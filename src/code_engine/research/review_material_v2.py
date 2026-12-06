"""Typed, location-specific material for isolated System A review v2.

These models project pending scientific assertions and source anchors; they do
not validate or grant scientific permission. Unknown keys are discarded at
EVERY declared object boundary. No recursively copied ``Any``/dict payload is
allowed, even inside flexible extracted values. Validation failures remain
technical errors instead of silently converting malformed facts into unknowns.
"""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, create_model, model_validator

VERSION = 'system_a_review_material_v2'
Scalar = str | int | float | bool | None


class Material(BaseModel):
    model_config = ConfigDict(extra='ignore', strict=True)


def _shape(name, scalars=(), strings=(), children=None):
    """Declare fields at one location; this is never a recursive key union."""
    fields = {key: (str | None, None) for key in scalars}
    fields.update({key: (list[str], []) for key in strings})
    fields.update({key: (annotation, None) for key, annotation in (children or {}).items()})
    return create_model(name, __base__=Material, **fields)


class Quantity(Material):
    """Bounded scientific value structure, not arbitrary provider metadata."""
    value: Scalar | list[Scalar] = None
    raw_text: str | None = None
    unit: str | None = None
    lower: int | float | None = None
    upper: int | float | None = None
    standard_error: int | float | None = None
    standard_deviation: int | float | None = None
    statistic: str | None = None
    comparator: str | None = None
    qualifier: str | None = None
    n: int | None = None

    @model_validator(mode='after')
    def bounded_value_required(self):
        if not self.model_fields_set:
            raise ValueError('review_material_unrecognized_value_structure')
        return self


EvidenceValue = Scalar | list[Scalar] | Quantity

Anchor = _shape('ReviewAnchor',
    scalars=('evidence_span_id', 'anchor_id', 'anchor_version', 'source_document_id', 'block_id',
             'text', 'text_hash', 'source_role', 'span_type', 'section', 'paragraph_id', 'sentence_id'),
    children={'char_start': int | None, 'char_end': int | None})
Source = _shape('ReviewSource',
    scalars=('paper_id', 'pmid', 'pmcid', 'source_document_id', 'fulltext_source_hash', 'section',
             'subsection', 'parent_block_id', 'child_block_id'),
    children={'evidence_spans': list[Anchor]})
Experiment = _shape('ReviewExperiment',
    scalars=('experiment_id', 'evidence_family_id', 'experiment_label_raw', 'evidence_family_label_raw',
             'experimental_design_raw', 'design_type', 'design_type_raw', 'species_raw', 'model_system_raw',
             'experimental_unit_raw', 'tissue_raw', 'disease_model_raw', 'genotype_raw', 'cohort_raw',
             'sample_raw', 'comparison_arm_raw', 'control_arm_raw'))
Intervention = _shape('ReviewIntervention',
    scalars=('intervention_id', 'role', 'intervention_type', 'intervention_type_raw', 'target_mention',
             'agent_mention', 'method_raw', 'dose_raw', 'duration_raw', 'route_raw', 'condition_raw'),
    strings=('evidence_span_ids',))
Measurement = _shape('ReviewNativeMeasurement',
    scalars=('measurement_dimension', 'measurement_dimension_raw', 'measured_entity_mention',
             'outcome_mention', 'assay_or_readout_raw', 'endpoint_raw'), strings=('evidence_span_ids',))
Result = _shape('ReviewNativeResult',
    scalars=('observed_result', 'quantitative_result_raw', 'statistical_support_raw', 'uncertainty_raw',
             'comparison_raw'), strings=('evidence_span_ids',), children={'negation': bool})
Relation = _shape('ReviewPendingRelation',
    scalars=('subject_mention', 'object_mention', 'relation_raw', 'lexical_direction',
             'lexical_direction_raw', 'evidence_design_raw'))
Native = _shape('ReviewNativeObservation',
    scalars=('schema_version', 'observation_id', 'combination_mode', 'combination_mode_raw',
             'interpretation_raw', 'statement_role'),
    strings=('evidence_span_ids', 'interpretation_evidence_span_ids'),
    children={'provenance': Source, 'experiment': Experiment, 'interventions': list[Intervention],
              'measurement': Measurement, 'observation': Result, 'candidate_relation': Relation})

CoreRevision = _shape('ReviewCoreRevision',
    scalars=('structured_observation_revision_id', 'source_observation_identity', 'source_fulltext_v3_identity',
             'observation_type', 'experiment_scope_identity'),
    strings=('experimental_factor_ids', 'measurement_ids', 'observed_result_ids', 'linkage_record_ids'))
ExtractedFactor = _shape('ReviewExtractedFactor',
    scalars=('intervention_id', 'local_factor_id', 'role', 'intervention_type', 'intervention_type_raw',
             'target_mention', 'agent_mention', 'method_raw', 'dose_raw', 'duration_raw', 'route_raw',
             'condition_raw', 'raw_text'), strings=('evidence_span_ids',),
    children={'extracted_value': EvidenceValue})
Factor = _shape('ReviewCoreFactor',
    scalars=('factor_id', 'observation_revision_identity', 'local_factor_id', 'role', 'raw_text', 'factor_group_id'),
    strings=('qualifier_refs', 'context_field_refs', 'evidence_anchor_ids'),
    children={'extracted_value': EvidenceValue | ExtractedFactor, 'order_index': int})
CoreMeasurement = _shape('ReviewCoreMeasurement',
    scalars=('measurement_id', 'observation_revision_identity', 'local_measurement_id',
             'measured_entity_raw', 'measured_entity_extracted', 'property_or_endpoint_raw',
             'property_or_endpoint_extracted', 'measurement_semantic_level', 'method_raw',
             'method_extracted', 'unit_raw', 'sample_ref', 'localization_ref', 'assay_context_ref'),
    strings=('evidence_anchor_ids',))
