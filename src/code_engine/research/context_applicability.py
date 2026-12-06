"""Versioned context requirements; planning is not scientific authorization.

Missing facts are never evidence of non-applicability.  Requiredness and evidence
availability remain separate, so an optional missing field does not block a pair.
The caller must submit this plan (including any N/A candidates) to A's isolated
dual review and bind its exact digest in the review credential.
"""
from __future__ import annotations

from .storage import digest

VERSION = "context_applicability_v2"
RULE_ID = "non_interventional_descriptive_v1"
REQUIREMENT_GROUPS = {
    "system": ("model_system", "cell_line", "cell_type"),
    "assay": ("assay", "measurement_method"),
    "endpoint": ("measured_endpoint",),
    "control": ("control", "comparator", "baseline_comparison"),
    "dose": ("dose", "concentration"),
    "time": ("duration", "timepoint"),
}
NO_INTERVENTION = frozenset({"no intervention", "no treatment", "untreated"})
INTERVENTION_FIELDS = frozenset({"dose", "concentration", "route", "frequency",
    "pretreatment", "post_treatment", "co_intervention"})


def _facts(context):
    if hasattr(context, "model_dump"):
        context = context.model_dump(mode="json")
    rows = context.get("facts", [])
    result = {}
    for raw in rows:
        if hasattr(raw, "model_dump"):
            raw = raw.model_dump(mode="json")
        row = dict(raw)
        fid = row["factor_id"]
        if fid in result:
            raise ValueError("duplicate_context_factor:" + fid)
        result[fid] = row
    return result


def _present(fact):
    return bool(fact and fact.get("status") == "explicit" and
                isinstance(fact.get("raw_value"), str) and fact["raw_value"].strip()
                and fact.get("evidence_anchor_ids"))


def plan_context_applicability(context_a, context_b, *, profile="in_vitro",
                               comparative=True, intervention_type=None):
    """Build unprivileged requirements from explicit, already bound Context facts.

    ``intervention_type`` is a typed experiment property, not a guessed entity
    class.  A drug comparison requires a dose and exposure-time evaluation;
    unknown intervention types retain those requirements conservatively.
    Aliases such as assay/measurement_method are a single requirement group.
    """
    if profile != "in_vitro":
        raise ValueError("unsupported_context_applicability_profile:" + str(profile))
    if not isinstance(comparative, bool):
        raise ValueError("context_comparative_flag_must_be_boolean")
    af, bf = _facts(context_a), _facts(context_b)
    required = {"system", "assay", "endpoint"}
    if comparative:
        required.add("control")
    if intervention_type in (None, "drug_treatment", "chemical_treatment", "combination_treatment"):
        required.update({"dose", "time"})
    elif intervention_type not in ("none", "knockout", "knockdown", "overexpression", "observational"):
        # An unfamiliar intervention must not silently lose exposure gates.
        required.update({"dose", "time"})
    selected = {}
    for group in sorted(required):
        aliases = REQUIREMENT_GROUPS[group]
        selected[group] = next((f for f in aliases if _present(af.get(f)) and _present(bf.get(f))),
                               next((f for f in aliases if f in af or f in bf), aliases[0]))
    no_intervention = (not comparative and intervention_type == "none" and
        all(_present(fs.get("intervention")) and
            fs["intervention"]["raw_value"].strip().casefold() in NO_INTERVENTION
            for fs in (af, bf)))
    all_ids = set(af) | set(bf) | set(selected.values())
    rows = []
    for fid in sorted(all_ids):
        a, b = af.get(fid), bf.get(fid)
        present_a, present_b = _present(a), _present(b)
        conflicting = any(f and f.get("status") == "conflicting" for f in (a, b))
        required_groups = [g for g, chosen in selected.items() if chosen == fid]
        na = no_intervention and fid in INTERVENTION_FIELDS and not (present_a or present_b)
        evidence = {"a": list(a.get("evidence_anchor_ids", [])) if present_a else [],
                    "b": list(b.get("evidence_anchor_ids", [])) if present_b else []}
        basis = ({"a": af["intervention"]["evidence_anchor_ids"],
                  "b": bf["intervention"]["evidence_anchor_ids"]} if na else evidence)
        rows.append({"factor_id": fid, "requirement": "required" if required_groups else "optional",
            "requirement_groups": required_groups,
            "applicability": "not_applicable" if na else "applicable" if present_a or present_b or required_groups else "unknown",
            "evidence_state": "conflicting" if conflicting else "present" if present_a and present_b else "missing",
            "source_evidence_ids": evidence, "applicability_evidence_ids": basis,
            "applicability_rule_id": RULE_ID if na else VERSION + ":requirement_groups",
            "requires_dual_review": True,
            "not_applicable_authorized": False})
    payload = {"schema_version": VERSION, "profile": profile, "comparative": comparative,
        "intervention_type": intervention_type, "factors": rows,
        "required_factor_ids": [r["factor_id"] for r in rows if r["requirement"] == "required"],
        "scientific_authorization": False}
    payload["plan_identity"] = digest(payload)
    return payload


