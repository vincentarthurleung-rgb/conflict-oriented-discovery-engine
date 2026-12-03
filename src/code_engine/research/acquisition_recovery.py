"""Versioned acquisition recovery; never reopens an immutable source journal.

Metadata recovery updates only the current corpus projection. Original discovery
and resolution rows remain evidence, and each network attempt is append-only.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import time
import xml.etree.ElementTree as ET

from code_engine.acquisition.literature_search import parse_pubmed_xml
from code_engine.corpus.identity import normalize_doi
from scripts import search_plan_v24_alpha318a3_correction_reference as correction

VERSION = "acquisition_recovery_v1"
TECHNICAL_METADATA_ERRORS = frozenset({
    "TimeoutError", "URLError", "HTTPError", "ConnectionError", "ConnectionResetError",
    "ConnectionAbortedError", "BrokenPipeError", "OSError", "SSLError", "SSLEOFError",
    "RemoteDisconnected", "IncompleteRead", "UnicodeDecodeError", "ParseError"})


def _json(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def _schema(db):
    db.execute("""CREATE TABLE IF NOT EXISTS acquisition_recovery_attempts(
        case_id TEXT, paper_key TEXT, attempt INTEGER, phase TEXT,
        payload TEXT, PRIMARY KEY(case_id,paper_key,attempt,phase))""")
    db.execute("""CREATE TABLE IF NOT EXISTS acquisition_recovery_projection(
        case_id TEXT, paper_key TEXT, status TEXT, payload TEXT,
        PRIMARY KEY(case_id,paper_key))""")


def verified_metadata(raw, expected):
    """Validate primary XML identifiers before reusing existing metadata gates."""
    raw = raw.encode() if isinstance(raw, str) else raw
    root = ET.fromstring(raw)
    articles = [root] if root.tag == "PubmedArticle" else root.findall("./PubmedArticle")
    if len(articles) != 1:
        raise ValueError("exactly_one_primary_pubmed_article_required")
    article = articles[0]
    primary = article.find("./MedlineCitation/PMID")
    pmid = (primary.text or "").strip() if primary is not None else ""
    if not pmid or pmid != str(expected.get("pmid") or ""):
        raise ValueError("official_metadata_primary_pmid_mismatch_or_missing")
    meta = parse_pubmed_xml(raw.decode("utf-8"), fallback_pmid=pmid)
    if meta.get("primary_identifier_conflicts"):
        raise ValueError("official_metadata_conflicting_primary_identifiers")
    for key in ("doi", "pmcid"):
        old, new = expected.get(key), meta.get(key)
        if old:
            left = normalize_doi(old) if key == "doi" else str(old).upper()
            right = normalize_doi(new) if new and key == "doi" else str(new or "").upper()
            if left != right:
                raise ValueError("official_metadata_primary_" + key + "_drift")
    rels = correction.parse_pubmed_relationships(raw)
    meta.update(publication_types=rels["publication_types"],
                correction_relationships=rels["relationships"],
                metadata_sha256=hashlib.sha256(raw).hexdigest(), metadata_xml=raw.decode("utf-8"))
    return meta


def recover_metadata(corpus, case_id, evidence_root, *, fetch_xml=None,
                     sleep=time.sleep, continue_work=lambda: True, max_attempts=3):
    """Recover technical metadata failures, counting the original call as attempt 1.

    `fetch_xml(record)` returns original PubMed XML bytes, not a parsed dict. No
    source download is performed and no new membership or download slot is made.
    A crashed reserved attempt counts toward the cap; it is never silently reset.
    """
    if type(max_attempts) is not int or not 1 <= max_attempts <= 3:
        raise ValueError("metadata_cumulative_attempt_cap_must_be_1_to_3")
    root = Path(evidence_root).resolve()
    root.mkdir(parents=True, exist_ok=True)
    if fetch_xml is None:
        if hasattr(corpus.client, "authorized") and not corpus.client.authorized and not getattr(corpus.client, "fixture", False):
            raise RuntimeError("new_metadata_acquisition_not_authorized")
        fetch_xml = lambda record: corpus.client.fetch(
            {"pmid": record["pmid"], "paper_id": record["pmid"]}, "pubmed")
    with corpus.tx() as db:
        _schema(db)
        rows = [dict(r) for r in db.execute(
            "SELECT p.*,m.reason FROM papers p JOIN membership m USING(paper_key) "
            "WHERE m.case_id=? AND m.decision='metadata_failed' ORDER BY p.paper_key", (case_id,))]
        frozen_row = db.execute("SELECT payload FROM cases WHERE case_id=?", (case_id,)).fetchone()
        if frozen_row is None:
            raise ValueError("recovery_case_missing")
        frozen = json.loads(frozen_row[0])
    results = []
    for row in rows:
        key = row["paper_key"]
        expected = json.loads(row["metadata"])
        if row["reason"].split(":", 1)[0].strip() not in TECHNICAL_METADATA_ERRORS:
            results.append({"paper_key": key, "status": "METADATA_IDENTITY_REVIEW_REQUIRED",
                            "reason": "Initial failure is not a recognized technical transport/parsing failure"})
            continue
        with corpus.tx() as db:
            # Recording the original failure once prevents resume resetting it.
            db.execute("INSERT OR IGNORE INTO acquisition_recovery_attempts VALUES(?,?,1,'completed',?)",
                       (case_id, key, _json({"status": "ORIGINAL_METADATA_FAILED", "reason": row["reason"]})))
        while continue_work():
            with corpus.tx() as db:
                count = db.execute("SELECT max(attempt) FROM acquisition_recovery_attempts "
                                   "WHERE case_id=? AND paper_key=?", (case_id, key)).fetchone()[0]
                # An uncompleted reserved attempt may still be in flight in a
                # different process. Never launch a concurrent retry of it.
                running = db.execute("SELECT 1 FROM acquisition_recovery_attempts r WHERE "
                    "r.case_id=? AND r.paper_key=? AND r.phase='reserved' AND NOT EXISTS "
                    "(SELECT 1 FROM acquisition_recovery_attempts c WHERE c.case_id=r.case_id "
                    "AND c.paper_key=r.paper_key AND c.attempt=r.attempt AND c.phase='completed')",
                    (case_id, key)).fetchone()
                current = db.execute("SELECT decision FROM membership WHERE case_id=? AND paper_key=?",
                                     (case_id, key)).fetchone()
                if current is None or current[0] != "metadata_failed":
                    break
                if running or count >= max_attempts:
                    results.append({"paper_key": key, "status": "METADATA_RECOVERY_IN_FLIGHT" if running
                                    else "METADATA_ATTEMPTS_EXHAUSTED", "attempts": count})
                    break
                attempt = count + 1
                db.execute("INSERT INTO acquisition_recovery_attempts VALUES(?,?,?,'reserved',?)",
                           (case_id, key, attempt, _json({"schema_version": VERSION})))
            sleep((1, 4)[attempt - 2])
            path = root / hashlib.sha256(key.encode()).hexdigest() / (str(attempt) + ".xml")
            path.parent.mkdir(parents=True, exist_ok=True)
            payload = {"attempt": attempt, "status": "METADATA_FAILED"}
            try:
                raw = fetch_xml(expected)
                raw = raw.encode("utf-8") if isinstance(raw, str) else bytes(raw)
                # Preserve even malformed/wrong-identity responses before parse.
                with path.open("xb") as stream:
                    stream.write(raw)
                payload["xml"] = {"path": str(path), "sha256": hashlib.sha256(raw).hexdigest()}
                meta = verified_metadata(raw, expected)
                identity = corpus.seen.check_source_identity(
                    {k: meta.get(k) for k in ("pmid", "pmcid", "doi")}, case_id="paper:" + str(meta["pmid"]))
                meta.update(identity)
                decision = corpus.relevance(frozen, meta)
                state = "eligible" if decision["eligible"] is True else "excluded" if decision["eligible"] is False else "uncertain"
                payload.update(status="METADATA_RECOVERED", decision=state,
                    correction_state=correction.classify(meta["publication_types"], meta["correction_relationships"])["state"])
                with corpus.tx() as db:
                    db.execute("UPDATE papers SET metadata=?,error=NULL WHERE paper_key=?",
                               (_json(meta), key))
                    db.execute("UPDATE membership SET decision=?,reason=? WHERE case_id=? AND paper_key=?",
                               (state, decision["reason"], case_id, key))
                    db.execute("INSERT INTO acquisition_recovery_attempts VALUES(?,?,?,'completed',?)",
                               (case_id, key, attempt, _json(payload)))
                    db.execute("INSERT OR REPLACE INTO acquisition_recovery_projection VALUES(?,?,?,?)",
                               (case_id, key, payload["status"], _json(payload)))
                results.append({"paper_key": key, **payload})
                break
            except Exception as exc:
                payload.update(error_type=type(exc).__name__, error=str(exc))
                with corpus.tx() as db:
                    db.execute("INSERT INTO acquisition_recovery_attempts VALUES(?,?,?,'completed',?)",
                               (case_id, key, attempt, _json(payload)))
                    db.execute("INSERT OR REPLACE INTO acquisition_recovery_projection VALUES(?,?,?,?)",
                               (case_id, key, payload["status"], _json(payload)))
                results.append({"paper_key": key, **payload})
    return {"schema_version": VERSION, "case_id": case_id, "recovery_rows": results,
            "model_calls": 0, "source_downloads": 0, "scientific_authorization": False}


def classify_source_recovery(metadata, *, journal_path=None, construction_failed=False):
    """A status projection only; it cannot grant acquisition or science authority."""
    rel = correction.classify(metadata.get("publication_types", []),
                              metadata.get("correction_relationships", []))
    if rel["state"] != "CORRECTION_REFERENCE_CLEAR":
        return {"status": rel["state"], "retry_allowed": False, "correction": rel}
    if construction_failed:
        return {"status": "CONSTRUCTION_IDENTITY_REVIEW_REQUIRED", "retry_allowed": False,
                "local_verified_handoff_projection_allowed": True}
    if journal_path:
        path = Path(journal_path)
        if (path / "request_manifest.json").exists():
            return {"status": "SOURCE_RECOVERY_AUTHORITY_REQUIRED", "retry_allowed": False,
                    "reason": "Existing journal is authoritative; no replacement journal or automatic refetch"}
    return {"status": "SOURCE_NOT_ATTEMPTED", "retry_allowed": False,
            "reason": "Normal acquisition authority must decide the initial request"}
