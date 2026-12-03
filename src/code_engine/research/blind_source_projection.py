"""Local, length-preserving identity blinding of a verified original handoff.

This is a new derived view, never a replacement for canonical source bytes.
Unmasked spans map one-to-one back to original source coordinates; a span that
touches a mask cannot be used as a verbatim scientific quotation.
"""
from __future__ import annotations

import copy
import hashlib
import json
from pathlib import Path
import re
import xml.etree.ElementTree as ET

from code_engine.construction import handoff_adapter as adapter
from code_engine.fulltext.source_windows import jats_source_view

VERSION = "verified_identity_blinding_projection_v1"
IDENTIFIER = re.compile(r"\bPMC[0-9]+\b|\b10\.[0-9]{4,9}/\S+", re.I)
MASK = "█"


def _hash(raw):
    return hashlib.sha256(raw.encode("utf-8") if isinstance(raw, str) else raw).hexdigest()


def _write(path, value):
    raw = adapter.canonical(value) + b"\n"
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        if path.read_bytes() != raw:
            raise ValueError("immutable_blinding_projection_drift")
    else:
        with path.open("xb") as stream:
            stream.write(raw)
        path.chmod(0o600)
    return {"path": str(path.resolve()), "sha256": _hash(raw)}


def _patterns(identity):
    # Mask PMIDs only if they are the exact source PMID. General numeric spans
    # remain untouched; DOI/PMC patterns match all identities in visible text.
    patterns = [IDENTIFIER]
    if identity.get("pmid"):
        patterns.append(re.compile(r"(?<!\w)" + re.escape(str(identity["pmid"])) + r"(?!\w)"))
    return patterns


def mask_text(text, identity):
    intervals = []
    for pattern in _patterns(identity):
        intervals.extend((m.start(), m.end()) for m in pattern.finditer(text))
    merged = []
    for start, end in sorted(intervals):
        if merged and start <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], end)
        else:
            merged.append([start, end])
    chars = list(text)
    for start, end in merged:
        chars[start:end] = MASK * (end - start)
    masked = "".join(chars)
    if len(masked) != len(text) or any(p.search(masked) for p in _patterns(identity)):
        raise ValueError("CONSTRUCTION_IDENTITY_REVIEW_REQUIRED")
    return masked, [{"start": a, "end": b, "original_sha256": _hash(text[a:b]),
                     "projected_sha256": _hash(masked[a:b])} for a, b in merged]


def _sanitized_xml(normalized, identity):
    root = ET.fromstring(normalized)
    # Flatten only evidence elements. The same frozen node_text normalization
    # used by the old constructor preserves scientific text and inline labels.
    def visit(node):
        name = adapter.construction.local(node.tag)
        if name in ("p", "caption", "abstract", "title"):
            text = adapter.construction.node_text(node)
            text, _ = mask_text(text, identity)
            for child in list(node):
                node.remove(child)
            node.text = text
            return
        for child in node:
            visit(child)
    visit(root)
    return ET.tostring(root, encoding="utf-8")


