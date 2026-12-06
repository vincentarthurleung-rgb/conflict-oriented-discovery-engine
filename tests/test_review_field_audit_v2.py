"""Inventory-bound V2 rendering and real-response replay; no new model sends.

Replay is structural engineering evidence. It does not turn a model verdict into
scientific authority, repair old responses, or reset any request attempt.
"""
from copy import deepcopy
import json
from pathlib import Path
import socket

import pytest

from code_engine.discovery.ai_review_shadow import content_hash
from code_engine.research.machine_review import derive, request_body
from code_engine.research.review_field_audit import (
    VERSION, VERSION_V2, SUPPORTED_CONTRACTS, instruction_for, response_schema,
    validate_field_audit_request,
)
from tests.test_review_field_audit import payload, raw


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    def deny(*args, **kwargs):
        raise AssertionError('NO_NETWORK_OR_REAL_MODEL_CALLS')
    monkeypatch.setattr(socket.socket, 'connect', deny)
    monkeypatch.setattr(socket, 'getaddrinfo', deny)


def prepared(candidate=None):
    pending = payload(candidate)
    body = request_body(pending, model='synthetic', max_output_tokens=32768,
                        field_audit_contract=VERSION_V2)
    actual = json.loads(body['messages'][-1]['content'])
    response = {
        'field_audit': [{'field_path': row['field_path'],
            'observed_candidate_value': row['candidate_value'], 'status': 'INSUFFICIENT',
            'rationale': 'SYNTHETIC unresolved evidence; not scientific approval', 'evidence_refs': []}
            for row in actual['required_field_audit']],
        'criteria': [], 'factors': [], 'overall': 'INSUFFICIENT', 'link_proposals': [],
        'applicability': [],
    }
    return pending, body, actual, response


def embedded_schema(body):
    system = body['messages'][0]['content']
    return json.loads(system[system.rfind('{"policy":'):])['schema']


def test_v1_renderer_is_byte_compatible_with_frozen_synthetic_request():
    body = request_body(payload(), model='synthetic', max_output_tokens=32768,
                        field_audit_contract=VERSION)
    assert content_hash(body) == 'bc9c0c63749c383ce31f9c0d569225b6ce61612ca41ce91110eca0543d9f8193'
    assert VERSION == 'candidate-field-audit-v1'
    assert SUPPORTED_CONTRACTS == (VERSION, VERSION_V2)


def test_v2_schema_is_bound_to_actual_inventory_without_changing_candidate():
    pending = payload()
    saved = deepcopy(pending)
    _, body, actual, _ = prepared()
    schema = embedded_schema(body)
    inventory = actual['required_field_audit']
    assert pending == saved and 'field_audit_contract' not in pending
    assert actual['field_audit_contract'] == VERSION_V2
    assert schema == response_schema(actual)
    assert list(schema['properties'])[0] == schema['required'][0] == 'field_audit'
    assert schema['properties']['field_audit']['minItems'] == len(inventory)
    assert schema['properties']['field_audit']['maxItems'] == len(inventory)
    assert schema['$defs']['CandidateFieldAudit']['properties']['field_path']['enum'] == [
        row['field_path'] for row in inventory]
    instruction = instruction_for(actual)
    assert f'exactly {len(inventory)} items' in instruction
    assert 'Even if a criterion or overall is FAIL or INSUFFICIENT' in instruction
    assert 'never invent evidence or prefill PASS' in instruction
    assert instruction in body['messages'][0]['content']
    validate_field_audit_request(body, pending, VERSION_V2)


def test_schema_updates_with_candidate_inventory_instead_of_fixed_110():
    _, _, a, _ = prepared({'ExperimentalObservationV3': {'experiment': {'species_raw': None}}})
    _, _, b, _ = prepared({'ExperimentalObservationV3': {'experiment': {
        'species_raw': None, 'experimental_unit_raw': 'SYNTHETIC Line-X'}}})
    assert response_schema(a)['properties']['field_audit']['maxItems'] == 1
    assert response_schema(b)['properties']['field_audit']['maxItems'] == 2
    assert response_schema(a) != response_schema(b)


@pytest.mark.parametrize('fault', ['minItems', 'maxItems', 'enum', 'field_order',
    'instruction', 'inventory', 'tokens', 'transport_format', 'policy_content'])
def test_actual_request_preflight_rejects_rendered_contract_drift(fault):
    pending, body, actual, _ = prepared()
    if fault in ('minItems', 'maxItems', 'enum', 'field_order', 'policy_content'):
        system = body['messages'][0]['content']
        marker = system.rfind('{"policy":')
        package = json.loads(system[marker:])
        if fault == 'policy_content':
            package['policy']['unexpected_promotion_rule'] = 'forged'
        elif fault == 'field_order':
            fields = package['schema']['properties'].pop('field_audit')
            package['schema']['properties']['field_audit'] = fields
        elif fault == 'enum':
            package['schema']['$defs']['CandidateFieldAudit']['properties']['field_path']['enum'].pop()
        else:
            package['schema']['properties']['field_audit'][fault] -= 1
        body['messages'][0]['content'] = system[:marker] + json.dumps(package, ensure_ascii=False)
    elif fault == 'instruction':
        body['messages'][0]['content'] = body['messages'][0]['content'].replace(
            'Even if a criterion or overall is FAIL or INSUFFICIENT', 'Skip on uncertainty')
    elif fault == 'tokens':
        body['max_tokens'] = 1
    elif fault == 'transport_format':
        body['response_format'] = {'type': 'text'}
    else:
        actual['required_field_audit'].pop()
        body['messages'][-1]['content'] = json.dumps(actual)
    with pytest.raises(ValueError):
        validate_field_audit_request(body, pending, VERSION_V2)


