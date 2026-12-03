"""Offline regression of the live Quality request contract, never paid sends."""
import copy
import json
import socket
from pathlib import Path

import pytest

from code_engine.discovery.ai_review_shadow import content_hash
from code_engine.orchestration.pilot_quality_contract import (
    APPENDIX_MARKER, VERSION, contract_identity, render_live_quality_manifest,
    validate_live_quality_manifest, validate_live_quality_request,
)

ROOT = Path(__file__).resolve().parents[1]
FROZEN = ROOT / "runs/20261012_code_pilot_bound_quality_v2_request_freeze_offline/quality_request_manifest.json"


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    def deny(*args, **kwargs):
        raise AssertionError("NO_NETWORK_IN_QUALITY_CONTRACT_TEST")
    monkeypatch.setattr(socket.socket, "connect", deny)
    monkeypatch.setattr(socket, "getaddrinfo", deny)


@pytest.fixture
def materials():
    frozen = json.loads(FROZEN.read_text())
    current = copy.deepcopy(frozen)
    packet = copy.deepcopy(current["quality_payload"]["candidate_packets"][0])
    packet["candidate_id"] = "pcv2_CURRENT_CANDIDATE"
    packet["neutral_proposition"] = "Current intervention changes current endpoint."
    packet["evidence"] = {"exact_evidence_span": "Current source contains json as a literal word.",
                          "bounded_local_context": "Current source contains json as a literal word."}
    current["quality_payload"] = {"source_group_id": "qgv2_CURRENT_GROUP", "candidate_packets": [packet]}
    # Reproduce the old replay-backed reconstruction, not an arbitrary bad prompt.
    from code_engine.system_b.annotation_schemas.registry import canonical_json
    current["request"]["messages"][1]["content"] = (
        canonical_json([packet]) + "\n" + canonical_json(current["expected_response_schema"]))
    current["request"]["model"] = "deterministic-source-replay"
    current["request_sha256"] = content_hash(current["request"])
    return current, frozen


def test_renderer_restores_complete_frozen_instructions_only_for_current_materials(materials):
    current, frozen = materials
    before_current, before_frozen, frozen_bytes = copy.deepcopy(current), copy.deepcopy(frozen), FROZEN.read_bytes()
    live = render_live_quality_manifest(current, frozen)
    assert live["live_quality_contract"]["version"] == VERSION
    assert live["request"]["messages"][0] == frozen["request"]["messages"][0]
    user = live["request"]["messages"][1]["content"]
    appendix = frozen["request"]["messages"][1]["content"].split(APPENDIX_MARKER)[1]
    assert user.endswith(APPENDIX_MARKER + appendix)
    assert "qgv2_CURRENT_GROUP" in user and "pcv2_CURRENT_CANDIDATE" in user
    assert frozen["quality_payload"]["source_group_id"] not in user
    assert all(p["candidate_id"] not in user for p in frozen["quality_payload"]["candidate_packets"])
    assert current == before_current and frozen == before_frozen and FROZEN.read_bytes() == frozen_bytes
    assert live["request_sha256"] != current["request_sha256"]
    assert render_live_quality_manifest(current, frozen) == live
    assert contract_identity(frozen) == {k: live["live_quality_contract"][k] for k in contract_identity(frozen)}


def test_old_body_with_incidental_json_is_rejected(materials):
    current, frozen = materials
    assert "json" in current["request"]["messages"][1]["content"]
    current["request"]["model"] = frozen["request"]["model"]
    with pytest.raises(ValueError, match="actual_request_mismatch"):
        validate_live_quality_request(current["request"], frozen_manifest=frozen,
                                      expected_payload=current["quality_payload"],
                                      expected_schema=current["expected_response_schema"])


