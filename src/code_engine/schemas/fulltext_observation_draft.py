"""Strict provider-owned draft contract for Fulltext L1 experimental observations."""
from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


DRAFT_SCHEMA_VERSION = "fulltext_l1_experimental_observation_draft_schema_v3_anchor_id_authoritative"


class DraftStrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class EvidenceAnchorReferenceDraft(DraftStrictModel):
    """Provider-owned anchor selection; source text is never provider-owned."""

    evidence_anchor_ids: list[str] = Field(min_length=1)
    span_type: Literal[
        "setup", "methods", "intervention", "comparison", "measurement",
        "observation", "interpretation", "other",
    ]
    model_selected_excerpt_raw: str | None = None


# Import compatibility only. The v3 JSON contract uses the explicit class name
# and contains no authoritative-looking ``text`` member.
EvidenceTextDraft = EvidenceAnchorReferenceDraft


class ExperimentDraft(DraftStrictModel):
    experiment_label_raw: str = Field(min_length=1)
    evidence_family_label_raw: str = Field(min_length=1)
    experimental_design_raw: str | None = None
    design_type_raw: str = Field(min_length=1)
    species_raw: str | None = None
    model_system_raw: str | None = None
    cell_line_or_type_raw: str | None = None
    tissue_raw: str | None = None
    disease_model_raw: str | None = None
    genotype_raw: str | None = None
    cohort_raw: str | None = None
    sample_raw: str | None = None
    comparison_arm_raw: str | None = None
    control_arm_raw: str | None = None


class InterventionDraft(DraftStrictModel):
    role_raw: str = Field(min_length=1)
    intervention_type_raw: str | None
    intervention_target_mention: str | None = None
    agent_or_drug_mention: str | None = None
    intervention_method_raw: str | None = None
    dose_raw: str | None = None
    duration_raw: str | None = None
    route_raw: str | None = None
    condition_raw: str | None = None
    evidence: EvidenceAnchorReferenceDraft | None = None


class MeasurementDraft(DraftStrictModel):
    measurement_dimension_raw: str = Field(min_length=1)
    measured_entity_mention: str | None = None
    outcome_mention: str | None = None
    assay_or_readout_raw: str | None = None
    endpoint_raw: str | None = None
    evidence: EvidenceAnchorReferenceDraft | None = None


class ObservationDraft(DraftStrictModel):
    observed_result: str = Field(min_length=1)
    lexical_direction_raw: str | None = None
    quantitative_result_raw: str | None = None
    statistical_support_raw: str | None = None
    uncertainty_raw: str | None = None
    comparison_raw: str | None = None
    negation: bool = False
    evidence: EvidenceAnchorReferenceDraft


class CandidateRelationDraft(DraftStrictModel):
    subject_mention: str | None = None
    object_mention: str | None = None
    relation_wording_raw: str | None = None
    lexical_direction_raw: str | None = None
    evidence_design_raw: str | None = None
    confidence_or_qualification_raw: str | None = None


class ExperimentalObservationDraft(DraftStrictModel):
    experiment: ExperimentDraft
    interventions: list[InterventionDraft]
    combination_mode_raw: str = Field(min_length=1)
    measurement: MeasurementDraft
    observation: ObservationDraft
    interpretation_raw: str | None = None
    interpretation_evidence: EvidenceAnchorReferenceDraft | None = None
    candidate_relation: CandidateRelationDraft
    statement_role: Literal[
        "current_study_experiment", "background", "review", "methods_only", "unknown",
    ]
    evidence_references: list[EvidenceAnchorReferenceDraft] = Field(min_length=1)
    extraction_warnings_raw: list[str] = Field(default_factory=list)


class FulltextL1DraftResponse(DraftStrictModel):
    schema_version: Literal[DRAFT_SCHEMA_VERSION]
    experimental_observations: list[ExperimentalObservationDraft]


