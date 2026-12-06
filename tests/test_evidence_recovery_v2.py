import copy
import hashlib
import json
from pathlib import Path
import socket

import pytest

from code_engine.research.evidence_recovery import recover_evidence_candidates, expand_window_from_explicit_links
from code_engine.fulltext.source_windows import plan_windows, extraction_block
from code_engine.fulltext.structural_table_source import structural_jats_source_view


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    def deny(*args, **kwargs):
        raise AssertionError("NO_NETWORK_OR_PAID_CALLS")
    monkeypatch.setattr(socket.socket, "connect", deny)
    monkeypatch.setattr(socket, "getaddrinfo", deny)


def sha(text):
    return hashlib.sha256(text.encode()).hexdigest()


def formal(text, source_sha="a" * 64):
    return {"observation_id": "software-observation", "experiment": {"experiment_label_raw": "HepG2 cells"},
        "provenance": {"fulltext_source_hash": source_sha, "evidence_spans": [
            {"evidence_span_id": "original-anchor", "text": text, "text_hash": sha(text)}]}}


def test_exact_references_retrieve_separate_source_coordinates_without_filling_values():
    source = {"sections": [{"text": "Figure 1C reports cell viability.", "source_xpath": "/results"},
        {"text": "Figure 1C: cells received 10 uM for 24 h.", "source_xpath": "/methods"},
        {"text": "Figure 1 reports 100 uM for 72 h.", "source_xpath": "/other-methods"},
        {"text": "Cells received 5 uM for 12 h.", "source_xpath": "/nearby"}]}
    row = formal(source["sections"][0]["text"])
    before = copy.deepcopy(row)
    result = recover_evidence_candidates(row, source, {"section_index": 0}, source_sha256="a" * 64)
    assert len(result["candidate_spans"]) == 1
    span = result["candidate_spans"][0]
    assert (span["section_index"], span["char_start"], span["char_end"]) == (1, 0, len(source["sections"][1]["text"]))
    assert span["text"] == source["sections"][1]["text"]
    assert row == before and not result["field_values_modified"] and not result["scientific_authorization"]


def test_generic_experiment_labels_or_nearby_methods_do_not_establish_linkage():
    row = formal("HepG2 cells had lower viability.")
    source = {"sections": [{"text": row["provenance"]["evidence_spans"][0]["text"]},
        {"text": "HepG2 cells received 10 uM for 24 h."}]}
    assert not recover_evidence_candidates(row, source, source_sha256="a" * 64)["candidate_spans"]


def test_explicit_links_require_source_digest_target_digest_and_exact_reference():
    source = {"sections": [{"text": "Experiment 2 cells received 10 uM."}]}
    row = formal("Experiment 2 reports lower viability.")
    link = {"observation_id": row["observation_id"], "source_sha256": "a" * 64,
        "reference_text": "Experiment 2", "link_type": "explicit_methods_reference", "target_section_index": 0,
        "target_section_sha256": sha(source["sections"][0]["text"]), "target_char_start": 0,
        "target_char_end": len(source["sections"][0]["text"])}
    result = recover_evidence_candidates(row, source, source_sha256="a" * 64, explicit_links=[link])
    assert any(l["link_type"] == "explicit_methods_reference" for l in result["candidate_links"])
    for field, value in [("source_sha256", "b" * 64), ("target_section_sha256", "b" * 64),
                         ("observation_id", "other-observation"), ("reference_text", "HepG2")]:
        bad = {**link, field: value}
        rejected = recover_evidence_candidates(row, source, source_sha256="a" * 64, explicit_links=[bad])
        assert rejected["unresolved"]
        assert not any(l["link_type"] == "explicit_methods_reference" for l in rejected["candidate_links"])
    with pytest.raises(ValueError, match="source_binding_mismatch"):
        recover_evidence_candidates(row, source, source_sha256="b" * 64)


def table_source(tmp_path, headers='headers="dose"'):
    path = tmp_path / "source.xml"
    path.write_text('<article><body><table-wrap><label>Table 1</label><table><thead><tr>'
        '<th id="dose">Dose (uM)</th><th id="response">Viability</th></tr></thead>'
        '<tbody><tr><td ' + headers + '>10</td><td>0.8</td></tr></tbody></table></table-wrap></body></article>')
    article = structural_jats_source_view(path, {"pmcid": "PMC900000001", "pmid": "900000001", "doi": None})
    target = tmp_path / "article.json"
    article["article_path"] = str(target)
    target.write_text(json.dumps(article))
    return article, hashlib.sha256(target.read_bytes()).hexdigest()


def table_formal(article, source_sha, quote="10"):
    window = plan_windows(article, source_sha)["windows"][0]
    block = extraction_block(window, article["pmcid"], article["pmid"])
    row = formal(quote, source_sha)
    start = block["text"].index(quote)
    row["provenance"]["evidence_spans"][0].update(block_id=block["block_id"], char_start=start, char_end=start+len(quote))
    return row, window


