"""Versioned public-OA source -> blinded construction candidate adapter.

This adapter issues only an opaque routing token. Neither the source package,
this handoff nor its envelope grants scientific reuse/admission authority.
"""
from __future__ import annotations

import copy
import hashlib
import json
from pathlib import Path
import re
import secrets

from code_engine.construction import handoff_adapter as construction_adapter
from code_engine.fulltext.source_windows import construction_window, jats_source_view, plan_windows
from code_engine.research.blind_source_projection import VERSION as BLINDING_VERSION, TABLE_IDENTITY_VERSION, IDENTIFIER, mask_text, mask_own_identity_text, verify_projection
from code_engine.research.public_oa import _write, validate_public_oa_package

VERSION = 'public_oa_construction_adapter_v1'
ENVELOPE = 'PublicOAConstructionInputV1'
HANDOFF = 'PublicOASourceHandoffV1'


def _hash(value):
    if isinstance(value, str):
        value = value.encode('utf-8')
    return hashlib.sha256(value).hexdigest()


def _bytes(value):
    return construction_adapter.canonical(value) + b'\n'


def _save(path, value):
    raw = _bytes(value)
    _write(path, raw)
    path.chmod(0o600)
    return {'path': str(path.resolve()), 'sha256': _hash(raw)}


def _pin(path):
    path = Path(path).resolve()
    return {'path': str(path), 'artifact_path': str(path), 'sha256': _hash(path.read_bytes())}