def recover_verified_handoff(config, token_authority, output_root):
    """Verify the complete original authority chain, then create a local view.

    Uses no acquisition transport, source journal mutation or budget operation.
    Callers may resolve UNKNOWN download slots only against this verified local
    artifact via their controlled ledger transaction, never from a status flag.
    """
    bundle = adapter.load_verified_evidence_bundle(config)
    source, normalized, body = adapter._validate_bundle(bundle)
    token = adapter.validate_opaque_source_token(token_authority, bundle, config.repository_root)
    identity = {k: config.expected_identity[k] for k in ("pmid", "pmcid", "doi")}
    namespace = _hash(adapter.canonical({"version": VERSION, "handoff": bundle["handoff_sha256"],
                                        "token": token}))
    root = Path(output_root).resolve() / namespace
    # The original view is built from the verified original normalized bytes.
    original_path = Path(bundle["normalized_jats_reference"]["artifact_path"])
    if not original_path.is_absolute():
        original_path = Path(config.repository_root) / original_path
    original = jats_source_view(original_path, identity)
    projected = copy.deepcopy(original)
    mappings = []
    for before, after in zip(original["sections"], projected["sections"]):
        after["text"], redactions = mask_text(before["text"], identity)
        after["section_title"], _ = mask_text(before.get("section_title", ""), identity)
        after["text_sha256"] = _hash(after["text"])
        mappings.append({"region_id": before["source_region_id"], "source_xpath": before["source_xpath"],
            "characters": len(before["text"]), "original_sha256": _hash(before["text"]),
            "projected_sha256": _hash(after["text"]), "redactions": redactions,
            "coordinate_map": "identity_unicode_character_offsets"})
    # Titles and identifiers remain controller-private ArticleJSON metadata, as
    # before; model evidence is exclusively the projected sections/document.
    projected["source_format"] = "blinded_complete_jats_region_view_v1"
    projected["blinding_projection_version"] = VERSION
    original_ref = _write(root / "original_source_view.json", original)
    map_value = {"schema_version": VERSION, "original_source": original_ref,
                 "original_normalized_jats": copy.deepcopy(bundle["normalized_jats_reference"]),
                 "handoff_sha256": bundle["handoff_sha256"], "regions": mappings,
                 "masked_spans_are_not_verbatim_evidence": True, "scientific_authorization": False}
    map_ref = _write(root / "identity_character_map.json", map_value)
    projected["blinding_character_map"] = map_ref
    projected["article_path"] = str(root / "article_text.json")
    article_ref = _write(root / "article_text.json", projected)
    # Rerun the unchanged old leakage gate on the new local representation.
    sanitized = _sanitized_xml(normalized, identity)
    document = adapter.construction.build_construction_document(sanitized, token)
    adapter.validate_construction_document(document, token)
    if IDENTIFIER.search(document["body_text"] + " " + document["abstract_text"]):
        raise ValueError("CONSTRUCTION_IDENTITY_REVIEW_REQUIRED")
    envelope = {"schema_version": "VerifiedConstructionInputV1", "construction_document": document,
        "construction_document_sha256": _hash(adapter.canonical(document)),
        "controller_private_provenance": {
            "pilot_root_sha256": bundle["pilot_root_sha256"], "handoff_sha256": bundle["handoff_sha256"],
            "handoff_reference": copy.deepcopy(bundle["handoff_reference"]),
            "source_identity": copy.deepcopy(bundle["expected_identity"]),
            "terminal": copy.deepcopy(source["terminal"]), "source_reference": copy.deepcopy(source["source_reference"]),
            "capture_reference": copy.deepcopy(source["capture"]), "gate_reference": copy.deepcopy(source["gates"]),
            "raw_jats_reference": copy.deepcopy(source["raw_artifact"]),
            "normalized_jats_reference": copy.deepcopy(source["outputs"]["normalized_jats"]),
            "canonical_body_reference": copy.deepcopy(source["outputs"]["canonical_body"]),
            "canonical_body_sha256_revalidated": _hash(body), "opaque_source_token": token,
            "opaque_source_token_sha256": token_authority["opaque_source_token_sha256"],
            "opaque_source_token_authority": copy.deepcopy(token_authority["generation"]),
            "evidence_index_sha256": bundle["evidence_index_sha256"], "blinding_character_map": map_ref,
            "blinding_projection_version": VERSION},
        "model_visible_public_source_identity_fields": [], "builder_or_quality_result": False}
    adapter.verify_downstream_deterministic_consumer(envelope)
    envelope_ref = _write(root / "construction_envelope.json", envelope)
    audit = {"schema_version": VERSION, "status": "VERIFIED_LOCAL_BLINDING_RECOVERY",
             "verified_identity": identity, "handoff": bundle["handoff_reference"],
             "article": article_ref, "construction_envelope": envelope_ref, "character_map": map_ref,
             "masked_regions": sum(bool(r["redactions"]) for r in mappings),
             "source_downloads": 0, "model_calls": 0, "scientific_authorization": False}
    audit_ref = _write(root / "local_recovery_audit.json", audit)
    return {"status": "available", "acquisition_execution": "verified_local_blinding_projection",
            "article_path": article_ref["path"], "source_sha256": article_ref["sha256"],
            "handoff": {"path": bundle["handoff_reference"]["artifact_path"], "sha256": bundle["handoff_sha256"]},
            "construction_envelope": envelope_ref, "verified_identity": identity,
            "verification_basis": "NCBI_JATS_identity_binding", "blinding_character_map": map_ref,
            "local_recovery_audit": audit_ref,
            "redistribution": "Original license gate retained; separate public release assessment required"}


