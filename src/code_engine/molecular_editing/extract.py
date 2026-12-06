"""Bounded deterministic field extraction and explicit-source method inheritance."""
from __future__ import annotations

from copy import deepcopy
import re

from code_engine.molecular_editing.sources import digest, normalize


def observed(evidence_ids, availability="post_experiment"):
    return {"kind": "observed", "availability": availability, "evidence_ids": evidence_ids}


def evidence(window, label, kind="other"):
    eid = "code_" + digest({"source": window["source_sha256"], "page": window["page"], "label": label,
                            "start": window["char_start"], "end": window["char_end"]})[:20]
    return {"evidence_id": eid, "source_type": "publication" if window["source"].endswith("/paper.pdf") else "supporting_information",
            "source": window["source"], "locator": f"PDF p.{window['page']}; {label}; layout chars {window['char_start']}:{window['char_end']}",
            "evidence_type": kind, "verification": "unverified", "details": window["text"]}


def source_entry(text, label):
    """Recognize a labelled experimental paragraph; never a neighboring NMR yield."""
    match = re.search(r"(?:\(\s*" + re.escape(label) + r"\s*\)|,\s*" + re.escape(label) + r")\s*:\s*", text)
    if match is None:
        return None
    remaining = text[match.start():]
    stop = re.search(r"(?:1\s*H|13\s*C|19\s*F)\s*NMR|HRMS|\n\s*\n\s*\n", remaining[match.end()-match.start():])
    end = match.end()-match.start()+stop.start() if stop else min(len(remaining), 2000)
    return remaining[:end]


def entry_facts(text, label):
    entry = source_entry(text, label)
    if not entry:
        return None
    compact = normalize(entry)
    facts = {"compound_label": label, "procedure_text": entry, "quantities_as_reported": [],
             "explicit_general_procedure_reference": bool(re.search(r"according to.*?general procedure", compact, re.I))}
    for match in re.finditer(r"(\d+(?:\.\d+)?)\s*(mmol|mol|mg|g|mL|µL|equiv|mol%)\b", compact):
        facts["quantities_as_reported"].append({"value": float(match[1]), "unit": match[2],
                                                "assignment_status": "unassigned_do_not_apply_to_inputs"})
    time = re.search(r"Reaction\s+time\s*:\s*(\d+(?:\.\d+)?)\s*(h|min)\b", compact, re.I)
    if time:
        facts["duration"] = {"value": float(time[1]), "unit": time[2]}
    y = re.search(r"afforded\s+" + re.escape(label) + r"\s*\([^)]*?([<≤]?)\s*(\d+(?:\.\d+)?)\s*%", compact, re.I)
    if y:
        facts["yield"] = {"value": float(y[2]), "unit": "%", "relation": "lt" if y[1] == "<" else "le" if y[1] else "eq"}
    else:
        y = re.search(r"obtained in\s+([<≤]?)\s*(\d+(?:\.\d+)?)\s*%\s*yield", compact, re.I)
        if y:
            facts["yield"] = {"value": float(y[2]), "unit": "%", "relation": "lt" if y[1] == "<" else "le" if y[1] else "eq"}
    return facts


def table_facts(text, entry_number):
    # A visually linear table is required. Image-only tables remain pending.
    matches = re.findall(r"^\s*" + str(int(entry_number)) + r"\s{2,}(.+?)\s{2,}([<≤]?)\s*(\d+(?:\.\d+)?)\s*$", text, re.M)
    if len(matches) != 1:
        return None
    deviation, rel, number = matches[0]
    return {"table_entry": entry_number, "deviation_as_reported": deviation.strip(),
            "yield": {"value": float(number), "unit": "%", "relation": "lt" if rel == "<" else "le" if rel else "eq"}}


def figure_label_facts(text, label):
    matches = re.findall(r"(?<!\w)" + re.escape(label) + r"\s*[,;:]?\s*([<≤]?)\s*(\d+(?:\.\d+)?)\s*%", text)
    if len(matches) != 1:
        return None
    relation, value = matches[0]
    return {"compound_label": label, "yield": {"value": float(value), "unit": "%",
            "relation": "lt" if relation == "<" else "le" if relation else "eq"},
            "extraction_status": "OCR_candidate_requires_visual_review", "structures_recognized": False}


def append_conflict(record, field, before, after, old_refs, new_refs, note):
    if before == after:
        return
    ex = record["extensions"].setdefault("extraction", {})
    conflict = {"field": field, "reports": [{"value": before, "evidence_ids": old_refs},
                {"value": after, "evidence_ids": new_refs}], "resolution": "unresolved", "note": note}
    if conflict not in ex.setdefault("conflicts", []):
        ex["conflicts"].append(conflict)


