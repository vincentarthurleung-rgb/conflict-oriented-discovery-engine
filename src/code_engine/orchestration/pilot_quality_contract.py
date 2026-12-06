"""Versioned live Quality rendering; historical replay bytes stay untouched.

The frozen manifest supplies instructions, never the live source or candidates.
Validation is a local request preflight, not scientific adjudication authority.
"""
from __future__ import annotations

import copy
from typing import Any

from code_engine.discovery.ai_review_shadow import content_hash
from code_engine.system_b.annotation_schemas.registry import canonical_json

VERSION = "live_quality_contract_v2_complete_judgments"
APPENDIX_MARKER = "Machine-output appendix:\n"
PACKETS_MARKER = "\nCandidate packets JSON (each candidate has its own evidence span and bounded context):\n"
SCHEMA_MARKER = "\nOutput JSON schema:\n"
GROUP_PREFIX = "Source-local group ID: "


def _instructions(frozen_manifest: dict[str, Any]) -> tuple[dict, str]:
    messages = frozen_manifest["request"]["messages"]
    if (len(messages) != 2 or messages[0].get("role") != "system"
            or messages[1].get("role") != "user"
            or not isinstance(messages[0].get("content"), str)
            or not messages[0]["content"].strip()):
        raise ValueError("quality_contract_frozen_message_layout_invalid")
    user = messages[1].get("content", "")
    if not isinstance(user, str) or user.count(APPENDIX_MARKER) != 1:
        raise ValueError("quality_contract_frozen_appendix_missing_or_ambiguous")
    appendix = user.split(APPENDIX_MARKER, 1)[1]
    # Do not accept a marker or a source's incidental 'json' as instructions.
    if (not appendix.startswith("Return exactly one JSON object matching the output schema.")
            or "For every expected candidate ID return exactly one judgment" not in appendix
            or "Return JSON only, with no Markdown or commentary." not in appendix):
        raise ValueError("quality_contract_frozen_output_instructions_incomplete")
    return copy.deepcopy(messages[0]), appendix


def _materials(payload: dict[str, Any], schema: dict[str, Any], frozen: dict[str, Any]) -> None:
    if not isinstance(payload, dict) or set(payload) != {"source_group_id", "candidate_packets"}:
        raise ValueError("quality_contract_payload_shape_invalid")
    group, packets = payload["source_group_id"], payload["candidate_packets"]
    if not isinstance(group, str) or not group.strip() or "\n" in group:
        raise ValueError("quality_contract_source_group_invalid")
    if not isinstance(packets, list) or not packets:
        raise ValueError("quality_contract_candidates_missing")
    ids = [p.get("candidate_id") if isinstance(p, dict) else None for p in packets]
    if any(not isinstance(i, str) or not i.strip() for i in ids) or len(set(ids)) != len(ids):
        raise ValueError("quality_contract_candidate_ids_invalid")
    if not isinstance(schema, dict) or schema != frozen.get("expected_response_schema"):
        raise ValueError("quality_contract_schema_drift")


def live_quality_response_schema(payload: dict, schema: dict) -> dict:
    """Bind the frozen strict shape to precisely the current candidate identities."""
    value = copy.deepcopy(schema)
    value["properties"]["source_group_id"] = {"const": payload["source_group_id"]}
    judgments = value["properties"]["judgments"]
    ids = [packet["candidate_id"] for packet in payload["candidate_packets"]]
    judgments["minItems"] = judgments["maxItems"] = len(ids)
    judgments["items"]["properties"]["candidate_id"] = {"enum": ids}
    judgments["allOf"] = [{"contains": {"properties": {"candidate_id": {"const": cid}},
                                       "required": ["candidate_id"]},
                           "minContains": 1, "maxContains": 1} for cid in ids]
    return value


def _shape_example(payload, schema):
    version = schema["properties"]["schema_version"]["const"]
    keys = schema["properties"]["judgments"]["items"]["properties"]["criteria"]["required"]
    return {"schema_version": version, "source_group_id": payload["source_group_id"],
            "judgments": [{"schema_version": version, "candidate_id": item["candidate_id"],
                           "criteria": {key: "UNRESOLVED" for key in keys},
                           "evidence_support_reference": None} for item in payload["candidate_packets"]]}


def _render_user(payload: dict, schema: dict, appendix: str) -> str:
    return (GROUP_PREFIX + payload["source_group_id"] + PACKETS_MARKER
            + canonical_json(payload["candidate_packets"]) + SCHEMA_MARKER
            + canonical_json(live_quality_response_schema(payload, schema))
            + "\nStructural example only; UNRESOLVED here is a placeholder, not an assessment. "
              "Every judgment MUST repeat schema_version, even though the root also has it:\n"
            + canonical_json(_shape_example(payload, schema))
            + "\nWhen evidence_segments are supplied, each text is a separate exact quote. "
              "Table layout is context, not proof that experimental arms are linked. "
              "Do not concatenate separate cells into a continuous quote. An evidence_support_reference "
              "must be a substring of one individual evidence segment.\n" + APPENDIX_MARKER + appendix)


def contract_identity(frozen_manifest: dict[str, Any]) -> dict[str, str]:
    """Identity suitable for dependency/cache fingerprints; contains no source text."""
    system, appendix = _instructions(frozen_manifest)
    return {"version": VERSION, "frozen_manifest_sha256": content_hash(frozen_manifest),
            "system_sha256": content_hash(system), "appendix_sha256": content_hash(appendix),
            "schema_sha256": content_hash(frozen_manifest["expected_response_schema"])}


