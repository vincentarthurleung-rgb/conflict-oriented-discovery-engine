"""Small standalone workflow: register -> bounded extract -> validate -> export."""
from __future__ import annotations

from collections import Counter, defaultdict
from copy import deepcopy
import csv
import html
import inspect
import json
import os
from pathlib import Path
import re
import sqlite3

from code_engine.corpus.io import atomic_write_json, atomic_write_jsonl, iter_jsonl
from code_engine.corpus.paper_artifact_cache import artifact_content_hash
from code_engine.molecular_editing import VERSION
from code_engine.molecular_editing.chemistry import check_structures
from code_engine.molecular_editing.extract import apply_local_fields, evidence
from code_engine.molecular_editing.model import ModelRunner, load_env
from code_engine.molecular_editing.sources import bind_visual_transcription, digest, evidence_window, locator_pages, ocr_window, parse_pdf, poppler_version, source_index
from code_engine.molecular_editing.upstream import ChemIR, pdf_assets, readonly, records, restore_asset


def load_config(path):
    cfg = json.loads(Path(path).read_text())
    for key in ("input_db", "upstream_database", "output_dir", "cache_dir"):
        if key not in cfg or not Path(cfg[key]).is_absolute():
            raise ValueError(f"absolute config path required: {key}")
    if Path(cfg["input_db"]).resolve().is_relative_to(Path(cfg["output_dir"]).resolve()):
        raise ValueError("source database must be outside output directory")
    return cfg


def role(record):
    roles = record.get("extensions", {}).get("extraction", {}).get("study_roles", [])
    if any(re.search("negative|fail|limit", r, re.I) for r in roles):
        return "negative_scope"
    if any(re.search("optimization|control|screen", r, re.I) for r in roles):
        return "optimization_or_control"
    if any("scope" in r for r in roles) or "experimental_validation" in roles:
        return "substrate_scope"
    return "other"


def automatic_items(rows, assets, cfg):
    """Bounded repair of missing machine-verifiable provenance, not re-extraction.

    Full records outside this explicit sampling cap are skipped. No unresolved
    chemistry field is deemed missing extraction merely because the source did
    not report it.
    """
    grouped = defaultdict(list)
    for row in rows:
        grouped[row["paper_key"]].append(row)
    available = {a["paper_key"] for a in assets}
    result = []
    explicit = {(i["paper_key"], i.get("base_reaction_id")) for i in cfg.get("items", [])}
    for paper, group in grouped.items():
        if paper not in available:
            continue
        for category in cfg.get("auto_provenance_roles", []):
            for row in group:
                rec = json.loads(row["record_json"])
                if role(rec) != category or (paper, row["reaction_id"]) in explicit:
                    continue
                if rec.get("extensions", {}).get("code_molecular_editing", {}).get("source_windows"):
                    continue
                sources = []
                for ev in rec["evidence"]:
                    if ev["source_type"] not in {"publication", "supporting_information"} or ev["evidence_type"] == "author_discussion":
                        continue
                    pages = locator_pages(ev["locator"])
                    matches = [a for a in assets if a["paper_key"] == paper and (
                        a["path"] == ev["source"] or Path(a["path"]).name == Path(ev["source"]).name)]
                    if not matches:
                        # The legacy source field may hold only a DOI. Document
                        # type is explicit; do not guess chemistry from title/name.
                        if ev["source_type"] == "publication":
                            matches = [a for a in assets if a["paper_key"] == paper and Path(a["path"]).name == "paper.pdf"]
                        else:
                            matches = [a for a in assets if a["paper_key"] == paper and (
                                Path(a["path"]).name == "supporting_information.pdf" or "MOESM1_ESM" in a["path"])]
                    if len(matches) != 1:
                        continue
                    for page in pages[:int(cfg.get("max_pages_per_evidence", 2))]:
                        sources.append({"source": matches[0]["path"], "page": page,
                                        "label": ev["locator"], "quote": ev.get("details"), "existing_evidence_id": ev["evidence_id"]})
                        ex = rec.get("extensions", {}).get("extraction", {})
                        label = ex.get("product_name", "")
                        if not re.fullmatch(r"\d+[a-z]{0,2}", label):
                            found = re.search(r"(?:product|compound)\s+([1-9]\d*[a-z]{0,2})\b", ev["locator"], re.I)
                            label = found[1] if found else ""
                        if label and ev["source_type"] == "supporting_information":
                            sources[-1].update(extract="entry", compound_label=label)
                    if len({s["source"] for s in sources}) >= 2:
                        break
                if not sources:
                    continue
                result.append({"paper_key": paper, "base_reaction_id": row["reaction_id"],
                    "item_key": "provenance:" + row["reaction_id"], "engine": "local",
                    "repair_fields": ["missing_source_hash_page_coordinates"], "sources": sources,
                    "purpose": "missing_provenance_repair", "validation_category": category})
                break
    return result


