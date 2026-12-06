"""Fulltext L1 v2 extraction without canonicalization or formal-science decisions."""
from __future__ import annotations

import hashlib
import json
import os
import re
from copy import deepcopy
from collections import Counter, defaultdict
from dataclasses import dataclass, asdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from code_engine.extraction.deepseek_client import (
    DeepSeekExtractionError, JSONExtractionResult, ThinkingMode,
    deepseek_thinking_mode_audit, validate_thinking_mode,
)
from code_engine.fulltext.fulltext_l1_extractor import (
    CHUNKER_VERSION, SECTION_WEIGHTS, _jsonl, _shared_cache_enabled_for_run,
    chunk_text, classify_section, select_sections,
)
from code_engine.schemas.fulltext_observation import (
    FulltextL1V2Response, FulltextL1V3Response, fulltext_l1_v2_prompt_examples,
    measurement_dimension_values,
)
from code_engine.schemas.fulltext_observation_draft import (
    DRAFT_SCHEMA_VERSION, FulltextL1DraftResponse, fulltext_l1_draft_prompt_examples,
    LIVE_DRAFT_SCHEMA_VERSION, FulltextL1DraftResponseV4, live_draft_prompt_examples, live_draft_response_schema,
)
from code_engine.fulltext.fulltext_l1_draft_hydration_v3 import (
    COMPLETENESS_POLICY_VERSION, HYDRATOR_VERSION, DraftHydrationV3Error,
    TrustedDraftContextV3, hydrate_draft_response_v3,
)
from code_engine.fulltext.experimental_semantics_registry import REGISTRY_VERSION
from code_engine.fulltext.evidence_anchors import EVIDENCE_ANCHOR_VERSION, EvidenceAnchor, generate_evidence_anchors
from code_engine.extraction_assets.adapters import raw_response_sink

V2_SCHEMA_VERSION = "fulltext_l1_experimental_observation_schema_v2"
SCHEMA_VERSION = "fulltext_l1_experimental_observation_schema_v3"
PROMPT_VERSION = "fulltext_experimental_observation_prompt_v8_results_anchor_contract"
LIVE_PROMPT_VERSION = "fulltext_experimental_observation_prompt_v9_relation_evidence_contract"
PARSER_VERSION = "fulltext_experimental_observation_draft_parser_v2_version_dispatch"
EXTRACTOR_VERSION = "fulltext_l1_extractor_v2"
DEFAULT_MAX_TOKENS = 32_768
MIN_MAX_TOKENS = 1_024
MAX_MAX_TOKENS = 131_072
DUPLICATE_RULE_VERSION = "fulltext_observation_duplicates_v1"
SPLIT_VERSION = "fulltext_block_split_v1"
MAX_SPLIT_DEPTH = 1
OVERSIZED_RAW_RESPONSE_CHARS = 180_000
DEFAULT_SAFE_INPUT_TOKENS = 6_000
DEFAULT_OBSERVATION_LIMIT = 40
MAX_CHILDREN_PER_PARENT = 48
MINIMUM_CHILD_INPUT_TOKENS = 80
TOKEN_ESTIMATOR_VERSION = "conservative_unicode_chars_v1"
CACHE_IDENTITY_VERSION = "fulltext_l1_v2_cache_identity_v6_results_anchor_contract"
LIVE_CACHE_IDENTITY_VERSION = "fulltext_l1_v2_cache_identity_v7_relation_evidence_contract"
DEFAULT_THINKING_MODE: ThinkingMode = "disabled"
PROMPT_RULES = (
    "Use only the supplied full-text block. External biological knowledge is forbidden.",
    "Seeds locate text only; never confirm them merely because they were supplied.",
    "Do not treat experimental group labels, samples, biopsies, or silenced cells as natural-state causal entities.",
    "Keep observed outcome separate from author interpretation and any derived causal interpretation.",
    "Bind every material fact using only evidence_anchor_ids from the supplied anchored block.",
    "An experimental observation represents an observed result.",
    "The observation/result evidence must reference at least one Results-compatible CURRENT_RESULTS anchor.",
    "Never use a LINKED_METHODS-only anchor as the sole evidence for observed_result, observation direction, result magnitude, result comparison, or final outcome.",
    "LINKED_METHODS anchors may only support experimental setup, intervention, treatment condition, dose, duration, measurement method, assay, or control/comparison design.",
    "A Methods statement does not prove an experimental result.",
    "Observation evidence and measurement/intervention evidence may use different anchors: bind the observed result to CURRENT_RESULTS and the method to LINKED_METHODS.",
    "Multiple endpoints from one experiment are separate observations sharing the same raw experiment and evidence-family labels.",
    "Split different experiments or comparisons even when they occur in one sentence or paragraph.",
    "Preserve every rescue, re-expression, secondary, and combination intervention as a separate structured item in interventions.",
    "Label background/review statements separately from experiments performed in the current paper.",
    "Never output canonical IDs, final entity acceptance, derived causal sign, final formal relation, strict-core eligibility, conflict, or hypothesis decisions.",
    "Species/model/method context may only bind from this experiment block; Methods context from another experiment must not be imported.",
    "Required Draft objects are experiment, interventions, measurement, observation, and candidate_relation; pipeline provenance is not a model responsibility.",
    "Extract only observations directly supported by this experiment block and never repeat an observation.",
    "Do not copy or rewrite source text as evidence identity; the pipeline resolves authoritative text, offsets, and hashes from anchor IDs.",
    "model_selected_excerpt_raw is optional audit context only and is never authoritative evidence.",
    "Do not repeat one anchor in unnecessary fields. Keep distinct endpoints separate without semantic duplication.",
    "If no qualifying observation exists, return a valid JSON object with an empty experimental_observations array.",
    "Every emitted experimental observation must contain a non-empty, explicitly supported observed_result.",
    "If the supplied block only describes methods, treatment conditions, assay setup, sample preparation, controls, or a planned measurement and does not state the measured result, do not emit an observation for that experiment.",
    "Never emit observed_result=null and never emit an observation merely to record a Methods-described experiment.",
    "Do not invent or infer a missing result.",
    "Every Draft field name must match the examples character-for-character; never abbreviate or alias a field name.",
    "Do not output paper IDs, document IDs, hashes, block IDs, offsets, observation IDs, experiment IDs, evidence-family IDs, canonical fields, formal relations, core/conflict fields, hypotheses, or Atlas fields.",
    "Preserve observed raw vocabulary in fields ending in _raw; do not guess a Formal controlled enum.",
    "Unknown information must use the null, empty-list, or raw unknown value shown as permitted by the Draft schema; never omit a required field.",
)

_BLOCK_RESPONSE_ERROR_KINDS = {"malformed_json", "schema_parse_failure", "empty_json_content", "output_truncated"}

_MEASUREMENT_ALIASES = {
    "protein_level": "abundance_expression", "protein_expression": "abundance_expression",
    "mrna_expression": "abundance_expression", "mrna_level": "abundance_expression",
    "gene_expression": "abundance_expression", "phosphorylation_level": "phosphorylation",
    "phospho_status": "phosphorylation", "phosphorylated": "phosphorylation",
    "activation_level": "activation_activity", "pathway_activation": "activation_activity",
    "cell_survival": "viability", "proliferative_capacity": "proliferation",
}


def _cause_chain(exc: BaseException) -> list[BaseException]:
    chain: list[BaseException] = []
    current: BaseException | None = exc
    while current is not None and current not in chain:
        chain.append(current)
        current = getattr(current, "cause", None) or current.__cause__
    return chain


def _deepseek_block_error_kind(exc: DeepSeekExtractionError) -> str | None:
    """Return only safely recoverable, response-local classifications."""
    explicit = str(getattr(exc, "error_kind", "") or "")
    if explicit in _BLOCK_RESPONSE_ERROR_KINDS:
        return explicit
    if explicit not in {"", "unknown"}:
        return None
    chain = _cause_chain(exc)
    if any(isinstance(item, json.JSONDecodeError) for item in chain):
        return "malformed_json"
    for item in chain:
        error_type = str(getattr(item, "error_type", "") or "")
        if error_type == "json_parse_failed":
            return "malformed_json"
        if error_type in {"response_not_object", "schema_parse_failed", "schema_validation_failed"}:
            return "schema_parse_failure"
    # Compatibility for older serialized/wrapped DeepSeek failures. Keep this
    # deliberately narrow; auth/configuration wording never qualifies.
    message = str(exc)
    if re.search(r"Unterminated string starting at:|Expecting (?:value|property name|',' delimiter)|JSONDecodeError|unexpected (?:end of (?:JSON|input)|EOF)", message, re.IGNORECASE):
        return "malformed_json"
    return None


def _json_position(exc: BaseException) -> dict[str, int | None]:
    for item in _cause_chain(exc):
        if isinstance(item, json.JSONDecodeError):
            return {"json_line": item.lineno, "json_column": item.colno, "json_character_position": item.pos}
    match = re.search(r"line\s+(\d+)\s+column\s+(\d+)\s+\(char\s+(\d+)\)", str(exc), re.IGNORECASE)
    return {"json_line": int(match.group(1)), "json_column": int(match.group(2)), "json_character_position": int(match.group(3))} if match else {"json_line": None, "json_column": None, "json_character_position": None}


def _response_text(value: Any) -> str:
    return value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, default=str)


def _usage_value(usage: dict[str, Any], *keys: str) -> Any:
    return next((usage[key] for key in keys if usage.get(key) is not None), None)


def _cached_tokens(usage: dict[str, Any]) -> Any:
    return _usage_value(usage, "cached_tokens", "prompt_cache_hit_tokens") or (usage.get("prompt_tokens_details") or {}).get("cached_tokens")


def _reasoning_tokens(usage: dict[str, Any]) -> int | str:
    value = _usage_value(usage, "reasoning_tokens")
    if value is None:
        value = (usage.get("completion_tokens_details") or {}).get("reasoning_tokens")
    return int(value) if value is not None else "unavailable"


def _redact(value: Any) -> str:
    text = _response_text(value)
    text = re.sub(r"(?i)(authorization\s*[:=]\s*bearer\s+)[^\s\"']+", r"\1[REDACTED]", text)
    text = re.sub(r"(?i)((?:api[_-]?key|token|secret)\s*[:=]\s*[\"']?)[^\s,\"'}]+", r"\1[REDACTED]", text)
    text = re.sub(r"\bsk-[A-Za-z0-9_-]{8,}\b", "[REDACTED]", text)
    return text


def _hash(value: Any) -> str:
    payload = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(payload.encode()).hexdigest()


def prompt_hash() -> str:
    empty_example, nonempty_example = fulltext_l1_draft_prompt_examples()
    return _hash({"version": PROMPT_VERSION, "draft_schema": DRAFT_SCHEMA_VERSION,
                  "response_json_schema": FulltextL1DraftResponse.model_json_schema(),
                  "empty_example": empty_example, "nonempty_example": nonempty_example,
                  "raw_vocabulary_policy": "preserve_raw_then_deterministically_normalize_v1", "rules": PROMPT_RULES,
                  "context_binding_order": "evidence_span>experiment_result_block>figure_or_table>linked_methods>subsection>paper_metadata>abstract_prior"})


def schema_hash() -> str:
    return _hash(FulltextL1DraftResponse.model_json_schema())


def formal_schema_hash() -> str:
    return _hash(FulltextL1V3Response.model_json_schema())


def _prompt_source_role(anchor: EvidenceAnchor, block_text: str) -> str:
    """Expose the existing source role to the model without changing anchor identity."""
    line_start = block_text.rfind("\n", 0, anchor.char_start) + 1
    prefix = block_text[line_start:anchor.char_start]
    if prefix.startswith("CURRENT_RESULTS:"):
        return "CURRENT_RESULTS (Results-compatible)"
    if prefix.startswith("LINKED_METHODS:"):
        return "LINKED_METHODS (Methods-only)"
    if prefix.startswith("PRECEDING_SETUP:"):
        return "PRECEDING_SETUP"
    current = re.match(r"CURRENT_([A-Z_]+):", prefix)
    return f"CURRENT_{current.group(1)}" if current else anchor.source_role.upper()


def _render_prompt_anchored_block(anchors: list[EvidenceAnchor], block_text: str) -> str:
    return "\n".join(
        f"[{item.anchor_id}] [SOURCE_ROLE={_prompt_source_role(item, block_text)}] {item.text}"
        for item in anchors
    )


