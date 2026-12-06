"""Pinned extraction reuse for an independently acquired source, without authority.

This configuration is an allowlist for revalidating existing native bytes. It is
never a source list, extraction retry, scientific approval or financial grant.
The caller must clear prior authorizations and perform current gates/reviews.
"""
from __future__ import annotations

from copy import deepcopy
import json
from pathlib import Path
import re

from .publication_identity import publication_key
from .record_store import load_records
from .storage import file_hash

VERSION = 'retained_source_revalidation_v1'


def _hash(value):
    return isinstance(value, str) and re.fullmatch(r'[0-9a-f]{64}', value) is not None


def _pin(value):
    if (not isinstance(value, dict) or set(value) != {'path', 'sha256'}
            or not isinstance(value['path'], str) or not value['path'].strip()
            or not _hash(value['sha256'])):
        raise ValueError('invalid_retained_revalidation_pin')
    if file_hash(value['path']) != value['sha256']:
        raise ValueError('retained_revalidation_pin_hash_drift')


def _records(entry):
    pin = entry['retained_record_manifest']
    _pin(pin)
    manifest = json.loads(Path(pin['path']).read_text())
    if (not isinstance(manifest, dict)
            or manifest.get('schema_version') != 'exhaustive_native_record_store_v1'
            or not isinstance(manifest.get('records'), list)):
        raise ValueError('invalid_retained_revalidation_native_manifest')
    for row in manifest['records']:
        refs = row.get('_retained_pins', [])
        for ref in refs:
            _pin(ref)
        inventory = {str(Path(ref['path']).resolve()): ref['sha256'] for ref in refs}
        required = [row[name] for name in ('core', 'packet', 'prompt')]
        required.append(row['source']['article_path'])
        if any(str(Path(path).resolve()) not in inventory for path in required):
            raise ValueError('retained_revalidation_native_pin_inventory_missing')
    rows = load_records(pin)  # Revalidates native source coordinates and grouping.
    if not rows:
        raise ValueError('retained_revalidation_requires_native_records')
    from code_engine.orchestration.pilot_assessment_generation import native_evidence
    seen = set()
    for record in rows:
        source = record['source']
        if (publication_key(source['identity']) != entry['publication_identity']
                or source['binding']['source_sha256'] != entry['source_sha256']):
            raise ValueError('retained_revalidation_record_source_mismatch')
        formal, _ = native_evidence(record)
        if formal['observation_id'] in seen:
            raise ValueError('retained_revalidation_duplicate_observation')
        seen.add(formal['observation_id'])
        # These pins are not in older record_store._retained_pins inventories.
        # Check them explicitly rather than accepting substituted V3 lineage.
        lineage = record.get('v3_lineage')
        if lineage:
            for key in ('response', 'validated'):
                _pin(lineage[key])
            context = lineage['hydration_context']
            if (context['fulltext_source_hash'] != entry['source_sha256']
                    or publication_key(context) != entry['publication_identity']):
                raise ValueError('retained_revalidation_lineage_source_mismatch')
            validated = json.loads(Path(lineage['validated']['path']).read_text())
            if formal not in validated.get('experimental_observations', []):
                from code_engine.extraction_assets.experimental_core.source_field_semantics import verify_source_field_projection
                verify_source_field_projection(record, validated.get('experimental_observations', []))
    return rows


def load_revalidation(pin):
    """Validate externally pinned configuration and all retained native inputs.

    A provider pending/request/response artifact is not a retained native record
    manifest. The strict schemas and load_records reject such substitutions.
    """
    _pin(pin)
    doc = json.loads(Path(pin['path']).read_text())
    if (not isinstance(doc, dict) or set(doc) != {'schema_version', 'entries'}
            or doc['schema_version'] != VERSION or not isinstance(doc['entries'], list)):
        raise ValueError('invalid_retained_revalidation_contract')
    seen = set()
    for entry in doc['entries']:
        if (not isinstance(entry, dict)
                or set(entry) != {'publication_identity', 'source_sha256', 'retained_record_manifest'}
                or not isinstance(entry['publication_identity'], str)
                or not entry['publication_identity'].strip() or not _hash(entry['source_sha256'])):
            raise ValueError('invalid_retained_revalidation_entry')
        if entry['publication_identity'] in seen:
            raise ValueError('retained_revalidation_duplicate_source')
        seen.add(entry['publication_identity'])
        _records(entry)
    return deepcopy(doc)


def select_retained_revalidation(configpin, source):
    """Select only after normal acquisition; return the original manifest pin.

    Unlisted sources continue normally. Listed identities with a different body
    fail closed: they must not silently reuse a different source version.
    This function does not acquire a source or issue any scientific permission.
    """
    doc = load_revalidation(configpin)
    key = publication_key(source['identity'])
    entry = next((row for row in doc['entries'] if row['publication_identity'] == key), None)
    if entry is None:
        return None
    expected = source['binding']['source_sha256']
    if expected != entry['source_sha256'] or file_hash(source['article_path']) != expected:
        raise ValueError('retained_revalidation_acquired_source_hash_mismatch')
    # Also compare all supplied public identifiers, not merely the preferred key.
    # A copied key cannot disguise a contradictory PMID/DOI in the acquired body.
    article = json.loads(Path(source['article_path']).read_text())
    for field in ('pmid', 'pmcid', 'doi'):
        value = source['identity'].get(field)
        if value is not None and str(article.get(field)) != str(value):
            raise ValueError('retained_revalidation_acquired_identity_mismatch')
    return deepcopy(entry['retained_record_manifest'])
