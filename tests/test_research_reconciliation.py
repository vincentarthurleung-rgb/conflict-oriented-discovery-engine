"""Offline recovery tests: genuine signed executor receipts, no paid sends."""
import copy
import json
from pathlib import Path

import pytest

from code_engine.orchestration.pilot_attempt_evidence import AttemptEvidence
from code_engine.orchestration.pilot_budget import BudgetStop, ModelBudget
from code_engine.research.budget import ResearchBudget
from code_engine.research.reconciliation import (
    IsolationRegistry, QuarantinedWork, attempt_action, inspect_request,
    ledger_rows, reconcile_request, recover_settled_response, source_aliases,
)
from code_engine.research.storage import DownloadLedger, atomic, digest, file_hash
from tests.test_unified_research_cli import config


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    import socket
    def denied(*args, **kwargs):
        raise AssertionError("NO_REAL_NETWORK_OR_PAID_MODELS")
    monkeypatch.setattr(socket.socket, "connect", denied)
    monkeypatch.setattr(socket, "getaddrinfo", denied)


def environment(tmp_path, *, attempts=2):
    case = tmp_path / "CASE"
    case.mkdir()
    _, c = config(case)
    c["max_attempts"] = attempts
    for model in c["models"].values():
        model["max_input_tokens"] = 131072
    budget = ResearchBudget(case / "costs.sqlite", c, offline=True, case_id="CASE")
    return case, budget


def unknown(case, budget, *, pmcid="PMC7144025", tail="a" * 64):
    logical = "quality_v2:" + pmcid + "_window_deadbeef:" + tail
    # Model the existing ledger contents before ResearchBudget's global unknown
    # guard: these are real ModelBudget reservations, not invented acceptance.
    rid = ModelBudget.reserve(budget, "CASE", logical, 1, "quality_v2", 131072, 32768)
    budget.dispatch(rid)
    pending = case / "shared_model_cache" / ("raw_v1_" + tail + ".pending")
    atomic(pending, {"case_id": "CASE", "request_id": rid})
    row = next(r for r in ledger_rows(budget) if r["request_id"] == rid)
    run = case / "runs" / (pmcid + "_run")
    atomic(run / "report.json", {"case_id": "CASE", "exhaustive": {"work_directory": str(case / "exhaustive")}, "costs": {
        "config_sha256": budget.fingerprint, "requests": [row]}})
    atomic(run / "state.json", {"status": "PAUSED"})
    atomic(run / "sealed.json", {"report_sha256": file_hash(run / "report.json"),
                                "state_sha256": file_hash(run / "state.json")})
    identity = {"pmid": "32168811", "pmcid": pmcid, "doi": "10.3390/molecules25061264"}
    # Separate source aliases for a second publication in a shared Case.
    if pmcid != "PMC7144025":
        identity = {"pmid": "36558554", "pmcid": pmcid, "doi": "10.3390/nu14245394"}
    article = case / "sources" / (pmcid + ".json")
    atomic(article, {**identity, "sections": [{"text": "original publication evidence"}]})
    download = DownloadLedger(case / "downloads.sqlite", None)
    slot, existing = download.reserve(identity)
    if existing is None:
        download.settle(slot, {"status": "available", "article_path": str(article), "source_sha256": file_hash(article)})
    package = {"case_id": "CASE", "costs": {"requests": [row]},
               "sources": [{"identity": identity, "source_sha256": file_hash(article)}]}
    package["package_sha256"] = digest(package)
    package_path = case / "exhaustive" / pmcid / "package.json"
    atomic(package_path, package)
    return rid, {"pending_path": pending, "sealed_run": run,
                 "source_package": package_path, "owner_authorization_ref": "explicit owner selection in chat"}