def build_prompt(candidate: dict[str, Any], block: dict[str, Any]) -> str:
    """Strict provider Draft extraction prompt v8 with result-role-aware anchors."""
    seed = {
        "case_id": candidate.get("case_id"),
        "subject_seed": candidate.get("subject"),
        "object_seed": candidate.get("object"),
        "abstract_prior_references": candidate.get("abstract_observation_ids", []),
    }
    rules = "\n".join(f"{index}. {rule}" for index, rule in enumerate(PROMPT_RULES, 1))
    empty_example, nonempty_example = fulltext_l1_draft_prompt_examples()
    empty_json = json.dumps(empty_example, ensure_ascii=False, separators=(",", ":"))
    nonempty_json = json.dumps(nonempty_example, ensure_ascii=False, separators=(",", ":"))
    metadata = block.get("paper_metadata") or {}
    source_document_id = str(metadata.get("pmcid") or metadata.get("pmid") or "current_document")
    section_value = block.get("section") or {}
    section = section_value.get("section_title") if isinstance(section_value, dict) else None
    block_text = str(block["text"])
    anchors = generate_evidence_anchors(block_id=str(block.get("block_id") or "current_block"),
                                        source_document_id=source_document_id,
                                        block_text=block_text, section=section)
    anchored_text = _render_prompt_anchored_block(anchors, block_text)
    return f"""Extract experimental observations from the supplied full-text block.
Return exactly one JSON object and nothing else. Do not use Markdown code fences or add text before or after the JSON object.
Valid empty JSON output example: {empty_json}
Valid complete non-empty Draft JSON output example: {nonempty_json}
In the non-empty schema-valid example, example_block:S0001 is a CURRENT_RESULTS anchor supporting
observed_result and observation evidence. example_block:S0002 is a LINKED_METHODS anchor supporting
the intervention and measurement only. These purposes deliberately use different anchors.
Methods-only negative example (do not emit an observation; return the valid empty JSON):
Cells were treated with inhibitor X for 24 hours. Expression was normalized to GAPDH.
Protein levels were measured by western blot.
Those sentences state treatment and measurement methods but no measured result.
Use the exact, unabbreviated Draft field names in these examples. Do not add aliases or omit required fields.
Fields ending in _raw preserve the wording/category supported by the block. The pipeline will normalize them later.
Pipeline metadata and deterministic identities are deliberately absent from this Draft contract; do not generate them.
Use evidence_anchor_ids from the anchored block as the sole evidence identity. Never invent an anchor ID.
Do not return source text, offsets, or hashes as authoritative fields. model_selected_excerpt_raw may be null;
when present it is a non-authoritative audit note and cannot change the registry evidence.
Rules:
{rules}
FINAL SELF-CHECK BEFORE OUTPUT — for every candidate observation:
1. observed_result is a non-empty string.
2. observation evidence includes a Results-compatible CURRENT_RESULTS anchor.
3. no observation/result claim relies only on LINKED_METHODS anchors.
4. if any condition is not met, remove the entire candidate observation before emitting JSON.
This is a pre-output selection rule, never a request to edit or repair provider output after generation.
TARGET_PRIOR (non-authoritative): {json.dumps(seed, ensure_ascii=False)}
CONTEXT_BINDING_ORDER: evidence_span > experiment_result_block > figure_or_table > linked_methods > subsection > paper_metadata > abstract_prior
FULLTEXT_BLOCK:
{anchored_text}"""


def live_schema_hash():
    return _hash(live_draft_response_schema())


LIVE_SCOPE_CONTRACT_V1 = "literal-experiment-scope-v1"
LIVE_SCOPE_CONTRACT_V2 = "literal-experiment-scope-v2"
LIVE_SCOPE_CONTRACTS = (LIVE_SCOPE_CONTRACT_V1, LIVE_SCOPE_CONTRACT_V2)


def validate_live_scope_contract(value):
    if not isinstance(value, str) or value not in LIVE_SCOPE_CONTRACTS:
        raise ValueError("unknown_live_experiment_scope_contract")
    return value


def build_live_draft_prompt(candidate, block, *, scope_contract=LIVE_SCOPE_CONTRACT_V1):
    """Render a future request under an explicit, frozen scope contract.

    V1 is byte-identical to the already dispatched V4 prompt, allowing exact raw
    reuse on resume. V2 adds scope/exposure instructions for explicitly selected
    future requests. It neither rewrites retained raw responses nor grants fact,
    causal or publication authority. Changing this selector does not authorize
    a third attempt or reset any logical/source request attempt allowance.
    The caller must preserve its frozen selector and existing financial guards.
    """
    validate_live_scope_contract(scope_contract)
    text = build_prompt(candidate, block).replace(DRAFT_SCHEMA_VERSION, LIVE_DRAFT_SCHEMA_VERSION)
    contract = ("OUTPUT_JSON_SCHEMA:\n" + json.dumps(live_draft_response_schema(), ensure_ascii=False, separators=(",", ":"))
                + "\nCandidate relation evidence is optional candidate material. Prefer candidate_relation.evidence; "
                  "evidence_references or direct evidence_anchor_ids are explicit alternative representations, "
                  "never combine representations. These references grant no causal or scientific authority. "
                  "Keep agent_or_drug_mention, intervention_target_mention, control_arm_raw, outcome_mention, "
                  "and assay_or_readout_raw as literal source names, never expanded or inferred prose. "
                  "Bind each intervention and measurement to its own evidence anchors. "
                  "Bind controls and comparison roles to explicit experimental evidence; use null when unsupported.\nRules:")
    if scope_contract == LIVE_SCOPE_CONTRACT_V2:
        scope_rules = (
            "EXPERIMENT_SCOPE_AND_EXPOSURE_CONTRACT literal-experiment-scope-v2\n"
            "Use only explicit source bindings for the current study. A statement about a cited or prior study "
            "does not become a current-study experiment because it appears in a Results section. Keep statement_role "
            "current_study_experiment, background, review, methods_only or unknown as supported; do not invent a result.\n"
            "One observation belongs to one explicitly identifiable experimental comparison and measured endpoint. "
            "Keep cell lines, culture systems, experiment labels and figure/table panels separate. "
            "A caption naming two cell lines does not assign every panel to both lines. A Methods paragraph "
            "describing several systems does not assign its conditions to each Results claim. "
            "Do not copy a cell line, treatment, dose, duration, comparator, assay or result from another panel, "
            "experimental arm, study or endpoint. If a source statement reports an aggregate across systems, "
            "retain its actual aggregate scope; do not create system-specific results. If the binding is unresolved, "
            "keep the affected raw field null and explain the missing binding in extraction_warnings_raw.\n"
            "Keep the complete tested arm and reference arm, including explicitly reported shared co-treatments, "
            "vehicles, carriers, transfection agents, lipoplex conditions and other components. A drug observed "
            "only in a co-treatment or transfection setting is not a monotherapy observation. Preserve each "
            "reported intervention component with its own source evidence. Shared context is not permission "
            "to attribute the combination response to one component or infer an untested single-agent effect. "
            "agent_or_drug_mention must be the literal source name explicitly assigned to that arm. "
            "Do not expand a compound class, abbreviation or research-question seed into an unnamed drug; "
            "retain the reported class/abbreviation or null when no name is given. Keep interpretation separate.\n"
            "For each intervention, duration_raw means its explicitly supported exposure interval in that arm. "
            "Cell seeding time, pre-culture duration, cell age, time before treatment, post-treatment recovery, "
            "washout and assay/readout collection time are different temporal roles. Do not copy any of them "
            "into duration_raw unless the source explicitly states that it is also the intervention exposure. "
            "A measurement taken a stated time after seeding does not establish drug exposure duration. "
            "If the source names an exposure time without connecting it to this intervention, cell line and panel, "
            "set duration_raw=null. Preserve other reported timing as separately supported raw setup context "
            "or extraction_warnings_raw; never synthesize a treatment duration by subtracting timestamps.\n"
            "Bind observed_result and direction to the result anchor for that exact arm, panel, system and endpoint. "
            "Bind intervention components, drug dose and exposure duration to their own matching evidence; "
            "explicit figure/panel or experimental identifiers must support Methods-to-Results associations. "
            "Cell viability, proliferation, marker staining and apoptosis are different endpoints. "
            "An assay name or another endpoint is not a reported viability result. Absence of significance, "
            "zero effect and unknown direction remain distinct.\n"
        )
        # Fictional complete schema example, unrelated to the user's materials.
        # Raw labels, quantities and timing roles are contained in these example
        # spans only. Its invented anchors must never be used for actual input.
        example_spans = [
            {"anchor_id": "scope_example:S0001", "source_role": "CURRENT_RESULTS",
             "text": "In this study's in vitro experiment in panel A, Line-U cell viability decreased after drug treatment with Compound R at 13 nM for 7 h versus vehicle."},
            {"anchor_id": "scope_example:S0002", "source_role": "LINKED_METHODS",
             "text": "For panel A, Line-U cells were seeded 11 h before drug treatment. Both arms received co-treatment with lipoplex. The viability readout was collected 3 h after treatment ended."},
            {"anchor_id": "scope_example:S0003", "source_role": "CURRENT_RESULTS",
             "text": "In this study's panel B, Compound R increased marker staining in Line-V cells; drug exposure time was not reported."},
        ]
        def evidence(anchor, purpose):
            return {"evidence_anchor_ids": [anchor], "span_type": purpose,
                    "model_selected_excerpt_raw": None}
        first = {
            "experiment": {"experiment_label_raw": "panel A", "evidence_family_label_raw": "panel A",
                           "design_type_raw": "in vitro", "model_system_raw": "Line-U",
                           "cell_line_or_type_raw": "Line-U", "comparison_arm_raw": "Compound R",
                           "control_arm_raw": "vehicle"},
            "interventions": [
                {"role_raw": "primary", "intervention_type_raw": "drug treatment", "agent_or_drug_mention": "Compound R",
                 "dose_raw": "13 nM", "duration_raw": "7 h", "evidence": evidence("scope_example:S0001", "intervention")},
                {"role_raw": "secondary", "intervention_type_raw": "co-treatment", "agent_or_drug_mention": "lipoplex",
                 "dose_raw": None, "duration_raw": None, "evidence": evidence("scope_example:S0002", "intervention")},
            ],
            "combination_mode_raw": "co-treatment",
            "measurement": {"measurement_dimension_raw": "viability", "outcome_mention": "cell viability",
                            "assay_or_readout_raw": "viability readout", "endpoint_raw": "cell viability",
                            "evidence": {"evidence_anchor_ids": ["scope_example:S0001", "scope_example:S0002"],
                                         "span_type": "measurement", "model_selected_excerpt_raw": None}},
            "observation": {"observed_result": "Line-U cell viability decreased after drug treatment with Compound R at 13 nM for 7 h versus vehicle",
                            "comparison_raw": "versus vehicle", "lexical_direction_raw": "decreased",
                            "evidence": evidence("scope_example:S0001", "observation")},
            "candidate_relation": {"subject_mention": "Compound R", "object_mention": "cell viability",
                                   "relation_wording_raw": "decreased", "lexical_direction_raw": "decreased",
                                   "evidence_design_raw": "drug treatment"},
            "statement_role": "current_study_experiment",
            "evidence_references": [evidence("scope_example:S0001", "observation"), evidence("scope_example:S0002", "methods")],
            "extraction_warnings_raw": ["11 h is pre-treatment seeding context; 3 h is post-treatment readout timing. Neither is drug exposure.",
                                        "Both tested and reference arms have lipoplex co-treatment; this is not a monotherapy result."],
        }
        second = {
            "experiment": {"experiment_label_raw": "panel B", "evidence_family_label_raw": "panel B",
                           "design_type_raw": "unknown", "model_system_raw": "Line-V", "cell_line_or_type_raw": "Line-V",
                           "comparison_arm_raw": "Compound R", "control_arm_raw": None},
            "interventions": [{"role_raw": "primary", "intervention_type_raw": None, "agent_or_drug_mention": "Compound R",
                               "dose_raw": None, "duration_raw": None, "evidence": evidence("scope_example:S0003", "intervention")}],
            "combination_mode_raw": "unknown",
            "measurement": {"measurement_dimension_raw": "marker staining", "outcome_mention": "marker staining",
                            "endpoint_raw": "marker staining", "assay_or_readout_raw": None,
                            "evidence": evidence("scope_example:S0003", "measurement")},
            "observation": {"observed_result": "Compound R increased marker staining in Line-V cells",
                            "comparison_raw": None, "lexical_direction_raw": "increased",
                            "evidence": evidence("scope_example:S0003", "observation")},
            "candidate_relation": {"subject_mention": "Compound R", "object_mention": "marker staining",
                                   "relation_wording_raw": "increased", "lexical_direction_raw": "increased"},
            "statement_role": "current_study_experiment",
            "evidence_references": [evidence("scope_example:S0003", "observation")],
            "extraction_warnings_raw": ["Panel B has no bound exposure duration, dose or control. Do not import panel A's timing, control, lipoplex condition or cell-viability endpoint."],
        }
        example = FulltextL1DraftResponseV4.model_validate({
            "schema_version": LIVE_DRAFT_SCHEMA_VERSION, "experimental_observations": [first, second],
        }).model_dump(mode="json")
        contract = contract.removesuffix("Rules:") + scope_rules + (
            "FICTIONAL_SCOPE_EXAMPLE_SOURCE_JSON:\n"
            + json.dumps(example_spans, ensure_ascii=False, separators=(",", ":"))
            + "\nFICTIONAL_SCOPE_EXAMPLE_OUTPUT_JSON:\n"
            + json.dumps(example, ensure_ascii=False, separators=(",", ":"))
            + "\nThis fictional example illustrates field binding only. Do not extract these invented observations or "
              "use scope_example anchors in the actual response. Only the supplied FULLTEXT_BLOCK is evidence.\nRules:"
        )
    return text.replace("Rules:", contract, 1)