def build_plan(cfg, rows, assets):
    lookup = {(r["paper_key"], r["reaction_id"]): r for r in rows}
    items = [*cfg.get("items", []), *automatic_items(rows, assets, cfg)]
    seen = set()
    seen_bases = set()
    existing_events = {(r["paper_key"], ex.get("source_event_key")) for r in rows
                       for ex in [json.loads(r["record_json"]).get("extensions", {}).get("extraction", {})]
                       if ex.get("source_event_key")}
    result = []
    for raw in items:
        item = deepcopy(raw)
        item.setdefault("engine", "local")
        item.setdefault("item_key", item.get("base_reaction_id") or item.get("new_reaction_id"))
        key = (item["paper_key"], item["item_key"])
        if not key[1] or key in seen:
            raise ValueError("missing or duplicate task identity")
        seen.add(key)
        if item.get("base_reaction_id"):
            base_key = (item["paper_key"], item["base_reaction_id"])
            if base_key in seen_bases:
                raise ValueError("combine field repairs into one task per base reaction")
            seen_bases.add(base_key)
        base = lookup.get((item["paper_key"], item.get("base_reaction_id")))
        if not base and item.get("source_event_key") and (item["paper_key"], item["source_event_key"]) in existing_events:
            item["plan_status"] = "skip_existing_source_event"
            result.append(item)
            continue
        if not base and (item["paper_key"], item.get("new_reaction_id")) in lookup:
            item["plan_status"] = "skip_existing_identity"
            result.append(item)
            continue
        if item.get("base_reaction_id") and base is None:
            raise ValueError("repair base record missing")
        if base and not item.get("repair_fields"):
            item["plan_status"] = "skip_existing_complete_no_requested_repair"
        elif not base and item["engine"] != "model":
            item["plan_status"] = "requires_model_or_explicit_new_record_adapter"
        else:
            item["plan_status"] = "ready"
        if not item.get("sources"):
            raise ValueError("bounded source selection required")
        result.append(item)
    return result


def register_local_packages(cfg, assets):
    for package in cfg.get("local_packages", []):
        paper = package["paper_key"]
        if not paper.startswith("Molecular_Editing/papers/") or ".." in Path(paper).parts:
            raise ValueError("invalid local paper key")
        roles = {s["role"] for s in package["sources"]}
        if not {"paper", "si"} <= roles:
            raise ValueError("local package requires both paper and SI")
        for source in package["sources"]:
            p = Path(source["file"]).resolve()
            assets.append({"paper_key": paper, "path": paper + "/" + p.name,
                "local_file": str(p), "sha256": artifact_content_hash(p), "size": p.stat().st_size,
                "role": "source_pdf", "document_role": source["role"]})
    if len({a["path"] for a in assets}) != len(assets):
        raise ValueError("duplicate source paths")


def reset_authority(record, base):
    record["curation_status"] = "draft"
    ex = record["extensions"].setdefault("extraction", {})
    for key in ("yield", "site", "method_recommendation", "mechanism_auxiliary", *ex.get("task_masks", {})):
        ex.setdefault("task_masks", {})[key] = False
    if record["mapping"]["status"] == "reviewed":
        record["mapping"]["status"] = "proposed"
    # Existing reviewed graph data may be inherited, never described as rechecked.
    return record


