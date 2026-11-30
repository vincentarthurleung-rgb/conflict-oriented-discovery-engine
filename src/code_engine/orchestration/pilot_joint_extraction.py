"""Explicitly budgeted Observation + Context V2 candidates; never activation."""
import json
from pathlib import Path
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field

from code_engine.discovery.ai_review_shadow import content_hash, file_hash
from code_engine.fulltext.evidence_anchors import generate_evidence_anchors, render_anchored_block
from code_engine.fulltext.source_windows import extraction_block
from code_engine.extraction_assets.experimental_core.models import reject_derived_fields
from code_engine.extraction_assets.context.field_registry import build_registry
from code_engine.orchestration.pilot_context_assets import build_context_bundle

VERSION = "research_grade_joint_v2_candidate_adapter_v1"
CONTRACT_PATH = Path(__file__).resolve().parents[3] / "docs/contracts/research_grade_observation_context_extraction_contract_v2.schema.json"
SUPPORTED_CONTRACT_SHA256 = "fc39e01709fca1cff6e0cd8a05c4df97a65e162a88b55cc30c57aa2cc143900f"


def contract_binding():
    actual = file_hash(CONTRACT_PATH)
    if actual != SUPPORTED_CONTRACT_SHA256:
        raise ValueError("joint_v2_contract_changed_requires_adapter_review")
    return {"contract": CONTRACT_PATH.name, "sha256": actual}


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class ContextField(Strict):
    value: str | None
    evidence_refs: list[str]


class Scope(Strict):
    scope_local_id: str = Field(min_length=1)
    shared_context: dict[str, ContextField]


class Factor(Strict):
    factor_local_id: str = Field(min_length=1)
    role: str = Field(min_length=1)
    raw_text: str | None
    order: int | None = None
    evidence_refs: list[str]


class Measurement(Strict):
    measurement_local_id: str = Field(min_length=1)
    target_raw: str | None
    endpoint_raw: str | None
    method_raw: str | None
    evidence_refs: list[str]


class Result(Strict):
    result_local_id: str = Field(min_length=1)
    measurement_ref: str = Field(min_length=1)
    comparison_status: Literal["comparative", "non_comparative", "unresolved"]
    comparison_factor_refs: list[str]
    baseline_ref: str | None
    qualitative_result: str | None
    direction: str | None = None
    evidence_refs: list[str]


class Observation(Strict):
    observation_local_id: str = Field(min_length=1)
    observation_type_candidate: Literal["interventional_experiment", "observational_comparison", "descriptive_measurement", "non_experimental_claim", "unresolved"]
    experiment_scope_ref: str | None
    experimental_factors: list[Factor]
    measurements: list[Measurement]
    observed_results: list[Result]
    local_context: dict[str, ContextField]
    evidence_refs: list[str]


class JointResponse(Strict):
    experiment_scopes: list[Scope]
    observations: list[Observation]


def source_block(payload):
    article = payload["article"]
    if not payload.get("window"):
        raise ValueError("joint_v2_requires_explicit_source_window")
    return extraction_block(payload["window"], article["pmcid"], article["pmid"])


def request_body(payload, *, model, max_output_tokens):
    block = source_block(payload)
    anchors = generate_evidence_anchors(block_id=block["block_id"], source_document_id=payload["article"]["pmcid"], block_text=block["text"])
    prompt = (VERSION + "\nReturn only source-bound Observation + Context V2 candidates using the supplied JSON schema. "
        "Use stable local IDs, preserve explicit factor order, and emit one atomic observation per result. "
        "Each non-null raw value must be copied literally from its cited anchor IDs. Null means unknown, never absence. "
        "Results reference their own observation's measurements and comparator/baseline factors. "
        "Shared context remains a scope candidate; do not silently copy it into observations. "
        "Context keys must come from the supplied registry. Do not emit canonical IDs, alignment, conflict, comparability or explanations. "
        "No scientific authorization is granted. The production contract remains not_activated.\n"
        + json.dumps({"repository_contract": contract_binding(), "output_schema": JointResponse.model_json_schema(),
                      "context_fields": [r.field_id for r in build_registry()]}, ensure_ascii=False)
        + "\nSOURCE_ANCHORS:\n" + render_anchored_block(anchors))
    return {"model": model, "messages": [{"role": "system", "content": prompt}],
            "response_format": {"type": "json_object"}, "max_tokens": max_output_tokens}


