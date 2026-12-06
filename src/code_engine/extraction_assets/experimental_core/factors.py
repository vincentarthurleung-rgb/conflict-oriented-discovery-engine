"""Deterministic projection of explicit historical factors."""
from __future__ import annotations

from typing import Any


def explicit_factor_candidates(source: dict[str, Any], *, bind_declared_arm_evidence: bool = False,
                               comparison_arm_role: str = 'comparator',
                               source_group_roles: dict[int, dict[str, Any]] | None = None) -> list[dict[str, Any]]:
    if comparison_arm_role not in ('comparator', 'experimental_group'):
        raise ValueError('unsupported_comparison_arm_projection_role')
    rows: list[dict[str, Any]] = []
    for index, item in enumerate(source.get("experimental_factors") or []):
        if isinstance(item, dict):
            rows.append({**item, "_source": "experimental_factors", "_order": index})
    for index, item in enumerate(source.get("interventions") or []):
        if isinstance(item, dict):
            row = {**item, "_source": "interventions", "_order": index}
            if source_group_roles and index in source_group_roles:
                projection = source_group_roles[index]
                if (projection['role'] not in ('control', 'experimental_group')
                        or projection['agent_mention'] != item.get('agent_mention')
                        or not projection['evidence_span_ids']
                        or not set(projection['evidence_span_ids']) <= set(item.get('evidence_span_ids') or [])):
                    raise ValueError('invalid_source_group_role_projection')
                row['_source_group_role'] = projection['role']
            rows.append(row)
    experiment = source.get("experiment") if isinstance(source.get("experiment"), dict) else {}
    for key, role in (
        ("control_arm_raw", "control"), ("comparison_arm_raw", comparison_arm_role),
        ("cohort_raw", "cohort"),
    ):
        value = experiment.get(key)
        if value:
            # The V3 experiment has no per-arm evidence array. Recover only an
            # exact arm name in this observation's already declared evidence;
            # never search other records or the surrounding full text. This is
            # a candidate citation, not a factor/result relation or permission.
            refs = []
            if bind_declared_arm_evidence:
                declared = set(source.get('evidence_span_ids') or [])
                for component in [source.get('measurement') or {}, source.get('observation') or {},
                                  *(source.get('interventions') or [])]:
                    declared.update(component.get('evidence_span_ids') or [])
                refs = sorted(span['evidence_span_id'] for span in
                    (source.get('provenance') or {}).get('evidence_spans', [])
                    if span['evidence_span_id'] in declared
                    and isinstance(value, str) and value and value in span['text'])
            rows.append({
                "local_factor_id": f"{role}_{len(rows)}",
                "role": role, "raw_text": str(value), "extracted_value": value,
                "evidence_span_ids": refs, "_source": f"experiment.{key}", "_order": len(rows),
            })
    return rows


def role_for(item: dict[str, Any]) -> str:
    role = item.get("role")
    if role in {
        "intervention", "treatment", "exposure", "genetic_manipulation",
        "environmental_condition", "disease_condition", "cohort",
        "experimental_group", "control", "comparator", "baseline",
        "sample_condition", "unresolved",
    }:
        return str(role)
    kind = str(item.get("intervention_type") or item.get("intervention_type_raw") or "").lower()
    return {
        "treatment": "treatment", "drug": "treatment", "exposure": "exposure",
        "knockout": "genetic_manipulation", "knockdown": "genetic_manipulation",
        "overexpression": "genetic_manipulation",
    }.get(kind, "intervention" if item.get("_source") == "interventions" else "unresolved")