@pytest.mark.parametrize('overall', ['PASS', 'FAIL', 'INSUFFICIENT'])
def test_every_overall_result_still_requires_all_fields(overall):
    _, _, actual, response = prepared()
    response['overall'] = overall
    assert len(derive(raw(response), request_payload=actual)['field_audit']) == len(actual['required_field_audit'])
    response['field_audit'].pop()
    with pytest.raises(ValueError, match='coverage_incomplete'):
        derive(raw(response), request_payload=actual)


@pytest.mark.parametrize('fault', ['empty', 'duplicate', 'substituted_value', 'wrong_null_type', 'unknown_evidence'])
def test_v2_does_not_fill_or_repair_invalid_response_fields(fault):
    _, _, actual, response = prepared()
    if fault == 'empty': response['field_audit'] = []
    elif fault == 'duplicate': response['field_audit'][-1] = deepcopy(response['field_audit'][0])
    elif fault == 'substituted_value': response['field_audit'][0]['observed_candidate_value'] = 'SYNTHETIC replacement'
    elif fault == 'wrong_null_type':
        next(row for row in response['field_audit'] if row['observed_candidate_value'] is None)['observed_candidate_value'] = ''
    else: response['field_audit'][0]['evidence_refs'] = ['scope_context:not_citable']
    before = deepcopy(response)
    with pytest.raises(ValueError):
        derive(raw(response), request_payload=actual)
    assert response == before


def real_packet(key):
    path = Path('research_runs/QUERCETIN_HEPG2_EXHAUSTIVE_20261201/shared_model_cache') / f'raw_v1_{key}.json'
    if not path.exists(): pytest.skip('retained actual executed development response not installed')
    return path, json.loads(path.read_text())


def test_retained_first_live_empty_array_overall_pass_stays_rejected_for_both_contracts():
    path, packet = real_packet('e39277019d2fb445437501d1cf07a1b9d1e51858349555e5aafa0f7707895d1f')
    original = path.read_bytes()
    body = packet['request_body']
    pending = json.loads(body['messages'][-1]['content'])
    provider = packet['raw_provider_response']
    value = json.loads(provider['choices'][0]['message']['content'])
    assert len(pending['required_field_audit']) == 110
    assert value['overall'] == 'PASS' and value['field_audit'] == []
    assert provider['choices'][0]['finish_reason'] == 'stop'
    assert provider['usage']['completion_tokens'] == 830
    assert content_hash(request_body(pending, model=body['model'], max_output_tokens=body['max_tokens'],
        field_audit_contract=VERSION)) == 'f4e5bc1dcf80f7935f91820f7166abc830b622acb7b34b086363243c66f96279'
    for contract in SUPPORTED_CONTRACTS:
        candidate_body = request_body(pending, model=body['model'], max_output_tokens=32768,
            field_audit_contract=contract)
        with pytest.raises(ValueError, match='field_audit'):
            derive(provider, request_payload=json.loads(candidate_body['messages'][-1]['content']))
    assert path.read_bytes() == original


def test_retained_110_exact_echo_success_replays_without_becoming_new_model_call_or_approval():
    path, packet = real_packet('6a0d4afc125436dc77ec357d6efd51c508f3a2642809711185a9ff76bcf5938c')
    original = path.read_bytes()
    pending = json.loads(packet['request_body']['messages'][-1]['content'])
    assert len(pending['required_field_audit']) == 110
    for contract in SUPPORTED_CONTRACTS:
        body = request_body(pending, model='synthetic-replay-only', max_output_tokens=32768,
                            field_audit_contract=contract)
        actual = json.loads(body['messages'][-1]['content'])
        value = derive(packet['raw_provider_response'], request_payload=actual)
        assert len(value['field_audit']) == 110
        assert value['overall'] == 'INSUFFICIENT'
        assert not any(key in value for key in ('authorization', 'published', 'scientific_authorization'))
    assert path.read_bytes() == original


@pytest.mark.parametrize('field_status', ['FAIL', 'INSUFFICIENT'])
def test_v2_transport_only_dual_review_cannot_promote_failed_or_unknown_fields(tmp_path, field_status):
    from code_engine.research.machine_authority import MachineAuthority
    from code_engine.research.machine_pipeline import evidence_for
    from code_engine.research.machine_review import ReviewCapture, dual_review
    from code_engine.research.storage import digest
    from tests.test_review_field_audit import AuditTransport
    from tests.test_system_a_machine_pipeline import synthetic_record

    record = synthetic_record(tmp_path / 'record', 0, 'decreased')
    store = MachineAuthority(tmp_path / 'authority', fixture=True,
        policy_id='machine-dual-review-v2', review_field_contract=VERSION_V2)
    transport = AuditTransport(field_status)

    def invoke(stage, key, pending):
        body = request_body(pending, model='synthetic', max_output_tokens=32768,
                            field_audit_contract=VERSION_V2)
        capture = ReviewCapture(tmp_path / 'raw', key, digest(body), body, fixture=True)
        provider = transport.send('synthetic', body, raw_response_sink=capture.received)
        return capture.finish(provider, lambda value: derive(value,
            request_payload=json.loads(body['messages'][-1]['content'])))

    with store.active():
        binding = store.register(record)
        result = dual_review('fact', binding, json.loads(record['core'].read_text()),
            evidence_for(record, 'observation'), invoke, store, record['record_key'])
    assert result['status'] == 'PENDING_REVIEW'
    # The signed pending decision remains auditable but grants no permission.
    assert not store.verify(result['authorization'], kind='fact', binding=binding)
    assert not store.has_machine_consensus(result['authorization'])
    assert len(transport.sends) == 2
