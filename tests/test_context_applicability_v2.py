import copy

import pytest

from code_engine.research.context_applicability import (
    plan_context_applicability, reviewed_applicability,
)


def context(**values):
    return {"facts": [{"factor_id": k, "status": "explicit" if v is not None else "unknown",
        "raw_value": v, "evidence_anchor_ids": [k + "_quote"] if v is not None else []}
        for k, v in values.items()]}


def complete(**extra):
    return context(model_system="HepG2 cells", assay="MTT", measured_endpoint="cell viability",
        control="vehicle", dose="10 uM", duration="24 h", **extra)


def reviews(plan):
    return [[{"factor_id": r["factor_id"], "applicability": r["applicability"] if r["applicability"] != "unknown" else "unknown",
        "evidence_refs": [ep + ":" + e for ep, es in r["applicability_evidence_ids"].items() for e in es]}
        for r in plan["factors"]] for _ in range(2)]


def test_optional_missing_never_becomes_required_or_not_applicable():
    plan = plan_context_applicability(complete(sex=None, genotype=None), complete(sex=None, genotype=None), intervention_type="drug_treatment")
    sex = next(f for f in plan["factors"] if f["factor_id"] == "sex")
    assert (sex["requirement"], sex["applicability"], sex["evidence_state"]) == ("optional", "unknown", "missing")
    result = reviewed_applicability(plan, reviews(plan), authorization_verified=True)
    assert result["ready_for_effect_review"] and not result["scientific_authorization"]
    assert not any(f["not_applicable_authorized"] for f in result["factors"])


@pytest.mark.parametrize("field", ["model_system", "assay", "measured_endpoint", "control", "dose", "duration"])
def test_required_missing_retains_blocker(field):
    a = complete()
    next(r for r in a["facts"] if r["factor_id"] == field).update(status="unknown", raw_value=None, evidence_anchor_ids=[])
    plan = plan_context_applicability(a, complete(), intervention_type="drug_treatment")
    result = reviewed_applicability(plan, reviews(plan), authorization_verified=True)
    assert not result["ready_for_effect_review"]
    assert field + ":required_evidence_missing" in result["blockers"]


def test_alias_group_requires_one_available_fact_not_every_alias():
    a = context(cell_line="HepG2", measurement_method="MTT", measured_endpoint="viability",
                comparator="vehicle", concentration="10 uM", timepoint="24 h")
    plan = plan_context_applicability(a, a, intervention_type="drug_treatment")
    assert set(plan["required_factor_ids"]) == {"cell_line", "measurement_method", "measured_endpoint", "comparator", "concentration", "timepoint"}
    assert reviewed_applicability(plan, reviews(plan), authorization_verified=True)["ready_for_effect_review"]


def test_explicit_optional_modifier_still_requires_effect_evaluation():
    plan = plan_context_applicability(complete(genotype="mutant"), complete(genotype=None), intervention_type="drug_treatment")
    result = reviewed_applicability(plan, reviews(plan), authorization_verified=True)
    assert result["ready_for_effect_review"]
    assert "genotype" not in result["required_active_factor_ids"]
    assert "genotype" in result["effect_factor_ids"]


def test_missing_different_aliases_do_not_erase_required_unknown():
    a = context(cell_line="HepG2", assay="MTT", measured_endpoint="viability", control="vehicle", dose="10 uM", duration="24 h")
    b = context(cell_type="HepG2", assay="MTT", measured_endpoint="viability", control="vehicle", dose="10 uM", duration="24 h")
    plan = plan_context_applicability(a, b, intervention_type="drug_treatment")
    result = reviewed_applicability(plan, reviews(plan), authorization_verified=True)
    assert "cell_line:required_evidence_missing" in result["blockers"]


def test_not_applicable_requires_explicit_rule_two_sources_and_verified_review():
    a = context(model_system="cultured cells", assay="counting", measured_endpoint="cell count", intervention="untreated", dose=None)
    plan = plan_context_applicability(a, a, comparative=False, intervention_type="none")
    row = next(r for r in plan["factors"] if r["factor_id"] == "dose")
    assert row["applicability"] == "not_applicable" and not row["not_applicable_authorized"]
    with pytest.raises(ValueError, match="verified_authorization_required"):
        reviewed_applicability(plan, reviews(plan))
    result = reviewed_applicability(plan, reviews(plan), authorization_verified=True)
    assert next(r for r in result["factors"] if r["factor_id"] == "dose")["not_applicable_authorized"]
    review = reviews(plan)
    next(r for r in review[1] if r["factor_id"] == "dose")["evidence_refs"] = ["a:intervention_quote"]
    rejected = reviewed_applicability(plan, review, authorization_verified=True)
    assert not next(r for r in rejected["factors"] if r["factor_id"] == "dose")["not_applicable_authorized"]


def test_no_intervention_string_without_both_source_anchors_is_not_rule():
    a = context(model_system="cultured cells", assay="counting", measured_endpoint="cell count", intervention="untreated", dose=None)
    b = copy.deepcopy(a)
    next(r for r in b["facts"] if r["factor_id"] == "intervention")["evidence_anchor_ids"] = []
    plan = plan_context_applicability(a, b, comparative=False, intervention_type="none")
    assert next(r for r in plan["factors"] if r["factor_id"] == "dose")["applicability"] == "unknown"


def test_unknown_disagreement_forged_na_or_plan_drift_cannot_pass():
    plan = plan_context_applicability(complete(), complete(), intervention_type="drug_treatment")
    for decisions in [("applicable", "unknown"), ("not_applicable", "not_applicable")]:
        review = reviews(plan)
        for i, decision in enumerate(decisions):
            next(r for r in review[i] if r["factor_id"] == "dose")["applicability"] = decision
        assert not reviewed_applicability(plan, review, authorization_verified=True)["ready_for_effect_review"]
    drift = copy.deepcopy(plan)
    drift["factors"][0]["requirement"] = "optional"
    with pytest.raises(ValueError, match="plan_drift"):
        reviewed_applicability(drift, reviews(plan), authorization_verified=True)


def test_duplicate_factors_and_unsupported_profiles_fail_closed():
    a = complete()
    a["facts"].append(a["facts"][0])
    with pytest.raises(ValueError, match="duplicate_context_factor"):
        plan_context_applicability(a, complete())
    with pytest.raises(ValueError, match="unsupported_context_applicability_profile"):
        plan_context_applicability(complete(), complete(), profile="clinical")