def verify_projection(article):
    ref = article.get("blinding_character_map")
    if not ref:
        raise ValueError("blinding_character_map_required")
    raw = Path(ref["path"]).read_bytes()
    if _hash(raw) != ref["sha256"]:
        raise ValueError("blinding_character_map_hash_drift")
    mapping = json.loads(raw)
    if mapping.get("schema_version") != VERSION:
        raise ValueError("blinding_character_map_version_invalid")
    source_ref = mapping["original_source"]
    source_raw = Path(source_ref["path"]).read_bytes()
    if _hash(source_raw) != source_ref["sha256"]:
        raise ValueError("blinding_original_source_hash_drift")
    original = json.loads(source_raw)
    identity = {k: original.get(k) for k in ("pmid", "pmcid", "doi")}
    xml_path = Path(original["original_xml_path"])
    xml_sha = _hash(xml_path.read_bytes())
    if (xml_sha != mapping["original_normalized_jats"]["sha256"] or
            xml_sha != original["original_xml_sha256"] or
            jats_source_view(xml_path, identity) != original):
        raise ValueError("blinding_original_normalized_source_drift")
    if len(article["sections"]) != len(original["sections"]) or len(mapping["regions"]) != len(original["sections"]):
        raise ValueError("blinding_region_count_drift")
    for after, before, region in zip(article["sections"], original["sections"], mapping["regions"]):
        expected, redactions = mask_text(before["text"], identity)
        if (after["text"] != expected or after["source_region_id"] != before["source_region_id"] or
                region["region_id"] != before["source_region_id"] or region["redactions"] != redactions or
                region["projected_sha256"] != _hash(expected) or region["original_sha256"] != _hash(before["text"])):
            raise ValueError("blinding_source_mapping_drift")
    return original, mapping


def trace_original_span(article, region_id, start, end, *, expected_projected_sha256):
    """Trace any span, including masked ones, without granting reuse authority."""
    original, mapping = verify_projection(article)
    for before, after, region in zip(original["sections"], article["sections"], mapping["regions"]):
        if region["region_id"] != region_id:
            continue
        if type(start) is not int or type(end) is not int or not 0 <= start < end <= len(before["text"]):
            raise ValueError("blinding_span_bounds_invalid")
        if _hash(after["text"][start:end]) != expected_projected_sha256:
            raise ValueError("blinding_projected_span_hash_drift")
        masked = any(start < r["end"] and end > r["start"] for r in region["redactions"])
        text = before["text"][start:end]
        if not masked and text != after["text"][start:end]:
            raise ValueError("blinding_verbatim_span_drift")
        return {"text": text, "text_hash": _hash(text), "char_start": start, "char_end": end,
                "source_xpath": before["source_xpath"], "region_id": region_id,
                "original_source": mapping["original_source"],
                "projected_text_sha256": expected_projected_sha256,
                "contains_masked_identity": masked, "verbatim_evidence_eligible": not masked,
                "coordinate_space": "original_ArticleJSON_section_unicode_chars",
                "scientific_authorization": False}
    raise ValueError("blinding_region_not_found")


def resolve_original_span(article, region_id, start, end, *, expected_projected_sha256):
    """Return an exact original span only if no identity mask is quoted."""
    result = trace_original_span(article, region_id, start, end,
                                 expected_projected_sha256=expected_projected_sha256)
    if result["contains_masked_identity"]:
        raise ValueError("masked_identity_span_is_not_verbatim_scientific_evidence")
    return result
