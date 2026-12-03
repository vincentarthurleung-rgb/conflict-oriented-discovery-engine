"""Offline operational transport evidence; no mocked scientific permission."""
import json
from pathlib import Path

import pytest

from code_engine.orchestration import pilot_attempt_evidence as module
from code_engine.orchestration.pilot_attempt_evidence import AttemptEvidence, read_verified


def make(tmp_path, **kwargs):
    values = dict(case_id="case", request_id="request/one", logical_id="quality:paper:window",
                  stage="quality_v2", attempt=1, request_identity={"provider": "deepseek", "model": "deepseek-flash"},
                  request_body={"model": "deepseek-flash", "messages": [{"role": "system", "content": "Return JSON"}]})
    values.update(kwargs)
    return AttemptEvidence(tmp_path / "evidence", **values)


@pytest.mark.parametrize("status", [200, 400, 429, 500])
def test_http_preserved_before_parse_or_raise(tmp_path, status):
    attempt = make(tmp_path)
    attempt.prepared()
    raw = b'{"model":"deepseek-flash","usage":{"prompt_tokens":12,"completion_tokens":3}}'
    attempt.received_http(status, {"X-Request-ID": "provider-one", "Authorization": "Bearer hidden", "Set-Cookie": "hidden"}, raw)
    # Process may die here. A fresh read still authenticates bytes and status.
    result = read_verified(attempt.root, "request/one", expected_identity={"provider": "deepseek", "model": "deepseek-flash"})
    assert result["response"]["http_status"] == status
    assert result["response"]["provider_request_ids"] == {"x-request-id": "provider-one"}
    assert result["raw_response_bytes"] == raw
    assert result["raw_provider_response"]["usage"]["prompt_tokens"] == 12
    assert result["verified_transport_original"] and result["request_material_original"]
    assert not result["scientific_authorization"] and not result["settlement_authorization"]


def test_idempotent_restart_and_event_binding(tmp_path):
    attempt = make(tmp_path)
    first = attempt.prepared()
    response = attempt.received_http(200, {}, b'{"ok":true}')
    attempt.completed({"usage_verified": True}, {"path": "/cache", "sha256": "abc"})
    restarted = make(tmp_path)
    assert restarted.prepared() == first
    assert restarted.received_http(200, {}, b'{"ok":true}') == response
    restarted.completed({"usage_verified": True}, {"path": "/cache", "sha256": "abc"})
    assert len(read_verified(attempt.root, "request/one")["events"]) == 3
    with pytest.raises(ValueError, match="immutable_drift"):
        restarted.received_http(200, {}, b'{"ok":false}')
    with pytest.raises(ValueError, match="request_binding_drift"):
        make(tmp_path, logical_id="other").prepared()


def test_redaction_does_not_claim_original(tmp_path):
    secret = "sensitive-no-prefix"
    attempt = make(tmp_path, request_body={"api_key": secret, "messages": [{"content": "Bearer bearer-secret"}]})
    attempt.prepared()
    attempt.received_http(400, {"x-request-id": "Bearer leaked-secret"}, json.dumps({"message": secret, "api_key": "different-key", "other": "sk-1234567890"}).encode())
    attempt.failed(ValueError("api_key=other-secret Bearer abc.123 sensitive-no-prefix"))
    result = read_verified(attempt.root, "request/one")
    assert result["response"]["representation"] == "redacted_transport_bytes"
    assert not result["verified_transport_original"]
    assert not result["request_material_original"]
    assert result["raw_response_bytes"] is None and result["raw_provider_response"] is None
    persisted = b"\n".join(p.read_bytes() for p in attempt.directory.iterdir() if p.is_file())
    for token in (secret, "bearer-secret", "leaked-secret", "different-key", "sk-1234567890", "other-secret", "abc.123"):
        assert token.encode() not in persisted


def test_exception_chain_bounded_and_no_traceback_locals(tmp_path):
    attempt = make(tmp_path)
    attempt.prepared()
    error = ValueError("first")
    for index in range(12):
        child = RuntimeError(str(index))
        child.__cause__ = error
        error = child
    attempt.failed(error, phase="parse")
    event = read_verified(attempt.root, "request/one")["events"][-1]
    assert event["payload"]["phase"] == "parse"
    assert len(event["payload"]["exception_chain"]) == 8
    assert event["payload"]["chain_truncated"] is True
    assert "traceback" not in json.dumps(event)


