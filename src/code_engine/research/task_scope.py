"""Source-bound planning roles and non-excluding metadata queue priorities.

These are planning labels, never entity authority, paper eligibility or evidence
of an effect.  No model, network, filesystem or annotation store is consulted.
"""
from __future__ import annotations

from copy import deepcopy
import hashlib
import json
import re
from typing import Any, Mapping

VERSION = "task_scope_roles_v1"
PRIORITY_VERSION = "metadata_queue_priority_v1"
_ROLES = {
    "intervention": {"compound", "drug", "chemical", "intervention", "treatment"},
    "biological_system": {"cell_line", "cell_type", "organism", "tissue", "biological_system"},
    "endpoint": {"phenotype", "endpoint", "outcome", "biological_process"},
}
_ENDPOINT_TERMS = {
    "viability": ("cell viability", "viability", "细胞活力"),
    "proliferation": ("proliferation", "antiproliferative", "细胞增殖"),
    "apoptosis": ("apoptosis", "apoptotic", "细胞凋亡"),
    "cytotoxicity": ("cytotoxicity", "cytotoxic", "细胞毒性"),
}


def _digest(value: Any) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False,
                                     separators=(",", ":")).encode()).hexdigest()


def _norm(value: str) -> str:
    return " ".join(value.casefold().split())


def _label_key(value: str, role: str) -> str:
    # A grammatical type suffix in a planner label is not a biological synonym.
    value = _norm(value)
    if role == "biological_system":
        value = re.sub(r"\s+(?:cell line|cells|cell)$", "", value)
    return value


def _strings(value: Any) -> list[str]:
    return [v.strip() for v in value if isinstance(v, str) and v.strip()] if isinstance(value, list) else []


def _semantic(adapted: Mapping, original: Mapping | None) -> tuple[Mapping, str]:
    if original is not None:
        return original, "original_semantic"
    nested = adapted.get("semantic_intake")
    return (nested, "adapted_intake/semantic_intake") if isinstance(nested, dict) and nested else (adapted, "adapted_intake")


def build_task_scope(adapted_intake: Mapping, original_semantic: Mapping | None = None) -> dict:
    """Resolve typed roles against the frozen intent, preserving ambiguity.

    Use an original SemanticIntakeResult, a converted ResearchIntakeResult with
    its embedded semantic_intake, or converted typed seeds.  Cardinality of the
    untyped primary_entities list is deliberately irrelevant.  Distinct typed
    primary targets remain ambiguous; importance scores never break ties.
    """
    if not isinstance(adapted_intake, Mapping) or (original_semantic is not None and not isinstance(original_semantic, Mapping)):
        raise ValueError("task_scope_object_required")
    semantic, root = _semantic(adapted_intake, original_semantic)
    intent = semantic.get("research_intent", {})
    adapted_intent = adapted_intake.get("research_intent", {})
    if not isinstance(intent, Mapping) or not isinstance(adapted_intent, Mapping):
        raise ValueError("task_scope_intent_object_required")
    left, right = adapted_intent.get("raw_user_input"), intent.get("raw_user_input")
    if left and right and left != right:
        raise ValueError("task_scope_question_mismatch")
    inputs = {"adapted_intake": _digest(adapted_intake)}
    if original_semantic is not None:
        inputs["original_semantic"] = _digest(original_semantic)
    typed: dict[str, list[dict]] = {r: [] for r in _ROLES}

    def add(label: Any, kind: Any, pointer: str, record: Any) -> None:
        if not isinstance(label, str) or not label.strip() or not isinstance(kind, str):
            return
        for role, types in _ROLES.items():
            if kind in types:
                typed[role].append({"label": label.strip(), "type": kind,
                                    "source_pointer": pointer, "source_value": deepcopy(record)})

    concepts = semantic.get("search_concepts", [])
    if not isinstance(concepts, list) or not any(isinstance(c, dict) for c in concepts):
        concepts = semantic.get("semantic_search_concepts", [])
        concept_name = "semantic_search_concepts"
    else:
        concept_name = "search_concepts"
    if isinstance(concepts, list):
        for index, concept in enumerate(concepts):
            if isinstance(concept, dict):
                add(concept.get("text"), concept.get("concept_type"), f"{root}/{concept_name}/{index}", concept)
    seeds = semantic.get("seed_triples", [])
    if isinstance(seeds, list):
        for index, triple in enumerate(seeds):
            if isinstance(triple, dict):
                for part in ("subject", "object"):
                    add(triple.get(part), triple.get(part + "_type"), f"{root}/seed_triples/{index}", triple)

    resolved, unresolved, bindings, candidates = {}, {}, {}, {}
    for role in _ROLES:
        field = "outcome_entities" if role == "endpoint" else "primary_entities"
        primary = _strings(intent.get(field)) or _strings(adapted_intent.get(field))
        primary_root = root if _strings(intent.get(field)) else "adapted_intake"
        # A dedicated, explicit intervention field can support a role when no
        # primary entity label is available; it cannot override primary targets.
        if role == "intervention" and not primary:
            field, primary = "intervention_entities", _strings(intent.get("intervention_entities"))
        matches: dict[str, list[dict]] = {}
        for label in primary:
            key = _label_key(label, role)
            witnesses = [item for item in typed[role] if _label_key(item["label"], role) == key]
            if witnesses:
                matches.setdefault(key, []).extend(witnesses)
        candidates[role] = deepcopy(typed[role])
        if len(matches) == 1:
            key, witnesses = next(iter(matches.items()))
            label = next(label for label in primary if _label_key(label, role) == key)
            resolved[role] = label
            bindings[role] = {"intent_pointer": f"{primary_root}/research_intent/{field}",
                              "intent_value": deepcopy(list(intent.get(field) or adapted_intent.get(field) or [])),
                              "selected_label": label, "typed_witnesses": witnesses,
                              "binding_kind": "EXACT_TYPED_PLANNING_LABEL", "scientific_identity_authority": False}
        else:
            unresolved[role] = {"state": "UNKNOWN_OR_AMBIGUOUS", "intake_values": primary,
                                "typed_matching_labels": sorted(matches),
                                "reason": "missing_typed_exact_primary_role" if not matches else "multiple_typed_primary_roles"}
    result = {"contract": VERSION, "scientific_scope": resolved,
              "unresolved_scientific_scope": unresolved, "source_bindings": {"inputs": inputs, "roles": bindings},
              "role_candidates": candidates,
              "qualifications": {"dose": "UNRESTRICTED_IF_UNSPECIFIED", "treatment_time": "UNRESTRICTED_IF_UNSPECIFIED",
                                 "intervention_variants": deepcopy(intent.get("intervention_entities", [])),
                                 "frozen_ambiguities": deepcopy(semantic.get("ambiguities", [])),
                                 "endpoint_metrics_do_not_define_endpoint": True,
                                 "seed_triples_are_planning_not_paper_evidence": True},
              "scientific_authorization": False, "automatic_exclusion_authority": False}
    result["scope_identity"] = _digest(result)
    return result