def test_table_explicit_header_relation_uses_separate_exact_cell_quotes(tmp_path):
    article, source_sha = table_source(tmp_path)
    row, window = table_formal(article, source_sha)
    result = recover_evidence_candidates(row, article, window, source_sha256=source_sha)
    assert [s["text"] for s in result["candidate_spans"]] == ["Dose (uM)"]
    assert result["candidate_links"][0]["link_type"] == "explicit_xml_table_header_candidate"
    assert result["candidate_spans"][0]["structural_source_lineage"]["verbatim_evidence_eligible"]
    assert result["candidate_links"][0]["experimental_arm_assignment"] == "REQUIRES_SOURCE_BOUNDED_REVIEW"


@pytest.mark.parametrize("headers", ["", 'headers="missing"'])
def test_table_adjacency_is_not_a_header_or_experimental_link(tmp_path, headers):
    article, source_sha = table_source(tmp_path, headers)
    row, window = table_formal(article, source_sha)
    result = recover_evidence_candidates(row, article, window, source_sha256=source_sha)
    assert not result["candidate_spans"]
    if headers:
        assert result["unresolved"][0]["reason"] == "table_header_id_missing_or_ambiguous"


def test_cross_cell_quote_stays_unresolved_and_source_drift_is_not_local_failure(tmp_path):
    article, source_sha = table_source(tmp_path)
    row, window = table_formal(article, source_sha, "10\t0.8")
    result = recover_evidence_candidates(row, article, window, source_sha256=source_sha)
    assert not result["candidate_spans"]
    assert any("not_verbatim" in r["reason"] for r in result["unresolved"])
    article["table_source_projection"]["regions"][0]["tables"][0]["cells"][0]["start"] += 1
    with pytest.raises(ValueError, match="drift"):
        recover_evidence_candidates(row, article, window, source_sha256=source_sha)


def methods_source():
    article = {"pmid": "900000001", "pmcid": "PMC900000001", "sections": [
        {"section_title": "Results", "text": "Figure 1C showed a decrease in cell viability."},
        {"section_title": "Materials and Methods", "text": "For Figure 1C, cells received 10 uM for 24 h."},
        {"section_title": "Materials and Methods", "text": "Figure 1 used 100 uM for 72 h."}]}
    window = plan_windows(article, "a" * 64)["windows"][0]
    return article, window


def test_unique_explicit_methods_enriches_first_request_with_exact_source_mapping():
    from code_engine.fulltext.source_windows import mapped_evidence_segments
    from code_engine.domain.extraction_routing import prepare_v3_prompt
    article, original = methods_source()
    before = copy.deepcopy(original)
    result = expand_window_from_explicit_links(article, original, source_sha256="a" * 64)
    assert result["expanded"] and original == before
    expanded = result["window"]
    assert expanded["window_id"] != original["window_id"]
    assert len(expanded["fragments"]) == 2
    assert expanded["fragments"][1]["source_role"] == "linked_methods"
    assert "100 uM" not in expanded["text"]
    assert expand_window_from_explicit_links(article, expanded, source_sha256="a" * 64)["window"] == expanded
    block = extraction_block(expanded, article["pmcid"], article["pmid"])
    prompt, _ = prepare_v3_prompt(article, block)
    assert "10 uM for 24 h" in prompt
    quote = "10 uM for 24 h"
    start = block["text"].index(quote)
    mapped = mapped_evidence_segments(expanded, {"evidence_span_id": "recovered-dose-time", "text": quote,
        "text_hash": sha(quote), "char_start": start, "char_end": start + len(quote)}, block=block)
    assert len(mapped) == 1 and mapped[0]["section_index"] == 1
    assert article["sections"][1]["text"][mapped[0]["char_start"]:mapped[0]["char_end"]] == quote
    assert mapped[0]["parent_block_span"]["char_start"] == start


@pytest.mark.parametrize("kind", ["ambiguous", "nearby", "same_number_other_panel", "generic_label", "resource_bound"])
def test_uncertain_methods_or_budget_does_not_expand_window(kind):
    article, original = methods_source()
    kwargs = {}
    if kind == "ambiguous":
        article["sections"].append({"section_title": "Methods", "text": "Figure 1C used another experimental arm at 20 uM."})
    elif kind == "nearby":
        article["sections"][1]["text"] = "Cells received 10 uM for 24 h."
    elif kind == "same_number_other_panel":
        article["sections"][1]["text"] = "Figure 1D cells received 10 uM for 24 h."
    elif kind == "generic_label":
        article["sections"][0]["text"] = "HepG2 cells showed a decrease in cell viability."
        original = plan_windows(article, "a" * 64)["windows"][0]
        article["sections"][1]["text"] = "HepG2 cells received 10 uM for 24 h."
    else:
        kwargs["max_chars"] = len(original["text"]) + 1
    result = expand_window_from_explicit_links(article, original, source_sha256="a" * 64, **kwargs)
    assert not result["expanded"] and result["window"] == original
    if kind in ("ambiguous", "resource_bound"):
        assert result["diagnostics"]


