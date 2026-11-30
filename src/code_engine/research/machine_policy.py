"""Explicit System A machine-review policy. No System B decisions are inputs."""
from code_engine.research.storage import digest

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


def validate_policy(config):
    if config.get("scientific_policy") != {"id": POLICY_ID, "sha256": POLICY_SHA256}:
        raise ValueError("machine_scientific_policy_missing_or_changed")
    if "machine_scientific_review" not in config.get("models", {}):
        raise ValueError("machine_review_model_not_budgeted")
