"""Literature-first reaction inventory and conservative existing-coverage checks.

The inventory builder has no database argument. Image transcriptions are explicit
source annotations, not legacy record IDs. The reconciler is a separate pass.
"""
from __future__ import annotations

from collections import Counter
import json
from pathlib import Path
import re

from code_engine.corpus.io import atomic_write_json, atomic_write_jsonl
from code_engine.molecular_editing.extract import entry_facts, source_entry, table_facts
from code_engine.molecular_editing.sources import digest, evidence_window, normalize, parse_pdf


def literature_inventory(paper, si, cache, annotations):
    documents = {}
    from code_engine.corpus.paper_artifact_cache import artifact_content_hash
    for key, path in (("paper", paper), ("si", si)):
        parsed, hit = parse_pdf(path, cache)
        documents[key] = {"path": str(Path(path).resolve()), "sha256": artifact_content_hash(path), "parsed": parsed}
    def ref(doc, page, locator, quote=None):
        d = documents[doc]
        w = evidence_window({"path": d["path"], "sha256": d["sha256"]}, d["parsed"], page, quote=quote)
        return {"file": d["path"], "sha256": d["sha256"], "page": page, "locator": locator,
                "char_start": w["char_start"], "char_end": w["char_end"], "quote": w["text"],
                "linkage_status": w["linkage_status"]}
    entries = []
    def add(key, category, labels, refs, **data):
        entries.append({"source_entry_key": key, "category": category, "compound_labels": labels,
                        "source_refs": refs, "origin": "literature_first_not_database_projection", **data})
    # Analytical headings are detected directly in SI pages, not enumerated from DB.
    for page in documents["si"]["parsed"]["pages"]:
        if page["page"] >= 48:
            break
        for match in re.finditer(r"\((3[a-t]|4[a-z])\)\s*:\s*According\s+to", page["text"]):
            label = match[1]
            text = source_entry(page["text"], label)
            facts = entry_facts(page["text"], label)
            add("scope:" + label, "substrate_scope", [label],
                [ref("si", page["page"], f"section 7; product {label}", text),
                 ref("paper", 3, f"Figure 2; product {label}")],
                source_procedure=text, extracted_local_facts=facts,
                explicit_protocol_reference="SI section 6; Supplementary Figure 19" if facts and facts["explicit_general_procedure_reference"] else None)
    # Linear article table: preserve every row independently of the existing DB.
    main = documents["paper"]["parsed"]["pages"][1]["text"]
    for row in re.finditer(r"^\s*(\d+)\s{2,}(.+?)\s{2,}([<≤]?\s*\d+(?:\.\d+)?)\s*$", main, re.M):
        number = int(row[1])
        if 1 <= number <= 12:
            add(f"main:table1:{number}", "optimization", ["1a", "2a", "3a"],
                [ref("paper", 2, f"Table 1; entry {number}", row[0].strip())],
                condition_variant=row[2].strip(), extracted_local_facts=table_facts(main, number))
    # Image tables and unsuccessful substrates are source-bound observations.
    for table in annotations["tables"]:
        image = Path(table["image"])
        image_hash = artifact_content_hash(image)
        if table["image_sha256"] != image_hash:
            raise ValueError("source table image annotation drift")
        for number, value in enumerate(table["rows"], 1):
            add(f"si:table{table['number']}:{number}", "optimization", ["1a", "2a", "3a"],
                [ref("si", table["page"], f"Supplementary Table {table['number']}; entry {number}")],
                condition_variant=value[0], reported_result=value[1],
                visual_observation={"image": str(image), "image_sha256": image_hash,
                    "observer_kind": "assistant_visual_inspection", "human_verified": False})
    for label, result in annotations["unsuccessful_substrates"]:
        add("negative:" + label, "negative_scope", [label],
            [ref("paper", 3, f"Figure 2; representative unsuccessful substrate {label}"),
             ref("si", 3, f"Supplementary Figure 1; substrate {label}")], reported_result=result,
            target_structure="NOT_REPORTED", positive_detection="NOT_ESTABLISHED_BY_UPPER_BOUND")
    # Non-scope experiments are specified by labels/sections actually seen in the source.
    for case in annotations["other_events"]:
        refs = [ref(r["doc"], r["page"], r["locator"]) for r in case["refs"]]
        add(case["key"], case["category"], case["labels"], refs,
            source_binding_note=case.get("note"), experimental_binding=case.get("binding", "source_reported"))
    keys = [e["source_entry_key"] for e in entries]
    if len(keys) != len(set(keys)):
        raise ValueError("duplicate independent source entry")
    # Chemistry eligibility is deliberately not inferred from paper title or N content.
    for e in entries:
        e["editing_eligibility"] = "requires_actual_transformation_review" if e["category"] not in ("precursor_preparation", "downstream") else "supporting_transformation_separate_from_primary_oxygen_insertion"
    return {"version": "literature_first_oxygen_insertion_v1", "database_read_for_inventory": False,
            "entries": entries, "entries_sha256": digest(entries), "counts": dict(Counter(e["category"] for e in entries)),
            "excluded_nonreaction_units": ["SI Figures 10/11 UV-Vis and titration", "SI Figure 19 shared protocol", "crystallography and NMR spectral reproductions"]}


def _target_names(record):
    wanted = set(record["outcome"]["target_species_ids"])
    return " ".join(s["name"] for s in record["species"] if s["species_id"] in wanted)


