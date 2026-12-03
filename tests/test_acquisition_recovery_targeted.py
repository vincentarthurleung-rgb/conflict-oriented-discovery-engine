"""Offline source recovery preserves frozen evidence and rejects false authority."""
from dataclasses import replace
import hashlib
import json
from pathlib import Path
import sqlite3

import pytest

from code_engine.acquisition.pilot_corpus import PilotCorpus
from code_engine.construction import handoff_adapter as adapter
from code_engine.research.acquisition_recovery import (
    recover_metadata, verified_metadata, classify_source_recovery)
from code_engine.research.blind_source_projection import (
    IDENTIFIER, recover_verified_handoff, verify_projection, resolve_original_span,
    trace_original_span)
from scripts.run_code_post_pilot_handoff_to_construction_adapter_offline import CONFIG


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    def denied(*args, **kwargs):
        raise AssertionError("No external sends in acquisition recovery tests")
    monkeypatch.setattr("urllib.request.urlopen", denied)


class Seen:
    def check_source_identity(self, identity, **kwargs):
        return identity


def corpus(tmp_path):
    c = PilotCorpus(tmp_path / "corpus.sqlite", seen=Seen(), client=None,
                    relevance=lambda req, meta: {"eligible": None, "reason": "pending fulltext relevance"},
                    acquire=lambda meta: pytest.fail("Recovery must not download"), min_interval=0)
    request = {"case_id": "case", "inclusion_criteria": ["primary"], "exclusion_criteria": ["review"],
               "queries": [{"query_id": "q"}]}
    c.freeze_case(request)
    with c.tx() as d:
        d.execute("INSERT INTO papers VALUES(?,?,?,NULL,NULL)", ("metadata:123", json.dumps({"pmid": "123"}), "pending"))
        d.execute("INSERT INTO membership VALUES(?,?,?,?,?)", ("case", "metadata:123", "metadata_failed", "TimeoutError: timeout", '["q"]'))
        d.execute("INSERT INTO resolution VALUES(?,?,?,?,?,?,?)", ("case", "q", 0, 0, "metadata:123", "metadata_failed", "original timeout"))
    return c


def xml(pmid="123", correction=False):
    rel = '<CommentsCorrectionsList><CommentsCorrections RefType="ErratumIn"><PMID>987</PMID></CommentsCorrections></CommentsCorrectionsList>' if correction else ""
    return (f'<PubmedArticleSet><PubmedArticle><MedlineCitation><PMID>{pmid}</PMID>'
            '<Article><ArticleTitle>Trial</ArticleTitle><PublicationTypeList><PublicationType>Journal Article</PublicationType>'
            f'</PublicationTypeList></Article>{rel}</MedlineCitation><PubmedData><ArticleIdList>'
            '<ArticleId IdType="doi">10.1234/own</ArticleId><ArticleId IdType="pmc">PMC123</ArticleId>'
            '</ArticleIdList></PubmedData></PubmedArticle></PubmedArticleSet>').encode()


def test_metadata_success_is_idempotent_and_preserves_original_resolution(tmp_path):
    c = corpus(tmp_path)
    calls, waits = [], []
    def fetch(record):
        calls.append(record)
        return xml(correction=True)
    result = recover_metadata(c, "case", tmp_path / "evidence", fetch_xml=fetch, sleep=waits.append)
    assert result["recovery_rows"][0]["status"] == "METADATA_RECOVERED"
    assert result["recovery_rows"][0]["correction_state"] == "CORRECTION_REFERENCE_UNRESOLVED"
    assert len(calls) == 1 and waits == [1]
    assert result["source_downloads"] == 0
    with c.tx() as d:
        assert d.execute("SELECT count(*) FROM papers").fetchone()[0] == 1
        assert d.execute("SELECT count(*) FROM membership").fetchone()[0] == 1
        assert d.execute("SELECT decision FROM membership").fetchone()[0] == "uncertain"
        assert tuple(d.execute("SELECT decision,reason FROM resolution").fetchone()) == ("metadata_failed", "original timeout")
        meta = json.loads(d.execute("SELECT metadata FROM papers").fetchone()[0])
        assert meta["correction_relationships"][0]["ref_type"] == "ErratumIn"
    assert recover_metadata(c, "case", tmp_path / "evidence", fetch_xml=fetch, sleep=waits.append)["recovery_rows"] == []
    assert len(calls) == 1


