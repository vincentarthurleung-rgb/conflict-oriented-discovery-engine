"""Source-bound Context candidates and an admission-gated Context handoff."""
import json
from pathlib import Path

from code_engine.discovery.ai_review_shadow import content_hash, file_hash
from code_engine.extraction_assets.context.models import (
    AssetProvenance, ExperimentalContextCandidateRevision, ContextFieldEvidence,
    ContextValueStateBasis, ContextAssetScopedAuthority,
)
from code_engine.extraction_assets.context.identities import context_asset_identity
from code_engine.extraction_assets.context.normalization import normalization_view
from code_engine.extraction_assets.context.validation import validate_field_evidence
from code_engine.extraction_assets.context.service import ExperimentalContextAssetService
from code_engine.extraction_assets.context.field_registry import build_registry
from code_engine.extraction_assets.models import ExtractionFieldEvidence, IdentityProvenance
from code_engine.orchestration.pilot_extraction_assets import write_asset

VERSION = "pilot_native_context_assets_v1"
FIELDS = {
    "species": ("experiment", "species_raw"), "model_system": ("experiment", "model_system_raw"),
    "cell_type": ("experiment", "experimental_unit_raw"), "tissue": ("experiment", "tissue_raw"),
    "disease": ("experiment", "disease_model_raw"), "genotype": ("experiment", "genotype_raw"),
    "control": ("experiment", "control_arm_raw"), "experimental_arm": ("experiment", "comparison_arm_raw"),
    "assay": ("measurement", "assay_or_readout_raw"), "measured_endpoint": ("measurement", "endpoint_raw"),
}


def native_context_fields(formal):
    rows = []
    for field, (group, key) in FIELDS.items():
        rows.append((field, group + "." + key, formal[group].get(key),
                     formal[group].get("evidence_span_ids", formal["evidence_span_ids"])))
    for index, intervention in enumerate(formal["interventions"]):
        for field, key in (("intervention", "agent_mention"), ("dose", "dose_raw"),
                           ("duration", "duration_raw"), ("route", "route_raw")):
            rows.append((field, "interventions." + str(index) + "." + key, intervention.get(key), intervention["evidence_span_ids"]))
    return rows