def verify_task_scope(scope: Mapping, adapted_intake: Mapping, original_semantic: Mapping | None = None) -> bool:
    if scope != build_task_scope(adapted_intake, original_semantic):
        raise ValueError("task_scope_source_or_projection_drift")
    return True


def _occurrences(text: str, phrase: str) -> list[tuple[int, int]]:
    # No stemming, fuzzy similarity, synonym expansion or assay equivalence.
    pattern = r"(?<!\w)" + r"\s+".join(re.escape(part) for part in phrase.split()) + r"(?!\w)"
    return [(m.start(), m.end()) for m in re.finditer(pattern, text, re.IGNORECASE)]


def metadata_priority(metadata: Mapping, scope: Mapping) -> dict:
    """Return a stable ascending queue priority; every paper stays in queue.

    Metadata matches are source-positioned lexical hints.  Even priority zero
    does not establish that an intervention was applied or an endpoint measured.
    """
    if not isinstance(metadata, Mapping) or not isinstance(scope, Mapping):
        raise ValueError("metadata_priority_objects_required")
    criteria = scope.get("scientific_scope", scope)
    fields = {k: metadata[k] for k in ("title", "abstract", "abstract_text") if isinstance(metadata.get(k), str)}
    matches: dict[str, list[dict]] = {}
    for role in _ROLES:
        term = criteria.get(role) if isinstance(criteria, Mapping) else None
        matches[role] = [{"field": field, "start": start, "end": end, "text": text[start:end]}
                         for field, text in fields.items() for start, end in _occurrences(text, term)] if isinstance(term, str) and term.strip() else []
    endpoints = {name: [{"field": field, "start": start, "end": end, "text": text[start:end]}
                        for field, text in fields.items() for term in terms for start, end in _occurrences(text, term)]
                 for name, terms in _ENDPOINT_TERMS.items()}
    nearby = " ".join(fields[m["field"]][max(0, m["start"] - 80):m["end"] + 100] for m in matches["intervention"])
    markers = {
        "glycoside_or_derivative": r"\b(?:glycosides?|glucosides?|glycosylated|derivatives?|rhamnosides?|rutinosides?)\b|糖苷|衍生物",
        "mixture_or_extract": r"\b(?:extracts?|mixtures?|fractions?|constituents?|pollen)\b|提取物|混合物",
        "co_treatment": r"\b(?:co[- ]?treatment|co[- ]?administration|combination|combined with|synerg\w*)\b|联合|联用",
    }
    forms = [name for name, pattern in markers.items() if re.search(pattern, nearby, re.IGNORECASE)]
    if forms:
        form = "+".join(forms)
    elif matches["intervention"]:
        form = "named_target_form_unverified"
    else:
        form = "unknown"
    complete_scope = all(isinstance(criteria.get(role), str) and criteria[role].strip() for role in _ROLES) if isinstance(criteria, Mapping) else False
    if not complete_scope or not any(text.strip() for text in fields.values()):
        classification, priority, reason = "unknown", 20, "scope_or_metadata_insufficient"
    elif all(matches.values()) and not forms:
        classification, priority, reason = "direct", 0, "all_frozen_role_labels_in_metadata; experimental_roles_unverified"
    elif all(matches.values()) or (matches["intervention"] and matches["biological_system"] and any(endpoints.values())):
        classification, priority, reason = "conditional", 10, "variant_or_other_endpoint_requires_fulltext_review"
    elif not matches["intervention"]:
        classification, priority, reason = "background", 30, "target_label_not_observed_in_metadata; fulltext_still_queued"
    else:
        classification, priority, reason = "unknown", 20, "partial_role_labels; no_exclusion_inferred"
    # Hash only the official identity and text actually consulted.  Display-only
    # B scores, notes and Gold labels cannot change even this planning output.
    bound_metadata = {**fields, **{key: metadata[key] for key in ("pmid", "pmcid", "doi") if key in metadata}}
    result = {"contract": PRIORITY_VERSION, "priority": priority, "classification": classification,
              "reason": reason, "intervention_form": form, "matches": matches, "endpoint_mentions": endpoints,
              "source_bindings": {"metadata_sha256": _digest(bound_metadata), "metadata_fields": sorted(bound_metadata), "scope_sha256": _digest(scope)},
              "queue_action": "retain", "scientific_authorization": False, "automatic_exclusion_authority": False}
    result["priority_identity"] = _digest(result)
    return result
