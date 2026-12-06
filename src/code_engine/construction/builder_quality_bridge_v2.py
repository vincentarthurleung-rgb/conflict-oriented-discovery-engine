"""Small engineering correction to V1's reviewable-claim graph handoff.

Retain V1 unchanged for its frozen run. Export its existing lexical relation
through the graph's native field; do not grant scientific or entity authority.
"""
from __future__ import annotations

from code_engine.construction.builder_quality_bridge import (
    normalize_reviewable_builder_claims as normalize_v1,
    require,
)
from code_engine.normalization.resolver import ResolverCascade
from code_engine.schemas.l1_extraction import L1ExtractedClaim
from code_engine.construction.source_quote_localization import verify_localized_quote_audit


def _normalize_continuous_reviewable_builder_claims(claims: list[dict], resolver: ResolverCascade | None = None) -> list[dict]:
    for raw in claims:
        claim = L1ExtractedClaim.model_validate(raw)
        value = claim.model_dump(mode="json")
        candidate = value.get("builder_candidate") or {}
        require(claim.claim_id == value.get("candidate_id") == value.get("quality_candidate_id"), "CLAIM_ID_BINDING_MISMATCH")
        require(claim.paper_id == (value.get("source_identity") or {}).get("pmid"), "CLAIM_SOURCE_BINDING_MISMATCH")
        for projected, original in (("subject_raw", "actor_or_intervention"), ("object_raw", "response_or_endpoint"),
                                    ("relation_raw", "relation_direction"), ("neutral_proposition", "neutral_proposition")):
            require(value.get(projected) == candidate.get(original), "CLAIM_PROJECTION_MISMATCH:" + projected)
        exact = (candidate.get("construction_evidence_span") or {}).get("exact_text")
        span = value.get("evidence_span") or {}
        localization = value.get("source_quote_localization")
        source_text = verify_localized_quote_audit(exact, localization) if localization is not None else exact
        require(exact and claim.evidence_quote == claim.evidence_sentence == span.get("exact_text") == source_text, "CLAIM_EVIDENCE_BINDING_MISMATCH")
        start, end = span.get("start_offset"), span.get("end_offset")
        require(type(start) is int and type(end) is int and 0 <= start < end and end-start == len(source_text), "CLAIM_OFFSET_BINDING_MISMATCH")
        if localization is not None:
            require(start == localization['body_document_start_offset'] and end == localization['body_document_end_offset'] and claim.chunk_id == localization['original_anchor_id'], "CLAIM_LOCALIZATION_BINDING_MISMATCH")
        require(claim.chunk_id == span.get("anchor_id"), "CLAIM_ANCHOR_BINDING_MISMATCH")
        require(all(claim.context.get(k) == candidate.get(k) for k in (
            "species", "biological_unit", "intrinsic_conditioning", "intrinsic_therapy_context", "intrinsic_disease_or_genotype_context")), "CLAIM_CONTEXT_BINDING_MISMATCH")
    records = normalize_v1(claims, resolver)
    for record in records:
        relation = record["lexical_relation_projection"]
        # Existing graph builder reads formal_relation before relation_family.
        # The name is an existing serialization field, NOT approval for core use.
        record["formal_relation"] = relation["relation"] if relation else None
        record["normalized_relation_family"] = relation["family"] if relation else None
        record["formal_relation_basis"] = "existing_lexical_registry_only_not_verified_causal_relation"
        record["bridge_handoff_version"] = "builder_quality_graph_field_handoff_v2"
        require(not record["canonical_graph_eligible"] and not record["conflict_reasoning_eligible"]
                and record["observation_id"] is None, "CLAIM_AUTHORITY_ESCALATION")
    return records