def reviewed_applicability(plan, reviews, *, authorization_verified=False):
    """Resolve a plan only after the caller verifies A's exact-bound credential.

    Reviews are exactly two lists of ``{factor_id, applicability, evidence_refs}``.
    Evidence refs use endpoint-qualified IDs (``a:<anchor>`` / ``b:<anchor>``).
    Return required active IDs and explicit blockers, never scientific permission.
    """
    body = {k: v for k, v in plan.items() if k != "plan_identity"}
    if plan.get("schema_version") != VERSION or plan.get("plan_identity") != digest(body):
        raise ValueError("context_applicability_plan_drift")
    if authorization_verified is not True:
        raise ValueError("context_applicability_verified_authorization_required")
    if len(reviews) != 2:
        raise ValueError("context_applicability_two_review_lanes_required")
    expected = {r["factor_id"] for r in plan["factors"]}
    lanes = []
    for lane in reviews:
        if not isinstance(lane, list) or len(lane) != len(expected):
            raise ValueError("context_applicability_factor_set_mismatch")
        mapped = {r["factor_id"]: r for r in lane}
        if set(mapped) != expected or len(mapped) != len(lane):
            raise ValueError("context_applicability_factor_set_mismatch")
        lanes.append(mapped)
    active, effect_factors, blockers, rows = [], [], [], []
    for factor in plan["factors"]:
        fid = factor["factor_id"]
        a, b = [lane[fid] for lane in lanes]
        decisions = [r.get("applicability") for r in (a, b)]
        status = decisions[0] if decisions[0] == decisions[1] else "unknown"
        if status not in ("applicable", "not_applicable", "unknown"):
            raise ValueError("context_applicability_invalid_review_status")
        na_ok = False
        if status == "not_applicable":
            required_refs = {ep + ":" + ref for ep, refs in factor["applicability_evidence_ids"].items() for ref in refs}
            na_ok = (factor["applicability"] == "not_applicable" and
                     factor["applicability_rule_id"] == RULE_ID and
                     bool(factor["applicability_evidence_ids"]["a"]) and
                     bool(factor["applicability_evidence_ids"]["b"]) and
                     all(required_refs <= set(review.get("evidence_refs", [])) for review in (a, b)))
            if not na_ok:
                status = "unknown"
        if factor["requirement"] == "required":
            if status == "applicable":
                active.append(fid)
                if factor["evidence_state"] != "present":
                    blockers.append(fid + ":required_evidence_" + factor["evidence_state"])
            elif not na_ok:
                blockers.append(fid + ":required_applicability_unknown")
        # A reported optional modifier must still be evaluated. Missing values
        # on the other side are visible to effect review, never inferred equal.
        if status == "applicable" and (factor["requirement"] == "required" or any(factor["source_evidence_ids"].values())):
            effect_factors.append(fid)
        rows.append({**factor, "reviewed_applicability": status, "not_applicable_authorized": na_ok})
    return {"schema_version": VERSION, "plan_identity": plan["plan_identity"], "factors": rows,
        "required_active_factor_ids": active, "effect_factor_ids": effect_factors, "blockers": blockers,
        "ready_for_effect_review": not blockers, "scientific_authorization": False}
