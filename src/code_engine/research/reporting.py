"""Deterministic evidence inventory from actual run artifacts; no new inference."""
import hashlib
import json


def evidence_inventory(artifacts):
    observations = []
    coverage = None
    comparisons = None
    applicability = None
    formal_dispatch = None
    extraction_assets = None
    context_assets = None
    joint_extraction = None
    machine_admission = None
    machine_decisions = None
    machine_publication = None
    for artifact in artifacts:
        path = artifact["path"]
        if not (path.endswith("/core.json") or path.endswith("/scientific_inclusion_coverage.json")
                or path.endswith("/scientific_comparison.json") or path.endswith("/observation_applicability.json")
                or path.endswith("/formal_qualification_dispatch.json") or path.endswith("/extraction_assets_summary.json")
                or path.endswith("/context_assets_summary.json") or path.endswith("/joint_extraction_v2_summary.json")
                or path.endswith('/machine_admission.json') or path.endswith('/machine_decisions.json') or path.endswith('/machine_publication.json')):
            continue
        if hashlib.sha256(artifact["utf8"].encode()).hexdigest() != artifact["sha256"]:
            raise ValueError("evidence_report_artifact_hash_drift")
        value = json.loads(artifact["utf8"])
        reference = {"path": path, "sha256": artifact["sha256"]}
        if path.endswith('/machine_admission.json'):machine_admission={'artifact':reference,**value}
        elif path.endswith('/machine_decisions.json'):machine_decisions={'artifact':reference,**value}
        elif path.endswith('/machine_publication.json'):machine_publication={'artifact':reference,**value}
        elif path.endswith("/extraction_assets_summary.json"):
            extraction_assets = {"artifact":reference, **value}
        elif path.endswith("/context_assets_summary.json"):
            context_assets = {"artifact":reference, **value}
        elif path.endswith("/joint_extraction_v2_summary.json"):
            joint_extraction = {"artifact":reference, **value}
        elif path.endswith("/observation_applicability.json"):
            applicability = {"artifact":reference, **value}
        elif path.endswith("/formal_qualification_dispatch.json"):
            formal_dispatch = {"artifact":reference, **value}
        elif path.endswith("/scientific_inclusion_coverage.json"):
            coverage = {"artifact": reference, "recorded_counts_and_limits": value}
        elif path.endswith("/scientific_comparison.json"):
            comparisons = {"artifact": reference, "input_state": value["input_state"],
                           "denominators": value["denominators"],
                           "formal_authority_blockers": value["formal_authority_blockers"],
                           "propositions":value["propositions"], "pairs":value["pairs"]}
        else:
            formal = value["ExperimentalObservationV3"]
            observations.append({"artifact": reference,
                "observation_id": formal["observation_id"],
                "core_revision_identity": value["ExperimentalCore"]["revision"]["identity"],
                "experiment_as_recorded": formal["experiment"],
                "interventions_as_recorded": formal["interventions"],
                "measurement_as_recorded": formal["measurement"],
                "result_as_recorded": formal["observation"],
                "provenance_as_recorded": formal["provenance"],
                "formal_scientific_admission": "NOT_GRANTED_BY_REPORT"})
    return {"schema_version": "development_research_evidence_inventory_v1",
            "basis": "Exact copied fields from actual artifacts; no new scientific inference",
            "scientific_authorization": False, "human_gold": False, "trusted_grounding": False,
            "retained_core_record_count": len(observations),
            "unique_native_observation_count": len({r['observation_id'] for r in observations}),
            "core_count_semantics": "Core artifacts include immutable reviewed revisions; unique Native observations are counted separately",
            "observations": observations,
            "coverage": coverage, "comparison": comparisons,
            "observation_applicability":applicability, "formal_dispatch":formal_dispatch,
            "extraction_assets":extraction_assets, "context_assets":context_assets, "joint_extraction_v2":joint_extraction,
            'machine_admission':machine_admission,'machine_decisions':machine_decisions,'machine_publication':machine_publication,
            "limitations": ["Retained records are not qualified findings or full-publication recall",
                            "Absent fields and unresolved eligibility remain unresolved",
                            "Offline provider fixtures are not real scientific validation"]}


def render_evidence(inventory):
    lines = ["\n## Evidence inventory\n",
             "Retained Core artifacts (including revisions): " + str(inventory["retained_core_record_count"]),
             "Unique Native observations: " + str(inventory['unique_native_observation_count']),
             "Copied source-bound records; admission and publication are reported separately below.\n"]
    for row in inventory["observations"]:
        lines.extend(["### " + row["observation_id"],
            "Artifact: " + row["artifact"]["path"], "SHA256: " + row["artifact"]["sha256"],
            "\n" + json.dumps({k: row[k] for k in ("experiment_as_recorded", "interventions_as_recorded",
                    "measurement_as_recorded", "result_as_recorded", "provenance_as_recorded")},
                    ensure_ascii=False, indent=2) + "\n"])
    if inventory["comparison"]:
        lines.extend(["## Comparison status\n", json.dumps(inventory["comparison"], ensure_ascii=False, indent=2)])
    for key in ("extraction_assets", "context_assets", "joint_extraction_v2",'machine_admission','machine_decisions','machine_publication'):
        if inventory.get(key):
            lines.extend(["## " + key + "\n", json.dumps(inventory[key], ensure_ascii=False, indent=2)])
    return "\n".join(lines) + "\n"