def test_metadata_three_total_attempts_and_xml_preserved_before_bad_identity(tmp_path):
    c = corpus(tmp_path)
    waits, calls = [], []
    def fetch(record):
        calls.append(record)
        return xml("999")
    recover_metadata(c, "case", tmp_path / "evidence", fetch_xml=fetch, sleep=waits.append)
    recover_metadata(c, "case", tmp_path / "evidence", fetch_xml=fetch, sleep=waits.append)
    assert len(calls) == 2 and waits == [1, 4]
    assert len(list((tmp_path / "evidence").rglob("*.xml"))) == 2
    with c.tx() as d:
        assert d.execute("SELECT max(attempt) FROM acquisition_recovery_attempts").fetchone()[0] == 3
        assert d.execute("SELECT decision FROM membership").fetchone()[0] == "metadata_failed"


def test_crashed_metadata_lease_does_not_launch_parallel_retry(tmp_path):
    c = corpus(tmp_path)
    recover_metadata(c, "case", tmp_path / "evidence", fetch_xml=lambda _: xml(), continue_work=lambda: False)
    with c.tx() as d:
        d.execute("INSERT INTO acquisition_recovery_attempts VALUES('case','metadata:123',2,'reserved','{}')")
    result = recover_metadata(c, "case", tmp_path / "evidence", fetch_xml=lambda _: pytest.fail("unsafe resend"))
    assert result["recovery_rows"][0]["status"] == "METADATA_RECOVERY_IN_FLIGHT"


def test_primary_identity_drift_and_ambiguous_metadata_rejected():
    with pytest.raises(ValueError, match="doi_drift"):
        verified_metadata(xml(), {"pmid": "123", "doi": "10.1234/other"})
    with pytest.raises(ValueError, match="exactly_one"):
        verified_metadata(b"<PubmedArticleSet/>", {"pmid": "123"})
    duplicate = xml().replace(b'</ArticleIdList>', b'<ArticleId IdType="doi">10.1234/other</ArticleId></ArticleIdList>')
    with pytest.raises(ValueError, match="conflicting_primary"):
        verified_metadata(duplicate, {"pmid": "123"})


def test_nontransport_metadata_failure_requires_review_not_automatic_retry(tmp_path):
    c = corpus(tmp_path)
    with c.tx() as d:
        d.execute("UPDATE membership SET reason='ValueError:official_metadata_primary_pmid_mismatch_or_missing'")
    result = recover_metadata(c, "case", tmp_path / "evidence", fetch_xml=lambda _: pytest.fail("identity gate retried"))
    assert result["recovery_rows"][0]["status"] == "METADATA_IDENTITY_REVIEW_REQUIRED"
    assert not list((tmp_path / "evidence").rglob("*.xml"))


def test_existing_source_journal_cannot_be_reopened(tmp_path):
    journal = tmp_path / "journal"
    journal.mkdir()
    (journal / "request_manifest.json").write_text("{}")
    result = classify_source_recovery({"publication_types": ["Journal Article"], "correction_relationships": []}, journal_path=journal)
    assert result["status"] == "SOURCE_RECOVERY_AUTHORITY_REQUIRED"
    assert not result["retry_allowed"]
    correction = classify_source_recovery({"publication_types": ["Journal Article"], "correction_relationships": [{"ref_type": "ErratumIn"}]}, journal_path=journal)
    assert correction["status"] == "CORRECTION_REFERENCE_UNRESOLVED"