def test_table_header_enrichment_uses_explicit_id_and_separate_fragments(tmp_path):
    article, source_sha = table_source(tmp_path)
    full = plan_windows(article, source_sha)["windows"][0]
    start = full["text"].index("10")
    window = {**full, "text": "10", "text_sha256": sha("10"), "source_char_start": start, "source_char_end": start + 2}
    result = expand_window_from_explicit_links(article, window, source_sha256=source_sha)
    assert result["expanded"]
    assert [f["text"] for f in result["window"]["fragments"]] == ["10", "Dose (uM)"]
    assert result["window"]["fragments"][1]["source_role"] == "linked_table_header"
    assert result["window"]["fragments"][1]["evidence_recovery_basis"]["header_id"] == "dose"


def test_expansion_rejects_corrupt_original_window_binding():
    article, window = methods_source()
    bad = {**window, "text": "injected 5 uM", "text_sha256": sha("injected 5 uM")}
    with pytest.raises(ValueError, match="source_binding_drift"):
        expand_window_from_explicit_links(article, bad, source_sha256="a" * 64)


@pytest.mark.parametrize("policy", ["machine-dual-review-v1", "machine-dual-review-v2"])
@pytest.mark.parametrize("failure", ["table_formatting_or_cross_cell_span_is_not_verbatim_scientific_evidence", "structural_source_artifact_hash_drift"])
def test_backend_local_mapping_isolation_is_v2_only_and_integrity_always_propagates(tmp_path, monkeypatch, policy, failure):
    from code_engine.orchestration import pilot_backend
    from tests.test_fulltext_observation_v3_domain_portability import payload as draft_payload
    from code_engine.fulltext.evidence_anchors import generate_evidence_anchors
    text = "Drug alpha and Drug beta reduced response versus vehicle."
    article = {"pmid": "900000001", "pmcid": "PMC900000001", "sections": [{"section_title": "Results", "text": text}]}
    path = tmp_path / "article.json"
    path.write_text(json.dumps(article))
    source_sha = hashlib.sha256(path.read_bytes()).hexdigest()
    window = plan_windows(article, source_sha)["windows"][0]
    request = {"article": article, "source_artifact": str(path), "source_sha256": source_sha, "window": window}
    backend = pilot_backend.ExistingStagesBackend(repository=Path.cwd(), catalog=object(), transport=None,
        pricing={"experimental_v3_core": {"model": "software-model", "max_output_tokens": 32768}},
        scientific_policy=policy)
    body, block, _ = backend.prepare_v3_request(request, model="software-model", max_output_tokens=32768)
    value = draft_payload(text, [("primary", "drug_treatment", "Drug alpha")], design="in_vitro", endpoint="response")
    second = draft_payload(text, [("primary", "drug_treatment", "Drug beta")], design="in_vitro", endpoint="response")
    value["experimental_observations"].extend(second["experimental_observations"])
    anchor = generate_evidence_anchors(block_id=block["block_id"], source_document_id=article["pmcid"], block_text=block["text"])[0].anchor_id
    def reanchor(item):
        if isinstance(item, dict):
            for key, v in item.items():
                if key == "evidence_anchor_ids": item[key] = [anchor]
                else: reanchor(v)
        elif isinstance(item, list):
            for v in item: reanchor(v)
    reanchor(value)
    original = pilot_backend.mapped_evidence_segments
    calls = []
    def mapping(*args, **kwargs):
        calls.append(True)
        if len(calls) == 1: raise ValueError(failure)
        return original(*args, **kwargs)
    monkeypatch.setattr(pilot_backend, "mapped_evidence_segments", mapping)
    raw = {"choices": [{"message": {"content": json.dumps(value)}}]}
    if policy.endswith("v1") or failure.endswith("hash_drift"):
        with pytest.raises(ValueError, match=failure):
            backend.derive_response("experimental_v3_core", request, raw, request_body=body)
    else:
        result = backend.derive_response("experimental_v3_core", request, raw, request_body=body)
        assert len(result["records"]) == 1 and len(result["assembly_failures"]) == 1
        assert result["assembly_failures"][0]["failure_stage"] == "source_evidence_mapping"
        assert result["records"][0]["ExperimentalObservationV3"]["interventions"][0]["agent_mention"] == "Drug beta"
        assert "evidence_recovery" in result["records"][0]
