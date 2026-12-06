"""Offline native reuse is neither source selection nor scientific permission."""
from copy import deepcopy
import json
import socket

import pytest

from code_engine.research.record_store import export_records
from code_engine.research.retained_revalidation import load_revalidation, select_retained_revalidation
from code_engine.research.storage import atomic, file_hash
from tests.test_system_a_machine_pipeline import synthetic_record


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    def deny(*args, **kwargs):
        raise AssertionError('NO_NETWORK_OR_MODEL_CALLS')
    monkeypatch.setattr(socket.socket, 'connect', deny)
    monkeypatch.setattr(socket, 'getaddrinfo', deny)


def setup(root, *, index=0):
    record = synthetic_record(root / 'record', index, 'decreased')
    record['prompt'] = root / 'record' / 'prompt.txt'
    record['prompt'].write_text('SYNTHETIC ENGINEERING INPUT')
    # Old review claims in retained bytes confer no new authority at selection.
    record['machine_review_authorization'] = {'path': 'not-an-approval', 'sha256': '0' * 64}
    manifest = export_records([record], root / 'retained')
    entry = {'publication_identity': record['source']['identity']['pmcid'],
             'source_sha256': record['source']['binding']['source_sha256'],
             'retained_record_manifest': manifest}
    path = root / 'config.json'
    doc = {'schema_version': 'retained_source_revalidation_v1', 'entries': [entry]}
    atomic(path, doc)
    return record, doc, {'path': str(path), 'sha256': file_hash(path)}


def rewrite(pin, doc):
    atomic(pin['path'], doc)
    pin['sha256'] = file_hash(pin['path'])


def test_select_returns_only_original_pin_after_matching_acquired_source(tmp_path):
    record, doc, pin = setup(tmp_path)
    original = doc['entries'][0]['retained_record_manifest']
    before = {p: file_hash(p) for p in (record['core'], record['packet'], record['prompt'])}
    assert load_revalidation(pin) == doc
    selected = select_retained_revalidation(pin, record['source'])
    assert selected == original and selected is not original
    assert set(selected) == {'path', 'sha256'}
    assert {p: file_hash(p) for p in before} == before
    other = deepcopy(record['source'])
    other['identity']['pmcid'] = 'PMCUNLISTED'
    assert select_retained_revalidation(pin, other) is None


def test_external_config_and_native_artifact_drift_fail_closed(tmp_path):
    record, _, pin = setup(tmp_path)
    wrong = {**pin, 'sha256': '0' * 64}
    with pytest.raises(ValueError, match='pin_hash_drift'):
        load_revalidation(wrong)
    record['prompt'].write_text('MODIFIED')
    with pytest.raises(ValueError, match='pin_hash_drift'):
        load_revalidation(pin)


@pytest.mark.parametrize('mutation', ['budget', 'permission', 'duplicate', 'wrong_hash', 'wrong_source'])
def test_config_rejects_cross_source_or_new_authority_fields(tmp_path, mutation):
    _, doc, pin = setup(tmp_path)
    if mutation == 'budget':
        doc['budget_usd'] = 200
    elif mutation == 'permission':
        doc['entries'][0]['scientific_authorization'] = True
    elif mutation == 'duplicate':
        doc['entries'].append(deepcopy(doc['entries'][0]))
    elif mutation == 'wrong_hash':
        doc['entries'][0]['source_sha256'] = '0' * 64
    else:
        doc['entries'][0]['publication_identity'] = 'PMCOTHER'
    rewrite(pin, doc)
    with pytest.raises(ValueError):
        load_revalidation(pin)