def guard_model_record(record, base, item, windows):
    supplied = {evidence(w, spec.get("label", "source locator"))["evidence_id"] for spec, w in windows}
    new_evidence = [evidence(w, spec.get("label", "source locator")) for spec, w in windows]
    if base:
        allowed = item.get("repair_paths", [])
        if not allowed:
            raise ValueError("model repairs require explicit repair_paths")
        expected = deepcopy(base)
        # Only exact pointer replacements; all other model edits are ignored.
        for pointer in allowed:
            if not pointer.startswith(("/inputs/", "/operations/", "/outcome/", "/extensions/extraction/")):
                raise ValueError("model repair pointer outside field allowlist")
            keys = pointer.lstrip("/").split("/")
            source = record
            dest = expected
            for k in keys[:-1]:
                source = source[int(k)] if isinstance(source, list) else source[k]
                dest = dest[int(k)] if isinstance(dest, list) else dest[k]
            k = keys[-1]
            value = source[int(k)] if isinstance(source, list) else source[k]
            if isinstance(dest, list):
                dest[int(k)] = value
            else:
                dest[k] = value
        record = expected
        record["evidence"].extend(new_evidence)
    else:
        if record.get("reaction_id") != item["new_reaction_id"]:
            raise ValueError("new record identity mismatch")
        record["evidence"] = new_evidence
        # Text extraction is not an authorized structure recognition service.
        proposals = {}
        for s in record["species"]:
            if s.get("smiles") or s.get("mapped_smiles"):
                proposals[s["species_id"]] = {"smiles": s.get("smiles"), "mapped_smiles": s.get("mapped_smiles"),
                                               "status": "unverified_model_proposal"}
            s.update(smiles=None, mapped_smiles=None, structure_status="unresolved")
            s.pop("structure_id", None)
            s.pop("mapping_claim", None)
        record["extensions"]["code_structure_proposals"] = proposals
        record["mapping"] = {"status": "unavailable", "reaction_smiles": None, "input_species_ids": [],
            "product_species_ids": [], "missing_reason": "No verified source structures; mapping not generated",
            "claim": {"kind": "unknown", "availability": "unknown", "evidence_ids": []}}
        record["net_edits"] = []
        record["mechanism"] = {"status": "unannotated", "pathways": []}
    # Reject invented citation IDs even in fields that the provider was allowed to edit.
    allowed_refs = supplied | {e["evidence_id"] for e in (base or {}).get("evidence", [])}
    def check(node):
        if isinstance(node, dict):
            if not set(node.get("evidence_ids", [])) <= allowed_refs:
                raise ValueError("model invented evidence reference")
            for child in node.values():
                check(child)
        elif isinstance(node, list):
            for child in node:
                check(child)
    check(record)
    return record