def build_context_bundle(observation_id, rows, spans, *, source_hash, source_refs, capture=None, provider_values=False):
    """Validate literal field evidence; never invent canonical values or shared scope."""
    evidence = {s["evidence_span_id"]: s for s in spans}
    provenance = AssetProvenance(producer=VERSION, producer_version="1", source_artifact_refs=source_refs,
        limitations=["Source-bound candidates; no independent scientific review or canonical normalization"])
    parsed_identity = (capture or {}).get("parsed_candidate_identity")
    snapshot_identity = (capture or {}).get("source_snapshot_identity")
    raw_context = {path: value for _, path, value, _ in rows}
    candidate_id = context_asset_identity("experimental_context_candidate_revision_v1", {
        "observation": observation_id, "source": source_hash, "fields": raw_context,
        "parsed_candidate": parsed_identity, "producer": VERSION})
    candidate = ExperimentalContextCandidateRevision(context_candidate_revision_id=candidate_id, identity=candidate_id,
        observation_candidate_identity=observation_id, parsed_candidate_revision_identity=parsed_identity,
        source_snapshot_identity=snapshot_identity, context_schema_name="source_bound_context_fields",
        context_schema_version=VERSION, extractor_name=VERSION, extractor_version="1",
        extraction_contract_identity=VERSION, raw_context_payload=raw_context, raw_context_payload_sha256=content_hash(raw_context),
        parse_status="parsed", schema_status="valid", provenance=provenance)
    fields, normalization, extraction_fields, coverage = [], [], [], []
    for field, path, value, refs in rows:
        refs = [r for r in refs if r in evidence]
        matches = [r for r in refs if isinstance(value, str) and value and value in evidence[r]["text"]]
        state = "present" if matches else "not_extracted" if value is None else "invalid"
        valid = bool(matches)
        basis = ContextValueStateBasis(value_state=state, state_basis_type="direct_literal_source" if valid else "provider_missing_or_unbound",
            state_authority="candidate", source_evidence_refs=matches)
        payload = dict(context_field_evidence_id="field:" + content_hash([candidate_id, path]),
            context_candidate_revision_identity=candidate_id, observation_candidate_identity=observation_id,
            field_id=field, field_path=path, provider_value=value if provider_values else None, extracted_value=value,
            raw_text=value if valid else None, canonical_value=None, value_state=state,
            value_origin="direct_local_evidence" if valid else "unavailable", value_state_basis=basis,
            evidence_anchor_ids=matches, source_block_ids=sorted({evidence[r]["block_id"] for r in matches if evidence[r].get("block_id")}),
            evidence_quote=evidence[matches[0]]["text"] if valid else None,
            deterministically_resolved_offsets=[(evidence[r]["char_start"], evidence[r]["char_end"]) for r in matches],
            anchor_precision="exact" if valid else "unresolved", anchor_validation_status="validated_exact" if valid else "unresolved",
            context_validation_status="source_bound_candidate" if valid else "unresolved", normalization_status="unresolved",
            authority_status="candidate_only", unresolved_reason_codes=["canonical_normalization_not_available"], provenance=provenance)
        item = validate_field_evidence(ContextFieldEvidence(**payload, identity=context_asset_identity("context_field_evidence_v1", payload)))
        fields.append(item.model_dump(mode="json"))
        view = normalization_view(raw_text=item.raw_text, extracted_value=value, canonical_value=None,
            status="unresolved", unresolved_reason="No independently authorized canonical mapping")
        nid = context_asset_identity("context_normalization_revision_v1", {"candidate": candidate_id, "field_path": path, **view})
        # Candidate fields have no validated semantic revision. Do not fabricate
        # a ContextNormalizationRevision pointing at a nonexistent validator result.
        normalization.append({"identity": nid, "field_id": field, "field_path": path, **view,
                              "validated_context_revision_identity": None, "status": "candidate_normalization_only"})
        if parsed_identity and snapshot_identity:
            common = dict(field_evidence_id="extraction:" + item.identity,
                parsed_candidate_revision_identity=parsed_identity, observation_candidate_id=observation_id,
                field_path=path, field_role=field, raw_text=item.raw_text, extracted_value=value, provider_value=item.provider_value,
                value_state=state, evidence_anchor_ids=matches, source_snapshot_identity=snapshot_identity,
                source_block_id=item.source_block_ids[0] if item.source_block_ids else "unresolved",
                character_spans=item.deterministically_resolved_offsets, anchor_status="exact" if valid else "unresolved",
                anchor_validation_status=item.anchor_validation_status, field_schema_status="valid",
                field_validation_status="source_bound_candidate", normalization_status="unresolved",
                provenance=IdentityProvenance(producer=VERSION, producer_version="1", source_artifact_refs=source_refs))
            extraction_fields.append(ExtractionFieldEvidence(**common, identity="extraction:" + item.identity).model_dump(mode="json"))
        coverage.append({"observation_id": observation_id, "field_id": field, "field_path": path,
            "source_presence": "confirmed_present" if valid else "unknown", "returned_value": value is not None,
            "anchor_validated": valid, "value_state": state, "parsed_candidate_identity": parsed_identity,
            "source_snapshot_identity": snapshot_identity, "field_evidence_identity": item.identity,
            "canonical_normalization": "unresolved"})
    consolidation = {field: ExperimentalContextAssetService.consolidate_field([
        {**r, "validation_status": "unreviewed", "resolution_method": "unresolved"} for r in fields if r["field_id"] == field])
        for field in {r["field_id"] for r in fields}}
    authority = ContextAssetScopedAuthority(observation_identity=observation_id, semantic_authority="candidate_only",
        evidence_authority="exact_field_anchor" if any(c["anchor_validated"] for c in coverage) else "evidence_unresolved",
        provenance_authority="end_to_end_direct" if capture and capture.get("representation") == "original_provider_bytes" else "parsed_or_context_artifact_only",
        replayability_authority="parser_replayable" if capture else "structured_artifact_replayable",
        downstream_use_authority="allowed_for_observation_display", downstream_authority_source="asset_display_policy",
        identity=context_asset_identity("context_asset_scoped_authority_v1", {"candidate": candidate_id}))
    return {"schema_version": VERSION, "observation_id": observation_id, "source_sha256": source_hash,
        "candidate": candidate.model_dump(mode="json"), "field_evidence": fields, "extraction_field_evidence": extraction_fields,
        "normalization": normalization, "consolidation": consolidation, "coverage": coverage,
        "authority": authority.model_dump(mode="json"), "scientific_authorization": False,
        "formal_context_status": "BLOCKED_PENDING_CORE_ADMISSION_AND_INDEPENDENT_CONTEXT_REVIEW"}


def materialize_native_context(record, directory):
    from code_engine.orchestration.pilot_assessment_generation import native_evidence
    formal, spans = native_evidence(record)
    bundle = build_context_bundle(formal["observation_id"], native_context_fields(formal), spans,
        source_hash=record["source"]["binding"]["source_sha256"], source_refs=[str(record["core"]), str(record["packet"])],
        capture=record.get("extraction_asset_capture"))
    pin = write_asset(Path(directory) / "context_assets.json", bundle)
    record["context_asset_pin"] = pin
    return bundle