def fulltext_l1_draft_prompt_examples() -> tuple[dict[str, Any], dict[str, Any]]:
    result_evidence = EvidenceAnchorReferenceDraft(
        evidence_anchor_ids=["example_block:S0001"],
        span_type="observation",
        model_selected_excerpt_raw="HIF1A knockdown decreased target-gene expression versus control.",
    )
    methods_evidence = EvidenceAnchorReferenceDraft(
        evidence_anchor_ids=["example_block:S0002"],
        span_type="methods",
        model_selected_excerpt_raw="HIF1A was depleted by RNA interference and expression was measured by RT-qPCR.",
    )
    row = ExperimentalObservationDraft(
        experiment=ExperimentDraft(
            experiment_label_raw="HIF1A knockdown experiment",
            evidence_family_label_raw="HIF1A perturbation",
            experimental_design_raw="Target knockdown compared with non-targeting control",
            design_type_raw="in_vitro",
            species_raw="Homo sapiens",
            model_system_raw="cultured cells",
            cell_line_or_type_raw="cultured cells",
            comparison_arm_raw="HIF1A knockdown",
            control_arm_raw="non-targeting control",
        ),
        interventions=[InterventionDraft(
            role_raw="primary",
            intervention_type_raw="knockdown",
            intervention_target_mention="HIF1A",
            intervention_method_raw="knockdown",
            evidence=methods_evidence.model_copy(update={"span_type": "intervention"}),
        )],
        combination_mode_raw="unknown",
        measurement=MeasurementDraft(
            measurement_dimension_raw="abundance_expression",
            measured_entity_mention="target gene",
            outcome_mention="target-gene expression",
            endpoint_raw="target-gene expression",
            evidence=methods_evidence.model_copy(update={"span_type": "measurement"}),
        ),
        observation=ObservationDraft(
            observed_result="decreased versus control",
            lexical_direction_raw="negative",
            comparison_raw="versus non-targeting control",
            evidence=result_evidence,
        ),
        candidate_relation=CandidateRelationDraft(
            subject_mention="HIF1A",
            object_mention="target-gene expression",
            relation_wording_raw="decreased",
            lexical_direction_raw="negative",
            evidence_design_raw="knockdown comparison",
        ),
        statement_role="current_study_experiment",
        evidence_references=[result_evidence, methods_evidence],
    )
    empty = FulltextL1DraftResponse(schema_version=DRAFT_SCHEMA_VERSION, experimental_observations=[])
    nonempty = FulltextL1DraftResponse(schema_version=DRAFT_SCHEMA_VERSION, experimental_observations=[row])
    return empty.model_dump(mode="json"), nonempty.model_dump(mode="json")


__all__ = [
    "DRAFT_SCHEMA_VERSION", "EvidenceAnchorReferenceDraft", "EvidenceTextDraft", "ExperimentDraft", "InterventionDraft",
    "MeasurementDraft", "ObservationDraft", "CandidateRelationDraft",
    "ExperimentalObservationDraft", "FulltextL1DraftResponse",
    "fulltext_l1_draft_prompt_examples",
]


LIVE_DRAFT_SCHEMA_VERSION = "fulltext_l1_experimental_observation_draft_schema_v4_relation_evidence"


class RelationEvidenceDraft(EvidenceAnchorReferenceDraft):
    """Evidence for an unapproved relation candidate, never causal authority."""
    span_type: Literal["setup", "methods", "intervention", "comparison", "measurement",
                       "observation", "interpretation", "other", "relation", "candidate_relation"]


class CandidateRelationDraftV4(CandidateRelationDraft):
    evidence: RelationEvidenceDraft | None = None
    evidence_references: list[RelationEvidenceDraft] | None = None
    evidence_anchor_ids: list[str] | None = Field(default=None, min_length=1)

    @model_validator(mode="after")
    def unambiguous_evidence_shape(self):
        if sum(value is not None for value in
               (self.evidence, self.evidence_references, self.evidence_anchor_ids)) > 1:
            raise ValueError("relation_evidence_representations_ambiguous")
        if self.evidence_references == []:
            raise ValueError("relation_evidence_references_empty")
        return self

    def anchor_references(self):
        if self.evidence is not None:
            return [self.evidence]
        if self.evidence_references is not None:
            return self.evidence_references
        if self.evidence_anchor_ids is not None:
            return [RelationEvidenceDraft(evidence_anchor_ids=self.evidence_anchor_ids,
                                           span_type="relation")]
        return []


class ExperimentalObservationDraftV4(ExperimentalObservationDraft):
    candidate_relation: CandidateRelationDraftV4


class FulltextL1DraftResponseV4(FulltextL1DraftResponse):
    schema_version: Literal[LIVE_DRAFT_SCHEMA_VERSION]
    experimental_observations: list[ExperimentalObservationDraftV4]


def live_draft_prompt_examples():
    empty, nonempty = fulltext_l1_draft_prompt_examples()
    for value in (empty, nonempty):
        value["schema_version"] = LIVE_DRAFT_SCHEMA_VERSION
    nonempty["experimental_observations"][0]["candidate_relation"]["evidence"] = {
        "evidence_anchor_ids": ["example_block:S0001"], "span_type": "relation",
        "model_selected_excerpt_raw": None,
    }
    return (FulltextL1DraftResponseV4.model_validate(empty).model_dump(mode="json"),
            FulltextL1DraftResponseV4.model_validate(nonempty).model_dump(mode="json"))


def live_draft_response_schema():
    """Same contract powers the prompt and parser; omit only schema annotations."""
    def compact(value):
        if isinstance(value, dict):
            return {key: compact(item) for key, item in value.items()
                    if key not in {"title", "description"}}
        if isinstance(value, list):
            return [compact(item) for item in value]
        return value
    return compact(FulltextL1DraftResponseV4.model_json_schema())