def run(cfg, *, dry_run=False):
    upstream = ChemIR(cfg["upstream_database"])
    out = Path(cfg["output_dir"])
    cache = Path(cfg["cache_dir"])
    out.mkdir(parents=True, exist_ok=True)
    cache.mkdir(parents=True, exist_ok=True)
    with readonly(cfg["input_db"]) as con:
        rows, assets = records(con), pdf_assets(con)
        baseline = digest([(r["paper_key"], r["reaction_id"], r["record_hash"]) for r in rows])
        register_local_packages(cfg, assets)
        asset_map = {a["path"]: a for a in assets}
        plan = build_plan(cfg, rows, assets)
        if cfg.get("packages"):
            plan = [i for i in plan if i["paper_key"] in cfg["packages"]]
        plan_doc = {"version": VERSION, "upstream_fingerprints": upstream.fingerprint,
            "source_database": cfg["input_db"], "source_record_set_sha256": baseline,
            "existing_records": len(rows), "packages": len({r["paper_key"] for r in rows}),
            "available_pdf_assets": len(assets), "planned_tasks": plan,
            "planned_model_calls_upper_bound": min(sum(i["engine"] == "model" for i in plan), int(cfg.get("model", {}).get("max_calls", 0))),
            "existing_records_are_not_new_extractions": True}
        atomic_write_json(out / ("dry_run.json" if dry_run else "plan.json"), plan_doc)
        if dry_run:
            return {"dry_run": True, "existing_records": len(rows), "planned_tasks": len(plan),
                    "model_calls": 0, "report": str(out / "dry_run.json")}
        load_env(cfg.get("env_file"))
        model = ModelRunner(cache, cfg.get("model", {}))
        from rdkit import rdBase
        runtime = {"poppler": poppler_version(), "rdkit": rdBase.rdkitVersion}
        ocr_fingerprint = None
        if cfg.get("ocr"):
            oc = cfg["ocr"]
            ocr_fingerprint = {"binary": artifact_content_hash(oc["binary"]),
                               "eng": artifact_content_hash(Path(oc["tessdata"]) / "eng.traineddata")}
            if oc.get("library_path"):
                ocr_fingerprint["libraries"] = {p.name: artifact_content_hash(p) for p in Path(oc["library_path"]).glob("*.so.*") if p.is_file()}
        parsed_sources, indexes, method_cache = {}, [], {}
        parse_hits = 0
        def source(path):
            nonlocal parse_hits
            if path not in asset_map:
                raise ValueError("unregistered bounded source: " + path)
            if path not in parsed_sources:
                asset = asset_map[path]
                p = Path(asset["local_file"]) if asset.get("local_file") else restore_asset(con, upstream, asset, out / "sources")
                if artifact_content_hash(p) != asset["sha256"]:
                    raise ValueError("registered source changed")
                parsed, hit = parse_pdf(p, cache)
                parse_hits += int(hit)
                parsed_sources[path] = parsed
                indexes.extend(source_index(asset, parsed))
            return parsed_sources[path]
        def window(spec):
            asset = asset_map[spec["source"]]
            if spec.get("ocr_bbox_fraction"):
                parsed = source(spec["source"])
                p = Path(asset["local_file"]) if asset.get("local_file") else restore_asset(con, upstream, asset, out / "sources")
                w = ocr_window(asset, parsed, p, spec, cfg["ocr"], cache)
                return bind_visual_transcription(w, spec["assisted_transcription"]) if spec.get("assisted_transcription") else w
            return evidence_window(asset, source(spec["source"]), spec["page"], quote=spec.get("quote"))
        def method(key):
            if key not in method_cache:
                spec = cfg["methods"][key]
                method_cache[key] = {"method_key": key, "label": spec["label"], "window": window(spec),
                                     "status": "source_reported_protocol_not_authorized_method_identity"}
            return method_cache[key]
        lookup = {(r["paper_key"], r["reaction_id"]): r for r in rows}
        results, failures, events = [], [], []
        for item in plan:
            if item["plan_status"] != "ready":
                events.append({"paper_key": item["paper_key"], "item_key": item["item_key"], "status": "skipped", "reason": item["plan_status"]})
                continue
            row = lookup.get((item["paper_key"], item.get("base_reaction_id")))
            base = json.loads(row["record_json"]) if row else None
            # Source file and shared-method dependencies are per task, not whole corpus.
            required = [asset_map[s["source"]]["sha256"] for s in item["sources"]]
            if item.get("method_key"):
                required.append(asset_map[cfg["methods"][item["method_key"]]["source"]]["sha256"])
            code_files = ["extract.py", "chemistry.py", "sources.py", "upstream.py"]
            if item["engine"] == "model":
                code_files.append("model.py")
            impl = {name: artifact_content_hash(Path(__file__).parent / name) for name in code_files}
            impl["authority_and_model_guard"] = digest(inspect.getsource(reset_authority) + (
                inspect.getsource(guard_model_record) if item["engine"] == "model" else ""))
            deps = {"version": VERSION, "item": item, "base_hash": row["record_hash"] if row else None,
                    "sources": required, "upstream": upstream.fingerprint, "implementation": impl,
                    "schema_version": "3.0.0", "runtime": runtime,
                    "model_config": {**cfg.get("model", {}), "resolved_env_model": os.getenv("MODEL_NAME"),
                                     "resolved_env_provider": os.getenv("L1_PROVIDER")} if item["engine"] == "model" else None,
                    "ocr": ocr_fingerprint if any(s.get("ocr_bbox_fraction") for s in item["sources"]) else None}
            task_key = digest(deps)
            target = cache / "tasks" / (task_key + ".json")
            try:
                if target.exists():
                    saved = json.loads(target.read_text())
                    if saved["dependencies"] != deps or saved["payload_sha256"] != digest(saved["result"]):
                        raise ValueError("extraction cache integrity failure")
                    result, reused = saved["result"], True
                else:
                    windows = [(s, window(s)) for s in item["sources"]]
                    if item["engine"] == "local":
                        methods = {item["method_key"]: method(item["method_key"])} if item.get("method_key") else {}
                        record, facts, source_windows, unresolved = apply_local_fields(base, item, windows, methods)
                    elif item["engine"] == "model":
                        if not cfg.get("enable_model", False):
                            raise ValueError("model_disabled")
                        task = {"paper_key": item["paper_key"], "item_key": item["item_key"], "item": item,
                                "base": base, "evidence": [evidence(w, s.get("label", "source locator")) for s, w in windows],
                                "source_dependencies": required, "upstream_fingerprints": upstream.fingerprint}
                        record = guard_model_record(model.extract(task, upstream.schema), base, item, windows)
                        facts, unresolved = [], []
                        source_windows = [w for s, w in windows]
                    else:
                        raise ValueError("unknown extraction engine")
                    reset_authority(record, base)
                    new_ext = {"version": VERSION, "review_status": "pending", "human_verified": False,
                        "task_key": task_key, "source_windows": source_windows, "new_source_facts": facts,
                        "upstream_record_hash": row["record_hash"] if row else None,
                        "upstream_curation_status": base["curation_status"] if base else None,
                        "upstream_mapping_status": base["mapping"]["status"] if base else None,
                        "structures_origin": "inherited_original_record_not_rechecked" if base else "unresolved",
                        "edit_classification": "pending_transformation_review",
                        "activity_measurements": {"status": "not_extracted_no_activity_inference"},
                        "purpose": item.get("purpose", "bounded_field_repair")}
                    record["extensions"]["code_molecular_editing"] = new_ext
                    ex = record["extensions"]["extraction"]
                    ex.setdefault("unresolved_fields", []).extend(unresolved)
                    if any(w["linkage_status"] == "page_only_entry_linkage_pending" for w in source_windows):
                        ex["unresolved_fields"].append({"field": "source_entry_linkage",
                            "reason": "Source hash and PDF page verified mechanically; entry/structure/yield correspondence still needs review."})
                    checks = check_structures(record)
                    errors = upstream.validate(record)
                    if errors:
                        raise ValueError("original_ChemIR_validator: " + " | ".join(errors[:12]))
                    result = {"paper_key": item["paper_key"], "item_key": item["item_key"],
                        "base_record_hash": row["record_hash"] if row else None,
                        "record": record, "structure_checks": checks,
                        "new_reaction": base is None, "category": item.get("validation_category", role(record))}
                    atomic_write_json(target, {"dependencies": deps, "result": result, "payload_sha256": digest(result)})
                    reused = False
                # Always revalidate cached records against the real validator.
                if upstream.validate(result["record"]):
                    raise ValueError("cached_record_validation_failed")
                results.append(result)
                events.append({"paper_key": item["paper_key"], "item_key": item["item_key"], "status": "exported_pending_review",
                               "cache_hit": reused, "new_reaction": result["new_reaction"]})
            except Exception as exc:
                failure = {"paper_key": item["paper_key"], "item_key": item["item_key"], "status": "failed_pending_review",
                           "error_type": type(exc).__name__, "reason": str(exc)[:1600]}
                failures.append(failure)
                events.append(failure)
            # Durable per-item checkpoint: successful earlier work survives later failure.
            atomic_write_jsonl(out / "progress.jsonl", events)
        # Recover source/method indexes on an all-cache-hit resume without reparsing.
        for result in results:
            for w in result["record"]["extensions"]["code_molecular_editing"]["source_windows"]:
                source(w["source"])
        for key in sorted({i["method_key"] for i in plan if i.get("method_key")}):
            method(key)
        return export(cfg, upstream, rows, assets, results, failures, events, indexes, method_cache,
                      model.stats(), parse_hits, baseline)


