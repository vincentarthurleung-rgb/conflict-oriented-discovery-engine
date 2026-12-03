from copy import deepcopy

import pytest

from code_engine.research.task_scope import build_task_scope, metadata_priority, verify_task_scope


def intake():
    semantic = {
        "research_intent": {"raw_user_input": "Compound X effect on Line Z viability at all doses/times?",
                            "primary_entities": ["Compound X", "Line Z"],
                            "outcome_entities": ["cell viability", "IC50", "consistency across studies"],
                            "intervention_entities": ["Compound X", "Compound X glycosides"]},
        "search_concepts": [
            {"text": "Compound X", "concept_type": "compound", "importance": 1},
            {"text": "Line Z cells", "concept_type": "cell_line", "importance": 1},
            {"text": "cell viability", "concept_type": "phenotype", "importance": .95},
            {"text": "IC50", "concept_type": "outcome_metric", "importance": .6},
            {"text": "apoptosis", "concept_type": "phenotype", "importance": .8}],
        "seed_triples": [{"subject": "Compound X", "subject_type": "compound", "object": "Line Z cell line",
                          "object_type": "cell_line", "relation": "affects", "is_evidence": False}],
        "ambiguities": ["dose and duration not specified", "derivatives uncertain"],
    }
    adapted = {"research_intent": {"raw_user_input": semantic["research_intent"]["raw_user_input"],
                                    "primary_entities": ["Compound X", "Line Z"],
                                    "outcome_entities": ["cell viability", "IC50", "consistency across studies"]},
               "semantic_intake": deepcopy(semantic)}
    return adapted, semantic


def scope():
    return build_task_scope(*intake())


def test_typed_roles_survive_lossy_compatibility_intake():
    adapted, semantic = intake()
    before = deepcopy((adapted, semantic))
    result = build_task_scope(adapted)
    assert result["scientific_scope"] == {"intervention": "Compound X", "biological_system": "Line Z", "endpoint": "cell viability"}
    assert result["unresolved_scientific_scope"] == {}
    assert result["qualifications"]["dose"] == "UNRESTRICTED_IF_UNSPECIFIED"
    assert result["qualifications"]["treatment_time"] == "UNRESTRICTED_IF_UNSPECIFIED"
    assert not result["scientific_authorization"]
    assert not result["automatic_exclusion_authority"]
    assert (adapted, semantic) == before


def test_external_original_exact_pointers_and_input_hashes():
    adapted, semantic = intake()
    result = build_task_scope(adapted, semantic)
    binding = result["source_bindings"]["roles"]["biological_system"]
    assert binding["intent_pointer"] == "original_semantic/research_intent/primary_entities"
    assert binding["selected_label"] == "Line Z"
    assert binding["typed_witnesses"][0]["source_pointer"] == "original_semantic/search_concepts/1"
    assert binding["typed_witnesses"][0]["source_value"] == semantic["search_concepts"][1]
    assert set(result["source_bindings"]["inputs"]) == {"adapted_intake", "original_semantic"}
    assert verify_task_scope(result, adapted, semantic)


@pytest.mark.parametrize("fault", ["input", "scope", "witness"])
def test_source_and_projection_drift_fails(fault):
    adapted, semantic = intake()
    result = build_task_scope(adapted, semantic)
    if fault == "input":
        semantic["search_concepts"][0]["text"] = "Compound Y"
    elif fault == "scope":
        result["scientific_scope"]["intervention"] = "Compound Y"
    else:
        result["source_bindings"]["roles"]["endpoint"]["typed_witnesses"] = []
    with pytest.raises(ValueError, match="drift"):
        verify_task_scope(result, adapted, semantic)


def test_question_mismatch_is_rejected():
    adapted, semantic = intake()
    semantic["research_intent"]["raw_user_input"] = "a different question"
    with pytest.raises(ValueError, match="question_mismatch"):
        build_task_scope(adapted, semantic)


def test_no_typed_role_from_single_untyped_primary_or_assay():
    result = build_task_scope({"research_intent": {"primary_entities": ["Compound X"], "outcome_entities": ["IC50"]},
                               "search_concepts": ["MTT assay", "IC50"]})
    assert result["scientific_scope"] == {}
    assert set(result["unresolved_scientific_scope"]) == {"intervention", "biological_system", "endpoint"}


