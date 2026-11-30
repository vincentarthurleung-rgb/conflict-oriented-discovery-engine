"""Exercise repaired joins through real modules with offline transports only."""
import copy
import json
import socket
from pathlib import Path

import pytest

from code_engine.construction.source_quote_localization import SourceQuoteLocalizationError, localize_for_quality
from code_engine.discovery.ai_review_shadow import file_hash
from code_engine.orchestration.pilot_backend import ExistingStagesBackend, RetryableProviderFailure
from code_engine.orchestration.pilot_budget import BudgetStop
from code_engine.orchestration.pilot_delivery import STAGES
from code_engine.research.budget import ResearchBudget
from code_engine.research.runner import ResearchRunner
from code_engine.system_b.annotation_schemas.registry import canonical_json
from tests.test_unified_research_cli import ExternalTransport, config, controls


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    def deny(*args, **kwargs):
        raise AssertionError("NETWORK_OR_PAID_MODEL_FORBIDDEN")
    for name in ("connect", "connect_ex"):
        monkeypatch.setattr(socket.socket, name, deny)
    for name in ("create_connection", "getaddrinfo"):
        monkeypatch.setattr(socket, name, deny)


def window_bundles(tmp_path, *, abstract="", corrupt=False):
    text = "Drug α at 80\u00a0μM reduced the measured response versus vehicle."
    article = {"pmid": "900000001", "pmcid": "PMC900000001", "title": "Software fixture",
               "abstract": abstract, "sections": [{"section_title": "Results", "text": text}]}
    path = tmp_path / "article.json"
    path.write_text(canonical_json(article))
    source = {"identity": {"pmid": article["pmid"], "pmcid": article["pmcid"], "doi": None},
              "article_path": str(path), "binding": {"source_sha256": file_hash(path)}}
    if corrupt:
        path.write_text(canonical_json({**article, "title": "Changed source"}))

    class Catalog:
        def window_source(self, spec):
            return {"article": article, "token": "src_" + "a" * 64}

    pricing = {stage: {"max_input_tokens": 131072}
               for stage in ("builder_v4", "quality_v2", "experimental_v3_core")}
    backend = ExistingStagesBackend(repository=Path.cwd(), catalog=Catalog(), transport=None, pricing=pricing)
    return backend.construction_bundles(source), text


def test_real_body_bundles_bind_new_localization_to_original_source(tmp_path):
    bundles, text = window_bundles(tmp_path)
    bundle, = bundles
    result = localize_for_quality(text.replace("\u00a0", " "), bundle["document"],
                                 context=bundle["source_localization_context"])
    assert result["localization_status"] == "PERMITTED_WHITESPACE_EQUIVALENT"
    assert result["original_source_text"] == text
    assert result["original_source_coordinates"]["char_start"] == 0
    assert not result["exact_match_boolean"] and not result["scientific_authorization"]


def test_source_drift_blocks_bundle_before_any_quality_request(tmp_path):
    with pytest.raises(SourceQuoteLocalizationError, match="frozen_source_hash_mismatch"):
        window_bundles(tmp_path, corrupt=True)


def test_abstract_windows_do_not_gain_body_localization_authority(tmp_path):
    abstract = "An abstract finding at 80\u00a0μM."
    bundles, _ = window_bundles(tmp_path, abstract=abstract)
    body, = [b for b in bundles if "source_localization_context" in b]
    abstract_bundle, = [b for b in bundles if "source_localization_context" not in b]
    assert all(type(f["section_index"]) is int for f in body["window"]["fragments"])
    with pytest.raises(SourceQuoteLocalizationError, match="SOURCE_QUOTE_NOT_FOUND"):
        localize_for_quality(abstract.replace("\u00a0", " "), abstract_bundle["document"])


class RepairTransport(ExternalTransport):
    def __init__(self, mode):
        super().__init__()
        self.mode = mode
        self.failures = 0
        self.builder_attempts = 0

    def send(self, provider, body):
        builder = body["messages"][-1]["content"].startswith("Source token: ")
        if builder:
            self.builder_attempts += 1
            if self.mode in ("429", "unknown") and not self.failures:
                self.failures += 1
                raise RetryableProviderFailure("SOFTWARE_REJECTION_FIXTURE", safe_to_retry=True,
                                               http_status=429 if self.mode == "429" else None)
        response = super().send(provider, body)
        if builder and self.mode == "duplicates":
            value = json.loads(response["choices"][0]["message"]["content"])
            value["candidates"].append(copy.deepcopy(value["candidates"][0]))
            response["choices"][0]["message"]["content"] = canonical_json(value)
        return response