def export(cfg, upstream, rows, assets, results, failures, events, indexes, methods, stats, parse_hits, baseline):
    out = Path(cfg["output_dir"])
    import shutil
    for result in results:
        for w in result["record"]["extensions"]["code_molecular_editing"]["source_windows"]:
            if w.get("image_path"):
                target = out / "evidence_images" / Path(w["image_path"]).name
                target.parent.mkdir(exist_ok=True)
                if Path(w["image_path"]).resolve() != target.resolve():
                    shutil.copy2(w["image_path"], target)
                w["image_path"] = str(target)
    atomic_write_jsonl(out / "chemir_candidates.jsonl", [r["record"] for r in results])
    atomic_write_jsonl(out / "patch_manifest.jsonl", [{"paper_key": r["paper_key"], "reaction_id": r["record"]["reaction_id"],
        "base_record_hash": r["base_record_hash"], "proposed_hash": upstream.manage.record_hash(r["record"]),
        "new_reaction": r["new_reaction"]} for r in results])
    atomic_write_jsonl(out / "source_index.jsonl", indexes)
    atomic_write_jsonl(out / "methods.jsonl", methods.values())
    atomic_write_jsonl(out / "failures.jsonl", failures)
    atomic_write_jsonl(out / "structure_checks.jsonl", [{"paper_key": r["paper_key"], "reaction_id": r["record"]["reaction_id"],
                                                        **r["structure_checks"]} for r in results])
    review, conflicts = [], []
    for result in results:
        r = result["record"]
        ex = r["extensions"].get("extraction", {})
        review.append({"paper_key": result["paper_key"], "reaction_id": r["reaction_id"], "review_status": "pending",
                       "human_verified": False, "unresolved_fields": ex.get("unresolved_fields", []),
                       "structure_checks": result["structure_checks"], "category": result["category"]})
        for conflict in ex.get("conflicts", []):
            conflicts.append({"paper_key": result["paper_key"], "reaction_id": r["reaction_id"], **conflict})
    atomic_write_jsonl(out / "review_queue.jsonl", review)
    atomic_write_jsonl(out / "conflicts.jsonl", conflicts)
    atomic_write_json(out / "model_usage.json", stats)
    # Shared species index retains exact source and record identities; no name-based merging.
    compounds = []
    for row in rows:
        if row["paper_key"] not in {a["paper_key"] for a in assets}:
            continue
        rec = json.loads(row["record_json"])
        for s in rec["species"]:
            compounds.append({"paper_key": row["paper_key"], "reaction_id": rec["reaction_id"],
                "species_id": s["species_id"], "name": s["name"], "smiles": s["smiles"],
                "identity_basis": "existing_database_unmodified", "source_record_hash": row["record_hash"]})
    atomic_write_jsonl(out / "compound_index.jsonl", compounds)
    coverage = []
    for paper in sorted({r["paper_key"] for r in rows} | {a["paper_key"] for a in assets}):
        n = sum(r["paper_key"] == paper for r in rows)
        succeeded = [r for r in results if r["paper_key"] == paper]
        failed = [f for f in failures if f["paper_key"] == paper]
        repaired = sum(not r["new_reaction"] for r in succeeded)
        attempted_existing = sum(bool(i.get("base_reaction_id")) for i in json.loads((out / "plan.json").read_text())["planned_tasks"] if i["paper_key"] == paper and i["plan_status"] == "ready")
        pdfs = [Path(a["path"]).name for a in assets if a["paper_key"] == paper]
        coverage.append({"paper_key": paper, "discovered_existing_records": n,
            "new_reactions_extracted": sum(r["new_reaction"] for r in succeeded), "field_repair_candidates": repaired,
            "skipped_existing_records": n - attempted_existing, "failed_tasks": len(failed),
            "pending_review_records": len(succeeded), "source_page_candidates": sum(i["source"].startswith(paper + "/") for i in indexes),
            "available_pdfs": len(pdfs), "full_paper_and_si_available": "paper.pdf" in pdfs and any(
                p == "supporting_information.pdf" or "MOESM1_ESM" in p for p in pdfs),
            "unprocessed_source_entries": "NOT_ENUMERATED_IMAGE_AND_TEXT_ENTRY_DISCOVERY_PENDING",
            "coverage_status": "bounded_repair_only_not_full_paper_extraction"})
    with (out / "coverage.csv").open("w", newline="", encoding="utf-8-sig") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(coverage[0]))
        writer.writeheader(); writer.writerows(coverage)
    report = {"version": VERSION, "source_record_set_sha256": baseline,
        "existing_records": len(rows), "packages": len(coverage), "planned_tasks": len(events),
        "exported_pending_review": len(results), "new_reactions_extracted": sum(r["new_reaction"] for r in results),
        "field_repair_candidates": sum(not r["new_reaction"] for r in results), "failed_tasks": len(failures),
        "conflicts_retained": len(conflicts), "cache_reused_tasks": sum(e.get("cache_hit", False) for e in events),
        "parsed_pdf_cache_hits": parse_hits, "source_pdf_count_with_indexes": len({i["source"] for i in indexes}),
        "shared_methods_extracted": len(methods), "original_schema_validation": "passed_for_all_exported_records",
        "records_with_new_local_source_facts": sum(bool(r["record"]["extensions"]["code_molecular_editing"]["new_source_facts"]) for r in results),
        "provenance_only_candidates": sum(not bool(r["record"]["extensions"]["code_molecular_editing"]["new_source_facts"]) for r in results),
        "ocr_source_windows": sum("ocr_dependencies" in w for r in results for w in r["record"]["extensions"]["code_molecular_editing"]["source_windows"]),
        "assistant_visual_transcriptions": sum("visual_transcription" in w for r in results for w in r["record"]["extensions"]["code_molecular_editing"]["source_windows"]),
        "human_verified_records": 0, "scientifically_authorized_records": 0, "model": stats,
        "source_database_modified": False, "output": str(out)}
    atomic_write_json(out / "summary.json", report)
    # A reviewable local report, with direct PDF page navigation; no review state
    # can be submitted or silently promoted from this read-only viewer.
    cards = []
    for result in results:
        r = result["record"]
        ext = r["extensions"]["code_molecular_editing"]
        links = []
        for w in ext["source_windows"]:
            href = "sources/" + w["source"] + "#page=" + str(w["page"])
            asset = next(a for a in assets if a["path"] == w["source"])
            if asset.get("local_file"):
                href = Path(asset["local_file"]).as_uri() + "#page=" + str(w["page"])
            link = f'<a href="{html.escape(href, quote=True)}">{html.escape(Path(w["source"]).name)} · PDF {w["page"]}</a>'
            if w.get("image_path"):
                link += f'<br><img alt="原图局部，待人工核验" src="evidence_images/{html.escape(Path(w["image_path"]).name)}">'
            links.append(link)
        review_data = {"新增局部抽取": ext["new_source_facts"], "冲突": r["extensions"]["extraction"].get("conflicts", []),
                       "未决字段": r["extensions"]["extraction"].get("unresolved_fields", []), "结构检查": result["structure_checks"]}
        cards.append(f'<article><h2>{html.escape(r["reaction_id"])}</h2><p>{html.escape(result["paper_key"])}</p>'
                     f'<p>待复核 · 原库状态：{html.escape(str(ext["upstream_curation_status"]))} · 当前导出：draft</p>'
                     + '<p>' + ' · '.join(links) + '</p><details><summary>查看提取、冲突及结构检查</summary><pre>'
                     + html.escape(json.dumps(review_data, ensure_ascii=False, indent=2)) + '</pre></details></article>')
    (out / "review.html").write_text('<!doctype html><html lang="zh-CN"><meta charset="utf-8"><title>C.O.D.E. 分子编辑待复核</title>'
        '<style>body{font:16px/1.6 sans-serif;max-width:1100px;margin:40px auto;padding:0 24px;background:#f7f8fa;color:#182435}'
        'article{background:white;border:1px solid #d7dce2;border-radius:8px;padding:22px;margin:20px 0}h2{font-size:20px}'
        'a{color:#005da8}pre{white-space:pre-wrap;overflow-wrap:anywhere;font-size:13px}img{max-width:360px}</style>'
        '<h1>分子编辑文献提取：待复核记录</h1><p>此报告不授予人工审核、化学正确性或训练准入状态。结构继承与本次抽取分别记录。</p>'
        f'<p>导出 {len(results)} 条候选；新增反应 {report["new_reactions_extracted"]}；失败任务 {len(failures)}。</p>'
        + ''.join(cards) + '</html>', encoding="utf-8")
    return report