def materialize_public_oa(package_path, metadata, output_root, *, structural_tables=False):
    """Create a complete blinded article and a bounded initial construction view.

    The article preserves every region/disposition from ``jats_source_view``.
    The construction document is explicitly an initial window only: consumers
    must schedule all article windows before claiming source processing complete.
    """
    package_path = Path(package_path).resolve()
    package = validate_public_oa_package(package_path, metadata)
    identity = copy.deepcopy(package['resolved_identifiers'])
    package_pin = _pin(package_path)
    xml_pin = _pin(package_path.parent / 'source.xml')
    publication_key = package['publication_key']
    work_key = 'source_' + _hash(publication_key)[:24]
    version = 'public_oa_structural_construction_adapter_v2' if structural_tables else VERSION
    blind_version = TABLE_IDENTITY_VERSION if structural_tables else BLINDING_VERSION
    masker = mask_own_identity_text if structural_tables else mask_text
    root = Path(output_root).resolve() / _hash(_bytes({'version': version, 'package_sha256': package_pin['sha256']}))
    original = jats_source_view(xml_pin['path'], identity,structural_tables=structural_tables)
    if not original['sections']:
        raise ValueError('public_oa_supported_source_regions_required')
    original_ref = _save(root / 'original_source_view.json', original)
    projected = copy.deepcopy(original)
    regions = []
    for before, after in zip(original['sections'], projected['sections']):
        after['text'], redactions = masker(before['text'], identity)
        after['section_title'], _ = masker(before.get('section_title', ''), identity)
        after['text_sha256'] = _hash(after['text'])
        regions.append({'region_id': before['source_region_id'], 'source_xpath': before['source_xpath'],
            'characters': len(before['text']), 'original_sha256': _hash(before['text']),
            'projected_sha256': _hash(after['text']), 'redactions': redactions,
            'coordinate_map': 'identity_unicode_character_offsets'})
    if structural_tables and any(IDENTIFIER.search(section['text']+' '+section.get('section_title',''))
                                  for section in projected['sections']):
        raise ValueError('public_oa_model_identity_leak')
    mapping = {'schema_version': blind_version, 'original_source': original_ref,
        'original_normalized_jats': xml_pin, 'handoff_sha256': package_pin['sha256'],
        'regions': regions, 'masked_spans_are_not_verbatim_evidence': True,
        'scientific_authorization': False}
    if structural_tables:
        mapping.update(verified_identity=identity,
            masking_policy='exact_current_source_identity_only_other_identifiers_unchanged')
    map_ref = _save(root / 'identity_character_map.json', mapping)
    projected.update(source_format='blinded_complete_jats_region_view_v3' if structural_tables else 'blinded_complete_jats_region_view_v1',
        blinding_projection_version=blind_version, blinding_character_map=map_ref,
        publication_key=publication_key, source_work_key=work_key,
        article_path=str(root / 'article_text.json'))
    verify_projection(projected)
    article_ref = _save(root / 'article_text.json', projected)
    token_path = root / 'opaque_source_token.json'
    binding = {'source_package_sha256': package_pin['sha256'], 'adapter_version': version,
        'publication_key': publication_key, 'source_work_key': work_key}
    if token_path.exists():
        token_record = json.loads(token_path.read_bytes())
        if token_record.get('binding') != binding:
            raise ValueError('public_oa_token_binding_drift')
        token = token_record.get('opaque_source_token', '')
        if not re.fullmatch(r'src_[0-9a-f]{64}', token) or token_record.get('opaque_source_token_sha256') != _hash(token):
            raise ValueError('public_oa_token_integrity_mismatch')
    else:
        token = 'src_' + secrets.token_hex(32)
        token_record = {'schema_version': 'PublicOAOpaqueRoutingTokenV1', 'binding': binding,
            'opaque_source_token': token, 'opaque_source_token_sha256': _hash(token),
            'generation': {'mechanism': 'secrets.token_hex(32)', 'entropy_bits_nominal': 256,
                'derived_from_source_identity': False, 'scientific_authorization': False}}
        _save(token_path, token_record)
    plan = plan_windows(projected, article_ref['sha256'], max_chars=16000, overlap_chars=256)
    plan_ref = _save(root / 'initial_window_plan.json', plan)
    initial = plan['windows'][0]
    document = construction_window(initial, token)
    construction_adapter.validate_construction_document(document, token)
    # Recheck actual model-visible text and headings; fields with public identity
    # (title, source key, DOI) remain in the controller-private article only.
    visible = document['body_text'] + document['abstract_text'] + ' '.join(
        heading for paragraph in document['paragraphs'] for heading in paragraph['section_headings'])
    if mask_text(visible, identity)[0] != visible:
        raise ValueError('public_oa_model_identity_leak')
    handoff = {'schema_version': HANDOFF, 'adapter_version': version,
        'source_package': package_pin, 'raw_jats_reference': xml_pin,
        'source_identity': identity, 'publication_key': publication_key, 'source_work_key': work_key,
        'article': article_ref, 'blinding_character_map': map_ref,
        'source_validation_only': True, 'scientific_authorization': False,
        'historical_evidence': False, 'scientific_result': False}
    handoff_ref = _save(root / 'handoff.json', handoff)
    envelope = {'schema_version': ENVELOPE, 'adapter_version': version,
        'construction_document': document,
        'construction_document_sha256': _hash(construction_adapter.canonical(document)),
        'construction_scope': {'mode': 'initial_window_only', 'complete_source_requires_windows': True,
            'initial_window_id': initial['window_id'], 'source_window_plan': plan_ref,
            'supported_source_region_count': len(projected['sections']),
            'source_processing_complete': False, 'scientific_extraction_complete': False},
        'controller_private_provenance': {
            'source_contract': package['contract'], 'source_package_reference': package_pin,
            'handoff_reference': handoff_ref, 'handoff_sha256': handoff_ref['sha256'],
            'source_identity': identity, 'publication_key': publication_key, 'source_work_key': work_key,
            'raw_jats_reference': xml_pin, 'normalized_jats_reference': xml_pin,
            'normalization_note': 'raw original JATS; source-view text normalization is explicitly versioned',
            'opaque_source_token': token, 'opaque_source_token_sha256': _hash(token),
            'opaque_source_token_authority': token_record['generation'],
            'blinding_character_map': map_ref, 'blinding_projection_version': blind_version},
        'model_visible_public_source_identity_fields': [], 'builder_or_quality_result': False,
        'scientific_authorization': False}
    envelope_ref = _save(root / 'construction_envelope.json', envelope)
    return {'status': 'available', 'acquisition_execution': 'validated_public_oa_local_materialization',
        'source_contract': package['contract'], 'article_path': article_ref['path'],
        'source_sha256': article_ref['sha256'], 'construction_envelope': envelope_ref,
        'handoff': handoff_ref, 'verified_identity': identity,
        'publication_key': publication_key, 'source_work_key': work_key,
        'source_package': package_pin, 'blinding_character_map': map_ref,
        'verification_basis': 'public_oa_primary_identity_license_body_and_source_pins_v1',
        'scientific_authorization': False,
        'redistribution': 'Source has an explicit recognized open license; separate release assessment required'}