def transport_receipt(case, budget, *, output=2, logical=None, status=200, raw_override=None):
    body = {"model": "deepseek-flash", "messages": [{"role": "user", "content": "Return JSON"}]}
    identity = {"schema_version": "exact_provider_request_v1", "provider": "deepseek",
                "endpoint": "https://api.deepseek.com/v1/chat/completions", "body_sha256": digest(body), "fixture": True}
    logical = logical or "quality_v2:PMC123_window_test:" + digest(identity)
    rid = ModelBudget.reserve(budget, "CASE", logical, 1, "quality_v2", 131072, 32768)
    budget.dispatch(rid)
    attempt = AttemptEvidence(case / "attempt_evidence", case_id="CASE", request_id=rid,
                              logical_id=logical, stage="quality_v2", attempt=1,
                              request_identity=identity, request_body=body)
    attempt.prepared()
    raw = {"model": "deepseek-flash", "usage": {"prompt_tokens": 10, "completion_tokens": output},
           "choices": [{"message": {"content": "{}"}}]}
    attempt.received_http(status, {"x-request-id": "provider-123"},
                          json.dumps(raw if raw_override is None else raw_override).encode())
    return rid, identity, attempt


def test_old_contract_remains_globally_blocked_and_inspection_is_readonly(tmp_path):
    case, budget = environment(tmp_path)
    rid, _ = unknown(case, budget)
    registry = IsolationRegistry(case, budget)
    before = ledger_rows(budget)
    assert registry.validated() == []
    assert registry.blocking_unknown_nusd() == 78643200
    assert inspect_request(budget, rid)["can_settle"] is False
    assert not registry.root.exists()
    assert ledger_rows(budget) == before
    with pytest.raises(BudgetStop, match="UNKNOWN_RECONCILIATION"):
        budget.reserve("CASE", "other", 1, "quality_v2", 1, 1)


def test_signed_isolation_retains_money_pending_and_blocks_all_source_aliases(tmp_path):
    case, budget = environment(tmp_path)
    rid, args = unknown(case, budget)
    before, pending = ledger_rows(budget), args["pending_path"].read_bytes()
    registry = IsolationRegistry(case, budget)
    value = registry.issue(rid, **args)
    assert registry.issue(rid, **args) == value  # immutable, idempotent authorization
    assert registry.blocking_unknown_nusd() == 0
    assert not value["supplier_settlement"] and not value["scientific_authorization"]
    assert ledger_rows(budget) == before
    assert args["pending_path"].read_bytes() == pending
    for identity in ({"pmcid": "pmc7144025"}, {"pmid": "32168811"},
                     {"doi": "https://doi.org/10.3390/MOLECULES25061264"}):
        with pytest.raises(QuarantinedWork):
            registry.assert_source_allowed(identity)
    # New request/version/window suffix does not release the publication.
    with pytest.raises(QuarantinedWork):
        registry.assert_logical_allowed("builder_v4:PMC7144025_window_NEW_RENDERER:" + "9" * 64)
    registry.assert_source_allowed({"pmcid": "PMC9783584"})
    registry.assert_logical_allowed("quality_v2:PMC71440250_window_other:" + "9" * 64)


def test_new_unknown_request_remains_blocking_after_explicit_single_isolation(tmp_path):
    case, budget = environment(tmp_path)
    rid, args = unknown(case, budget)
    registry = IsolationRegistry(case, budget)
    registry.issue(rid, **args)
    new, _ = unknown(case, budget, pmcid="PMC9783584", tail="c" * 64)
    assert new != rid
    assert registry.blocking_unknown_nusd() == 78643200
    assert len(registry.validated()) == 1


@pytest.mark.parametrize("field", ["signature", "case", "source", "request", "flags"])
def test_plain_json_flags_and_signed_payload_mutation_never_authorize(tmp_path, field):
    case, budget = environment(tmp_path)
    rid, args = unknown(case, budget)
    registry = IsolationRegistry(case, budget)
    registry.issue(rid, **args)
    path = registry.root / (rid + ".isolation.json")
    value = json.loads(path.read_text())
    if field == "signature":
        value = {"verified": True, "approved": True, "payload": value["payload"], "signature": "0" * 64}
    elif field == "case":
        value["payload"]["case_id"] = "OTHER"
    elif field == "source":
        value["payload"]["source_identity"]["pmcid"] = "PMC9783584"
    elif field == "request":
        value["payload"]["request"]["reserved"] = 0
    else:
        value["payload"]["supplier_settlement"] = True
    atomic(path, value)
    with pytest.raises(BudgetStop, match="signature_invalid"):
        registry.blocking_unknown_nusd()