def test_failure_to_write_never_masks_primary(tmp_path, monkeypatch):
    attempt = make(tmp_path)
    attempt.prepared()
    primary = TimeoutError("provider timed out")
    def fail(*args):
        raise OSError("disk full")
    monkeypatch.setattr(module, "_freeze", fail)
    assert attempt.failed(primary) is None
    assert primary.__notes__ == ["Attempt evidence write failed: OSError"]
    with pytest.raises(OSError, match="disk full"):
        attempt.received_http(200, {}, b"body")


def test_tamper_and_untrusted_json_are_rejected(tmp_path):
    attempt = make(tmp_path)
    attempt.prepared()
    attempt.received_http(200, {}, b'{"passed":true}')
    path = attempt.directory / "00000001.json"
    value = json.loads(path.read_text())
    value["payload"]["http_status"] = 201
    path.write_text(json.dumps(value))
    with pytest.raises(ValueError, match="invalid_signature"):
        read_verified(attempt.root, "request/one")
    with pytest.raises(FileNotFoundError):
        read_verified(tmp_path / "untrusted", "request/one")
    assert not (tmp_path / "untrusted").exists()


def test_body_hash_and_identity_are_verified(tmp_path):
    attempt = make(tmp_path)
    attempt.prepared()
    attempt.received_http(200, {}, b"not json")
    result = read_verified(attempt.root, "request/one")
    assert result["raw_provider_response"] is None
    assert result["raw_response_bytes"] == b"not json"
    with pytest.raises(ValueError, match="expected_identity_mismatch"):
        read_verified(attempt.root, "request/one", expected_identity={"provider": "wrong"})
    (attempt.directory / "http-body.bin").write_bytes(b"altered")
    with pytest.raises(ValueError, match="body_drift"):
        read_verified(attempt.root, "request/one")


def test_crash_temp_ignored_but_missing_chain_rejected(tmp_path):
    attempt = make(tmp_path)
    attempt.prepared()
    (attempt.directory / ".00000001.json.crash-temp").write_bytes(b"partial")
    assert len(read_verified(attempt.root, "request/one")["events"]) == 1
    attempt.received_http(200, {}, b"body")
    (attempt.directory / "00000001.json").rename(attempt.directory / "00000002.json")
    with pytest.raises(ValueError, match="chain_gap"):
        read_verified(attempt.root, "request/one")


def test_evidence_written_with_private_permissions(tmp_path):
    attempt = make(tmp_path)
    attempt.prepared()
    attempt.received_http(200, {}, b"body")
    assert (attempt.root / ".issuer_key").stat().st_mode & 0o777 == 0o600
    assert (attempt.directory / "http-body.bin").stat().st_mode & 0o777 == 0o600


def test_no_completed_claim_can_create_transport_evidence(tmp_path):
    attempt = make(tmp_path)
    attempt.prepared()
    attempt.completed({"passed": True, "usage_verified": True})
    result = read_verified(attempt.root, "request/one")
    assert result["response"] is None
    assert not result["verified_transport_original"]
    assert not result["settlement_authorization"]


def test_reconstructed_fixture_bytes_are_not_original(tmp_path):
    attempt = make(tmp_path)
    attempt.prepared()
    attempt.received_http(200, {}, b'{"usage":{"prompt_tokens":5}}', original_provider_bytes=False)
    result = read_verified(attempt.root, "request/one")
    assert result["response"]["representation"] == "reconstructed_or_fixture_bytes"
    assert not result["verified_transport_original"]
    assert result["raw_provider_response"] is None


def test_public_error_description_redacts_context(tmp_path):
    try:
        raise ValueError("Bearer private api_key=sensitive")
    except ValueError:
        try:
            raise RuntimeError("outer")
        except RuntimeError as error:
            result = module.sanitized_exception(error)
    assert [item["type"] for item in result["exception_chain"]] == ["RuntimeError", "ValueError"]
    assert "private" not in json.dumps(result) and "sensitive" not in json.dumps(result)


def test_concurrent_identical_callback_is_idempotent(tmp_path):
    from concurrent.futures import ThreadPoolExecutor
    attempt = make(tmp_path)
    attempt.prepared()
    with ThreadPoolExecutor(max_workers=4) as pool:
        pins = list(pool.map(lambda _: make(tmp_path).received_http(200, {}, b"body"), range(8)))
    assert all(pin == pins[0] for pin in pins)
    assert len(read_verified(attempt.root, "request/one")["events"]) == 2