def derive(payload, raw):
    binding = contract_binding()
    if not raw.get("choices") or raw["choices"][0].get("finish_reason") != "stop":
        raise ValueError("joint_v2_incomplete_provider_response")
    value = json.loads(raw["choices"][0]["message"]["content"])
    reject_derived_fields(value)
    response = JointResponse.model_validate(value)
    block = source_block(payload)
    anchors = generate_evidence_anchors(block_id=block["block_id"], source_document_id=payload["article"]["pmcid"], block_text=block["text"])
    evidence = {a.anchor_id: {**a.as_dict(), "evidence_span_id": a.anchor_id} for a in anchors}
    ids = [s.scope_local_id for s in response.experiment_scopes]
    for obs in response.observations:
        ids += [obs.observation_local_id] + [x.factor_local_id for x in obs.experimental_factors]
        ids += [x.measurement_local_id for x in obs.measurements] + [x.result_local_id for x in obs.observed_results]
    if len(ids) != len(set(ids)):
        raise ValueError("joint_v2_duplicate_local_identity")
    scopes = {s.scope_local_id for s in response.experiment_scopes}
    registry = {r.field_id for r in build_registry()}

    def check_refs(refs, values=(), *, result=False):
        if any(ref not in evidence for ref in refs):
            raise ValueError("joint_v2_unknown_or_cross_window_anchor")
        if result and any(evidence[r]["source_role"] != "current" for r in refs):
            raise ValueError("joint_v2_result_requires_current_experiment_evidence")
        for item in values:
            if item is not None and (not item or not refs or not any(item in evidence[r]["text"] for r in refs)):
                raise ValueError("joint_v2_value_not_literal_source_supported")

    bundles = []
    def context_bundle(local_id, fields):
        if not fields:
            return
        if not set(fields) <= registry:
            raise ValueError("joint_v2_unknown_context_field")
        rows = []
        for key, item in fields.items():
            check_refs(item.evidence_refs, [item.value])
            rows.append((key, "local_context." + key, item.value, item.evidence_refs))
        identity = "joint_candidate:" + content_hash([payload["source_sha256"], block["block_id"], local_id])
        bundles.append(build_context_bundle(identity, rows, list(evidence.values()), source_hash=payload["source_sha256"],
            source_refs=[payload["source_artifact"]], provider_values=True))

    for scope in response.experiment_scopes:
        context_bundle("scope:" + scope.scope_local_id, scope.shared_context)
    for obs in response.observations:
        if obs.experiment_scope_ref is not None and obs.experiment_scope_ref not in scopes:
            raise ValueError("joint_v2_dangling_scope_reference")
        check_refs(obs.evidence_refs)
        factor_ids = {x.factor_local_id for x in obs.experimental_factors}
        measurement_ids = {x.measurement_local_id for x in obs.measurements}
        experimental = obs.observation_type_candidate in {"interventional_experiment", "observational_comparison", "descriptive_measurement"}
        if experimental and (not obs.measurements or not obs.observed_results):
            raise ValueError("joint_v2_missing_measurement_or_result")
        if obs.observation_type_candidate in {"interventional_experiment", "observational_comparison"} and not factor_ids:
            raise ValueError("joint_v2_missing_experimental_factor")
        if len(obs.observed_results) > 1:
            raise ValueError("joint_v2_observation_not_atomic")
        for factor in obs.experimental_factors:
            check_refs(factor.evidence_refs, [factor.raw_text])
        for measurement in obs.measurements:
            check_refs(measurement.evidence_refs, [measurement.target_raw, measurement.endpoint_raw, measurement.method_raw])
        for result in obs.observed_results:
            check_refs(result.evidence_refs, [result.qualitative_result], result=True)
            if result.measurement_ref not in measurement_ids or not set(result.comparison_factor_refs) <= factor_ids or result.baseline_ref not in factor_ids | {None}:
                raise ValueError("joint_v2_dangling_or_cross_observation_component_reference")
            if result.comparison_status == "comparative" and not (result.comparison_factor_refs or result.baseline_ref):
                raise ValueError("joint_v2_comparative_result_missing_reference")
        context_bundle(obs.observation_local_id, obs.local_context)
    return {"schema_version": VERSION, "contract_binding": binding, "candidate": response.model_dump(mode="json"),
        "source_sha256": payload["source_sha256"], "source_block_id": block["block_id"],
        "context_assets": bundles, "source_evidence": list(evidence.values()),
        "production_status": "not_activated", "native_core_conversion": "NOT_AUTHORIZED_BY_CANDIDATE_PATH",
        "scientific_authorization": False, "human_gold": False}