@pytest.mark.parametrize("artifact", ["pending_path", "source_package", "sealed_run"])
def test_isolation_pinned_artifact_drift_is_fail_closed(tmp_path, artifact):
    case, budget = environment(tmp_path)
    rid, args = unknown(case, budget)
    registry = IsolationRegistry(case, budget)
    registry.issue(rid, **args)
    path = args[artifact] / "report.json" if artifact == "sealed_run" else args[artifact]
    path.write_text(path.read_text() + " ")
    with pytest.raises(BudgetStop, match="artifact_drift"):
        registry.blocking_unknown_nusd()


def test_source_package_cannot_bind_an_unrelated_publication(tmp_path):
    case, budget = environment(tmp_path)
    rid, args = unknown(case, budget)
    package = json.loads(args["source_package"].read_text())
    package["sources"][0]["identity"]["pmcid"] = "PMC9783584"
    package.pop("package_sha256")
    package["package_sha256"] = digest(package)
    atomic(args["source_package"], package)
    with pytest.raises(BudgetStop, match="lineage_unresolved"):
        IsolationRegistry(case, budget).issue(rid, **args)


def test_wrong_case_and_budget_binding_cannot_authorize(tmp_path):
    case, budget = environment(tmp_path)
    rid, args = unknown(case, budget)
    report_path = args["sealed_run"] / "report.json"
    report = json.loads(report_path.read_text())
    report["costs"]["config_sha256"] = "wrong-budget"
    atomic(report_path, report)
    seal = json.loads((args["sealed_run"] / "sealed.json").read_text())
    seal["report_sha256"] = file_hash(report_path)
    atomic(args["sealed_run"] / "sealed.json", seal)
    with pytest.raises(BudgetStop, match="sealed_request_binding"):
        IsolationRegistry(case, budget).issue(rid, **args)
    with pytest.raises(BudgetStop, match="case_ledger_root"):
        IsolationRegistry(tmp_path / "OTHER", budget)


def test_missing_key_or_pending_is_not_silently_recreated(tmp_path):
    case, budget = environment(tmp_path)
    rid, args = unknown(case, budget)
    registry = IsolationRegistry(case, budget)
    registry.issue(rid, **args)
    (registry.root / ".issuer_key").unlink()
    with pytest.raises(BudgetStop, match="key_missing"):
        registry.validated()
    assert not (registry.root / ".issuer_key").exists()


def test_inspect_then_settle_and_cache_recovery_are_idempotent(tmp_path):
    case, budget = environment(tmp_path)
    rid, identity, evidence = transport_receipt(case, budget)
    before = ledger_rows(budget)
    kwargs = {"evidence_root": evidence.root, "expected_identity": identity}
    assert inspect_request(budget, rid, **kwargs)["can_settle"]
    assert reconcile_request(budget, rid, **kwargs)["ledger_changed"] is False
    assert ledger_rows(budget) == before
    first = reconcile_request(budget, rid, apply=True, **kwargs)
    second = reconcile_request(budget, rid, apply=True, **kwargs)
    assert first["ledger_changed"] and not second["ledger_changed"]
    assert first["charged_nusd"] == 5400
    recovered = recover_settled_response(budget, rid, **kwargs)
    assert recovered["request_id"] == rid and recovered["settlement"] == "verified"
    assert json.loads(recovered["transport_response_bytes"]) == recovered["raw_provider_response"]
    assert len(ledger_rows(budget)) == 1


@pytest.mark.parametrize("kind", ["no_receipt", "bad_status", "missing_usage", "wrong_model", "wrong_identity", "excess_usage", "tampered"])
def test_untrusted_or_mismatched_evidence_cannot_settle(tmp_path, kind):
    case, budget = environment(tmp_path)
    kwargs = {}
    if kind == "bad_status":
        kwargs["status"] = 400
    elif kind == "missing_usage":
        kwargs["raw_override"] = {"model": "deepseek-flash", "approved": True}
    elif kind == "wrong_model":
        kwargs["raw_override"] = {"model": "other", "usage": {"prompt_tokens": 1, "completion_tokens": 1}}
    elif kind == "excess_usage":
        kwargs["output"] = 32769
    rid, identity, evidence = transport_receipt(case, budget, **kwargs)
    before = ledger_rows(budget)
    if kind == "no_receipt":
        root = case / "plain_json"
        atomic(root / (rid + ".json"), {"verified": True, "charged": 0})
    else:
        root = evidence.root
    if kind == "wrong_identity":
        identity = {**identity, "endpoint": "https://untrusted.invalid"}
    if kind == "tampered":
        path = evidence.directory / "http-body.bin"
        path.write_bytes(b'{"approved":true}')
    result = inspect_request(budget, rid, evidence_root=root, expected_identity=identity)
    assert result["can_settle"] is False
    with pytest.raises((BudgetStop, ValueError, FileNotFoundError)):
        reconcile_request(budget, rid, evidence_root=root, expected_identity=identity, apply=True)
    assert ledger_rows(budget) == before


