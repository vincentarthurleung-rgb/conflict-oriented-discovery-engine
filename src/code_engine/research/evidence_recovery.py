"""Recover unprivileged source candidates through explicit references only.

This module never fills an experimental field or upgrades an authority status.
Separate spans remain separate quotations. Table layout alone is not evidence
that a dose, time, assay, or measurement belongs to an experimental arm.
"""
from __future__ import annotations

import hashlib
import re

from .storage import digest

VERSION = "source_evidence_recovery_v2"
_FIGURE = re.compile(r"\b(?:Figure|Fig\.|Table|Tab\.)\s+[Ss]?[0-9]+[A-Za-z]?(?![A-Za-z0-9])")
_EXPERIMENT = re.compile(r"\b(?:Experiment|Exp\.)\s+[A-Za-z]?[0-9]+[A-Za-z]?(?![A-Za-z0-9])")
_LOCAL_MAPPING_ERRORS = frozenset({"masked_identity_span_is_not_verbatim_scientific_evidence",
    "evidence_points_into_controller_prefix", "window_evidence_offset_mismatch",
    "table_formatting_or_cross_cell_span_is_not_verbatim_scientific_evidence",
    "structural_source_span_bounds_invalid", "recovery_source_span_bounds_invalid",
    "recovery_masked_identity_is_not_verbatim_evidence"})


