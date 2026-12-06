"""Explicit System A machine-review policy. No System B decisions are inputs."""
from code_engine.research.storage import digest
from copy import deepcopy

POLICY_ID = "machine-dual-review-v1"
PROFILE = "machine-reviewed-v1"
POLICY = {
    "id": POLICY_ID, "version": 1, "review_lanes": ["A", "B"],
    "isolation": "same_model_separate_contexts_no_extractor_reasoning_no_peer_decision",
    "authority": "system_a_machine_review_only", "human_gold": False,
    "system_b_decision_inputs": False, "source_scope": "supplied_source_evidence_only",
    "required_core_checks": ["source_binding", "experimental_design", "factor_measurement_result_linkage",
        "comparator_orientation", "measurement_semantics", "causal_direction_provenance"],
    "required_context_checks": ["source_binding", "field_scope", "unknowns_preserved", "context_completeness"],
    "required_pair_checks": ["independent_publications", "proposition_alignment", "opposed_results",
        "direct_comparability", "joint_factor_interactions", "factor_coverage"],
    "allowed_severity": ["none", "minor"], "required_explanation": "not_explanatory",
    "minor_requires_published_caveat": True, "unknown_or_disagreement": "system_a_pending_review",
    "aggregation": "two_explicit_whole_pair_reviews_and_each_required_factor_no_max_severity",
    "automatic_publication": True, "destination": "system_a_results_and_atlas_snapshot",
}
POLICY_SHA256 = digest(POLICY)

POLICY_V2 = deepcopy(POLICY)
POLICY_V2.update(id='machine-dual-review-v2', version=2,
    admission_layers=['reviewed_experimental_fact', 'strict_causal_relation', 'formal_conflict'],
    required_fact_checks=['source_binding', 'experiment_scope', 'measurement_result_support',
        'type_specific_linkage', 'unknowns_preserved'],
    required_applicability_checks=['source_binding', 'factor_requirement', 'factor_applicability', 'unknowns_preserved'],
    context_requirements='versioned_applicability_not_all_registered_fields',
    identity_authority='explicit_frozen_exact_resources',
    reviewer_input='typed_fact_whitelist_v2')
POLICY_V2_SHA256 = digest(POLICY_V2)
MACHINE_PROFILES = ('machine-reviewed-v1', 'machine-reviewed-v2')


def policy_for(value=POLICY_ID):
    if value in (POLICY_ID, 'machine-reviewed-v1', 'v1'):
        return deepcopy(POLICY)
    if value in (POLICY_V2['id'], 'machine-reviewed-v2', 'v2'):
        return deepcopy(POLICY_V2)
    raise ValueError('unknown_machine_scientific_policy')


def active_policy():
    from .machine_authority import current_authority
    authority = current_authority()
    return authority.policy if authority is not None else POLICY


def validate_policy(config, *, policy_id=None):
    selected = policy_for(policy_id or (config.get('scientific_policy') or {}).get('id', POLICY_ID))
    if config.get("scientific_policy") != {"id": selected['id'], "sha256": digest(selected)}:
        raise ValueError("machine_scientific_policy_missing_or_changed")
    if "machine_scientific_review" not in config.get("models", {}):
        raise ValueError("machine_review_model_not_budgeted")