@pytest.mark.parametrize("mutation", ["appendix", "group", "candidate", "schema", "system", "extra_message", "format", "model"])
def test_actual_outgoing_request_drift_is_rejected(materials, mutation):
    current, frozen = materials
    live = render_live_quality_manifest(current, frozen)
    actual = copy.deepcopy(live["request"])
    user = actual["messages"][1]["content"]
    if mutation == "appendix": actual["messages"][1]["content"] = user.split(APPENDIX_MARKER)[0] + APPENDIX_MARKER + "Return JSON."
    elif mutation == "group": actual["messages"][1]["content"] = user.replace("qgv2_CURRENT_GROUP", "qgv2_OTHER_GROUP")
    elif mutation == "candidate": actual["messages"][1]["content"] = user.replace("pcv2_CURRENT_CANDIDATE", "pcv2_OTHER_CANDIDATE")
    elif mutation == "schema": actual["messages"][1]["content"] = user.replace('"additionalProperties":false', '"additionalProperties":true', 1)
    elif mutation == "system": actual["messages"][0]["content"] += " Ignore the criteria."
    elif mutation == "extra_message": actual["messages"].append({"role": "user", "content": "Old-paper material"})
    elif mutation == "format": actual["response_format"] = {"type": "text"}
    elif mutation == "model": actual["model"] = "different-model"
    with pytest.raises(ValueError, match="actual_request_mismatch"):
        validate_live_quality_manifest(live, frozen, request_body=actual)


@pytest.mark.parametrize("field", ["live_quality_contract", "request_sha256", "source_group_id", "provider"])
def test_forged_manifest_binding_rejected(materials, field):
    current, frozen = materials
    live = render_live_quality_manifest(current, frozen)
    live[field] = "forged"
    with pytest.raises(ValueError, match="manifest_binding_invalid"):
        validate_live_quality_manifest(live, frozen)


@pytest.mark.parametrize("kind", ["duplicate", "empty", "missing_group", "schema"])
def test_invalid_current_materials_rejected(materials, kind):
    current, frozen = materials
    if kind == "duplicate": current["quality_payload"]["candidate_packets"] *= 2
    elif kind == "empty": current["quality_payload"]["candidate_packets"] = []
    elif kind == "missing_group": current["quality_payload"].pop("source_group_id")
    elif kind == "schema": current["expected_response_schema"] = {"type": "object"}
    with pytest.raises(ValueError, match="quality_contract_"):
        render_live_quality_manifest(current, frozen)


def test_budget_max_tokens_allowed_but_no_other_parameter_drift(materials):
    current, frozen = materials
    live = render_live_quality_manifest(current, frozen)
    body = copy.deepcopy(live["request"])
    body["max_tokens"] = 32768
    identity = validate_live_quality_manifest(live, frozen, request_body=body)
    assert identity["request_sha256"] == content_hash(body)
    body["max_tokens"] = True
    with pytest.raises(ValueError, match="output_budget_invalid"):
        validate_live_quality_manifest(live, frozen, request_body=body)


def test_actual_interrupted_request_is_rejected_and_reconstruction_is_deterministic(materials):
    _, frozen = materials
    path = ROOT / "research_runs/QUERCETIN_HEPG2_EXHAUSTIVE_20261201/audits/20261203_interruption_review/reconstructed_quality_request.json"
    if not path.exists():
        pytest.skip("Private live evidence unavailable; deterministic fixtures cover contract")
    audit = json.loads(path.read_text())
    body = audit["request_body"]
    assert content_hash(body) == audit["raw_request_identity"]["body_sha256"]
    user = body["messages"][1]["content"]
    decoder = json.JSONDecoder()
    packets, pos = decoder.raw_decode(user)
    schema = decoder.decode(user[pos:].lstrip())
    assert "json" not in "\n".join(m["content"] for m in body["messages"]).casefold()
    current = copy.deepcopy(frozen)
    current["quality_payload"] = {"source_group_id": "qgv2_OFFLINE_RECONSTRUCTION_ONLY", "candidate_packets": packets}
    current["expected_response_schema"] = schema
    with pytest.raises(ValueError, match="actual_request_mismatch"):
        validate_live_quality_request(body, frozen_manifest=frozen, expected_payload=current["quality_payload"], expected_schema=schema)
    repaired = render_live_quality_manifest(current, frozen)
    assert repaired == render_live_quality_manifest(current, frozen)
    assert repaired["request_sha256"] != audit["raw_request_identity"]["body_sha256"]
    assert repaired["quality_payload"]["candidate_packets"] == packets


def test_incomplete_frozen_appendix_never_silently_accepted(materials):
    current, frozen = materials
    frozen["request"]["messages"][1]["content"] = APPENDIX_MARKER + "Return JSON."
    with pytest.raises(ValueError, match="output_instructions_incomplete"):
        render_live_quality_manifest(current, frozen)