def expand_window_from_explicit_links(article, window, *, source_sha256, max_chars=16000):
    """Enrich one V2 extraction request; no second call and no field inference.

    Returns ``{window, expanded, diagnostics}``. Only a unique Methods region
    explicitly naming an exact source-quoted Figure/Table/Experiment reference
    can be added. An XML ``headers`` ID can add a separate exact header cell for
    a data cell already covered by the current window. All added fragments keep
    their original source coordinate space and receive a new bound window ID.
    Ambiguous references, unsupported layouts and size overflow remain visible
    diagnostics and leave their unadded evidence unknown.
    """
    if not re.fullmatch(r"[0-9a-f]{64}", source_sha256):
        raise ValueError("recovery_source_digest_invalid")
    if type(max_chars) is not int or not 1 <= max_chars <= 60000:
        raise ValueError("recovery_window_budget_invalid")
    if article.get("blinding_character_map"):
        from .blind_source_projection import verify_projection
        verify_projection(article)
    elif article.get("source_view_contract") or article.get("table_source_projection"):
        from code_engine.fulltext.structural_table_source import verify_structural_source_view
        verify_structural_source_view(article)
    sections = article["sections"]
    fragments = [dict(f) for f in window.get("fragments", [window])]
    diagnostics = []
    if not fragments:
        raise ValueError("recovery_window_fragments_empty")
    for f in fragments:
        index = f.get("section_index")
        if index is None:
            return {"window": window, "expanded": False, "diagnostics": [{"reason": "abstract_fragment_not_recovery_eligible"}]}
        if type(index) is not int or not 0 <= index < len(sections):
            raise ValueError("recovery_window_section_binding_invalid")
        section = sections[index]
        a, b = f["source_char_start"], f["source_char_end"]
        from code_engine.discovery.ai_review_shadow import content_hash
        expected_region = section.get("source_region_id") or content_hash([source_sha256, index])
        if (type(a) is not int or type(b) is not int or not 0 <= a < b <= len(section["text"]) or
                f["text"] != section["text"][a:b] or f.get("text_sha256") != _sha(f["text"]) or
                f["region_id"] != expected_region or f.get("source_xpath") != section.get("source_xpath") or
                f.get("paragraph_id") != section.get("paragraph_id", expected_region)):
            raise ValueError("recovery_window_source_binding_drift")
    if window["text"] != "\n\n".join(f["text"] for f in fragments):
        raise ValueError("recovery_window_fragment_text_drift")
    covered_indices = {f["section_index"] for f in fragments}
    refs = sorted({m.group(0) for f in fragments for pattern in (_FIGURE, _EXPERIMENT)
                   for m in pattern.finditer(f["text"])})
    added = []

    def already_covered(index, start, end):
        return any(f["section_index"] == index and f["source_char_start"] <= start and end <= f["source_char_end"]
                   for f in fragments + added)

    def append_fragment(index, start, end, role, basis):
        if already_covered(index, start, end):
            return
        sec = sections[index]
        text = sec["text"][start:end]
        if not text:
            return
        if sum(len(f["text"]) for f in fragments + added) + 2 * (len(fragments + added)) + len(text) > max_chars:
            diagnostics.append({"reason": "linked_source_exceeds_request_window_budget", "section_index": index, "basis": basis})
            return
        sid = sec.get("source_region_id")
        if not sid:
            # Use the same deterministic region identity as plan_windows.
            from code_engine.discovery.ai_review_shadow import content_hash
            sid = content_hash([source_sha256, index])
        value = {"window_id": "linked_fragment_" + digest([VERSION, source_sha256, sid, start, end, _sha(text)])[:24],
            "region_id": sid, "section_index": index, "section_title": sec.get("section_title", ""),
            "source_xpath": sec.get("source_xpath"), "paragraph_id": sec.get("paragraph_id", sid),
            "source_char_start": start, "source_char_end": end, "text": text, "text_sha256": _sha(text),
            "overlap_previous_chars": 0, "source_role": role, "evidence_recovery_basis": basis}
        if article.get("source_view_contract"):
            if not article.get("article_path"):
                raise ValueError("recovery_structural_source_artifact_required")
            value["structural_source_artifact"] = {"path": article["article_path"], "sha256": source_sha256}
        added.append(value)

    structural_regions = article.get("table_source_projection", {}).get("regions", [])
    for ref in refs:
        pattern = re.compile(r"(?<![A-Za-z0-9])" + re.escape(ref) + r"(?![A-Za-z0-9])")
        matches = [i for i, sec in enumerate(sections) if i not in covered_indices and
                   "method" in sec.get("section_title", "").casefold() and pattern.search(sec["text"])]
        if len(matches) > 1:
            diagnostics.append({"reason": "explicit_methods_reference_ambiguous", "reference": ref, "section_indices": matches})
        elif matches:
            index = matches[0]
            if any(r["source_region_id"] == sections[index].get("source_region_id") for r in structural_regions):
                diagnostics.append({"reason": "linked_methods_table_requires_explicit_cell_links", "reference": ref, "section_index": index})
            else:
                append_fragment(index, 0, len(sections[index]["text"]), "linked_methods",
                    {"rule": "unique_exact_source_reference_v2", "reference": ref})
    # Structural headers cannot be inferred from a row/column coordinate.
    for region in structural_regions:
        indices = [i for i, sec in enumerate(sections) if sec.get("source_region_id") == region["source_region_id"]]
        if len(indices) != 1:
            raise ValueError("recovery_table_region_binding_invalid")
        index = indices[0]
        for table in region.get("tables", []):
            header_ids = {}
            for c in table["cells"]:
                cid = c.get("attributes", {}).get("id")
                if cid:
                    header_ids.setdefault(cid, []).append(c)
            for cell in table["cells"]:
                if not any(f["section_index"] == index and f["source_char_start"] < cell["end"] and
                           cell["start"] < f["source_char_end"] for f in fragments):
                    continue
                for hid in (cell.get("headers_raw") or "").split():
                    targets = header_ids.get(hid, [])
                    if len(targets) != 1:
                        diagnostics.append({"reason": "table_header_id_missing_or_ambiguous", "header_id": hid})
                        continue
                    header = targets[0]
                    try:
                        _source_span(article, index, header["start"], header["end"], source_sha256)
                    except ValueError as error:
                        if str(error) not in _LOCAL_MAPPING_ERRORS:
                            raise
                        diagnostics.append({"reason": str(error), "header_id": hid})
                        continue
                    append_fragment(index, header["start"], header["end"], "linked_table_header",
                        {"rule": "explicit_xml_headers_v2", "header_id": hid,
                         "source_cell_xpath": cell["source_xpath"], "header_cell_xpath": header["source_xpath"]})
    if not added:
        return {"window": window, "expanded": False, "diagnostics": diagnostics}
    from code_engine.discovery.ai_review_shadow import content_hash
    combined = fragments + added
    wid = "window_" + content_hash([VERSION, source_sha256, window["window_id"],
        [{k: f.get(k) for k in ("region_id", "source_char_start", "source_char_end", "text_sha256", "source_role", "evidence_recovery_basis")} for f in combined]])[:24]
    expanded = {"window_id": wid, "section_title": window["section_title"],
        "text": "\n\n".join(f["text"] for f in combined), "fragments": combined,
        "evidence_recovery_contract": VERSION, "original_window_id": window["window_id"],
        "source_sha256": source_sha256, "recovery_diagnostics": diagnostics}
    expanded["text_sha256"] = _sha(expanded["text"])
    return {"window": expanded, "expanded": True, "diagnostics": diagnostics}