@pytest.mark.parametrize("mode", ["duplicates", "429", "unknown"])
def test_unified_runner_preserves_quality_join_and_bounded_retry(tmp_path, monkeypatch, mode):
    cfg, values = config(tmp_path)
    values["max_attempts"] = 2
    cfg.write_text(canonical_json(values))
    transport = RepairTransport(mode)
    monkeypatch.setattr("code_engine.research.runner.get_transport", lambda *a, **kw: transport)
    runner = ResearchRunner(tmp_path / "research", "CASE")
    run = runner.store.create("androgen receptor affects skeletal muscle regeneration",
        controls(execution_config=str(cfg), offline_recording=str(tmp_path / "external.json")))
    report = runner.execute(run)
    package = json.loads((run / "scientific_package.json").read_text())
    science = run / "science" / "CASE"
    assert package["run_manifest"]["stage_contract_version"] == "case_stages_v6"
    assert [s["stage"] for s in package["run_manifest"]["stages"]] == list(STAGES)
    assert not report["scientific_authorization"]
    if mode == "unknown":
        assert package["terminal_state"] == "MODEL_FAILED"
        assert transport.builder_attempts == 1
        assert report["costs"]["unknown_nusd"] > 0
        assert not report["costs"]["rejected_attempts"]
        assert list(runner.store.case.rglob("raw_v1_*.pending"))
        return
    assert report["stages"]["quality_v2"]["status"] == "COMPLETED", package["reason"]
    assert report["stages"]["experimental_v3_core"]["status"] == "COMPLETED", package["reason"]
    if mode == "duplicates":
        quality = [json.loads(p.read_text()) for p in science.glob("*_quality.json")]
        assert quality and all(len(q["request_manifest"]["quality_payload"]["candidate_packets"]) == 1 for q in quality)
        assert all(c["original_array_positions"] == [0, 1] for q in quality for c in q["validated_claims"])
    else:
        rejected, = [r for r in report["costs"]["requests"] if r["state"] == "REJECTED"]
        assert rejected["charged"] is None
        assert report["costs"]["known_rejection_reserved_nusd"] == rejected["reserved"] > 0
        assert report["costs"]["unknown_nusd"] == 0
        assert any(r["logical_id"] == rejected["logical_id"] and r["attempt"] == 2 and r["state"] == "SETTLED"
                   for r in report["costs"]["requests"])
        assert list(science.glob("*_rejected_attempt_1.json"))
        assert not list(runner.store.case.rglob("raw_v1_*.pending"))


def test_rejected_attempt_retains_cap_and_dispatch_limits_after_restart(tmp_path):
    _, values = config(tmp_path)
    values["max_attempts"] = 2
    values["max_dispatches"] = 1
    path = tmp_path / "budget.sqlite"
    budget = ResearchBudget(path, values, offline=True, case_id="CASE")
    rid = budget.reserve("CASE", "builder", 1, "builder_v4", 100, 50)
    budget.dispatch(rid)
    receipt = {"provider": "DeepSeek", "model": "deepseek-flash", "http_status": 429, "reason": "SOFTWARE_FIXTURE"}
    budget.record_rejected_attempt(rid, receipt)
    restored = ResearchBudget(path, values, offline=True, case_id="CASE")
    snap = restored.snapshot("CASE")
    assert snap["accounted_nusd"] == snap["known_rejection_reserved_nusd"] > 0
    assert snap["rejected_attempts"] == [{"request_id": rid, "evidence": receipt}]
    with pytest.raises(BudgetStop, match="max_dispatches_reached"):
        restored.reserve("CASE", "builder", 2, "builder_v4", 100, 50)
    values["max_dispatches"] = 2
    values["case_cap_usd"] = str(snap["accounted_nusd"] / 10**9)
    capped = ResearchBudget(tmp_path / "capped.sqlite", values, offline=True, case_id="CASE")
    rid = capped.reserve("CASE", "builder", 1, "builder_v4", 100, 50)
    capped.dispatch(rid)
    capped.record_rejected_attempt(rid, receipt)
    with pytest.raises(BudgetStop, match="case_financial_cap"):
        capped.reserve("CASE", "builder", 2, "builder_v4", 100, 50)


@pytest.mark.parametrize("field,value", [("http_status", 500), ("http_status", None), ("provider", "other"), ("model", "other")])
def test_unverified_rejection_cannot_clear_unknown_dispatch(tmp_path, field, value):
    _, values = config(tmp_path)
    budget = ResearchBudget(tmp_path / "budget.sqlite", values, offline=True, case_id="CASE")
    rid = budget.reserve("CASE", "builder", 1, "builder_v4", 100, 50)
    budget.dispatch(rid)
    receipt = {"provider": "DeepSeek", "model": "deepseek-flash", "http_status": 429, "reason": "SOFTWARE_FIXTURE", field: value}
    with pytest.raises(BudgetStop, match="unverified_provider_rejection"):
        budget.record_rejected_attempt(rid, receipt)
    assert budget.snapshot()["unknown_nusd"] > 0
    with pytest.raises(BudgetStop, match="IN_FLIGHT_UNKNOWN"):
        budget.reserve("CASE", "other", 1, "builder_v4", 100, 50)


@pytest.mark.parametrize("status,safe", [(429, True), (503, False)])
def test_provider_rejection_preserves_http_status_without_sending(monkeypatch, status, safe):
    import httpx
    from code_engine.orchestration.pilot_backend import PilotProviderTransport
    monkeypatch.setenv("DEEPSEEK_API_KEY", "OFFLINE_SOFTWARE_FIXTURE")
    response = httpx.Response(status, headers={"Retry-After": "0"},
                              request=httpx.Request("POST", "https://api.deepseek.com/v1/chat/completions"))
    transport = PilotProviderTransport(execute_authorized=True, post=lambda *a, **kw: response)
    with pytest.raises(RetryableProviderFailure) as caught:
        transport.send("DeepSeek", {"model": "deepseek-flash", "messages": []})
    assert caught.value.http_status == status
    assert caught.value.safe_to_retry is safe