def reconcile_inventory(inventory, database_rows, bindings):
    """Bindings identify exact legacy records after the source inventory is frozen.

    Presence is not completeness, and a shared old row does not establish that
    two distinct source variants are the same experiment.
    """
    result = []
    for entry in inventory["entries"]:
        ids = bindings.get(entry["source_entry_key"], [])
        matches = [r for r in database_rows if r["reaction_id"] in ids]
        row = {**entry, "existing_reaction_ids": [r["reaction_id"] for r in matches], "field_gaps": [],
               "coverage_status": "uncertain_if_already_recorded", "comparison_basis": "explicit_source_locator_label_binding"}
        if not matches:
            row["coverage_status"] = "literature_entry_not_in_database" if entry["source_entry_key"] in bindings else "uncertain_if_already_recorded"
            result.append(row); continue
        if entry.get("experimental_binding") == "shared_R_variants_not_proven_one_pot":
            row["field_gaps"].append({"field": "reaction_instance_atomicity", "reason": "Original row combines R=Ts/Boc variants; source does not establish a single two-product experiment."})
            result.append(row); continue
        if len(matches) != 1:
            row["field_gaps"].append({"field": "identity_binding", "reason": "Multiple exact legacy candidates; no automatic selection."})
            result.append(row); continue
        record = json.loads(matches[0]["record_json"])
        row["original_curation_status"] = record["curation_status"]
        labels = entry["compound_labels"]
        target_names = _target_names(record)
        source_text = entry.get("source_procedure") or ""
        row["provenance_gaps"] = []
        # An old checked-against-source flag cannot override an independently
        # rediscovered product heading at a different physical page.
        if entry["source_entry_key"] == "downstream:9c":
            if any("p48" in e["locator"].replace(" ", "") for e in record["evidence"]):
                row["provenance_gaps"].append({"field": "/evidence/*/locator", "existing": "SI PDF p.48", "source_observed": "SI PDF p.47 product 9c"})
        reported = entry.get("reported_result")
        source_yield = entry.get("extracted_local_facts", {}).get("yield") if entry.get("extracted_local_facts") else None
        if reported and re.fullmatch(r"[<≤]?\d+(?:\.\d+)?%", reported):
            source_yield = {"value": float(re.search(r"\d+(?:\.\d+)?", reported)[0]), "unit": "%",
                            "relation": "lt" if reported.startswith("<") else "le" if reported.startswith("≤") else "eq"}
        old_yields = [m for m in record["outcome"]["measurements"] if m["kind"] == "yield"]
        if source_yield and len(old_yields) == 1:
            q = old_yields[0]["quantity"]
            if any(q.get(k) != source_yield[k] for k in ("value", "unit", "relation")):
                row["field_gaps"].append({"field": "/outcome/measurements/yield", "reason": "Existing yield differs from independently read source report.",
                    "source_report": source_yield, "existing_report": {k: q.get(k) for k in ("value", "unit", "relation")}})
        if reported == "ND" and any(m["quantity"]["value"] == 0 for m in old_yields):
            row["field_gaps"].append({"field": "/outcome/measurements", "reason": "ND must not be converted to a numeric zero."})
        kinds = {o["kind"] for o in record["operations"]}
        # A typed not_reported field is not a defect when the source also omits it.
        if entry["category"] == "substrate_scope" and source_text:
            source_mass_mentions = re.findall(r"\d+(?:\.\d+)?\s*mg\b", source_text.split("afforded")[0])
            known_input_masses = [a for i in record["inputs"] for a in i["amounts"] if a["kind"] == "mass" and a["quantity"]["status"] == "known"]
            if len(source_mass_mentions) > len(known_input_masses):
                row["field_gaps"].append({"field": "/inputs/*/amounts", "reason": "Specific SI reports input masses missing from existing typed inputs.",
                    "source_mass_mentions": len(source_mass_mentions), "existing_known_input_masses": len(known_input_masses)})
            if not {"charge", "add", "workup"} <= kinds:
                row["field_gaps"].append({"field": "/operations", "reason": "Explicitly cited SI protocol provides ordered charging/addition/workup absent from existing operation list; article/SI conditions require separate context binding."})
            if not any("light_distance" in o.get("settings", {}) for o in record["operations"]):
                row["field_gaps"].append({"field": "/operations/*/settings/light_distance", "reason": "Referenced SI protocol specifies 6 cm; existing field absent."})
        if entry["category"] in {"mechanistic_control", "precursor_preparation", "downstream"}:
            if not any(o["kind"] in {"charge", "add"} for o in record["operations"]) and any(
                    re.search(r"charged|was added|were added", r["quote"], re.I) for r in entry["source_refs"]):
                row["field_gaps"].append({"field": "/operations", "reason": "Source procedure states ordered charging/addition not represented in original operations."})
        if entry["category"] == "negative_scope" and entry.get("reported_result", "").startswith("<") and record["outcome"]["target_status"] == "not_detected":
            row["field_gaps"].append({"field": "/outcome/target_status", "reason": "Upper bound alone does not establish nondetection; source conflict/semantics needs review."})
        row["coverage_status"] = "existing_record_experimental_fields_missing" if row["field_gaps"] else "existing_record_complete_within_bounded_source_check"
        row["completeness_scope"] = "reported_fields_checked_here_only_not_chemical_or_human_approval"
        result.append(row)
    return result