def test_distinct_typed_endpoints_not_collapsed_by_importance():
    adapted, semantic = intake()
    semantic["research_intent"]["outcome_entities"].append("apoptosis")
    result = build_task_scope(adapted, semantic)
    assert "endpoint" not in result["scientific_scope"]
    assert result["unresolved_scientific_scope"]["endpoint"]["typed_matching_labels"] == ["apoptosis", "cell viability"]


def test_distinct_interventions_not_silently_chosen():
    adapted, semantic = intake()
    semantic["research_intent"]["primary_entities"].append("Compound Y")
    semantic["search_concepts"].append({"text": "Compound Y", "concept_type": "compound", "importance": .1})
    result = build_task_scope(adapted, semantic)
    assert "intervention" not in result["scientific_scope"]


def test_similar_names_are_not_equated():
    adapted, semantic = intake()
    semantic["search_concepts"][1]["text"] = "Line ZZ cells"
    semantic["seed_triples"] = []
    assert "biological_system" not in build_task_scope(adapted, semantic)["scientific_scope"]


def test_converted_typed_seed_only_supported_without_original():
    adapted, semantic = intake()
    adapted.pop("semantic_intake")
    adapted["seed_triples"] = semantic["seed_triples"] + [{"subject": "Compound X", "subject_type": "compound",
                                                         "object": "cell viability", "object_type": "phenotype"}]
    result = build_task_scope(adapted)
    assert set(result["scientific_scope"]) == {"intervention", "biological_system", "endpoint"}


def test_scope_does_not_consume_b_annotations():
    adapted, semantic = intake()
    a = build_task_scope(adapted, semantic)
    # B is not an API argument, so it has no role in scope construction.
    metadata = {"title": "Compound X Line Z cell viability", "Gold": "FAIL", "blind_score": 0}
    b = metadata_priority(metadata, a)
    metadata.update(Gold="PASS", blind_score=100)
    c = metadata_priority(metadata, a)
    assert b == c
    assert not b["scientific_authorization"]


@pytest.mark.parametrize("title,classification,form,priority", [
    ("Compound X decreases Line Z cell viability", "direct", "named_target_form_unverified", 0),
    ("Compound X glycoside decreases Line Z cell viability", "conditional", "glycoside_or_derivative", 10),
    ("Compound X-3-O-glucoside decreases Line Z cell viability", "conditional", "glycoside_or_derivative", 10),
    ("Extract containing Compound X alters Line Z cell viability", "conditional", "mixture_or_extract", 10),
    ("Compound X combined with Drug Q changes Line Z cell viability", "conditional", "co_treatment", 10),
    ("Compound X induces apoptosis in Line Z", "conditional", "named_target_form_unverified", 10),
    ("Compound X inhibits proliferation of Line Z", "conditional", "named_target_form_unverified", 10),
    ("Compound X Line Z MTT IC50", "unknown", "named_target_form_unverified", 20),
    ("Compound Y Line Z cell viability", "background", "unknown", 30),
    ("HydroxyCompound X Line ZZ cell viability", "background", "unknown", 30),
])
def test_metadata_priority_retains_every_paper(title, classification, form, priority):
    result = metadata_priority({"title": title}, scope())
    assert (result["classification"], result["intervention_form"], result["priority"]) == (classification, form, priority)
    assert result["queue_action"] == "retain"
    assert not result["scientific_authorization"]
    assert not result["automatic_exclusion_authority"]


def test_missing_metadata_and_scope_stay_unknown():
    assert metadata_priority({}, scope())["classification"] == "unknown"
    assert metadata_priority({"title": "Compound X Line Z viability"}, {})["classification"] == "unknown"


def test_endpoint_categories_and_evidence_offsets_remain_separate():
    metadata = {"title": "Compound X in Line Z: cell viability, proliferation and apoptosis"}
    result = metadata_priority(metadata, scope())
    for name in ("viability", "proliferation", "apoptosis"):
        assert result["endpoint_mentions"][name]
        for match in result["endpoint_mentions"][name]:
            assert metadata[match["field"]][match["start"]:match["end"]] == match["text"]
    assert result["matches"]["endpoint"][0]["text"] == "cell viability"


def test_priorities_deterministic_with_no_mutation():
    metadata = {"title": "Compound X in Line Z cell viability"}
    frozen = scope()
    before = deepcopy((metadata, frozen))
    assert metadata_priority(metadata, frozen) == metadata_priority(metadata, frozen)
    assert (metadata, frozen) == before