def materialize_authorized_context(record, semantic_view, directory):
    """Validate a source-bound candidate after admission; never mint Context authority."""
    from code_engine.fulltext.experimental_projection_handoff import prepare_experimental_handoff
    from code_engine.normalization.core_eligibility import core_graph_eligibility
    from code_engine.context_attribution.observation_context.identities import observation_context_identity
    from code_engine.context_attribution.observation_context.validation import validate_observation_context
    from code_engine.extraction_assets.context.adapters import adapt_validated_observation_context
    from code_engine.orchestration.pilot_assessment_generation import native_evidence
    prepared = prepare_experimental_handoff(json.loads(Path(record["core"]).read_text()), Path(record["core"]))
    prepared['machine_review_authorization'] = record.get('machine_review_authorization')
    gate = core_graph_eligibility(prepared)
    if not gate["eligible"] or not gate["conflict_eligible"]:
        return {"status": "BLOCKED_CORE_ADMISSION", "blockers": gate["reasons"]}
    formal, spans = native_evidence(record)
    pin = record.get("context_asset_pin")
    if not pin or file_hash(Path(pin["path"])) != pin["sha256"]:
        raise ValueError("context_asset_binding_missing_or_drifted")
    bundle = json.loads(Path(pin["path"]).read_text())
    if bundle["observation_id"] != formal["observation_id"] or bundle["source_sha256"] != record["source"]["binding"]["source_sha256"]:
        raise ValueError("context_asset_observation_source_mismatch")
    expected = build_context_bundle(formal["observation_id"], native_context_fields(formal), spans,
        source_hash=record["source"]["binding"]["source_sha256"], source_refs=[str(record["core"]), str(record["packet"])],
        capture=record.get("extraction_asset_capture"))
    if bundle != expected:
        raise ValueError("context_asset_derivation_drift")
    facts = []
    for field in sorted({r["field_id"] for r in bundle["field_evidence"]}):
        rows = [r for r in bundle["field_evidence"] if r["field_id"] == field and r["value_state"] == "present"]
        values = {r["raw_text"] for r in rows}
        # Multiple treatments/timepoints remain unresolved instead of collapsing scopes.
        if len(values) != 1:
            facts.append({"factor_id": field, "status": "unknown", "confidence": 0.0})
            continue
        row = rows[0]
        facts.append({"factor_id": field, "status": "explicit", "raw_value": row["raw_text"],
            "normalized_value": None, "evidence_anchor_ids": row["evidence_anchor_ids"],
            "token_span": {"coordinate_space": "source_Unicode_codepoints", "spans": row["deterministically_resolved_offsets"]},
            "confidence": 1.0})
    core = semantic_view.proposition_core_view
    from code_engine.research.machine_authority import current_authority, native_binding
    authority = current_authority()
    from code_engine.research.machine_review import context_review_material
    context_binding = {'native':native_binding(json.loads(Path(record['core']).read_text())), 'context_content_sha256':content_hash(context_review_material(bundle))}
    authorized = authority is not None and authority.verify(record.get('context_review_authorization') or {},kind='context',binding=context_binding)
    payload = dict(schema_version="observation_context_v1", observation_id=formal["observation_id"],
        normalized_claim_identity=core.normalized_claim_identity,
        canonical_subject=gate["subject_effective_canonical_id"], canonical_relation=gate["relation_family"],
        canonical_object=gate["object_effective_canonical_id"], normalized_polarity={1:'positive',-1:'negative',0:'neutral'}.get(gate['sign'],'unknown'),
        evidence_chain_identity=content_hash(formal["evidence_span_ids"]), token_catalog_identity=content_hash(spans),
        anchor_set_identity=content_hash(spans), registry_identity=content_hash([r.model_dump(mode="json") for r in build_registry()]),
        composition_identity=VERSION + ":direct_only_no_scope_propagation", facts=facts,
        provenance={"producer": VERSION, "fulltext_source_hash": record["source"]["binding"]["source_sha256"],
                    "context_asset_pin": pin, "core_admission_recomputed": True,
                    "independent_context_review": "system_a_dual_machine_review" if authorized else "NOT_CONFIGURED",
                    "machine_review_authorization":record.get('context_review_authorization')},
        validator_version="observation_context_validator_v1", validation_status="validated" if authorized else "rejected")
    payload["observation_context_identity"] = observation_context_identity(payload)
    context = adapt_validated_observation_context(payload)
    # Identity includes defaults in the owner model, including fact provenance.
    context=context.model_copy(update={'observation_context_identity':observation_context_identity(context.model_dump(mode='json'))})
    context, errors = validate_observation_context(context)
    if authorized and not errors:
        result_pin=write_asset(Path(directory)/'observation_context.json',context.model_dump(mode='json'))
        record['observation_context_pin']=result_pin
        return {'status':'AUTHORIZED_MACHINE_CONTEXT','pin':result_pin,'human_gold':False,'scientific_authorization':True}
    candidate_pin = write_asset(Path(directory) / "observation_context.candidate.json", context.model_dump(mode="json"))
    return {"status": "BLOCKED_INDEPENDENT_CONTEXT_REVIEW", "candidate_pin": candidate_pin,
            "blockers": errors + ["independent_context_review_verifier_not_configured"], "scientific_authorization": False}
