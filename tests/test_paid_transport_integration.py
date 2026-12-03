"""External HTTP replacement only: exercise the real paid transport adapter."""
import json

import httpx
import pytest

from code_engine.orchestration.pilot_attempt_evidence import AttemptEvidence, read_verified
from code_engine.orchestration.pilot_backend import PilotProviderTransport
from code_engine.research.paid_io import dispatch, send_transport


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    import socket
    def denied(*args, **kwargs):
        raise AssertionError("NO_REAL_NETWORK_OR_MODEL_SENDS")
    monkeypatch.setattr(socket.socket, "connect", denied)
    monkeypatch.setattr(socket, "getaddrinfo", denied)
    monkeypatch.setenv("DEEPSEEK_API_KEY", "OFFLINE_TRANSPORT_TEST_CREDENTIAL")


def evidence(tmp_path):
    value = AttemptEvidence(tmp_path / "attempt_evidence", case_id="CASE", request_id="request",
                            logical_id="quality_v2:PMC123_window_one", stage="quality_v2", attempt=1,
                            request_identity={"provider": "deepseek"}, request_body={"model": "deepseek-flash"})
    value.prepared()
    return value


@pytest.mark.parametrize("status", [200, 400, 429, 500])
def test_real_transport_preserves_response_before_status_check_and_json_parse(tmp_path, status):
    trace = evidence(tmp_path)
    response = httpx.Response(status, content=b"not JSON", headers={"X-Request-ID": "supplier-123", "Retry-After": "0"},
                              request=httpx.Request("POST", "https://api.deepseek.com/v1/chat/completions"))
    transport = PilotProviderTransport(execute_authorized=True, post=lambda *args, **kwargs: response)
    with pytest.raises(Exception):
        send_transport(transport, "deepseek", {"model": "deepseek-flash"}, trace)
    verified = read_verified(trace.root, "request")
    assert verified["response"]["http_status"] == status
    assert verified["raw_response_bytes"] == b"not JSON"
    assert verified["response"]["provider_request_ids"] == {"x-request-id": "supplier-123"}
    assert verified["events"][-1]["kind"] == "failed"
    assert [e["kind"] for e in verified["events"]][:2] == ["prepared", "received_http"]


def test_capture_failure_precedes_status_or_json_and_does_not_claim_success(tmp_path, monkeypatch):
    trace = evidence(tmp_path)
    response = httpx.Response(200, json={"choices": []}, request=httpx.Request("POST", "https://api.deepseek.com"))
    def failed_write(*args, **kwargs):
        raise OSError("disk full before parsing")
    monkeypatch.setattr(trace, "received_http", failed_write)
    parsed = []
    monkeypatch.setattr(response, "json", lambda: parsed.append(True))
    transport = PilotProviderTransport(execute_authorized=True, post=lambda *args, **kwargs: response)
    with pytest.raises(OSError, match="before parsing"):
        send_transport(transport, "deepseek", {}, trace)
    verified = read_verified(trace.root, "request")
    assert parsed == []
    assert verified["response"] is None
    assert verified["events"][-1]["kind"] == "failed"


def test_live_transport_without_evidence_support_is_never_called(tmp_path):
    trace = evidence(tmp_path)
    class Unsupported:
        sends = 0
        def send(self, *args, **kwargs):
            self.sends += 1
            raise AssertionError("must not send")
    transport = Unsupported()
    with pytest.raises(RuntimeError, match="requires_attempt_evidence"):
        send_transport(transport, "deepseek", {}, trace)
    assert transport.sends == 0


def test_live_response_echoed_credential_never_reaches_scientific_capture_or_parser(tmp_path):
    trace = evidence(tmp_path)
    response = httpx.Response(200, json={"error": "OFFLINE_TRANSPORT_TEST_CREDENTIAL"},
                              request=httpx.Request("POST", "https://api.deepseek.com"))
    transport = PilotProviderTransport(execute_authorized=True, post=lambda *args, **kwargs: response)
    parsed, scientific_raw = [], []
    original_json = response.json
    def parse():
        parsed.append(True)
        return original_json()
    response.json = parse
    class Backend:
        fixture = False
        def dispatch_raw(self, provider, body, **kwargs):
            return transport.send(provider, body, **kwargs)
    with pytest.raises(RuntimeError, match="sensitive_material_redacted"):
        dispatch(Backend(), "deepseek", {}, trace, scientific_raw.append)
    assert scientific_raw == [] and parsed == []
    verified = read_verified(trace.root, "request")
    assert verified["response"]["representation"] == "redacted_transport_bytes"
    assert not verified["verified_transport_original"]
    assert b"OFFLINE_TRANSPORT_TEST_CREDENTIAL" not in (trace.directory / "http-body.bin").read_bytes()


def test_planner_missing_usage_logs_postresponse_failure(tmp_path):
    from code_engine.research.budget import PlannerClient, ResearchBudget
    from code_engine.research.reconciliation import ledger_rows
    from tests.test_unified_research_cli import config
    _, conf = config(tmp_path)
    budget = ResearchBudget(tmp_path / "costs.sqlite", conf, offline=True, case_id="CASE")
    class Fixture:
        fixture = True
        def send(self, *args, **kwargs):
            return {"model": "deepseek-flash", "choices": [{"message": {"content": "{}"}}]}
    client = PlannerClient(budget, Fixture(), tmp_path / "planner", lambda: True)
    with pytest.raises(RuntimeError, match="usage_missing"):
        client.extract_json("Return JSON")
    rows = ledger_rows(budget)
    assert len(rows) == 1
    verified = read_verified(tmp_path / "attempt_evidence", rows[0]["request_id"])
    assert verified["events"][-1]["kind"] == "failed"
    assert verified["events"][-1]["payload"]["phase"] != "transport"