def _sha(text):
    return hashlib.sha256(text.encode()).hexdigest()


def _source_span(article, index, start, end, source_sha256):
    section = article["sections"][index]
    text = section["text"]
    if type(start) is not int or type(end) is not int or not 0 <= start < end <= len(text):
        raise ValueError("recovery_source_span_bounds_invalid")
    result = {"section_index": index, "region_id": section.get("source_region_id") or section.get("section_id"),
        "source_xpath": section.get("source_xpath"), "char_start": start, "char_end": end,
        "text": text[start:end], "text_hash": _sha(text[start:end]),
        "source_section_text_sha256": _sha(text), "source_sha256": source_sha256,
        "coordinate_space": "exact_source_ArticleJSON_section_unicode_chars"}
    if article.get("source_view_contract") or article.get("table_source_projection"):
        from code_engine.fulltext.structural_table_source import resolve_structural_source_span
        # The blinded view has its own verified coordinate map. Never quote a
        # replacement character or claim a controller separator as original.
        original = article
        if article.get("blinding_character_map"):
            from .blind_source_projection import verify_projection
            original, _ = verify_projection(article)
        if "█" in result["text"]:
            raise ValueError("recovery_masked_identity_is_not_verbatim_evidence")
        traced = resolve_structural_source_span(original, result["region_id"], start, end)
        if traced["text"] != result["text"]:
            raise ValueError("recovery_structural_source_span_drift")
        result["structural_source_lineage"] = traced
    result["evidence_candidate_id"] = "recovery:" + digest(result)
    return result