def render_live_quality_manifest(current_manifest: dict[str, Any], frozen_manifest: dict[str, Any]) -> dict:
    """Render a live request from replay-prepared current materials, without mutation."""
    result = copy.deepcopy(current_manifest)
    payload, schema = result["quality_payload"], result["expected_response_schema"]
    _materials(payload, schema, frozen_manifest)
    system, appendix = _instructions(frozen_manifest)
    # Preserve frozen generation settings, but never its user-source material.
    request = copy.deepcopy(frozen_manifest["request"])
    request["messages"] = [system, {"role": "user", "content": _render_user(payload, schema, appendix)}]
    if request.get("response_format") != {"type": "json_object"}:
        raise ValueError("quality_contract_json_response_format_missing")
    result["request"] = request
    result["provider"] = frozen_manifest["provider"]
    result["request_sha256"] = content_hash(request)
    result["source_group_id"] = payload["source_group_id"]
    result["builder_candidate_count"] = len(payload["candidate_packets"])
    result["live_quality_contract"] = {
        **contract_identity(frozen_manifest), "payload_sha256": content_hash(payload),
        "request_sha256": content_hash(request),
    }
    validate_live_quality_manifest(result, frozen_manifest)
    return result


def validate_live_quality_request(request_body: dict[str, Any], *, frozen_manifest: dict[str, Any],
                                  expected_payload: dict[str, Any], expected_schema: dict[str, Any]) -> dict:
    """Validate the actual provider body before any reservation/dispatch.

    Trusted expected materials must be supplied by the request renderer, not parsed
    from an untrusted response. Budget-selected ``max_tokens`` is the only permitted
    difference from the renderer's frozen generation settings.
    """
    _materials(expected_payload, expected_schema, frozen_manifest)
    system, appendix = _instructions(frozen_manifest)
    expected = copy.deepcopy(frozen_manifest["request"])
    expected["messages"] = [system, {"role": "user", "content": _render_user(expected_payload, expected_schema, appendix)}]
    if expected.get("response_format") != {"type": "json_object"}:
        raise ValueError("quality_contract_json_response_format_missing")
    actual = copy.deepcopy(request_body)
    if "max_tokens" in actual:
        tokens = actual.pop("max_tokens")
        if type(tokens) is not int or tokens <= 0:
            raise ValueError("quality_contract_output_budget_invalid")
    expected.pop("max_tokens", None)
    if actual != expected:
        raise ValueError("quality_contract_actual_request_mismatch")
    return {**contract_identity(frozen_manifest), "payload_sha256": content_hash(expected_payload),
            "request_sha256": content_hash(request_body)}


def validate_live_quality_manifest(manifest: dict[str, Any], frozen_manifest: dict[str, Any], *,
                                   request_body: dict[str, Any] | None = None) -> dict:
    """Validate prepared metadata and, optionally, its exact outgoing provider body."""
    payload, schema, body = manifest["quality_payload"], manifest["expected_response_schema"], manifest["request"]
    expected_identity = {**contract_identity(frozen_manifest), "payload_sha256": content_hash(payload),
                         "request_sha256": content_hash(body)}
    if (manifest.get("live_quality_contract") != expected_identity
            or manifest.get("request_sha256") != content_hash(body)
            or manifest.get("source_group_id") != payload.get("source_group_id")
            or manifest.get("provider") != frozen_manifest.get("provider")):
        raise ValueError("quality_contract_manifest_binding_invalid")
    validate_live_quality_request(body, frozen_manifest=frozen_manifest,
                                  expected_payload=payload, expected_schema=schema)
    return validate_live_quality_request(request_body if request_body is not None else body,
                                        frozen_manifest=frozen_manifest,
                                        expected_payload=payload, expected_schema=schema)


def validate_live_quality_response(response, *, payload, schema):
    """One bound schema plus original scientific/evidence checks; no repair."""
    from scripts import search_plan_v24_alpha317d_preregister_quality_v2_offline as quality
    if not isinstance(response, dict):
        raise ValueError("quality_response_object_required")
    packets = payload["candidate_packets"]
    visible = {}
    by_id = {p["candidate_id"]: p for p in packets}
    for packet in packets:
        evidence = packet["evidence"]
        if "evidence_segments" in evidence:
            visible[packet["candidate_id"]] = "\n\n".join(row["text"] for row in evidence["evidence_segments"])
        else:
            visible[packet["candidate_id"]] = evidence["exact_evidence_span"] + "\n" + evidence["bounded_local_context"]
    for judgment in response.get("judgments", []):
        if not isinstance(judgment, dict):
            raise ValueError("quality_judgment_object_required")
        packet = by_id.get(judgment.get("candidate_id"))
        reference = judgment.get("evidence_support_reference")
        if packet and "evidence_segments" in packet["evidence"] and reference is not None:
            if not isinstance(reference, str) or not any(reference in segment["text"] for segment in packet["evidence"]["evidence_segments"]):
                raise ValueError("quality_reference_crosses_evidence_segments")
    return quality.validate_response(response, payload["source_group_id"], set(visible), visible, schema)