def resolve_max_tokens(value: int | str | None = None) -> int:
    """Resolve explicit Fulltext L1 output budget with fail-fast bounds."""
    raw = value if value is not None else os.getenv("FULLTEXT_L1_V2_MAX_TOKENS", DEFAULT_MAX_TOKENS)
    try:
        parsed = int(raw)
    except (TypeError, ValueError) as exc:
        raise ValueError("fulltext_l1_v2 max_tokens must be an integer") from exc
    if not MIN_MAX_TOKENS <= parsed <= MAX_MAX_TOKENS:
        raise ValueError(f"fulltext_l1_v2 max_tokens must be between {MIN_MAX_TOKENS} and {MAX_MAX_TOKENS}")
    return parsed


@dataclass(frozen=True)
class FulltextTokenBudget:
    max_tokens: int = DEFAULT_MAX_TOKENS
    model_context_limit: int = 131_072
    model_maximum_output: int = 384_000
    safe_input_tokens: int = DEFAULT_SAFE_INPUT_TOKENS
    safety_margin: int = 4_096
    observation_limit: int = DEFAULT_OBSERVATION_LIMIT
    max_split_depth: int = MAX_SPLIT_DEPTH
    minimum_child_input_tokens: int = MINIMUM_CHILD_INPUT_TOKENS
    maximum_children_per_parent: int = MAX_CHILDREN_PER_PARENT
    maximum_recovery_calls_per_parent: int = MAX_CHILDREN_PER_PARENT


def estimate_tokens(text: str) -> int:
    """Conservative tokenizer estimate; it is always labelled as an estimate."""
    # CJK characters tend toward one token each; Latin prose is conservatively
    # estimated at one token per three characters.
    cjk = len(re.findall(r"[\u3400-\u9fff]", text))
    return cjk + (max(0, len(text) - cjk) + 2) // 3


def token_budget_preflight(candidate: dict[str, Any], block: dict[str, Any],
                           budget: FulltextTokenBudget) -> dict[str, Any]:
    prompt = build_prompt(candidate, block)
    text = str(block.get("text") or "")
    # A DOTALL Methods match used to consume every later CURRENT_RESULTS line.
    # Track framing boundaries explicitly, retaining multiline source content.
    regions = {"setup": [], "methods": [], "body": []}
    region = "body"
    for line in text.splitlines(keepends=True):
        if line.startswith("PRECEDING_SETUP:"):
            region = "setup"
        elif line.startswith("LINKED_METHODS:"):
            region = "methods"
        elif re.match(r"^CURRENT_[A-Z_]+:", line):
            region = "body"
        regions[region].append(line)
    setup = "".join(regions["setup"])
    methods = "".join(regions["methods"])
    block_body = "".join(regions["body"])
    fixed_prompt = prompt.replace(text, "")
    system_tokens = estimate_tokens(fixed_prompt)
    body_tokens = estimate_tokens(block_body)
    setup_tokens = estimate_tokens(setup)
    methods_tokens = estimate_tokens(methods)
    input_estimate = system_tokens + body_tokens + setup_tokens + methods_tokens
    figure_hints = sorted(set(re.findall(r"(?i)\b(?:fig(?:ure)?|table)\s*[A-Z]?\d+[A-Za-z]?", block_body)))
    estimated_observations = max(1, len(figure_hints), len(re.findall(r"[↑↓]|(?i:\b(?:increased|decreased|reduced|induced|inhibited|promoted|suppressed)\b)", block_body)))
    reasons = []
    if input_estimate > budget.safe_input_tokens:
        reasons.append("safe_input_budget_exceeded")
    if len(figure_hints) > 1:
        reasons.append("multiple_figure_or_experiment_units")
    if estimated_observations > budget.observation_limit:
        reasons.append("estimated_observation_limit_exceeded")
    total = input_estimate + budget.max_tokens + budget.safety_margin
    decision = "split_before_provider_call" if reasons else "execute_as_is"
    if budget.max_tokens > budget.model_maximum_output or total > budget.model_context_limit:
        decision = "reject_invalid_configuration"
        reasons.append("model_budget_exceeded")
    return {
        "block_id": block.get("block_id"), "input_token_estimate": input_estimate,
        "system_prompt_token_estimate": input_estimate, "user_prompt_token_estimate": 0,
        "block_body_token_estimate": body_tokens, "setup_context_token_estimate": setup_tokens,
        "linked_methods_token_estimate": methods_tokens,
        "json_schema_instruction_token_estimate": estimate_tokens(fixed_prompt),
        "requested_output_token_budget": budget.max_tokens, "total_context_budget": total,
        "model_context_limit": budget.model_context_limit,
        "model_maximum_output_limit": budget.model_maximum_output,
        "safety_margin": budget.safety_margin, "preflight_decision": decision,
        "preflight_reasons": reasons, "estimated_observation_count": estimated_observations,
        "figure_experiment_hints": figure_hints, "token_estimator": TOKEN_ESTIMATOR_VERSION,
        "values_are_estimates": True,
    }