def normalize_reviewable_builder_claims(claims, resolver=None):
    """Segmented records stay reviewable; no synthetic continuous evidence."""
    from copy import deepcopy
    from code_engine.construction.builder_quality_bridge import canonical, sha
    from code_engine.construction.source_quote_localization import verify_localized_quote_segments_audit
    continuous = [claim for claim in claims if claim.get('record_kind') != 'builder_quality_segmented_reviewable_claim']
    normal = {claim['claim_id']: claim for claim in _normalize_continuous_reviewable_builder_claims(continuous, resolver)}
    result, seen = [], {}
    for raw in claims:
        cid = raw['claim_id']
        if cid in seen:
            require(seen[cid] == canonical(raw), 'DUPLICATE_CLAIM_ID_CONFLICT')
            continue
        seen[cid] = canonical(raw)
        if raw.get('record_kind') != 'builder_quality_segmented_reviewable_claim':
            result.append(normal[cid])
            continue
        claim = L1ExtractedClaim.model_validate(raw).model_dump(mode='json')
        candidate = claim['builder_candidate']
        require(cid == claim.get('candidate_id') == claim.get('quality_candidate_id'), 'CLAIM_ID_BINDING_MISMATCH')
        require(claim['paper_id'] == claim['source_identity']['pmid'], 'CLAIM_SOURCE_BINDING_MISMATCH')
        require(claim['evidence_quote'] == claim['evidence_sentence'] == '', 'SEGMENTED_CLAIM_CANNOT_CLAIM_CONTINUOUS_QUOTE')
        document, context = claim['segmented_construction_document'], claim['segmented_source_context']
        require(sha(canonical(document)) == claim['source_bindings']['construction_document_sha256'], 'DOCUMENT_HASH_MISMATCH')
        require(context['source_identity'] == {k: str(claim['source_identity'][k]) for k in ('pmcid', 'pmid')}, 'SOURCE_LOCALIZATION_IDENTITY_MISMATCH')
        segments = verify_localized_quote_segments_audit(candidate['construction_evidence_span']['exact_text'],
                       claim['source_quote_localization'], document, context)
        require(claim['chunk_id'] == claim['source_quote_localization']['source_localization_audit']['anchor_id'], 'CLAIM_ANCHOR_BINDING_MISMATCH')
        require(all(claim['context'].get(key) == candidate.get(key) for key in
                    ('species', 'biological_unit', 'intrinsic_conditioning', 'intrinsic_therapy_context', 'intrinsic_disease_or_genotype_context')),
                'CLAIM_CONTEXT_BINDING_MISMATCH')
        require(segments == claim['source_quote_segments'], 'SEGMENTED_EVIDENCE_BINDING_MISMATCH')
        require(claim['chunk_hash'] == sha(canonical(segments)), 'SEGMENTED_EVIDENCE_HASH_MISMATCH')
        for projected, original in (('subject_raw', 'actor_or_intervention'), ('object_raw', 'response_or_endpoint'),
                                    ('relation_raw', 'relation_direction'), ('neutral_proposition', 'neutral_proposition')):
            require(claim[projected] == candidate[original], 'CLAIM_PROJECTION_MISMATCH:' + projected)
        require(not claim.get('experimental_observation_verified') and not claim.get('scientific_authorization'), 'CLAIM_AUTHORITY_ESCALATION')
        value = deepcopy(claim)
        value.update(canonical_graph_eligible=False, allow_high_confidence_graph_use=False,
                     conflict_reasoning_eligible=False, formal_hypothesis_eligible=False,
                     subject_canonical_id=None, object_canonical_id=None,
                     formal_relation=None, normalized_relation_family=None,
                     lexical_relation_projection=None, derived_causal_sign=None, direct_relation_sign='unknown',
                     therapeutic_direction='unknown', observation_id=None,
                     graph_layer='reviewable_claim', scientific_edge_layer='segmented_reviewable',
                     core_exclusion_reasons=['builder_claim_not_verified_experimental_observation', 'segmented_evidence_requires_experimental_linkage'],
                     bridge_handoff_version='builder_quality_segmented_handoff_v1')
        result.append(value)
    return result