def integrate_snapshot(cfg, *, target):
    """Apply exported repairs through the original safe API in a separate snapshot.

    The authoritative source and its audit statuses are untouched. Its prior
    versions remain in the integrated copy too. CAS checking prevents stale repairs.
    """
    upstream = ChemIR(cfg["upstream_database"])
    target = Path(target).resolve()
    source = Path(cfg["input_db"]).resolve()
    if target == source or target.exists():
        raise ValueError("integration requires a new, separate database path")
    out = Path(cfg["output_dir"])
    candidates = list(iter_jsonl(out / "chemir_candidates.jsonl"))
    patches = list(iter_jsonl(out / "patch_manifest.jsonl"))
    if not candidates or len(candidates) != len(patches):
        raise ValueError("complete non-empty export required before integration")
    target.parent.mkdir(parents=True, exist_ok=True)
    stage = target.with_suffix(target.suffix + ".building")
    if stage.exists():
        raise ValueError("interrupted integration snapshot requires explicit inspection")
    # Preflight everything before creating or mutating the snapshot.
    with readonly(source) as con:
        for record, patch in zip(candidates, patches):
            if record["reaction_id"] != patch["reaction_id"] or upstream.manage.record_hash(record) != patch["proposed_hash"]:
                raise ValueError("export manifest drift")
            if upstream.validate(record):
                raise ValueError("export fails upstream validator")
            if patch["new_reaction"]:
                found = con.execute("SELECT 1 FROM reactions WHERE paper_key=? AND reaction_id=?", (patch["paper_key"], patch["reaction_id"])).fetchone()
                if found:
                    raise ValueError("new reaction already exists")
                continue
            current = upstream.manage.get_record(con, patch["reaction_id"], patch["paper_key"])
            if current["record_hash"] != patch["base_record_hash"]:
                raise ValueError("source changed since export")
        with sqlite3.connect(stage) as dest:
            con.backup(dest)
    try:
        con = upstream.manage.connect(stage, Path(cfg["upstream_database"]).parent)
        with upstream.manage.operation_lock(stage):
            changed = []
            new = [(r, p) for r, p in zip(candidates, patches) if p["new_reaction"]]
            if new:
                staging = out / "integration_staging"
                if staging.exists():
                    raise ValueError("integration staging already exists; inspect interrupted work")
                grouped = defaultdict(list)
                for record, patch in new:
                    grouped[patch["paper_key"]].append(record)
                for paper, items in grouped.items():
                    if not paper.startswith("Molecular_Editing/papers/") or ".." in Path(paper).parts:
                        raise ValueError("unsafe new paper key")
                    atomic_write_jsonl(staging / paper / "reaction_records/all_records.jsonl", items)
                # Include locally registered source bytes in original commit boundary.
                import shutil
                for package in cfg.get("local_packages", []):
                    if package["paper_key"] in grouped:
                        for s in package["sources"]:
                            shutil.copy2(s["file"], staging / package["paper_key"] / Path(s["file"]).name)
                upstream.manage.commit_staging(con, staging)
                changed.extend({"reaction_id": r["reaction_id"], "new_reaction": True} for r, p in new)
            for record, patch in zip(candidates, patches):
                if patch["new_reaction"]:
                    continue
                changed.append(upstream.manage.edit_record(con, Path(cfg["upstream_database"]).parent,
                    patch["reaction_id"], record, paper=patch["paper_key"]))
            con.execute("PRAGMA wal_checkpoint(TRUNCATE)")
            quick = con.execute("PRAGMA quick_check").fetchone()[0]
            if quick != "ok":
                raise ValueError("integration SQLite quick_check failed")
            for record, patch in zip(candidates, patches):
                stored = upstream.manage.get_record(con, patch["reaction_id"], patch["paper_key"])
                if stored["record_hash"] != patch["proposed_hash"]:
                    raise ValueError("integrated record differs from export")
        con.close()
        stage.replace(target)
    except Exception:
        # Preserve the .building artifact for diagnosis; do not claim success.
        raise
    report = {"database": str(target), "source_database": str(source), "source_database_modified": False,
              "safe_api": "upstream.manage.edit_record / commit_staging", "changed": len(changed), "status": "pending_review_draft",
              "original_versions_preserved": True, "sqlite_quick_check": quick}
    atomic_write_json(out / "integration.json", report)
    return report