def test_mixed_source_manifest_rejected_even_when_every_native_record_is_valid(tmp_path):
    _, doc, pin = setup(tmp_path / 'first')
    second, _, _ = setup(tmp_path / 'second', index=1)
    manifest = doc['entries'][0]['retained_record_manifest']
    data = json.loads(open(manifest['path']).read())
    second_pin = export_records([second], tmp_path / 'second_export')
    data['records'].extend(json.loads(open(second_pin['path']).read())['records'])
    rewrite(manifest, data)
    rewrite(pin, doc)
    with pytest.raises(ValueError, match='record_source_mismatch'):
        load_revalidation(pin)


def test_pending_raw_response_is_not_a_native_manifest(tmp_path):
    _, doc, pin = setup(tmp_path)
    raw = tmp_path / 'pending.json'
    atomic(raw, {'state': 'DISPATCHED', 'response': None})
    doc['entries'][0]['retained_record_manifest'] = {'path': str(raw), 'sha256': file_hash(raw)}
    rewrite(pin, doc)
    with pytest.raises(ValueError, match='native_manifest'):
        load_revalidation(pin)


def test_acquired_source_body_hash_or_public_identity_mismatch(tmp_path):
    record, _, pin = setup(tmp_path)
    bad_hash = deepcopy(record['source'])
    bad_hash['binding']['source_sha256'] = '0' * 64
    with pytest.raises(ValueError, match='acquired_source_hash_mismatch'):
        select_retained_revalidation(pin, bad_hash)
    bad_identity = deepcopy(record['source'])
    bad_identity['identity']['pmid'] = 'NOT_THE_ACQUIRED_PMID'
    with pytest.raises(ValueError, match='acquired_identity_mismatch'):
        select_retained_revalidation(pin, bad_identity)


def test_manifest_cannot_omit_immutable_artifact_pin_inventory(tmp_path):
    _, doc, pin = setup(tmp_path)
    manifest = doc['entries'][0]['retained_record_manifest']
    data = json.loads(open(manifest['path']).read())
    data['records'][0]['_retained_pins'] = []
    rewrite(manifest, data)
    rewrite(pin, doc)
    with pytest.raises(ValueError, match='pin_inventory_missing'):
        load_revalidation(pin)


@pytest.mark.parametrize('wrong', ['source', 'formal', 'response_pin'])
def test_lineage_substitution_rejected_without_any_paid_transport(tmp_path, wrong):
    record, doc, pin = setup(tmp_path)
    formal = json.loads(record['core'].read_text())['ExperimentalObservationV3']
    validated = tmp_path / 'validated.json'
    atomic(validated, {'schema_version': 'synthetic', 'experimental_observations': [formal]})
    response = tmp_path / 'response.json'
    atomic(response, {'choices': [{'finish_reason': 'stop'}]})
    context = {**record['source']['identity'], 'fulltext_source_hash': doc['entries'][0]['source_sha256']}
    lineage = {'response': {'path': str(response), 'sha256': file_hash(response)},
               'validated': {'path': str(validated), 'sha256': file_hash(validated)},
               'hydration_context': context}
    if wrong == 'source':
        context['fulltext_source_hash'] = '0' * 64
    elif wrong == 'formal':
        atomic(validated, {'experimental_observations': []})
        lineage['validated']['sha256'] = file_hash(validated)
    else:
        lineage['response']['sha256'] = '0' * 64
    record['v3_lineage'] = lineage
    doc['entries'][0]['retained_record_manifest'] = export_records([record], tmp_path / 'with_lineage')
    rewrite(pin, doc)
    with pytest.raises(ValueError):
        load_revalidation(pin)


def test_coordinate_forgery_rejected_even_if_manifest_is_repinned(tmp_path):
    record, doc, pin = setup(tmp_path)
    core = json.loads(record['core'].read_text())
    core['ExperimentalObservationV3']['provenance']['evidence_spans'][0]['char_start'] = 1
    atomic(record['core'], core)
    doc['entries'][0]['retained_record_manifest'] = export_records([record], tmp_path / 'repinned')
    rewrite(pin, doc)
    with pytest.raises(ValueError, match='native_packet_anchor_mismatch'):
        load_revalidation(pin)