CoreResult = _shape('ReviewCoreResult',
    scalars=('observed_result_id', 'observation_revision_identity', 'local_result_id', 'measurement_ref',
             'baseline_ref', 'qualitative_result', 'direction', 'sign', 'statistical_statement',
             'significance_status', 'uncertainty_text'),
    strings=('comparison_factor_refs', 'evidence_anchor_ids'),
    children={'negation': bool, 'quantitative_value_raw': EvidenceValue,
              'effect_size': EvidenceValue, 'confidence_interval': EvidenceValue})
Link = _shape('ReviewCoreLink',
    scalars=('linkage_id', 'observation_revision_identity', 'relation_type', 'source_ref', 'target_ref'),
    strings=('evidence_anchor_ids', 'evidence_refs'), children={'order': int | None})
Core = _shape('ReviewExperimentalCore', children={
    'revision': CoreRevision, 'factors': list[Factor], 'measurements': list[CoreMeasurement],
    'results': list[CoreResult], 'linkages': list[Link]})
CoreCandidate = _shape('ReviewCoreCandidate', children={
    'ExperimentalObservationV3': Native, 'ExperimentalCore': Core})

ContextField = _shape('ReviewContextField',
    scalars=('field_id', 'field_path', 'raw_text', 'value_state'),
    strings=('evidence_anchor_ids', 'source_block_ids'),
    children={'extracted_value': EvidenceValue, 'deterministically_resolved_offsets': list[list[int]]})
ContextCandidate = _shape('ReviewContextCandidate',
    scalars=('observation_id', 'source_sha256'), children={'fields': list[ContextField]})

# Only endpoint/proposition identities are needed from qualification. In
# particular the qualification verdict, alignment verdict, contradiction verdict,
# their confidences and producer rationale are NOT reviewer input.
PairIdentity = _shape('ReviewPairIdentity',
    scalars=('candidate_id', 'observation_a_id', 'observation_b_id', 'endpoint_claim_identity_a',
             'endpoint_claim_identity_b', 'proposition_core_identity_a', 'proposition_core_identity_b',
             'scientific_candidate_pair_identity'))
DifferenceFactor = _shape('ReviewDifferenceFactor',
    scalars=('factor_id', 'status', 'claim_a_value', 'claim_b_value'),
    strings=('claim_a_anchor_ids', 'claim_b_anchor_ids'))
Difference = _shape('ReviewContextDifference',
    scalars=('candidate_id', 'observation_a_id', 'observation_b_id', 'claim_a_identity', 'claim_b_identity'),
    children={'factor_differences': list[DifferenceFactor]})
PropositionFacet = _shape('ReviewPropositionFacet', scalars=('value',), strings=('evidence_refs',))
# FACETS are explicit positions, not a global allow-key union or a copied dict.
PropositionFacets = _shape('ReviewPropositionFacets', children={
    key: PropositionFacet for key in (
        'entity', 'factor', 'focal_contrast', 'tested_arm', 'reference_arm', 'shared_conditions',
        'system', 'species', 'cell_type', 'tissue', 'endpoint', 'assay', 'time', 'dose', 'genotype',
        'statistical_interpretation')})
PropositionResult = _shape('ReviewPropositionResult', scalars=('direction', 'comparator_orientation'),
    children={'description': PropositionFacet, 'effect_size': PropositionFacet})
Proposition = _shape('ReviewProposition',
    scalars=('key', 'scope_identity', 'experiment_identity', 'native_observation_id', 'factor_role'),
    children={'facets': PropositionFacets, 'result': PropositionResult})
PairCandidate = _shape('ReviewPairCandidate', children={
    'qualification': PairIdentity, 'context_difference': Difference, 'observations': list[Native],
    'propositions': list[Proposition]})

EndpointEvidence = _shape('ReviewEndpointEvidence', strings=('a', 'b'))
ApplicabilityFactor = _shape('ReviewApplicabilityFactor',
    scalars=('factor_id', 'requirement', 'applicability', 'evidence_state', 'applicability_rule_id'),
    strings=('requirement_groups',),
    children={'source_evidence_ids': EndpointEvidence, 'applicability_evidence_ids': EndpointEvidence})
ApplicabilityPlan = _shape('ReviewApplicabilityPlan',
    scalars=('profile', 'intervention_type', 'plan_identity'),
    children={'comparative': bool, 'factors': list[ApplicabilityFactor]})
ApplicabilityCandidate = _shape('ReviewApplicabilityCandidate',
    children={'applicability_plan': ApplicabilityPlan})


ReviewKind = Literal['core', 'fact', 'context', 'pair', 'applicability']


def project_review_material(value: dict, *, kind: ReviewKind) -> dict:
    """Return scientific candidate material without upstream judgments.

    Excluded keys never change the result bytes. Malformed values at admitted
    scientific positions raise instead of being recursively copied or repaired.
    This projection grants no authority; consumers still bind and dual-review
    the returned material against separately verified original source evidence.
    """
    models = {'core': CoreCandidate, 'fact': CoreCandidate, 'context': ContextCandidate,
              'pair': PairCandidate, 'applicability': ApplicabilityCandidate}
    if kind not in models:
        raise ValueError('review_material_unknown_kind')
    if not isinstance(value, dict):
        raise TypeError('review_material_object_required')
    if kind == 'context' and 'field_evidence' in value:
        if 'fields' in value:
            raise ValueError('review_material_duplicate_context_field_container')
        value = {**value, 'fields': value['field_evidence']}
    projected = models[kind].model_validate(value).model_dump(mode='json', exclude_unset=True)
    if not projected:
        raise ValueError('review_material_recognized_candidate_required')
    return projected
