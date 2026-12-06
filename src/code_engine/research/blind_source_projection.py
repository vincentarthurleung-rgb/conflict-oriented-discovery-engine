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
OWN_IDENTITY_VERSION = "verified_own_identity_blinding_projection_v2"
TABLE_IDENTITY_VERSION = "verified_structural_source_blinding_projection_v3"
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


def mask_own_identity_text(text, identity):
    """Mask only exact current-source identifiers, retaining all other text.

    A DOI can be followed by a publisher's figure suffix glued to caption text
    by the frozen JATS node-text normalization. Only this bounded suffix is
    recognized; another DOI sharing a prefix is not the current source DOI.
    """
    intervals = []
    for kind in ('pmid', 'pmcid', 'doi'):
        value = identity.get(kind)
        if not value:
            continue
        suffix = r'(?![\w/-]|\.[0-9])'
        if kind == 'doi':
            suffix = r'(?=$|[\s\"<>),;\]}]|[.!?:](?!\w)|/fig-[1-9][0-9]*(?:Figure|(?=[\s\"<>),;\]}]|$)))'
        pattern = re.compile(r'(?<![\w])' + re.escape(str(value)) + suffix, re.I)
        intervals.extend((m.start(), m.end()) for m in pattern.finditer(text))
    chars = list(text)
    merged = []
    for start, end in sorted(intervals):
        if merged and start <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], end)
        else:
            merged.append([start, end])
    for start, end in merged:
        chars[start:end] = MASK * (end - start)
    masked = ''.join(chars)
    return masked, [{'start': start, 'end': end, 'original_sha256': _hash(text[start:end]),
                     'projected_sha256': _hash(masked[start:end])} for start, end in merged]


def _masker(version):
    if version == VERSION:return mask_text
    if version in (OWN_IDENTITY_VERSION,TABLE_IDENTITY_VERSION):return mask_own_identity_text
    raise ValueError('blinding_character_map_version_invalid')


def _sanitized_xml(normalized, identity, masker=mask_text):
    root = ET.fromstring(normalized)
    # Flatten only evidence elements. The same frozen node_text normalization
    # used by the old constructor preserves scientific text and inline labels.
    def visit(node):
        name = adapter.construction.local(node.tag)
        if name in ("p", "caption", "abstract", "title"):
            text = adapter.construction.node_text(node)
            text, _ = masker(text, identity)
            for child in list(node):
                node.remove(child)
            node.text = text
            return
        for child in node:
            visit(child)
    visit(root)
    return ET.tostring(root, encoding="utf-8")