def recover_evidence_candidates(formal, article, window=None, *, source_sha256, explicit_links=()):
    """Return separately anchored candidates without modifying ``formal``.

    A reference must be quoted in the observation's original evidence. Exact
    experiment labels / figure labels can retrieve other regions mentioning the
    same label; retrieval remains review-required, including whether the label
    actually identifies the same experiment. An explicit link must bind the
    observation, source digest, already quoted reference, target section digest,
    and exact target character interval. Table headers use XML ``headers`` IDs,
    never a nearest-cell or row-adjacency heuristic.
    """
    if formal.get("provenance", {}).get("fulltext_source_hash") != source_sha256:
        raise ValueError("recovery_source_binding_mismatch")
    if not re.fullmatch(r"[0-9a-f]{64}", source_sha256):
        raise ValueError("recovery_source_digest_invalid")
    if article.get("blinding_character_map"):
        from .blind_source_projection import verify_projection
        verify_projection(article)
    elif article.get("source_view_contract") or article.get("table_source_projection"):
        from code_engine.fulltext.structural_table_source import verify_structural_source_view
        verify_structural_source_view(article)
    native = formal.get("provenance", {}).get("evidence_spans", [])
    original_quotes = [span["text"] for span in native]
    labels = set()
    for quote in original_quotes:
        labels.update(m.group(0) for m in _FIGURE.finditer(quote))
        labels.update(m.group(0) for m in _EXPERIMENT.finditer(quote))
    spans, links, unresolved = {}, [], []
    sections = article["sections"]
    window_indices = ({f.get("section_index") for f in window.get("fragments", [window])}
                      if window else set())

    def add(index, start, end, basis, reference):
        try:
            span = _source_span(article, index, start, end, source_sha256)
        except ValueError as error:
            if str(error) not in _LOCAL_MAPPING_ERRORS:
                raise
            unresolved.append({"section_index": index, "reason": str(error), "basis": basis})
            return
        spans[span["evidence_candidate_id"]] = span
        links.append({"target_evidence_candidate_id": span["evidence_candidate_id"], "link_type": basis,
            "source_reference_text": reference, "observation_id": formal["observation_id"],
            "experimental_arm_assignment": "REQUIRES_SOURCE_BOUNDED_REVIEW"})

    for index, section in enumerate(sections):
        if index in window_indices:
            continue
        matches = [label for label in sorted(labels) if re.search(
            r"(?<![A-Za-z0-9])" + re.escape(label) + r"(?![A-Za-z0-9])", section["text"])]
        if not matches:
            continue
        structural = next((r for r in article.get("table_source_projection", {}).get("regions", [])
                           if r["source_region_id"] == section.get("source_region_id")), None)
        if structural:
            # Do not turn the formatted table row into one fabricated quote.
            for segment in structural["segments"]:
                if segment.get("original_source_text") and any(label in section["text"][segment["start"]:segment["end"]] for label in matches):
                    add(index, segment["start"], segment["end"], "exact_reference_same_table_candidate", matches)
        else:
            add(index, 0, len(section["text"]), "exact_experiment_or_figure_reference_candidate", matches)
    # Header relations are explicit JATS/XHTML ID references, not physical
    # alignment. Resolve only cells already identified by exact native offsets.
    if window and article.get("table_source_projection"):
        from code_engine.fulltext.source_windows import mapped_evidence_segments, extraction_block
        block = extraction_block(window, article.get("pmcid", ""), article.get("pmid", ""))
        for quote in native:
            try:
                mapped = mapped_evidence_segments(window, quote, block=block)
            except ValueError as error:
                if str(error) not in _LOCAL_MAPPING_ERRORS:
                    raise
                unresolved.append({"reason": str(error), "basis": "native_table_mapping"})
                continue
            for part in mapped:
                for region in article["table_source_projection"]["regions"]:
                    if region["source_region_id"] != part["region_id"]:
                        continue
                    for table in region.get("tables", []):
                        id_cells = {}
                        for cell in table["cells"]:
                            cid = cell.get("attributes", {}).get("id")
                            if cid:
                                id_cells.setdefault(cid, []).append(cell)
                        cells = [c for c in table["cells"] if c["start"] <= part["char_start"] < part["char_end"] <= c["end"]]
                        for cell in cells:
                            for header_id in (cell.get("headers_raw") or "").split():
                                headers = id_cells.get(header_id, [])
                                if len(headers) != 1:
                                    unresolved.append({"reason": "table_header_id_missing_or_ambiguous", "header_id": header_id})
                                    continue
                                header = headers[0]
                                add(part["section_index"], header["start"], header["end"], "explicit_xml_table_header_candidate",
                                    {"source_cell_xpath": cell["source_xpath"], "header_id": header_id,
                                     "header_cell_xpath": header["source_xpath"], "native_evidence_span_id": quote["evidence_span_id"]})
    for link in explicit_links:
        try:
            if (link["observation_id"] != formal["observation_id"] or
                    link["source_sha256"] != source_sha256 or
                    link["reference_text"] not in labels or
                    link["link_type"] not in {"explicit_methods_reference", "explicit_experiment_reference"}):
                raise ValueError("recovery_explicit_link_binding_mismatch")
            index = link["target_section_index"]
            if type(index) is not int or not 0 <= index < len(sections):
                raise ValueError("recovery_explicit_link_section_invalid")
            if link["target_section_sha256"] != _sha(sections[index]["text"]):
                raise ValueError("recovery_explicit_link_section_drift")
            # A self-reported pointer cannot manufacture a scientific link: the
            # exact reference itself must occur inside the target quotation.
            start, end = link["target_char_start"], link["target_char_end"]
            target = sections[index]["text"][start:end]
            if not link["reference_text"] or link["reference_text"] not in target:
                raise ValueError("recovery_explicit_target_reference_missing")
            add(index, start, end, link["link_type"], link["reference_text"])
        except (KeyError, TypeError, ValueError) as error:
            unresolved.append({"reason": str(error), "basis": "explicit_link_rejected"})
    return {"schema_version": VERSION, "observation_id": formal["observation_id"],
        "source_sha256": source_sha256, "candidate_spans": list(spans.values()),
        "candidate_links": links, "unresolved": unresolved,
        "field_values_modified": False, "scientific_authorization": False}