def actual_config(pmid):
    source_root = Path(CONFIG.repository_root) / "research_runs/QUERCETIN_HEPG2_EXHAUSTIVE_REFERENCE_20261201/sources"
    pilot = source_root / pmid
    if not (pilot / "journal/handoff.json").exists():
        pytest.skip("Private actual source handoff unavailable in this checkout")
    identity = json.loads((pilot / "source_identity.json").read_text())
    marker = "pilot_source_root_sha256"
    cfg = replace(CONFIG, pilot_directory=str(pilot), pilot_marker=marker,
                  pilot_root_sha256=adapter.root_hash(pilot, marker),
                  handoff_sha256=adapter.sha256((pilot / "journal/handoff.json").read_bytes()),
                  source_id=pmid, **{k: identity[k] for k in ("pmid", "pmcid", "doi")})
    token = json.loads((source_root / "derived" / pmid / "token_authority.json").read_text())
    return cfg, token, pilot


@pytest.mark.parametrize("pmid", ["29163752", "26419945"])
def test_real_verified_handoff_blinding_recovers_without_touching_source(tmp_path, pmid):
    cfg, token, pilot = actual_config(pmid)
    before = adapter.root_hash(pilot, cfg.pilot_marker)
    with pytest.raises(ValueError, match="source identifier in model-visible"):
        adapter.adapt_verified_handoff(cfg, token)
    result = recover_verified_handoff(cfg, token, tmp_path)
    assert result["status"] == "available"
    assert adapter.root_hash(pilot, cfg.pilot_marker) == before
    again = recover_verified_handoff(cfg, token, tmp_path)
    assert again == result
    article = json.loads(Path(result["article_path"]).read_text())
    original, mapping = verify_projection(article)
    assert len(original["sections"]) == len(article["sections"])
    assert sum(bool(r["redactions"]) for r in mapping["regions"]) > 0
    for projected, orig in zip(article["sections"], original["sections"]):
        assert len(projected["text"]) == len(orig["text"])
        assert not IDENTIFIER.search(projected["text"])
    envelope = json.loads(Path(result["construction_envelope"]["path"]).read_text())
    assert adapter.verify_downstream_deterministic_consumer(envelope)["status"] == "PASS"
    # Every projected region has an exact, unchanged source prefix or suffix.
    for sec, region in zip(article["sections"], mapping["regions"]):
        cut = next((r["start"] for r in region["redactions"]), len(sec["text"]))
        if cut:
            text = sec["text"][:cut]
            recovered = resolve_original_span(article, region["region_id"], 0, cut,
                expected_projected_sha256=hashlib.sha256(text.encode()).hexdigest())
            assert recovered["text"] == text
    masked = next(r for r in mapping["regions"] if r["redactions"])
    redaction = masked["redactions"][0]
    sec = next(s for s in article["sections"] if s["source_region_id"] == masked["region_id"])
    a, b = redaction["start"], redaction["end"]
    traced = trace_original_span(article, masked["region_id"], a, b,
        expected_projected_sha256=hashlib.sha256(sec["text"][a:b].encode()).hexdigest())
    assert traced["contains_masked_identity"] and not traced["verbatim_evidence_eligible"]
    assert IDENTIFIER.search(traced["text"])
    with pytest.raises(ValueError, match="not_verbatim"):
        resolve_original_span(article, masked["region_id"], a, b,
            expected_projected_sha256=hashlib.sha256(sec["text"][a:b].encode()).hexdigest())
    article["sections"][0]["text"] += "tamper"
    with pytest.raises(ValueError, match="mapping_drift"):
        verify_projection(article)


def test_forged_source_identity_cannot_gain_projection(tmp_path):
    cfg, token, _ = actual_config("29163752")
    with pytest.raises(adapter.AdapterValidationError, match="SOURCE_IDENTITY_MISMATCH"):
        recover_verified_handoff(replace(cfg, doi="10.1234/fake"), token, tmp_path)