def recover_verified_handoff(config, token_authority, output_root, *, projection_version=VERSION,
                             structural_tables=False):
    """Verify the complete original authority chain, then create a local view.

    Uses no acquisition transport, source journal mutation or budget operation.
    Callers may resolve UNKNOWN download slots only against this verified local
    artifact via their controlled ledger transaction, never from a status flag.
    """
    masker = _masker(projection_version)
    if structural_tables != (projection_version == TABLE_IDENTITY_VERSION):
        raise ValueError('structural_blinding_contract_mismatch')
    bundle = adapter.load_verified_evidence_bundle(config)
    source, normalized, body = adapter._validate_bundle(bundle)
    token = adapter.validate_opaque_source_token(token_authority, bundle, config.repository_root)
    identity = {k: config.expected_identity[k] for k in ("pmid", "pmcid", "doi")}
    namespace = _hash(adapter.canonical({"version": projection_version, "handoff": bundle["handoff_sha256"],
                                        "token": token}))
    root = Path(output_root).resolve() / namespace
    # The original view is built from the verified original normalized bytes.
    original_path = Path(bundle["normalized_jats_reference"]["artifact_path"])
    if not original_path.is_absolute():
        original_path = Path(config.repository_root) / original_path
    original = jats_source_view(original_path, identity,structural_tables=structural_tables)
    projected = copy.deepcopy(original)
    mappings = []
    for before, after in zip(original["sections"], projected["sections"]):
        after["text"], redactions = masker(before["text"], identity)
        after["section_title"], _ = masker(before.get("section_title", ""), identity)
        after["text_sha256"] = _hash(after["text"])
        mappings.append({"region_id": before["source_region_id"], "source_xpath": before["source_xpath"],
            "characters": len(before["text"]), "original_sha256": _hash(before["text"]),
            "projected_sha256": _hash(after["text"]), "redactions": redactions,
            "coordinate_map": "identity_unicode_character_offsets"})
    if structural_tables and any(IDENTIFIER.search(section['text']+' '+section.get('section_title',''))
                                  for section in projected['sections']):
        from code_engine.fulltext.structural_table_source import TableProjectionReviewRequired
        raise TableProjectionReviewRequired('structural_source_unmasked_identity_review_required')
    # Titles and identifiers remain controller-private ArticleJSON metadata, as
    # before; model evidence is exclusively the projected sections/document.
    projected["source_format"] = ("blinded_complete_jats_region_view_v3" if projection_version == TABLE_IDENTITY_VERSION else
                                  "blinded_complete_jats_region_view_v2" if projection_version == OWN_IDENTITY_VERSION
                                  else "blinded_complete_jats_region_view_v1")
    projected["blinding_projection_version"] = projection_version
    original_ref = _write(root / "original_source_view.json", original)
    map_value = {"schema_version": projection_version, "original_source": original_ref,
                 "original_normalized_jats": copy.deepcopy(bundle["normalized_jats_reference"]),
                 "handoff_sha256": bundle["handoff_sha256"], "regions": mappings,
                 "masked_spans_are_not_verbatim_evidence": True, "scientific_authorization": False}
    if projection_version in (OWN_IDENTITY_VERSION,TABLE_IDENTITY_VERSION):
        map_value.update(verified_identity=identity,
                         masking_policy='exact_current_source_identity_only_other_identifiers_unchanged')
    map_ref = _write(root / "identity_character_map.json", map_value)
    projected["blinding_character_map"] = map_ref
    projected["article_path"] = str(root / "article_text.json")
    article_ref = _write(root / "article_text.json", projected)
    # Rerun the unchanged old leakage gate on the new local representation.
    sanitized = _sanitized_xml(normalized, identity, masker)
    document = adapter.construction.build_construction_document(sanitized, token)
    adapter.validate_construction_document(document, token)
    if IDENTIFIER.search(document["body_text"] + " " + document["abstract_text"]):
        raise ValueError("CONSTRUCTION_IDENTITY_REVIEW_REQUIRED")
    scope = None
    if structural_tables:
        from code_engine.fulltext.source_windows import plan_windows,construction_window
        plan = plan_windows(projected,article_ref['sha256'])
        plan_ref = _write(root/'initial_structural_window_plan.json',plan)
        document = construction_window(plan['windows'][0],token)
        scope = {'mode':'initial_window_only','complete_source_requires_windows':True,
                 'source_window_plan':plan_ref,'initial_window_id':plan['windows'][0]['window_id'],
                 'source_processing_complete':False,'source_view_contract':projected.get('source_view_contract')}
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
            "blinding_projection_version": projection_version},
        "model_visible_public_source_identity_fields": [], "builder_or_quality_result": False}
    if scope is not None:envelope['construction_scope']=scope
    adapter.verify_downstream_deterministic_consumer(envelope)
    envelope_ref = _write(root / "construction_envelope.json", envelope)
    audit = {"schema_version": projection_version, "status": "VERIFIED_LOCAL_BLINDING_RECOVERY",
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
    version = mapping.get('schema_version')
    masker = _masker(version)
    source_ref = mapping["original_source"]
    source_raw = Path(source_ref["path"]).read_bytes()
    if _hash(source_raw) != source_ref["sha256"]:
        raise ValueError("blinding_original_source_hash_drift")
    original = json.loads(source_raw)
    identity = {k: original.get(k) for k in ("pmid", "pmcid", "doi")}
    if version in (OWN_IDENTITY_VERSION,TABLE_IDENTITY_VERSION) and (
            mapping.get('verified_identity') != identity or
            article.get('blinding_projection_version') != version or
            {k:article.get(k) for k in identity} != identity):
        raise ValueError('blinding_source_identity_drift')
    if version in (OWN_IDENTITY_VERSION,TABLE_IDENTITY_VERSION):
        transformed = {'sections','source_format','blinding_projection_version','blinding_character_map','article_path'}
        if version==TABLE_IDENTITY_VERSION and ('publication_key' in article or 'source_work_key' in article):
            # Public-OA packages retain their existing PubMed/DOI namespace,
            # even if official identity resolution also learned a real PMCID.
            key = 'pubmed:'+str(identity['pmid']) if identity.get('pmid') else 'doi:'+identity['doi']
            if article.get('publication_key')!=key or article.get('source_work_key')!='source_'+_hash(key)[:24]:
                raise ValueError('blinding_source_identity_drift')
            transformed.update(('publication_key','source_work_key'))
        if ({k:v for k,v in article.items() if k not in transformed} !=
                {k:v for k,v in original.items() if k not in transformed} or
                article.get('source_format') != ('blinded_complete_jats_region_view_v3' if version==TABLE_IDENTITY_VERSION else 'blinded_complete_jats_region_view_v2')):
            raise ValueError('blinding_source_mapping_drift')
    xml_path = Path(original["original_xml_path"])
    xml_sha = _hash(xml_path.read_bytes())
    if (xml_sha != mapping["original_normalized_jats"]["sha256"] or
            xml_sha != original["original_xml_sha256"] or
            jats_source_view(xml_path, identity,structural_tables=version==TABLE_IDENTITY_VERSION) != original):
        raise ValueError("blinding_original_normalized_source_drift")
    if len(article["sections"]) != len(original["sections"]) or len(mapping["regions"]) != len(original["sections"]):
        raise ValueError("blinding_region_count_drift")
    for after, before, region in zip(article["sections"], original["sections"], mapping["regions"]):
        expected, redactions = masker(before["text"], identity)
        if (after["text"] != expected or after["source_region_id"] != before["source_region_id"] or
                region["region_id"] != before["source_region_id"] or region["redactions"] != redactions or
                region["projected_sha256"] != _hash(expected) or region["original_sha256"] != _hash(before["text"])):
            raise ValueError("blinding_source_mapping_drift")
        expected_section = {**before, 'text':expected, 'text_sha256':_hash(expected),
                            'section_title':masker(before.get('section_title',''),identity)[0]}
        if version in (OWN_IDENTITY_VERSION,TABLE_IDENTITY_VERSION) and (
                after != expected_section or
                region.get('characters') != len(before['text']) or
                region.get('source_xpath') != before['source_xpath'] or
                region.get('coordinate_map') != 'identity_unicode_character_offsets'):
            raise ValueError('blinding_source_mapping_drift')
    return original, mapping


def project_own_identity_source(spec, output_root, *, repository_root, structural_tables=False):
    """Opt-in local projection for an already AVAILABLE verified source spec.

    Returns a new selected spec; never edits its corpus row, journal, source,
    token authority or prior derived artifacts, and never opens a transport.
    """
    from dataclasses import replace
    from scripts.run_code_post_pilot_handoff_to_construction_adapter_offline import CONFIG
    article_path = Path(spec['article_path']).resolve()
    binding = spec['binding']
    if _hash(article_path.read_bytes()) != binding['source_sha256']:
        raise ValueError('blinding_selected_source_hash_drift')
    article = json.loads(article_path.read_bytes())
    identity = {k:spec['identity'].get(k) for k in ('pmid','pmcid','doi')}
    if {k:article.get(k) for k in identity} != identity or binding.get('verified_identity') != identity:
        raise ValueError('blinding_selected_source_identity_drift')
    if article.get('blinding_character_map'):
        verify_projection(article)
        if not structural_tables or article.get('blinding_projection_version')==TABLE_IDENTITY_VERSION:return spec
    needs = any(mask_own_identity_text(section.get(key,''),identity)[1]
                for section in article['sections'] for key in ('text','section_title'))
    if structural_tables:
        # Do not classify a table-layout error until the original authority
        # chain has been revalidated below. XML/identity drift is never a local
        # pending-layout outcome.
        needs = True
    if not needs:
        return spec
    envelope_ref = binding['construction_envelope']
    if _hash(Path(envelope_ref['path']).read_bytes()) != envelope_ref['sha256']:
        raise ValueError('construction_envelope_hash_drift')
    envelope = json.loads(Path(envelope_ref['path']).read_bytes())
    if structural_tables and envelope.get('schema_version')=='PublicOAConstructionInputV1':
        from code_engine.research.public_source_adapter import materialize_public_oa
        from code_engine.research.public_oa import validate_public_oa_package
        from code_engine.fulltext.structural_table_source import structural_jats_source_view
        ref = envelope['controller_private_provenance']['source_package_reference']
        if (_hash(Path(ref['path']).read_bytes())!=ref['sha256'] or
                binding.get('source_package',{}).get('sha256')!=ref['sha256']):
            raise ValueError('structural_public_source_package_binding_drift')
        validate_public_oa_package(ref['path'],identity)
        if not structural_jats_source_view(Path(ref['path']).parent/'source.xml',identity).get('source_view_contract'):
            return project_own_identity_source(spec,output_root,repository_root=repository_root)
        result = materialize_public_oa(ref['path'],identity,output_root,structural_tables=True)
        selected = copy.deepcopy(spec)
        selected.update(article_path=result['article_path'],handoff=result['handoff'])
        selected['binding']={**binding,**result,'upstream_source_view_binding':{
            'article_path':str(article_path),'source_sha256':binding['source_sha256'],
            'construction_envelope':copy.deepcopy(envelope_ref)},
            'acquisition_execution':'verified_local_structural_table_projection_no_download'}
        return selected
    if envelope.get('schema_version') != 'VerifiedConstructionInputV1':
        unchanged = copy.deepcopy(spec)
        unchanged['binding']['own_identity_projection_status'] = 'UNSUPPORTED_SOURCE_CONTRACT_REVIEW_REQUIRED'
        return unchanged
    private = envelope['controller_private_provenance']
    handoff = spec['handoff']
    handoff_path = Path(handoff['path']).resolve()
    pilot = handoff_path.parent.parent
    marker = 'pilot_source_root_sha256'
    root_hash = adapter.root_hash(pilot, marker)
    if ((pilot / marker).read_text().strip() != root_hash or
            root_hash != private['pilot_root_sha256'] or
            _hash(handoff_path.read_bytes()) != handoff['sha256'] or
            handoff['sha256'] != private['handoff_sha256'] or
            private['source_identity'] != {'source_id':str(identity['pmid']),**identity}):
        raise ValueError('blinding_original_handoff_binding_drift')
    config = replace(CONFIG,repository_root=Path(repository_root).resolve(),pilot_directory=str(pilot),
                     pilot_marker=marker,pilot_root_sha256=root_hash,handoff_sha256=handoff['sha256'],
                     source_id=str(identity['pmid']),**identity)
    token_path = pilot.parent / 'derived' / str(identity['pmid']) / 'token_authority.json'
    authority = json.loads(token_path.read_bytes())
    if authority.get('opaque_source_token') != private['opaque_source_token']:
        raise ValueError('blinding_original_token_binding_drift')
    # Check that the selected full view reproduces the original verified JATS,
    # rather than silently replacing an altered view with an authentic one.
    normalized = Path(private['normalized_jats_reference']['artifact_path'])
    if not normalized.is_absolute():normalized=Path(repository_root)/normalized
    expected = {**jats_source_view(normalized,identity),'article_path':str(article_path)}
    if expected != article and not (structural_tables and article.get('blinding_character_map')):
        raise ValueError('blinding_selected_source_view_drift')
    if structural_tables:
        bundle = adapter.load_verified_evidence_bundle(config)
        adapter._validate_bundle(bundle)
        adapter.validate_opaque_source_token(authority,bundle,config.repository_root)
        from code_engine.fulltext.structural_table_source import structural_jats_source_view
        if not structural_jats_source_view(normalized,identity).get('source_view_contract'):
            return project_own_identity_source(spec,output_root,repository_root=repository_root)
    try:
        result = recover_verified_handoff(config,authority,output_root,
                                          projection_version=TABLE_IDENTITY_VERSION if structural_tables else OWN_IDENTITY_VERSION,
                                          structural_tables=structural_tables)
    except ValueError as error:
        if ('source identifier in model-visible' not in str(error) and
                str(error) != 'CONSTRUCTION_IDENTITY_REVIEW_REQUIRED'):
            raise
        # An unmasked third-party identifier still trips the original firewall.
        # It cannot turn into authority or abort unrelated sources' selection.
        unchanged = copy.deepcopy(spec)
        unchanged['binding']['own_identity_projection_status'] = 'UNMASKED_IDENTIFIER_REVIEW_REQUIRED'
        return unchanged
    derived = json.loads(Path(result['article_path']).read_bytes())
    verify_projection(derived)
    selected = copy.deepcopy(spec)
    selected.update(article_path=result['article_path'],handoff=result['handoff'])
    provenance_key = 'upstream_source_view_binding' if structural_tables else 'original_source_binding'
    selected['binding'] = {**binding,**result,provenance_key:{
        'article_path':str(article_path),'source_sha256':binding['source_sha256'],
        'construction_envelope':copy.deepcopy(envelope_ref)},
        'acquisition_execution':('verified_local_structural_table_projection_no_download' if structural_tables else
                                 'verified_local_own_identity_projection_no_download')}
    return selected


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
        result = {"text": text, "text_hash": _hash(text), "char_start": start, "char_end": end,
                "source_xpath": before["source_xpath"], "region_id": region_id,
                "original_source": mapping["original_source"],
                "projected_text_sha256": expected_projected_sha256,
                "contains_masked_identity": masked, "verbatim_evidence_eligible": not masked,
                "coordinate_space": "original_ArticleJSON_section_unicode_chars",
                "scientific_authorization": False}
        if original.get('source_view_contract'):
            from code_engine.fulltext.structural_table_source import trace_structural_source_span
            trace = trace_structural_source_span(original,region_id,start,end)
            result['structural_source_lineage'] = trace
            result['verbatim_evidence_eligible'] = not masked and trace['verbatim_evidence_eligible']
        return result
    raise ValueError("blinding_region_not_found")


def resolve_original_span(article, region_id, start, end, *, expected_projected_sha256):
    """Return an exact original span only if no identity mask is quoted."""
    result = trace_original_span(article, region_id, start, end,
                                 expected_projected_sha256=expected_projected_sha256)
    if result["contains_masked_identity"]:
        raise ValueError("masked_identity_span_is_not_verbatim_scientific_evidence")
    if not result['verbatim_evidence_eligible']:
        raise ValueError('table_formatting_or_cross_cell_span_is_not_verbatim_scientific_evidence')
    return result