def apply_local_fields(base, item, windows, methods):
    """Enrich only explicitly selected missing fields; keep existing structures intact."""
    record = deepcopy(base)
    added = []
    facts = []
    source_windows = []
    for spec, window in windows:
        ev = evidence(window, spec.get("label") or item.get("label") or "source locator")
        if ev["evidence_id"] not in {e["evidence_id"] for e in record["evidence"]}:
            record["evidence"].append(ev)
        source_windows.append({**window, "evidence_id": ev["evidence_id"]})
        result = None
        if spec.get("extract") == "entry":
            result = entry_facts(window["text"], spec["compound_label"])
        elif spec.get("extract") == "table":
            result = table_facts(window["text"], spec["entry_number"])
        elif spec.get("extract") == "figure_label":
            result = figure_label_facts(window["text"], spec["compound_label"])
        if result:
            if window.get("visual_transcription"):
                result["extraction_status"] = "assistant_visual_transcription_pending_human_review"
            result["evidence_ids"] = [ev["evidence_id"]]
            facts.append(result)
            if "duration" in result:
                for oi, op in enumerate(record["operations"]):
                    for pi, p in enumerate(op["parameters"]):
                        q = p["quantity"]
                        if p["name"] in {"time", "duration"} and q["status"] == "known":
                            append_conflict(record, f"/operations/{oi}/parameters/{pi}/quantity",
                                {"value": q["value"], "unit": q["unit"]}, result["duration"],
                                q["claim"]["evidence_ids"], result["evidence_ids"],
                                "Article scope conditions and the specific SI entry report different durations. Both reports retained; no automatic choice or assertion that they are the same experimental run.")
            if "yield" in result:
                ys = [m for m in record["outcome"]["measurements"] if m["kind"] == "yield"]
                # Do not allocate a mixture yield to one species, or choose among yields.
                if len(ys) == 1 and ys[0]["scope"] == "single_product":
                    q = ys[0]["quantity"]
                    if q["status"] == "known":
                        append_conflict(record, "/outcome/measurements/0/quantity",
                            {k: q[k] for k in ("value", "unit", "relation")}, result["yield"],
                            q["claim"]["evidence_ids"], result["evidence_ids"],
                            "Independent source report retained; yield differences require review.")
                    if result["yield"]["relation"] in {"lt", "le"} and item.get("review_bound_only_detection"):
                        old_status = record["outcome"]["target_status"]
                        if old_status == "not_detected":
                            record["outcome"]["target_status"] = "unknown"
                            append_conflict(record, "/outcome/target_status", old_status, "unknown",
                                record["outcome"]["claim"]["evidence_ids"], result["evidence_ids"],
                                "An upper-bound yield alone does not establish nondetection. Candidate detection state is unknown; original database value retained as a conflicting report. No complete product inventory is inferred.")
        if spec.get("extract") and result is None:
            added.append({"field": "source_entry", "reason": "Requested local rule did not uniquely match; no values filled.",
                          "evidence_ids": [ev["evidence_id"]]})
    # Explicitly bound method, and a literal reference in the entry, are both required.
    linked = item.get("method_key")
    if linked and linked in methods:
        method = methods[linked]
        linked_facts = [f for f in facts if f.get("explicit_general_procedure_reference")]
        if linked_facts and not any(o["kind"] == "workup" for o in record["operations"]):
            text = method["window"]["text"]
            start = re.search(r"After the reaction was complete", text, re.I)
            end = re.search(r"desired product 3 or 4\.", text, re.I)
            # Conservative extractive workup: never infer unseen operations or amounts.
            if start and end and end.end() > start.start():
                mev = evidence(method["window"], method["label"])
                record["evidence"].append(mev)
                source_windows.append({**method["window"], "evidence_id": mev["evidence_id"]})
                refs = [mev["evidence_id"], *linked_facts[0]["evidence_ids"]]
                sequence = max([o["sequence"] for o in record["operations"]], default=0) + 1
                workup = {"operation_id": "code_workup_" + digest(linked)[:8], "sequence": sequence,
                    "kind": "workup", "input_ids": [], "parameters": [], "settings": {},
                    "note": text[start.start():end.end()], "claim": observed(refs, "pre_experiment")}
                condition_conflict = any(c.get("field", "").startswith("/operations/")
                    for c in record["extensions"].get("extraction", {}).get("conflicts", []))
                if condition_conflict:
                    linked_facts[0]["workup_candidate"] = workup
                    linked_facts[0]["workup_binding_status"] = "pending_article_SI_condition_conflict_review"
                else:
                    record["operations"].append(workup)
    return record, facts, source_windows, added