def deterministic_child_blocks(parent: dict[str, Any], *, reason: str,
                               budget: FulltextTokenBudget) -> list[dict[str, Any]]:
    """Partition on figure/paragraph/sentence boundaries, never string midpoints."""
    text = str(parent.get("text") or "")
    setup_lines = [x for x in text.splitlines() if x.startswith("PRECEDING_SETUP:")]
    method_lines = [x for x in text.splitlines() if x.startswith("LINKED_METHODS:")]
    body_lines = [x for x in text.splitlines() if not x.startswith(("PRECEDING_SETUP:", "LINKED_METHODS:"))]
    body = "\n".join(body_lines)
    boundary = r"\n\s*\n+|(?=(?i:\b(?:Fig(?:ure)?|Table)\s*[A-Z]?\d+[A-Za-z]?\b|\bexperiment\s*\d+\b|\b(?:human|murine|mice|mouse|rat|patient)\b))"
    units = [x.strip() for x in re.split(boundary, body) if x.strip()]
    if len(units) == 1 and estimate_tokens(units[0]) > budget.safe_input_tokens:
        units = [x.strip() for x in re.split(r"(?<=[.!?])\s+(?=[A-Z0-9])", units[0]) if x.strip()]
    groups: list[list[str]] = []
    current: list[str] = []
    for unit in units:
        hard_boundary = bool(re.match(r"(?i)^(?:Fig(?:ure)?|Table)\s*[A-Z]?\d+|experiment\s*\d+|human\b|murine\b|mice\b|mouse\b|rat\b|patient\b", unit))
        if hard_boundary and current:
            groups.append(current); current = []
        proposed = " ".join([*current, unit])
        if current and estimate_tokens(proposed) > max(budget.minimum_child_input_tokens, budget.safe_input_tokens // 2):
            groups.append(current); current = []
        current.append(unit)
    if current:
        groups.append(current)
    if len(groups) > budget.maximum_children_per_parent:
        return []
    if len(groups) < 2 and len(units) > 1:
        midpoint = max(1, len(units) // 2)
        groups = [units[:midpoint], units[midpoint:]]
    children = []
    for index, group in enumerate(groups):
        child_text = "\n".join([*setup_lines, " ".join(group), *method_lines])
        child_id = f"{parent['block_id']}__split_{SPLIT_VERSION}_{index:02d}"
        child = deepcopy(parent)
        child.update({
            "block_id": child_id, "parent_block_id": parent["block_id"],
            "child_block_id": child_id, "split_index": index, "split_count": len(groups),
            "split_reason": reason, "split_strategy": "figure_paragraph_sentence_budget",
            "split_strategy_version": SPLIT_VERSION, "split_depth": int(parent.get("split_depth", 0)) + 1,
            "inherited_setup_blocks": setup_lines, "inherited_methods_blocks": method_lines,
            "source_span_ranges": [],
            "species_experiment_boundary_hints": sorted(set(re.findall(r"(?i)\b(?:human|mouse|mice|murine|rat|patient|experiment\s*\d+)\b", " ".join(group)))),
            "text": child_text, "chunk_hash": _hash({"parent": parent["chunk_hash"], "version": SPLIT_VERSION, "index": index, "text": child_text}),
        })
        children.append(child)
    return children


def _alias_key(value: Any) -> str:
    return re.sub(r"[^a-z0-9]+", "_", str(value or "").casefold()).strip("_")


def _normalize_measurements(payload: dict[str, Any], audit: list[dict[str, Any]]) -> dict[str, Any]:
    normalized = deepcopy(payload)
    rows = normalized.get("experimental_observations")
    if not isinstance(rows, list):
        return normalized
    allowed = set(measurement_dimension_values())
    for index, row in enumerate(rows):
        if not isinstance(row, dict) or not isinstance(row.get("measurement"), dict):
            continue
        raw = row["measurement"].get("measurement_dimension")
        if raw in allowed:
            continue
        key = _alias_key(raw)
        canonical = _MEASUREMENT_ALIASES.get(key)
        entry = {
            "observation_id": row.get("observation_id"), "observation_index": index,
            "measurement_dimension_raw": raw, "measurement_dimension_normalized": canonical,
            "status": "canonicalized" if canonical else "rejected",
            "mapping_rule": f"measurement_dimension_aliases_v1:{key}" if canonical else None,
            "reason": "whitelisted_alias" if canonical else "measurement_dimension_alias_not_whitelisted",
        }
        audit.append(entry)
        if canonical:
            row["measurement"]["measurement_dimension"] = canonical
    return normalized


def split_transport_metadata(response: Any) -> tuple[Any, dict[str, Any]]:
    """Precisely remove only the two historical transport keys."""
    if isinstance(response, JSONExtractionResult):
        return response.payload, {
            "raw_response": response.raw_response, "warnings": response.warnings,
            "finish_reason": response.finish_reason, "usage": response.usage,
            "attempt_count": response.attempt_count, **response.provider_metadata,
        }
    if not isinstance(response, dict):
        return response, {}
    payload = dict(response)
    warnings = payload.pop("__json_warnings", [])
    raw = payload.pop("__json_raw_response", None)
    return payload, {"warnings": warnings if isinstance(warnings, list) else [str(warnings)], "raw_response": raw}


def parse_response(response: Any, *, normalization_audit: list[dict[str, Any]] | None = None) -> list[dict[str, Any]]:
    """Legacy Formal parser retained only for historical migration tooling."""
    response, _ = split_transport_metadata(response)
    if isinstance(response, str):
        response = json.loads(response)
    audit = normalization_audit if normalization_audit is not None else []
    normalized = _normalize_measurements(response, audit) if isinstance(response, dict) else response
    validated = FulltextL1V2Response.model_validate(normalized)
    return [row.model_dump(mode="json") for row in validated.experimental_observations]


def parse_draft_response(response: Any) -> FulltextL1DraftResponse:
    response, _ = split_transport_metadata(response)
    if isinstance(response, str):
        response = json.loads(response)
    model = FulltextL1DraftResponseV4 if isinstance(response, dict) and response.get("schema_version") == LIVE_DRAFT_SCHEMA_VERSION else FulltextL1DraftResponse
    return model.model_validate(response)


def validate_live_draft_request(request_body, *, expected_prompt):
    """Actual provider body preflight; run before budget reservation.

    Routed prompts may append bounded retrieval guidance; the complete canonical
    schema must remain present and the exact compiled prompt is bound by caller.
    """
    schema = json.dumps(live_draft_response_schema(), ensure_ascii=False, separators=(",", ":"))
    if not isinstance(expected_prompt, str) or "OUTPUT_JSON_SCHEMA:\n" + schema not in expected_prompt:
        raise ValueError("V3_live_output_contract_missing_or_drifted")
    messages = request_body.get("messages")
    if messages != [{"role": "system", "content": expected_prompt}] or request_body.get("response_format") != {"type": "json_object"}:
        raise ValueError("V3_actual_request_contract_mismatch")
    return {"draft_schema_version": LIVE_DRAFT_SCHEMA_VERSION, "schema_sha256": live_schema_hash(),
            "prompt_sha256": _hash(expected_prompt), "request_sha256": _hash(request_body)}


def hydrate_provider_draft(response: Any, *, run_id: str, paper: dict[str, Any], block: dict[str, Any],
                           source_hash: str, source_artifact: str) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    draft = parse_draft_response(response)
    section_value = block.get("section") or {}
    section = section_value.get("section_title") if isinstance(section_value, dict) else str(section_value or "") or None
    context = TrustedDraftContextV3(
        run_id=run_id, block_id=str(block["block_id"]),
        parent_block_id=block.get("parent_block_id") or block.get("block_id"),
        child_block_id=block.get("child_block_id"), block_text=str(block["text"]),
        source_block_hash=str(block.get("chunk_hash") or _hash(block["text"])),
        source_document_id=str(paper.get("pmcid") or paper.get("pmid") or paper.get("paper_id")),
        paper_id=str(paper.get("paper_id") or paper.get("pmid") or paper.get("pmcid")),
        pmid=str(paper.get("pmid")) if paper.get("pmid") is not None else None,
        pmcid=str(paper.get("pmcid")) if paper.get("pmcid") is not None else None,
        fulltext_source_hash=source_hash, source_artifact=source_artifact, section=section,
    )
    hydrated = hydrate_draft_response_v3(draft, context)
    if hydrated.rejected:
        reasons = ",".join(f"{x['observation_index']}:{x['status']}" for x in hydrated.rejected)
        error = DraftHydrationV3Error("draft_hydration_incomplete", reasons)
        error.hydration_audit = [*hydrated.audit, *hydrated.rejected]
        raise error
    return list(hydrated.formal_response["experimental_observations"]), hydrated.audit


def cache_key(*, source_fulltext_hash: str, chunk_hash: str, provider: str, model: str,
              config_hash: str, candidate_prior_hash: str,
              thinking_mode: ThinkingMode = DEFAULT_THINKING_MODE,
              max_tokens: int = DEFAULT_MAX_TOKENS) -> str:
    mode = validate_thinking_mode(thinking_mode)
    return _hash({
        "cache_identity_version": CACHE_IDENTITY_VERSION,
        "source_fulltext_hash": source_fulltext_hash, "chunk_hash": chunk_hash,
        "prompt_hash": prompt_hash(), "draft_schema_version": DRAFT_SCHEMA_VERSION,
        "draft_schema_hash": schema_hash(), "hydrator_version": HYDRATOR_VERSION,
        "semantics_registry_version": REGISTRY_VERSION,
        "evidence_anchor_version": EVIDENCE_ANCHOR_VERSION,
        "completeness_policy_version": COMPLETENESS_POLICY_VERSION,
        "formal_schema_version": SCHEMA_VERSION, "formal_schema_hash": formal_schema_hash(),
        "extractor_version": EXTRACTOR_VERSION, "parser_version": PARSER_VERSION,
        "chunker_version": CHUNKER_VERSION, "relevant_config_hash": config_hash,
        "provider": provider, "model": model, "candidate_prior_hash": candidate_prior_hash,
        "thinking_mode": mode, "max_tokens": int(max_tokens),
    })


def build_experiment_blocks(article: dict[str, Any], paper: dict[str, Any], *, max_sections: int,
                            max_chars: int, max_chunks: int) -> list[dict[str, Any]]:
    sections = select_sections(article, max_sections=max_sections)
    all_sections = list(article.get("sections") or [])
    methods = [s for s in all_sections if "method" in str(s.get("section_title") or "").casefold()]
    blocks: list[dict[str, Any]] = []
    for section in sections:
        index = int(section.get("section_index") or 0)
        previous = all_sections[index - 1] if index > 0 else {}
        setup = str(previous.get("text") or "")[-1200:] if "result" in str(section.get("section_title") or "").casefold() else ""
        linked_methods = []
        section_tokens = {x.casefold() for x in str(section.get("text") or "").split() if len(x) > 5}
        for method in methods:
            overlap = section_tokens & {x.casefold() for x in str(method.get("text") or "").split() if len(x) > 5}
            if len(overlap) >= 2:
                linked_methods.append(str(method.get("text") or "")[:1000])
        for chunk_index, chunk in enumerate(chunk_text(str(section.get("text") or ""), max_chars)):
            text = "\n".join(x for x in (f"PRECEDING_SETUP: {setup}" if setup else "", f"CURRENT_{classify_section(str(section.get('section_title') or '')).upper()}: {chunk}", *(f"LINKED_METHODS: {x}" for x in linked_methods[:1])) if x)
            blocks.append({
                "block_id": f"{paper.get('pmcid')}_{index}_{chunk_index}", "section": section,
                "text": text, "chunk_hash": _hash(text),
                "paper_metadata": {k: paper.get(k) for k in ("paper_id", "pmid", "pmcid", "title")},
                "context_sources": ["current_evidence_span", "same_result_block"] + (["preceding_experimental_setup"] if setup else []) + (["linked_methods"] if linked_methods else []),
            })
            if len(blocks) >= max_chunks:
                return blocks
    return blocks


def observation_as_legacy_claim(row: dict[str, Any]) -> dict[str, Any]:
    """Explicit compatibility adapter; it never invents canonical or formal decisions."""
    rel = row.get("candidate_relation") or {}; prov = row.get("provenance") or {}
    obs = row.get("observation") or {}; exp = row.get("experiment") or {}; measurement = row.get("measurement") or {}
    interventions = row.get("interventions") or []
    intervention = interventions[0] if interventions else (row.get("intervention") or {})
    v3 = row.get("schema_version") == SCHEMA_VERSION
    spans = prov.get("evidence_spans") or []
    return {
        "claim_id": row.get("observation_id"), "observation_id": row.get("observation_id"),
        "source_scope": "full_text", "schema_version": row.get("schema_version") or V2_SCHEMA_VERSION,
        "paper_id": prov.get("paper_id"), "pmid": prov.get("pmid"), "pmcid": prov.get("pmcid"),
        "section_title": prov.get("section"), "section_type": classify_section(str(prov.get("section") or "")),
        "subject": rel.get("subject_mention"), "subject_raw": rel.get("subject_mention"), "predicate": rel.get("relation_raw"),
        "object": rel.get("object_mention"), "object_raw": rel.get("object_mention"), "relation_raw": rel.get("relation_raw"),
        "polarity": rel.get("lexical_direction", "unclear"), "direction": rel.get("lexical_direction", "unclear"),
        "relation_family": rel.get("evidence_design_raw") if v3 else rel.get("evidence_design_candidate"), "evidence_sentence": " ".join(str(x.get("text") or "") for x in spans),
        "context": {k: exp.get(k) for k in (("species_raw", "model_system_raw", "experimental_unit_raw", "tissue_raw", "disease_model_raw", "genotype_raw") if v3 else ("species", "model_system", "cell_line", "cell_type", "tissue", "disease_model", "genotype", "localization"))},
        "experiment_id": exp.get("experiment_id"), "evidence_family_id": exp.get("evidence_family_id"),
        "intervention_target": intervention.get("target_mention") if v3 else intervention.get("intervention_target_mention"), "intervention_type": intervention.get("intervention_type"),
        "intervention_sign": intervention.get("intervention_sign"), "observed_outcome_sign": obs.get("observed_outcome_sign"),
        "observed_result": obs.get("observed_result"), "measurement_dimension": measurement.get("measurement_dimension"),
        "measured_entity": measurement.get("measured_entity_mention") or measurement.get("outcome_mention"),
        "evidence_design": rel.get("evidence_design_raw") if v3 else rel.get("evidence_design_candidate"),
        "linked_abstract_observation_ids": [row.get("source_abstract_observation_id")] if row.get("source_abstract_observation_id") else [],
        "extraction_warnings": list(row.get("extraction_warnings") or []) + (["legacy_lossy_projection_multi_intervention"] if len(interventions) > 1 else []) + ["compatibility_adapter_no_formal_decisions"],
        "legacy_lossy_projection": {"discarded_intervention_ids": [x.get("intervention_id") for x in interventions[1:]], "lossy": len(interventions) > 1},
        "fulltext_l1_v2_observation": row,
    }


def merge_child_observations(child_results: list[dict[str, Any]], required_child_ids: list[str]) -> dict[str, Any]:
    """Merge only when every required child parsed or explicitly returned empty."""
    by_id = {str(x.get("child_block_id")): x for x in child_results}
    successful = {"completed", "cache_hit", "recovered_offline_success", "completed_empty"}
    missing_or_failed = [child_id for child_id in required_child_ids
                         if child_id not in by_id or by_id[child_id].get("status") not in successful]
    rows: list[dict[str, Any]] = []; seen: set[str] = set()
    if not missing_or_failed:
        for child_id in required_child_ids:
            for row in by_id[child_id].get("observations") or []:
                fingerprint = _hash(row)
                if fingerprint not in seen:
                    seen.add(fingerprint); rows.append(row)
    return {"parent_complete": not missing_or_failed, "observations": rows,
            "required_child_ids": required_child_ids, "failed_or_missing_child_ids": missing_or_failed,
            "dedup_rule_version": DUPLICATE_RULE_VERSION}


def run_fulltext_l1_v2_extraction(*, run_dir: Path, fulltext_candidates_path: Path, parsed_articles_dir: Path,
                                  l1_provider: str, l1_model: str, api_enabled: bool, network_enabled: bool,
                                  client: Any | None = None, dry_run: bool = False, max_papers: int = 20,
                                  max_sections_per_paper: int = 12, max_chunks_per_paper: int = 24,
                                  max_chars_per_chunk: int = 6000, max_total_chunks: int = 200,
                                  read_timeout_seconds: float = 240, max_retries: int = 1,
                                  parent_abstract_run_id: str | None = None,
                                  max_tokens: int | None = None,
                                  observation_limit: int = DEFAULT_OBSERVATION_LIMIT,
                                  safe_input_tokens: int = DEFAULT_SAFE_INPUT_TOKENS,
                                  max_split_depth: int = MAX_SPLIT_DEPTH,
                                  thinking_mode: ThinkingMode = DEFAULT_THINKING_MODE) -> dict[str, Any]:
    run = Path(run_dir); artifacts = run / "artifacts"; cache = artifacts / "cache/fulltext_l1_v2"; cache.mkdir(parents=True, exist_ok=True)
    shared = Path("data/interim/cache/fulltext_l1_v2"); shared_enabled = _shared_cache_enabled_for_run(run)
    if shared_enabled: shared.mkdir(parents=True, exist_ok=True)
    effective_max_tokens = resolve_max_tokens(max_tokens)
    configured_thinking_mode = validate_thinking_mode(thinking_mode)
    thinking_audit = deepseek_thinking_mode_audit(configured_thinking_mode)
    budget = FulltextTokenBudget(max_tokens=effective_max_tokens, observation_limit=int(observation_limit),
                                 safe_input_tokens=int(safe_input_tokens), max_split_depth=int(max_split_depth))
    config = {"max_sections": max_sections_per_paper, "max_chunks_per_paper": max_chunks_per_paper,
              "max_chars": max_chars_per_chunk, "max_total_chunks": max_total_chunks,
              "max_tokens": effective_max_tokens, "observation_limit": observation_limit,
              "safe_input_tokens": safe_input_tokens, "max_split_depth": max_split_depth,
              "split_version": SPLIT_VERSION, "duplicate_rule_version": DUPLICATE_RULE_VERSION,
              "cache_identity_version": CACHE_IDENTITY_VERSION,
              "thinking_mode": configured_thinking_mode}
    config_hash = _hash(config); observations: list[dict[str, Any]] = []; executions = []; bindings = []
    parser_normalization_audit: list[dict[str, Any]] = []; preflight_records: list[dict[str, Any]] = []
    duplicate_audit: list[dict[str, Any]] = []
    api_calls = actual_llm_calls = cache_hits = parse_errors = retryable_exhausted = 0
    total_blocks = completed_blocks = skipped_blocks = 0
    failed_block_ids: list[str] = []; affected_paper_ids: set[str] = set()
    recovered_block_ids: list[str] = []; newly_failed: list[str] = []; still_failed: list[str] = []
    for paper in _jsonl(Path(fulltext_candidates_path))[:max_papers]:
        article_path = Path(parsed_articles_dir) / str(paper.get("pmcid")) / "article_text.json"
        if not article_path.is_file(): continue
        source_hash = hashlib.sha256(article_path.read_bytes()).hexdigest(); article = json.loads(article_path.read_text(encoding="utf-8"))
        parents = build_experiment_blocks(article, paper, max_sections=max_sections_per_paper, max_chars=max_chars_per_chunk, max_chunks=max_chunks_per_paper)
        blocks: list[dict[str, Any]] = []
        for parent in parents:
            check = token_budget_preflight(paper, parent, budget); preflight_records.append(check)
            if check["preflight_decision"] == "reject_invalid_configuration":
                raise ValueError(f"invalid Fulltext L1 token budget for {parent['block_id']}: {check['preflight_reasons']}")
            if check["preflight_decision"] == "split_before_provider_call":
                children = deterministic_child_blocks(parent, reason=",".join(check["preflight_reasons"]), budget=budget)
                if len(children) < 2:
                    failed_block_ids.append(parent["block_id"]); parse_errors += 1
                    executions.append({"block_id": parent["block_id"], "status": "oversized_block_unresolved",
                                       "api_called": False, "preflight": check})
                    continue
                blocks.extend(children)
            else:
                blocks.append(parent)
        block_index = 0
        while block_index < len(blocks):
            block = blocks[block_index]
            if total_blocks >= max_total_chunks: break
            total_blocks += 1
            block["paper_metadata"]["fulltext_source_hash"] = source_hash
            key = cache_key(source_fulltext_hash=source_hash, chunk_hash=block["chunk_hash"], provider=l1_provider, model=l1_model, config_hash=config_hash, candidate_prior_hash=_hash({k: paper.get(k) for k in ("subject", "object", "abstract_observation_ids")}), thinking_mode=configured_thinking_mode, max_tokens=effective_max_tokens)
            paths = [cache / f"{key}.json"] + ([shared / f"{key}.json"] if shared_enabled else [])
            prior_failures = sorted(cache.glob(f"{key}.*.raw_error.json")) + sorted(cache.glob(f"{key}.raw_error.json"))
            hit = next((p for p in paths if p.is_file()), None)
            if hit is not None:
                try:
                    cached_identity = json.loads(hit.read_text(encoding="utf-8"))
                except (OSError, json.JSONDecodeError):
                    hit = None
                else:
                    if not (
                        cached_identity.get("prompt_version") == PROMPT_VERSION
                        and cached_identity.get("prompt_hash") == prompt_hash()
                        and cached_identity.get("draft_schema_version") == DRAFT_SCHEMA_VERSION
                        and cached_identity.get("draft_schema_hash") == schema_hash()
                        and cached_identity.get("hydrator_version") == HYDRATOR_VERSION
                        and cached_identity.get("semantics_registry_version") == REGISTRY_VERSION
                        and cached_identity.get("evidence_anchor_version") == EVIDENCE_ANCHOR_VERSION
                        and cached_identity.get("completeness_policy_version") == COMPLETENESS_POLICY_VERSION
                        and cached_identity.get("formal_schema_version") == SCHEMA_VERSION
                        and cached_identity.get("formal_schema_hash") == formal_schema_hash()
                    ):
                        hit = None
            raw_rows = []
            transport: dict[str, Any] = {}
            scientific_payload: Any = {}
            block_audit: list[dict[str, Any]] = []
            if hit:
                payload = json.loads(hit.read_text(encoding="utf-8"))
                scientific_payload = payload.get("response")
                raw_rows, block_audit = hydrate_provider_draft(
                    scientific_payload, run_id=run.name, paper=paper, block=block,
                    source_hash=source_hash, source_artifact=str(article_path))
                transport = dict(payload.get("transport_metadata") or {})
                cache_hits += 1; completed_blocks += 1
                status = "recovered_offline_success" if payload.get("origin", "").startswith("recovered_from_historical") else "cache_hit"
            elif dry_run or not (api_enabled and network_enabled and client is not None):
                skipped_blocks += 1
                executions.append({"block_id": block["block_id"], "parent_block_id": block.get("parent_block_id"),
                                   "status": "planned" if dry_run else "blocked", "api_called": False,
                                   "cache_key": key, "max_tokens": effective_max_tokens,
                                   "response_format": {"type": "json_object"}, "cache_status": "miss",
                                   **thinking_audit})
                block_index += 1; continue
            else:
                response = None
                response_received = False
                try:
                    call = getattr(client, "extract_json_result", client.extract_json)
                    call_kwargs = {
                        "model": l1_model, "temperature": 0, "top_p": 1,
                        "timeout": read_timeout_seconds, "max_retries": max_retries,
                        "max_tokens": effective_max_tokens, "thinking_mode": configured_thinking_mode,
                    }
                    # The native provider transport supports this pre-parser
                    # durability hook. Test/fake clients remain untouched.
                    if type(client).__module__ == "code_engine.extraction.deepseek_client":
                        call_kwargs["raw_response_sink"] = raw_response_sink(
                            cache / "raw_provider_response_archive_v1",
                            f"legacy_cache_key:{key}",
                        )
                    response = call(build_prompt(paper, block), **call_kwargs)
                    response_received = True
                    scientific_payload, transport = split_transport_metadata(response)
                    api_calls += 1; actual_llm_calls += int(transport.get("attempt_count") or 1)
                    raw_rows, block_audit = hydrate_provider_draft(
                        scientific_payload, run_id=run.name, paper=paper, block=block,
                        source_hash=source_hash, source_artifact=str(article_path))
                    if len(raw_rows) > observation_limit:
                        raise OverflowError(f"observation_overflow:{len(raw_rows)}>{observation_limit}")
                    status = "completed"; completed_blocks += 1
                    payload = {"schema_version": DRAFT_SCHEMA_VERSION, "draft_schema_version": DRAFT_SCHEMA_VERSION,
                               "draft_schema_hash": schema_hash(), "formal_schema_version": SCHEMA_VERSION,
                               "formal_schema_hash": formal_schema_hash(), "hydrator_version": HYDRATOR_VERSION,
                               "semantics_registry_version": REGISTRY_VERSION,
                               "evidence_anchor_version": EVIDENCE_ANCHOR_VERSION,
                               "completeness_policy_version": COMPLETENESS_POLICY_VERSION,
                               "prompt_version": PROMPT_VERSION,
                               "schema_hash": schema_hash(), "prompt_hash": prompt_hash(), "parser_version": PARSER_VERSION,
                               "extractor_version": EXTRACTOR_VERSION, "source_fulltext_hash": source_hash,
                               "response": scientific_payload, "transport_metadata": transport,
                               "parser_normalization_audit": block_audit, "config": config,
                               "configured_thinking_mode": configured_thinking_mode,
                               "effective_thinking_mode": thinking_audit["effective_thinking_mode"],
                               "thinking_parameter_sent": thinking_audit["thinking_parameter_sent"],
                               "thinking_request_payload": thinking_audit["thinking_request_payload"],
                               "block_provenance": {k: block.get(k) for k in ("block_id", "parent_block_id", "child_block_id", "split_index", "split_count", "split_reason", "split_strategy", "split_strategy_version")}}
                    paths[0].write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
                    if len(paths) > 1: paths[1].write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
                except DeepSeekExtractionError as exc:
                    api_calls += 1; actual_llm_calls += int(getattr(exc, "attempts", 1) or 1)
                    error_kind = _deepseek_block_error_kind(exc)
                    if error_kind is None:
                        raise
                    response = getattr(exc, "raw_response", None)
                    parse_errors += 1; retryable_exhausted += int(error_kind != "output_truncated")
                    timestamp = datetime.now(timezone.utc).isoformat()
                    stamp = timestamp.replace(":", "").replace("+", "_").replace(".", "_")
                    raw_response_path = cache / f"{key}.{stamp}.raw_response.txt"
                    if response not in (None, ""):
                        raw_response_path.write_text(_redact(response), encoding="utf-8")
                    else:
                        raw_response_path = None
                    raw_text = _response_text(response) if response not in (None, "") else ""
                    cause = (_cause_chain(exc)[1:] or [None])[0]
                    record = {
                        "paper_id": paper.get("paper_id"), "pmid": paper.get("pmid"), "pmcid": paper.get("pmcid"),
                        "block_id": block["block_id"], "experiment_block_index": block_index,
                        "input_character_count": len(block["text"]), "prompt_version": PROMPT_VERSION,
                        "prompt_hash": prompt_hash(), "schema_version": SCHEMA_VERSION,
                        "schema_hash": schema_hash(), "parser_version": PARSER_VERSION,
                        "extractor_version": EXTRACTOR_VERSION, "cache_key": key,
                        "provider": getattr(exc, "provider", None) or l1_provider,
                        "model": getattr(exc, "model", None) or l1_model,
                        "attempt_count": int(getattr(exc, "attempts", 1) or 1),
                        "exception_class": type(exc).__name__, "error_kind": error_kind,
                        "error_message": _redact(str(exc)),
                        "underlying_cause": None if cause is None else {"class": type(cause).__name__, "message": _redact(str(cause))},
                        "raw_response_path": str(raw_response_path) if raw_response_path else None,
                        "raw_response_character_count": len(raw_text),
                        "finish_reason": getattr(exc, "finish_reason", None),
                        "usage": getattr(exc, "usage", {}) or {},
                        "reasoning_tokens": _reasoning_tokens(getattr(exc, "usage", {}) or {}),
                        "max_tokens": effective_max_tokens,
                        "configured_max_tokens": effective_max_tokens, "effective_max_tokens": effective_max_tokens,
                        "max_tokens_parameter_source": "argument" if max_tokens is not None else "env" if os.getenv("FULLTEXT_L1_V2_MAX_TOKENS") else "default_constant",
                        "response_format": {"type": "json_object"}, "json_output_enabled": True,
                        "cache_status": "miss",
                        **thinking_audit,
                        "possible_output_truncation": getattr(exc, "finish_reason", None) == "length" or "unterminated string" in str(exc).casefold() or "unexpected eof" in str(exc).casefold(),
                        "output_truncated": error_kind == "output_truncated", "retryable": error_kind != "output_truncated",
                        "failure_timestamp": timestamp, **_json_position(exc),
                    }
                    raw_path = cache / f"{key}.{stamp}.raw_error.json"
                    raw_path.write_text(json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
                    failed_block_ids.append(block["block_id"]); affected_paper_ids.add(str(paper.get("paper_id") or paper.get("pmid") or paper.get("pmcid")))
                    (still_failed if prior_failures else newly_failed).append(block["block_id"])
                    executions.append({**record, "status": "parse_error", "api_called": True, "raw_error_artifact": str(raw_path), "raw_response_artifact": str(raw_response_path) if raw_response_path else None})
                    if error_kind == "output_truncated" and int(block.get("split_depth", 0)) < max_split_depth:
                        children = deterministic_child_blocks(block, reason="finish_reason_length", budget=budget)
                        if len(children) >= 2:
                            blocks[block_index + 1:block_index + 1] = children
                    block_index += 1; continue
                except (ValidationError, ValueError, TypeError, json.JSONDecodeError, OverflowError, DraftHydrationV3Error) as exc:
                    if not response_received:
                        raise
                    if isinstance(exc, DraftHydrationV3Error):
                        block_audit = list(getattr(exc, "hydration_audit", []))
                    parse_errors += 1
                    timestamp = datetime.now(timezone.utc).isoformat()
                    stamp = timestamp.replace(":", "").replace("+", "_").replace(".", "_")
                    raw_response_path = cache / f"{key}.{stamp}.raw_response.txt"
                    scientific_payload, transport = split_transport_metadata(response)
                    raw_response_path.write_text(_redact(transport.get("raw_response") or scientific_payload), encoding="utf-8")
                    error_kind = "observation_overflow" if isinstance(exc, OverflowError) else "schema_parse_failure" if isinstance(exc, ValidationError) else "malformed_json"
                    record = {
                        "paper_id": paper.get("paper_id"), "pmid": paper.get("pmid"), "pmcid": paper.get("pmcid"),
                        "block_id": block["block_id"], "experiment_block_index": block_index,
                        "input_character_count": len(block["text"]), "prompt_version": PROMPT_VERSION,
                        "prompt_hash": prompt_hash(), "schema_version": SCHEMA_VERSION,
                        "schema_hash": schema_hash(), "parser_version": PARSER_VERSION, "extractor_version": EXTRACTOR_VERSION,
                        "cache_key": key, "provider": l1_provider, "model": l1_model, "attempt_count": 1,
                        "exception_class": type(exc).__name__, "error_kind": error_kind,
                        "error_message": _redact(str(exc)), "underlying_cause": None,
                        "raw_response_path": str(raw_response_path), "raw_response_character_count": len(_response_text(transport.get("raw_response") or scientific_payload)),
                        "raw_response": scientific_payload, "parser_normalization_audit": block_audit,
                        "finish_reason": transport.get("finish_reason"), "usage": transport.get("usage") or {},
                        "reasoning_tokens": _reasoning_tokens(transport.get("usage") or {}),
                        "max_tokens": effective_max_tokens, "configured_max_tokens": effective_max_tokens,
                        "effective_max_tokens": effective_max_tokens,
                        "response_format": {"type": "json_object"}, "json_output_enabled": True,
                        "cache_status": "miss",
                        **thinking_audit,
                        "possible_output_truncation": False, "observation_overflow": isinstance(exc, OverflowError),
                        "retryable": True, "failure_timestamp": timestamp, **_json_position(exc),
                    }
                    raw_path = cache / f"{key}.{stamp}.raw_error.json"
                    raw_path.write_text(json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
                    parser_normalization_audit.extend(block_audit)
                    failed_block_ids.append(block["block_id"]); affected_paper_ids.add(str(paper.get("paper_id") or paper.get("pmid") or paper.get("pmcid")))
                    (still_failed if prior_failures else newly_failed).append(block["block_id"])
                    executions.append({**record, "status": "parse_error", "api_called": True, "raw_error_artifact": str(raw_path), "raw_response_artifact": str(raw_response_path)})
                    if isinstance(exc, OverflowError) and int(block.get("split_depth", 0)) < max_split_depth:
                        children = deterministic_child_blocks(block, reason="observation_overflow", budget=budget)
                        if len(children) >= 2:
                            blocks[block_index + 1:block_index + 1] = children
                    block_index += 1; continue
                if prior_failures:
                    recovered_block_ids.append(block["block_id"])
            if not raw_rows and status in {"completed", "cache_hit"}:
                status = "completed_empty"
            parser_normalization_audit.extend(block_audit)
            for row in raw_rows:
                row["parent_abstract_run_id"] = row.get("parent_abstract_run_id") or parent_abstract_run_id
                row["provenance"]["fulltext_source_hash"] = source_hash
                fingerprint = _hash(row)
                if any(item.get("fingerprint") == fingerprint for item in duplicate_audit):
                    duplicate_audit.append({"fingerprint": fingerprint, "block_id": block["block_id"], "status": "exact_duplicate_removed", "rule_version": DUPLICATE_RULE_VERSION})
                    continue
                duplicate_audit.append({"fingerprint": fingerprint, "block_id": block["block_id"], "status": "unique", "rule_version": DUPLICATE_RULE_VERSION})
                observations.append(row)
                bindings.append({"observation_id": row["observation_id"], "experiment_id": row["experiment"]["experiment_id"], "context_source": row["experiment"].get("context_source") or block["context_sources"], "binding_confidence": row["experiment"].get("binding_confidence", 0), "source_block_id": block["block_id"], "cross_experiment_binding": False})
            usage = transport.get("usage") or {}
            executions.append({"block_id": block["block_id"], "parent_block_id": block.get("parent_block_id"),
                "status": status, "api_called": hit is None and status in {"completed", "completed_empty"}, "cache_key": key,
                "cache_status": "hit" if hit is not None else "miss",
                "observation_count": len(raw_rows), "finish_reason": transport.get("finish_reason"),
                "usage": usage, "input_tokens": _usage_value(usage, "prompt_tokens", "input_tokens"),
                "output_tokens": _usage_value(usage, "completion_tokens", "output_tokens"), "total_tokens": usage.get("total_tokens"),
                "reasoning_tokens": _reasoning_tokens(usage),
                "cached_tokens": _cached_tokens(usage),
                "raw_response_character_count": len(str(transport.get("raw_response") or "")),
                "parsed_json_character_count": len(json.dumps(scientific_payload, ensure_ascii=False)),
                "max_tokens": effective_max_tokens, "configured_max_tokens": effective_max_tokens,
                "effective_max_tokens": effective_max_tokens, "response_format": {"type": "json_object"},
                "json_output_enabled": True, "provider": l1_provider, "model": l1_model,
                "prompt_version": PROMPT_VERSION, "prompt_hash": prompt_hash(),
                "schema_version": SCHEMA_VERSION, "schema_hash": schema_hash(),
                **thinking_audit,
                "attempt_number": transport.get("attempt_count", 0 if status == "cache_hit" else 1),
                "http_status": transport.get("http_status"), "latency_seconds": transport.get("latency_seconds")})
            block_index += 1
    claims = [observation_as_legacy_claim(x) for x in observations]
    def write_jsonl(name: str, rows: list[dict[str, Any]]): (artifacts / name).write_text("".join(json.dumps(x, ensure_ascii=False) + "\n" for x in rows), encoding="utf-8")
    write_jsonl("fulltext_experiment_observations.jsonl", observations); write_jsonl("fulltext_context_binding_audit.jsonl", bindings); write_jsonl("fulltext_l1_v2_execution_records.jsonl", executions)
    write_jsonl("fulltext_l1_v2_parser_normalization_audit.jsonl", parser_normalization_audit)
    write_jsonl("fulltext_l1_v2_duplicate_audit.jsonl", duplicate_audit)
    write_jsonl("fulltext_l1_v2_preflight.jsonl", preflight_records)
    write_jsonl("l35_fulltext_l1_chunks.jsonl", [{"chunk_id": x.get("block_id"), "cache_key": x.get("cache_key"), "cache_status": "hit" if x.get("status") == "cache_hit" else "miss", "api_call_made": bool(x.get("api_called")), "extraction_status": x.get("status")} for x in executions])
    write_jsonl("l35_fulltext_l1_claims.jsonl", claims)
    coverage = {"schema_version": "fulltext_l1_schema_coverage_v1", "v1_record_count": 0,
                "v2_record_count": sum(x.get("schema_version") == V2_SCHEMA_VERSION for x in observations),
                "v3_record_count": sum(x.get("schema_version") == SCHEMA_VERSION for x in observations),
                "experiment_count": len({x["experiment"]["experiment_id"] for x in observations}),
                "observation_count": len(observations),
                "context_binding_coverage": sum(bool(x.get("context_source")) for x in bindings) / len(bindings) if bindings else 0.0}
    def covered(row: dict[str, Any], name: str) -> bool:
        if name == "species":
            return bool(row["experiment"].get("species_raw") or row["experiment"].get("species"))
        if name == "comparison":
            return bool(row["experiment"].get("comparison_arm_raw") or row["experiment"].get("comparison_arm"))
        if name == "intervention":
            if "interventions" in row:
                return any(bool(x.get("target_mention") or x.get("agent_or_drug_mention")) for x in row["interventions"])
            return bool((row.get("intervention") or {}).get("intervention_target_mention"))
        value = (row.get("measurement") or {}).get("measurement_dimension")
        return bool(value and value != "unknown")
    coverage.update({f"{name}_coverage": sum(covered(x, name) for x in observations) / len(observations) if observations else 0.0
                     for name in ("species", "intervention", "comparison", "measurement")})
    statuses = {str(x.get("status")) for x in executions}
    l1_status = "completed_with_block_failures" if parse_errors else "completed" if observations else "planned" if dry_run else "skipped_provider_unavailable" if statuses and statuses <= {"blocked"} else "completed_no_observations"
    partial = bool(parse_errors)
    summary = {"schema_version": SCHEMA_VERSION, "fulltext_l1_status": l1_status, "prompt_version": PROMPT_VERSION, "prompt_hash": prompt_hash(), "parser_version": PARSER_VERSION, "extractor_version": EXTRACTOR_VERSION, "source_document_count": len({x["provenance"]["source_document_id"] for x in observations}), "experiment_count": coverage["experiment_count"], "observation_count": len(observations), "api_calls_made": api_calls, "cache_hits": cache_hits, "parse_errors": parse_errors, "paid_call_count": actual_llm_calls, "network_call_count": actual_llm_calls, "download_call_count": 0, "config_hash": config_hash,
        "planned_block_count": total_blocks, "attempted_block_count": total_blocks - skipped_blocks,
        "completed_block_count": completed_blocks, "cache_hit_block_count": cache_hits,
        "actual_llm_call_count": actual_llm_calls, "parse_error_block_count": parse_errors,
        "retryable_exhausted_block_count": retryable_exhausted, "fatal_error_count": 0,
        "skipped_block_count": skipped_blocks, "generated_observation_count": len(observations),
        "failed_block_ids": failed_block_ids, "affected_paper_ids": sorted(affected_paper_ids),
        "previously_failed_now_recovered": recovered_block_ids, "still_failed": still_failed,
        "newly_failed": newly_failed, "scientific_input_complete": not partial,
        "partial_block_failures": partial,
        "json_output_enabled_count": sum(bool(x.get("json_output_enabled")) for x in executions),
        "finish_reason_distribution": dict(Counter(str(x.get("finish_reason") or "unknown") for x in executions)),
        "max_tokens_distribution": dict(Counter(str(x.get("max_tokens")) for x in executions if x.get("max_tokens") is not None)),
        "configured_max_tokens": effective_max_tokens, "effective_max_tokens": effective_max_tokens,
        **thinking_audit,
        "max_tokens_parameter_source": "argument" if max_tokens is not None else "env" if os.getenv("FULLTEXT_L1_V2_MAX_TOKENS") else "default_constant",
        "token_budget": asdict(budget), "token_estimator": TOKEN_ESTIMATOR_VERSION,
        "consistency_report": {
            "projection_may_continue_for_diagnosis": partial,
            "complete_scientific_run": not partial,
            "publication_allowed": not partial,
            "message": "failed blocks must be resumed/recovered before publication" if partial else "all planned scientific inputs completed",
        }}
    (artifacts / "fulltext_l1_v2_summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"); (artifacts / "fulltext_l1_schema_coverage.json").write_text(json.dumps(coverage, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return {"summary": summary, "observations": observations, "claims": claims, "executions": executions,
            "parser_normalization_audit": parser_normalization_audit, "preflight": preflight_records}


def _distribution(observations: list[dict[str, Any]], *, valid_blocks: int,
                  empty_blocks: int, nonempty_blocks: int,
                  paper_block_counts: Counter[str], validation_failures: Counter[str]) -> dict[str, Any]:
    by_paper = Counter(str(x["provenance"].get("pmcid") or x["provenance"].get("paper_id")) for x in observations)
    by_section = Counter(str(x["provenance"].get("section") or "unknown") for x in observations)
    by_context = Counter(source for x in observations for source in (x["experiment"].get("context_source") or ["unknown"]))
    return {
        "schema_version": "fulltext_l1_v2_response_distribution_v1",
        "valid_json_block_count": valid_blocks, "empty_observation_response_count": empty_blocks,
        "nonempty_observation_response_count": nonempty_blocks, "observation_count": len(observations),
        "per_paper_block_count": dict(sorted(paper_block_counts.items())),
        "per_paper_observation_count": dict(sorted(by_paper.items())),
        "section_observation_count": dict(sorted(by_section.items())),
        "context_source_observation_count": dict(sorted(by_context.items())),
        "measurement_dimension_distribution": dict(sorted(Counter(x["measurement"].get("measurement_dimension") or "unknown" for x in observations).items())),
        "experiment_role_distribution": dict(sorted(Counter(x["experiment"].get("design_type") or "unknown" for x in observations).items())),
        "statement_role_distribution": dict(sorted(Counter(x.get("statement_role") or "unknown" for x in observations).items())),
        "schema_validation_failure_reasons": dict(sorted(validation_failures.items())),
    }


def recover_fulltext_l1_v2_offline(run_dir: str | Path, *, max_tokens: int | None = None) -> dict[str, Any]:
    """Reparse paid raw errors in-place without constructing any client."""
    from code_engine.fulltext.fulltext_l1_v2_migration import (
        FIELD_MAPPINGS, HistoricalMigrationError, SCHEMA_MIGRATION_VERSION,
        TrustedBlockContext, locate_evidence_span, migrate_historical_response,
    )

    run = Path(run_dir); artifacts = run / "artifacts"; cache = artifacts / "cache/fulltext_l1_v2"
    if not cache.is_dir():
        raise FileNotFoundError(f"Fulltext L1 v2 cache not found: {cache}")
    if max_tokens is not None:
        raise ValueError("offline recovery does not accept max_tokens because it makes no provider request")
    budget = FulltextTokenBudget()
    errors = sorted(cache.glob("*.raw_error.json"))
    existing_exec_path = artifacts / "fulltext_l1_v2_execution_records.jsonl"
    existing_exec = [x for x in (_jsonl(existing_exec_path) if existing_exec_path.is_file() else [])
                     if x.get("status") != "recovered_offline_success"]
    observations: list[dict[str, Any]] = []; bindings: list[dict[str, Any]] = []
    recovered_exec: list[dict[str, Any]] = []; normalization_audit: list[dict[str, Any]] = []; migration_audit: list[dict[str, Any]] = []
    recovered_ids: list[str] = []; unresolved_ids: list[str] = []
    paper_blocks: Counter[str] = Counter(); paper_observations: Counter[str] = Counter(); failures: Counter[str] = Counter()
    field_counts: Counter[str] = Counter(); span_counts: Counter[str] = Counter()
    valid_json = schema_direct = schema_valid = nonempty = raw_present = malformed = schema_invalid = 0
    scanned_observations = generated_ids = 0
    oversized_records: list[dict[str, Any]] = []

    # Rebuild the exact historical inputs from trusted article/candidate artifacts.
    candidates = {str(x.get("pmcid")): x for x in _jsonl(artifacts / "l35_fulltext_oa_candidate_papers.jsonl")}
    trusted_blocks: dict[str, tuple[dict[str, Any], str, str]] = {}
    for pmcid, paper in candidates.items():
        article_path = artifacts / "fulltext/pmc_oa" / pmcid / "article_text.json"
        if not article_path.is_file():
            continue
        article = json.loads(article_path.read_text(encoding="utf-8"))
        source_hash = hashlib.sha256(article_path.read_bytes()).hexdigest()
        parents = build_experiment_blocks(article, paper, max_sections=12, max_chars=6000, max_chunks=24)
        for parent in parents:
            trusted_blocks[parent["block_id"]] = (parent, str(article_path), source_hash)
            for child in deterministic_child_blocks(parent, reason="historical_input_reconstruction", budget=budget):
                trusted_blocks[child["block_id"]] = (child, str(article_path), source_hash)

    # Preserve and formally recover the 93 already-valid historical empty blocks.
    empty_success = 0
    for old_cache_path in sorted(cache.glob("*.json")):
        if old_cache_path.name.endswith(".raw_error.json") or ".recovered." in old_cache_path.name:
            continue
        try:
            old_cache = json.loads(old_cache_path.read_text(encoding="utf-8"))
            parsed_empty = FulltextL1V2Response.model_validate(old_cache.get("response"))
        except (OSError, json.JSONDecodeError, ValidationError, TypeError):
            continue
        if parsed_empty.experimental_observations:
            continue
        empty_success += 1
        bp = old_cache.get("block_provenance") or {}
        recovered_path = cache / f"{old_cache_path.stem}.recovered.{SCHEMA_MIGRATION_VERSION}.json"
        prior_recovered = json.loads(recovered_path.read_text(encoding="utf-8")) if recovered_path.is_file() else {}
        recovered_empty = {
            **old_cache, "origin": "recovered_from_historical_success_cache",
            "original_prompt_version": old_cache.get("prompt_version"),
            "original_prompt_hash": old_cache.get("prompt_hash"),
            "original_parser_version": old_cache.get("parser_version"),
            "original_extractor_version": old_cache.get("extractor_version"),
            "recovery_parser_version": PARSER_VERSION,
            "schema_migration_version": SCHEMA_MIGRATION_VERSION,
            "recovered_at": prior_recovered.get("recovered_at") or datetime.now(timezone.utc).isoformat(),
            "raw_response_hash": _hash(old_cache.get("response")),
            "source_block_hash": (trusted_blocks.get(str(bp.get("block_id"))) or ({}, None, None))[0].get("chunk_hash"),
            "transport_metadata": {**(old_cache.get("transport_metadata") or {}),
                                   "usage_availability": "available" if (old_cache.get("transport_metadata") or {}).get("usage") else "unavailable"},
            "block_provenance": {**bp, "recovered_offline_compatible": True},
        }
        recovered_path.write_text(json.dumps(recovered_empty, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    for error_path in errors:
        record = json.loads(error_path.read_text(encoding="utf-8"))
        block_id = str(record.get("block_id") or error_path.name); paper_key = str(record.get("pmcid") or record.get("paper_id") or "unknown")
        paper_blocks[paper_key] += 1
        raw_path_value = record.get("raw_response_path")
        raw_path = Path(raw_path_value) if raw_path_value else None
        if raw_path and not raw_path.is_absolute() and not raw_path.is_file():
            raw_path = Path.cwd() / raw_path
        if not raw_path or not raw_path.is_file():
            unresolved_ids.append(block_id); failures["raw_response_missing"] += 1; continue
        raw_present += 1; raw_text = raw_path.read_text(encoding="utf-8")
        try:
            raw_value = json.loads(raw_text)
        except json.JSONDecodeError:
            malformed += 1; unresolved_ids.append(block_id); failures["malformed_json"] += 1
            oversized_records.append(record); continue
        valid_json += 1
        payload, legacy_transport = split_transport_metadata(raw_value)
        rows = payload.get("experimental_observations") if isinstance(payload, dict) else None
        if isinstance(rows, list) and rows:
            nonempty += 1; scanned_observations += len(rows); paper_observations[paper_key] += len(rows)
        block_audit: list[dict[str, Any]] = []
        migrated = False
        try:
            parsed = parse_response(payload, normalization_audit=block_audit); schema_direct += 1
        except (ValidationError, ValueError, TypeError, json.JSONDecodeError) as direct_exc:
            if not isinstance(rows, list):
                schema_invalid += 1; unresolved_ids.append(block_id); failures[type(direct_exc).__name__] += 1; continue
            trusted_value = trusted_blocks.get(block_id)
            if trusted_value is None:
                schema_invalid += 1; unresolved_ids.append(block_id); failures["trusted_block_not_found"] += 1; continue
            block, source_artifact, source_hash = trusted_value
            context = TrustedBlockContext(
                run_id=run.name, block_id=block_id, parent_block_id=block.get("parent_block_id"),
                text=str(block.get("text") or ""), source_block_hash=str(block.get("chunk_hash") or _hash(block.get("text") or "")),
                source_document_id=str(record.get("pmcid") or record.get("pmid") or record.get("paper_id")),
                paper_id=str(record.get("paper_id") or record.get("pmid")),
                pmid=str(record.get("pmid")) if record.get("pmid") else None,
                pmcid=str(record.get("pmcid")) if record.get("pmcid") else None,
                fulltext_source_hash=source_hash, source_artifact=source_artifact,
            )
            # Count every observed legacy mapping and verbatim span result even
            # when a later unknown field correctly makes the block fail strict validation.
            for row in rows:
                if not isinstance(row, dict):
                    span_counts["missing"] += 1
                    continue
                detected = []
                for source, destination, _rule in FIELD_MAPPINGS:
                    current: Any = row
                    for part in source:
                        current = current.get(part) if isinstance(current, dict) else None
                    parent: Any = row
                    for part in source[:-1]:
                        parent = parent.get(part) if isinstance(parent, dict) else None
                    if isinstance(parent, dict) and source[-1] in parent:
                        mapping = f"{'.'.join(source)}->{'.'.join(destination)}"
                        field_counts[mapping] += 1; detected.append(mapping)
                provenance = row.get("provenance") if isinstance(row.get("provenance"), dict) else {}
                evidence = provenance.get("evidence_span")
                if "evidence_span" in provenance:
                    field_counts["provenance.evidence_span->provenance.evidence_spans"] += 1
                observation_value = row.get("observation") if isinstance(row.get("observation"), dict) else {}
                if "direction" in observation_value:
                    field_counts["observation.direction->observation.observed_result"] += 1
                if evidence is None and isinstance(provenance.get("evidence_spans"), list) and provenance["evidence_spans"]:
                    item = provenance["evidence_spans"][0]
                    evidence = item.get("text") if isinstance(item, dict) else item
                try:
                    locate_evidence_span(evidence, context.text, section=provenance.get("section") or provenance.get("source_section"))
                    span_counts["exact"] += 1
                except HistoricalMigrationError as span_exc:
                    span_counts["ambiguous" if "ambiguous" in str(span_exc) else "missing"] += 1
            try:
                migrated_payload, block_audit = migrate_historical_response(
                    payload, context=context, raw_response_path=str(raw_path),
                    original_prompt_version=record.get("prompt_version"), original_prompt_hash=record.get("prompt_hash"))
                parsed = parse_response(migrated_payload, normalization_audit=block_audit)
                payload = migrated_payload; migrated = True
            except (HistoricalMigrationError, ValidationError, ValueError, TypeError, json.JSONDecodeError) as exc:
                reason = str(exc)
                cause = exc.__cause__
                if isinstance(cause, ValidationError) and cause.errors():
                    first_error = cause.errors()[0]
                    key = f"{first_error['type']}:{'.'.join(map(str, first_error.get('loc') or ())) }"
                else:
                    key = "evidence_span_ambiguous" if "evidence_span_ambiguous" in reason else "evidence_span_missing" if "evidence_span_missing" in reason else "migration_rule_rejected"
                schema_invalid += 1; unresolved_ids.append(block_id); failures[key] += 1
                timestamp = datetime.now(timezone.utc).isoformat()
                for index, row in enumerate(rows):
                    row_mappings = []
                    if isinstance(row, dict):
                        for source, destination, _rule in FIELD_MAPPINGS:
                            parent: Any = row
                            for part in source[:-1]:
                                parent = parent.get(part) if isinstance(parent, dict) else None
                            if isinstance(parent, dict) and source[-1] in parent:
                                row_mappings.append(f"{'.'.join(source)}->{'.'.join(destination)}")
                    migration_audit.append({"run_id": run.name, "paper_id": record.get("paper_id"), "pmid": record.get("pmid"),
                        "pmcid": record.get("pmcid"), "block_id": block_id, "observation_index": index,
                        "raw_response_path": str(raw_path), "original_prompt_version": record.get("prompt_version"),
                        "original_prompt_hash": record.get("prompt_hash"), "original_schema_version": row.get("schema_version") if isinstance(row, dict) else None,
                        "migration_version": SCHEMA_MIGRATION_VERSION,
                        "original_field_path": None, "original_value": None,
                        "destination_field_path": None, "migrated_value": None,
                        "migration_rule": "block_strict_validation_failed",
                        "value_source": "historical_raw_response",
                        "source_artifact": source_artifact, "source_hash": source_hash,
                        "generated_observation_id_inputs": None,
                        "generated_observation_id_inputs_hash": None,
                        "validation_status": "invalid",
                        "validation_failure_reason": reason, "detected_field_mappings": row_mappings,
                        "evidence_span_match_status": key.removeprefix("evidence_span_") if key.startswith("evidence_span_") else "see_block_evidence_accounting",
                        "timestamp": timestamp})
                continue
        schema_valid += 1; recovered_ids.append(block_id); normalization_audit.extend(block_audit)
        for item in block_audit:
            item.setdefault("evidence_span_match_status", "exact" if item.get("migration_rule") == "verbatim_span_to_singleton_v1" else "not_applicable")
            item["validation_status"] = "valid"; item["validation_failure_reason"] = None
            item["timestamp"] = datetime.now(timezone.utc).isoformat()
            if item.get("migration_rule", "").startswith("fulltext_l1_v2_observation_id"):
                generated_ids += 1
        migration_audit.extend(block_audit)
        clean_rows: list[dict[str, Any]] = []; seen: set[str] = set()
        for row in parsed:
            fingerprint = _hash(row)
            if fingerprint in seen: continue
            seen.add(fingerprint); clean_rows.append(row); observations.append(row)
            bindings.append({"observation_id": row["observation_id"], "experiment_id": row["experiment"]["experiment_id"],
                "context_source": row["experiment"].get("context_source") or ["historical_raw_response"],
                "binding_confidence": row["experiment"].get("binding_confidence", 0), "source_block_id": block_id,
                "cross_experiment_binding": False, "recovered_offline_from_raw_response": True})
        source_hash = context.fulltext_source_hash if migrated else record.get("source_fulltext_hash")
        recovered_cache_path = cache / f"{record.get('cache_key') or _hash(block_id)}.recovered.{SCHEMA_MIGRATION_VERSION}.json"
        prior_recovered = json.loads(recovered_cache_path.read_text(encoding="utf-8")) if recovered_cache_path.is_file() else {}
        success = {"schema_version": V2_SCHEMA_VERSION, "origin": "recovered_from_historical_raw_response",
            "original_prompt_version": record.get("prompt_version"), "original_prompt_hash": record.get("prompt_hash"),
            "original_parser_version": record.get("parser_version"), "original_extractor_version": record.get("extractor_version"),
            "recovery_parser_version": PARSER_VERSION, "schema_migration_version": SCHEMA_MIGRATION_VERSION,
            "recovered_at": prior_recovered.get("recovered_at") or datetime.now(timezone.utc).isoformat(), "raw_response_hash": _hash(raw_text),
            "source_block_hash": context.source_block_hash if migrated else None,
            "source_fulltext_hash": source_hash, "provider": record.get("provider"), "model": record.get("model"),
            "response": {"schema_version": V2_SCHEMA_VERSION, "experimental_observations": clean_rows},
            "transport_metadata": {"raw_response_artifact": str(raw_path), "warnings": legacy_transport.get("warnings") or [],
                "finish_reason": record.get("finish_reason"), "usage": record.get("usage") if record.get("usage") else None,
                "usage_availability": "available" if record.get("usage") else "unavailable",
                "raw_response_character_count": len(raw_text), "recovered_offline_from_raw_response": True},
            "parser_normalization_audit": block_audit,
            "block_provenance": {"block_id": block_id, "recovered_offline_from_raw_response": True,
                "recovered_offline_compatible": True, "historical_raw_error_artifact": str(error_path)}}
        recovered_cache_path.write_text(json.dumps(success, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        recovered_exec.append({"block_id": block_id, "paper_id": record.get("paper_id"), "pmid": record.get("pmid"),
            "pmcid": record.get("pmcid"), "status": "recovered_offline_success", "api_called": False,
            "network_called": False, "cache_key": record.get("cache_key"), "observation_count": len(clean_rows),
            "raw_response_character_count": len(raw_text), "finish_reason": record.get("finish_reason"),
            "usage": record.get("usage") if record.get("usage") else None,
            "usage_availability": "available" if record.get("usage") else "unavailable",
            "historical_request_max_tokens": record.get("max_tokens"),
            "historical_response_format": record.get("response_format"), "historical_shape_migrated": migrated,
            "origin": "recovered_from_historical_raw_response", "schema_migration_version": SCHEMA_MIGRATION_VERSION,
            "historical_raw_error_artifact": str(error_path), "historical_raw_response_artifact": str(raw_path)})
    claims = [observation_as_legacy_claim(x) for x in observations]
    def write_jsonl(path: Path, rows: list[dict[str, Any]]) -> None:
        path.write_text("".join(json.dumps(x, ensure_ascii=False) + "\n" for x in rows), encoding="utf-8")
    write_jsonl(artifacts / "fulltext_experiment_observations.jsonl", observations)
    write_jsonl(artifacts / "l35_fulltext_l1_claims.jsonl", claims)
    write_jsonl(artifacts / "fulltext_context_binding_audit.jsonl", bindings)
    write_jsonl(existing_exec_path, [*existing_exec, *recovered_exec])
    write_jsonl(artifacts / "fulltext_l1_v2_parser_normalization_audit.jsonl", normalization_audit)
    write_jsonl(artifacts / "fulltext_l1_v2_schema_migration_audit.jsonl", migration_audit)
    distribution = _distribution(observations, valid_blocks=valid_json, empty_blocks=empty_success, nonempty_blocks=nonempty,
                                 paper_block_counts=paper_blocks, validation_failures=failures)
    (artifacts / "fulltext_l1_v2_response_distribution.json").write_text(json.dumps(distribution, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    md = ["# Fulltext L1 v2 Response Distribution", "", f"- Valid JSON blocks: {valid_json}",
          f"- Empty / non-empty blocks: {empty_success} / {nonempty}", f"- Recovered observations: {len(observations)}", "",
          "## Per-paper observations", ""] + [f"- {key}: {value}" for key, value in distribution["per_paper_observation_count"].items()]
    (artifacts / "fulltext_l1_v2_response_distribution.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    recovery = {"schema_version": "fulltext_l1_v2_offline_recovery_v2", "scanned_block_count": empty_success + len(errors),
        "scanned_error_blocks": len(errors), "empty_success_block_count": empty_success,
        "nonempty_schema_failure_count": nonempty, "successfully_migrated_block_count": len(recovered_ids),
        "still_invalid_block_count": len(unresolved_ids), "scanned_observation_count": scanned_observations,
        "migrated_observation_count": len(observations), "rejected_observation_count": scanned_observations - len(observations),
        "evidence_span_exact_match_count": span_counts["exact"], "evidence_span_ambiguous_count": span_counts["ambiguous"],
        "evidence_span_missing_count": span_counts["missing"], "generated_observation_id_count": generated_ids,
        "field_mapping_counts": dict(sorted(field_counts.items())), "validation_failure_reason_counts": dict(sorted(failures.items())),
        "original_observation_count_by_paper": dict(sorted(paper_observations.items())),
        "raw_response_present": raw_present, "valid_json_count": valid_json, "direct_schema_valid_count": schema_direct,
        "schema_valid_count": schema_valid, "schema_invalid_count": schema_invalid,
        "empty_observation_response_count": empty_success, "nonempty_observation_response_count": nonempty,
        "recovered_observation_count": len(observations), "recovered_legacy_claim_count": len(claims),
        "still_malformed_count": malformed, "still_schema_invalid_count": schema_invalid,
        "api_calls": 0, "network_calls": 0, "provider_clients_constructed": 0,
        "recovered_block_ids": recovered_ids, "unresolved_block_ids": unresolved_ids,
        "download_calls": 0, "provider_calls": 0,
        "historical_shape_migration_count": sum(bool(x.get("historical_shape_migrated")) for x in recovered_exec)}
    (artifacts / "offline_recovery_summary.json").write_text(json.dumps(recovery, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (artifacts / "fulltext_l1_v2_schema_migration_summary.json").write_text(json.dumps(recovery, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    _write_oversized_recovery_plan(run, oversized_records, budget)
    coverage = {"schema_version": "fulltext_l1_schema_coverage_v1", "v1_record_count": 0,
        "v2_record_count": len(observations), "experiment_count": len({x["experiment"]["experiment_id"] for x in observations}),
        "observation_count": len(observations), "context_binding_coverage": sum(bool(x.get("context_source")) for x in bindings) / len(bindings) if bindings else 0.0}
    (artifacts / "fulltext_l1_schema_coverage.json").write_text(json.dumps(coverage, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    old_summary_path = artifacts / "fulltext_l1_v2_summary.json"
    old_summary = json.loads(old_summary_path.read_text(encoding="utf-8")) if old_summary_path.is_file() else {}
    summary = {**old_summary, "fulltext_l1_status": "completed_with_block_failures" if unresolved_ids else "completed",
        "observation_count": len(observations), "generated_observation_count": len(observations),
        "fulltext_l1_claim_count": len(claims),
        "experiment_count": coverage["experiment_count"], "completed_block_count": schema_valid,
        "parse_errors": len(unresolved_ids), "parse_error_block_count": len(unresolved_ids),
        "failed_block_ids": unresolved_ids, "previously_failed_now_recovered": recovered_ids,
        "recovered_offline": recovered_ids, "recovered_by_provider_retry": [], "recovered_by_block_split": [],
        "still_failed": unresolved_ids, "newly_failed": [], "scientific_input_complete": not unresolved_ids,
        "partial_block_failures": bool(unresolved_ids), "offline_recovery_api_calls": 0,
        "offline_recovery_network_calls": 0,
        "json_output_enabled_count": len(errors),
        "consistency_report": {"projection_may_continue_for_diagnosis": False,
            "complete_scientific_run": not unresolved_ids, "publication_allowed": False,
            "message": "offline recovery never publishes; unresolved blocks require an explicit recovery plan" if unresolved_ids else "scientific inputs complete; publication remains a separate explicit action"}}
    old_summary_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (artifacts / "l35_fulltext_l1_summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    for path in (artifacts / "l35_fulltext_retrieval_summary.json", artifacts / "l35_fulltext_conflict_confirmation_summary.json", artifacts / "pipeline_stage_summary.json"):
        if not path.is_file(): continue
        value = json.loads(path.read_text(encoding="utf-8")); target = value.get("fulltext") if isinstance(value.get("fulltext"), dict) else value
        target.update({"fulltext_l1_claim_count": len(claims), "scientific_input_complete": not unresolved_ids,
                       "partial_block_failures": bool(unresolved_ids)})
        path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    for path in (run / "fulltext_bridge_replay_manifest.json", artifacts / "fulltext_bridge_replay_manifest.json"):
        if not path.is_file(): continue
        value = json.loads(path.read_text(encoding="utf-8"))
        stage_summary = value.get("stage_summary") if isinstance(value.get("stage_summary"), dict) else {}
        stage_summary.update({"fulltext_l1_claim_count": len(claims), "scientific_input_complete": not unresolved_ids,
                              "partial_block_failures": bool(unresolved_ids), "fulltext_l1_status": summary["fulltext_l1_status"]})
        value["stage_summary"] = stage_summary
        path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return {"summary": recovery, "observations": observations, "claims": claims, "distribution": distribution}


def _write_oversized_recovery_plan(run: Path, records: list[dict[str, Any]], budget: FulltextTokenBudget) -> dict[str, Any]:
    artifacts = run / "artifacts"; candidates = {str(x.get("pmcid")): x for x in _jsonl(artifacts / "l35_fulltext_oa_candidate_papers.jsonl")}
    planned: list[dict[str, Any]] = []
    for record in records:
        paper = candidates.get(str(record.get("pmcid")), {"pmcid": record.get("pmcid"), "paper_id": record.get("paper_id")})
        article_path = artifacts / "fulltext/pmc_oa" / str(record.get("pmcid")) / "article_text.json"
        if not article_path.is_file(): continue
        article = json.loads(article_path.read_text(encoding="utf-8"))
        blocks = build_experiment_blocks(article, paper, max_sections=12, max_chars=6000, max_chunks=24)
        parent = next((x for x in blocks if x.get("block_id") == record.get("block_id")), None)
        if parent is None: continue
        preflight = token_budget_preflight(paper, parent, budget)
        preflight["preflight_decision"] = "split_before_provider_call"
        preflight["preflight_reasons"] = sorted(set([*preflight.get("preflight_reasons", []), "historical_finish_reason_length_oversized"]))
        children = deterministic_child_blocks(parent, reason="historical_finish_reason_length_oversized", budget=budget)
        planned.append({"paper_id": record.get("paper_id"), "pmid": record.get("pmid"), "pmcid": record.get("pmcid"),
            "parent_block_id": record.get("block_id"), "historical_finish_reason": record.get("finish_reason"),
            "historical_raw_response_character_count": record.get("raw_response_character_count"),
            "preflight": preflight, "child_count": len(children), "estimated_provider_calls": len(children),
            "children": [{**{k: child.get(k) for k in ("child_block_id", "split_index", "split_count", "split_reason", "split_strategy", "split_strategy_version", "inherited_setup_blocks", "inherited_methods_blocks", "source_span_ranges", "species_experiment_boundary_hints")},
                "input_token_estimate": token_budget_preflight(paper, child, budget)["input_token_estimate"],
                "input_character_count": len(child["text"]), "chunk_hash": child["chunk_hash"]} for child in children]})
    result = {"schema_version": "fulltext_l1_v2_oversized_recovery_plan_v1", "api_calls": 0, "network_calls": 0,
              "requires_user_confirmation_before_provider_calls": True, "parent_count": len(planned), "plans": planned}
    (artifacts / "oversized_block_recovery_plan.json").write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    lines = ["# Oversized Block Recovery Plan", "", "No provider or network calls were made.", ""]
    for item in planned:
        lines += [f"## {item['parent_block_id']}", "", f"- Child blocks: {item['child_count']}",
                  f"- Estimated provider calls after confirmation: {item['estimated_provider_calls']}",
                  f"- Historical finish reason: {item['historical_finish_reason']}", ""]
        lines += [f"- `{child['child_block_id']}`: estimated {child['input_token_estimate']} input tokens, {child['input_character_count']} characters" for child in item["children"]]
        lines.append("")
    (artifacts / "oversized_block_recovery_plan.md").write_text("\n".join(lines), encoding="utf-8")
    return result


def reparse_retained_draft_v4(response):
    """Explicit, auditable local reparse; never relabel the historical response.

    Only the version discriminator is changed in a separate derived copy. Every
    provider field is retained and all V4 structure/anchor checks still apply.
    The caller must hydrate against the original source before considering facts.
    """
    raw = json.loads(response) if isinstance(response, str) else deepcopy(response)
    if not isinstance(raw, dict) or raw.get("schema_version") != DRAFT_SCHEMA_VERSION:
        raise ValueError("V3_retained_reparse_requires_exact_legacy_draft_version")
    original_hash = _hash(raw)
    derived = deepcopy(raw)
    derived["schema_version"] = LIVE_DRAFT_SCHEMA_VERSION
    parsed = FulltextL1DraftResponseV4.model_validate(derived)
    return parsed, {"version": "retained_draft_reparse_v4", "raw_response_sha256": original_hash,
                    "original_schema_version": DRAFT_SCHEMA_VERSION,
                    "derived_schema_version": LIVE_DRAFT_SCHEMA_VERSION,
                    "derived_response_sha256": _hash(parsed.model_dump(mode="json")),
                    "source_validation_required": True, "scientific_authorization": False}


def parse_live_draft_response(response):
    """A V4 request cannot silently accept a provider claiming an older version."""
    value, _ = split_transport_metadata(response)
    if isinstance(value, str):
        value = json.loads(value)
    return FulltextL1DraftResponseV4.model_validate(value)