def test_unknown_without_response_does_not_become_cache_hit(tmp_path):
    case, budget = environment(tmp_path)
    rid, _ = unknown(case, budget)
    assert not inspect_request(budget, rid, evidence_root=case / "attempt_evidence")["can_settle"]
    with pytest.raises(FileNotFoundError):
        recover_settled_response(budget, rid, evidence_root=case / "attempt_evidence")


def test_valid_signature_under_an_arbitrary_external_root_is_not_authority(tmp_path):
    import shutil
    case, budget = environment(tmp_path)
    rid, identity, evidence = transport_receipt(case, budget)
    other = tmp_path / "untrusted_evidence"
    shutil.copytree(evidence.root, other)
    assert not inspect_request(budget, rid, evidence_root=other)["can_settle"]
    with pytest.raises(BudgetStop, match="controlled_evidence_root"):
        reconcile_request(budget, rid, evidence_root=other, apply=True)


def test_concurrent_reconciliation_settles_once_and_uses_one_attempt(tmp_path):
    from concurrent.futures import ThreadPoolExecutor
    case, budget = environment(tmp_path)
    rid, identity, evidence = transport_receipt(case, budget)
    with ThreadPoolExecutor(max_workers=3) as pool:
        results = list(pool.map(lambda _: reconcile_request(budget, rid, evidence_root=evidence.root, apply=True), range(3)))
    assert sum(item["ledger_changed"] for item in results) == 1
    assert len(ledger_rows(budget)) == 1


def test_remaining_attempts_survive_renderer_change_and_no_presend_reservation_reset(tmp_path):
    case, budget = environment(tmp_path)
    logical = "quality_v2:PMC123_window_test:" + "a" * 64
    assert attempt_action(budget, logical) == {"action": "first_attempt", "attempt": 1, "attempts_used": 0}
    rid = budget.reserve("CASE", logical, 1, "quality_v2", 10, 10)
    assert attempt_action(budget, logical)["action"] == "reuse_reserved"
    changed = logical[:-64] + "b" * 64
    assert attempt_action(budget, changed)["reason"] == "reserved_request_identity_drift"
    budget.dispatch(rid)
    assert attempt_action(budget, changed)["reason"] == "unknown_lineage_send"
    budget.record_rejected_attempt(rid, {"http_status": 429, "provider": "DeepSeek", "model": "deepseek-flash", "reason": "HTTP429"})
    assert attempt_action(budget, changed) == {"action": "retry", "attempt": 2, "attempts_used": 1}
    # The integrating ResearchBudget enforces lineage retry numbering across
    # exact request hashes; this helper preserves that numbering in its plan.
    with pytest.raises(BudgetStop, match="retry_sequence"):
        budget.reserve("CASE", changed, 1, "quality_v2", 10, 10)
    second = budget.reserve("CASE", changed, 2, "quality_v2", 10, 10)
    budget.dispatch(second)
    budget.record_rejected_attempt(second, {"http_status": 429, "provider": "DeepSeek", "model": "deepseek-flash", "reason": "HTTP429"})
    assert attempt_action(budget, logical[:-64] + "c" * 64)["action"] == "exhausted"


def test_alias_validation_is_conservative():
    assert source_aliases({"doi": "DOI:10.3390/ABC", "pmcid": "pmc123"}) == {"doi": "10.3390/abc", "pmcid": "PMC123"}
    for value in ({}, {"pmcid": "PMC123garbage"}, {"pmid": "unknown"}, {"doi": "same-paper"}):
        with pytest.raises(BudgetStop):
            source_aliases(value)
