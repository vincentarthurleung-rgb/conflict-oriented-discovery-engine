"""Field/value binding is structural engineering evidence, not scientific gold."""
from copy import deepcopy
import json
from pathlib import Path
import socket

import pytest

from code_engine.research.machine_authority import MachineAuthority
from code_engine.research.machine_pipeline import evidence_for
from code_engine.research.machine_policy import POLICY_V2_SHA256
from code_engine.research.machine_review import ReviewCapture, derive, dual_review, request_body, scientific_candidate
from code_engine.research.review_field_audit import VERSION, required_field_audit, validate_field_audit_request
from code_engine.research.storage import digest, file_hash
from tests.test_system_a_machine_pipeline import synthetic_record, ReviewTransport


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    def deny(*args, **kwargs):
        raise AssertionError('NO_NETWORK_OR_REAL_MODEL_CALLS')
    monkeypatch.setattr(socket.socket, 'connect', deny)
    monkeypatch.setattr(socket, 'getaddrinfo', deny)


def payload(candidate=None):
    return {'kind': 'fact', 'candidate': candidate or {'ExperimentalObservationV3': {
        'experiment': {'experimental_unit_raw': '3D Colon26 cells', 'model_system_raw': None},
        'interventions': [{'duration_raw': '3 and 7 d', 'agent_mention': None}],
        'measurement': {'endpoint_raw': 'gene expression'},
        'observation': {'observed_result': 'did not decrease', 'negation': False}}},
        'policy_sha256': POLICY_V2_SHA256, 'required_criteria': [], 'required_factor_ids': [],
        'source_evidence': [{'review_evidence_id': 'observation:source_1', 'text': 'SYNTHETIC source'}]}


def body_and_response():
    pending = payload()
    body = request_body(pending, model='synthetic', max_output_tokens=32768, field_audit_contract=VERSION)
    actual = json.loads(body['messages'][-1]['content'])
    response = {'criteria': [], 'factors': [], 'overall': 'PASS', 'link_proposals': [], 'applicability': [],
        'field_audit': [{'field_path': field['field_path'], 'observed_candidate_value': field['candidate_value'],
            'status': 'PASS', 'rationale': 'SYNTHETIC field check', 'evidence_refs': ['observation:source_1']}
            for field in actual['required_field_audit']]}
    return pending, body, actual, response


def raw(value):
    return {'choices': [{'finish_reason': 'stop', 'message': {'content': json.dumps(value)}}]}


def test_actual_candidate_values_not_context_correction_are_required():
    _, _, actual, response = body_and_response()
    assert derive(raw(response), policy_version='v2', request_payload=actual)['field_audit']
    cell = next(row for row in response['field_audit'] if row['field_path'].endswith('/experimental_unit_raw'))
    cell['observed_candidate_value'] = '3D HepG2 cells'
    with pytest.raises(ValueError, match='candidate_value_mismatch'):
        derive(raw(response), policy_version='v2', request_payload=actual)


@pytest.mark.parametrize('fault', ['missing', 'extra', 'duplicate', 'wrong_type', 'unknown_evidence', 'missing_evidence'])
def test_response_coverage_and_exact_json_types_are_enforced(fault):
    _, _, actual, response = body_and_response()
    if fault == 'missing': response['field_audit'].pop()
    elif fault == 'extra': response['field_audit'].append({**response['field_audit'][0], 'field_path': '/FAKE'})
    elif fault == 'duplicate': response['field_audit'][-1] = deepcopy(response['field_audit'][0])
    elif fault == 'wrong_type':
        next(row for row in response['field_audit'] if row['field_path'].endswith('/negation'))['observed_candidate_value'] = 0
    elif fault == 'unknown_evidence': response['field_audit'][0]['evidence_refs'] = ['scope_context:NOT_CITABLE']
    else: response['field_audit'][0]['evidence_refs'] = []
    with pytest.raises(ValueError):
        derive(raw(response), policy_version='v2', request_payload=actual)


@pytest.mark.parametrize('fault', ['inventory', 'schema', 'instructions', 'tokens', 'candidate'])
def test_final_actual_transport_request_checked_before_reservation(fault):
    pending, body, _, _ = body_and_response()
    if fault in ('inventory', 'candidate'):
        actual = json.loads(body['messages'][-1]['content'])
        if fault == 'inventory': actual['required_field_audit'].pop()
        else: actual['candidate']['ExperimentalObservationV3']['experiment']['experimental_unit_raw'] = 'HepG2'
        body['messages'][-1]['content'] = json.dumps(actual)
    elif fault == 'tokens': body['max_tokens'] = 1
    elif fault == 'schema': body['messages'][0]['content'] = body['messages'][0]['content'].replace('"field_audit":', '"silently_removed_field_audit":')
    else: body['messages'][0]['content'] = 'schema removed'
    with pytest.raises(ValueError):
        validate_field_audit_request(body, pending, VERSION)


def test_inventory_covers_scientific_values_excludes_ids_and_is_bounded():
    candidate = {'ExperimentalCore': {'factors': [{'factor_id': 'NOT_REVIEWED_ID',
        'raw_text': 'quercetin', 'extracted_value': {'intervention_id': 'NOT_REVIEWED_ID',
            'dose_raw': '25 µM', 'duration_raw': None, 'evidence_span_ids': ['NOT_REVIEWED_ID']}}]}}
    inventory = required_field_audit(candidate)
    assert {row['field_path'] for row in inventory} == {'/ExperimentalCore/factors/0/raw_text',
        '/ExperimentalCore/factors/0/extracted_value/dose_raw', '/ExperimentalCore/factors/0/extracted_value/duration_raw'}
    assert 'NOT_REVIEWED_ID' not in json.dumps(inventory)
    candidate['ExperimentalCore']['factors'] *= 100
    with pytest.raises(ValueError, match='request_size_exceeded'):
        required_field_audit(candidate)


class AuditTransport(ReviewTransport):
    def __init__(self, field_status):
        super().__init__()
        self.field_status = field_status

    def send(self, provider, body, *, raw_response_sink=None):
        response = super().send(provider, body)
        actual = json.loads(body['messages'][-1]['content'])
        value = json.loads(response['choices'][0]['message']['content'])
        value['field_audit'] = [{'field_path': field['field_path'],
            'observed_candidate_value': field['candidate_value'], 'status': self.field_status,
            'rationale': 'SYNTHETIC exact-value check, not independent verification',
            'evidence_refs': [actual['source_evidence'][0]['review_evidence_id']]}
            for field in actual['required_field_audit']]
        response['choices'][0]['message']['content'] = json.dumps(value)
        if raw_response_sink: raw_response_sink(json.dumps(response).encode())
        return response


@pytest.mark.parametrize('field_status, expected', [('PASS', 'APPROVED'), ('FAIL', 'PENDING_REVIEW'),
    ('INSUFFICIENT', 'PENDING_REVIEW')])
def test_dual_review_does_not_authorize_failed_fields_even_with_overall_pass(tmp_path, field_status, expected):
    record = synthetic_record(tmp_path / 'record', 0, 'decreased')
    store = MachineAuthority(tmp_path / 'authority', fixture=True, policy_id='machine-dual-review-v2',
        review_field_contract=VERSION)
    transport = AuditTransport(field_status)
    def invoke(stage, key, pending):
        body = request_body(pending, model='synthetic', max_output_tokens=32768, field_audit_contract=VERSION)
        cap = ReviewCapture(tmp_path / 'raw', key, digest(body), body, fixture=True)
        response = transport.send('synthetic', body, raw_response_sink=cap.received)
        return cap.finish(response, lambda value: derive(value, policy_version='v2',
            request_payload=json.loads(body['messages'][-1]['content'])))
    with store.active():
        binding = store.register(record)
        result = dual_review('fact', binding, json.loads(record['core'].read_text()),
            evidence_for(record, 'observation'), invoke, store, record['record_key'])
    assert result['status'] == expected
    assert len(transport.sends) == 2


def test_explicit_new_contract_does_not_take_old_operator_shortcut(tmp_path):
    record = synthetic_record(tmp_path / 'record', 0, 'decreased')
    store = MachineAuthority(tmp_path / 'authority', fixture=True, policy_id='machine-dual-review-v2')
    with store.active():
        binding = store.register(record)
        store.submit_manual('fact', binding, {'criteria': [], 'factors': [], 'overall': 'PASS'},
            reviewer='SYNTHETIC_ENGINEERING_OPERATOR')
        assert store.manual_for('fact', binding)['review_mode'] == 'SYSTEM_A_OPERATOR_RESOLUTION'
        store = MachineAuthority(tmp_path / 'authority', fixture=True, policy_id='machine-dual-review-v2',
            review_field_contract=VERSION)
        sends = []
        def invoke(stage, key, pending):
            sends.append(key)
            # The controller must demand a new audit before any old manual
            # shortcut could authorize. This deliberately returns no receipt.
            assert pending['field_audit_contract'] == VERSION
            assert pending['required_field_audit']
            return {}
        with pytest.raises(ValueError, match='missing_controlled_receipt'):
            dual_review('fact', binding, json.loads(record['core'].read_text()),
                evidence_for(record, 'observation'), invoke, store, record['record_key'])
        assert len(sends) == 1


def test_controller_backend_contract_mismatch_rejects_after_first_lane(tmp_path):
    record = synthetic_record(tmp_path / 'record', 0, 'decreased')
    store = MachineAuthority(tmp_path / 'authority', fixture=True, policy_id='machine-dual-review-v2',
        review_field_contract=VERSION)
    transport = ReviewTransport()
    def invoke(stage, key, pending):
        old_payload = {key: value for key, value in pending.items()
            if key not in ('field_audit_contract', 'required_field_audit')}
        body = request_body(old_payload, model='synthetic', max_output_tokens=32768)
        cap = ReviewCapture(tmp_path / 'raw', key, digest(body), body, fixture=True)
        response = transport.send('synthetic', body, raw_response_sink=cap.received)
        return cap.finish(response, lambda value: derive(value, policy_version='v2'))
    with store.active():
        binding = store.register(record)
        with pytest.raises(ValueError, match='controller_backend_contract_mismatch'):
            dual_review('fact', binding, json.loads(record['core'].read_text()),
                evidence_for(record, 'observation'), invoke, store, record['record_key'])
    assert len(transport.sends) == 1


def test_old_response_and_legacy_schema_remain_legacy_only():
    pending, _, actual, response = body_and_response()
    legacy_response = {key: value for key, value in response.items() if key != 'field_audit'}
    with pytest.raises(ValueError, match='field_audit'):
        derive(raw(legacy_response), policy_version='v2', request_payload=actual)
    assert derive(raw(legacy_response), policy_version='v2') == legacy_response
    legacy = request_body(pending, model='synthetic', max_output_tokens=32768)
    assert json.loads(legacy['messages'][-1]['content']) == pending
    assert 'Candidate field audit contract' not in legacy['messages'][0]['content']
    assert '"title": "ReviewV2FieldAudit"' not in legacy['messages'][0]['content']


def test_retained_real_scope_v2_responses_lack_new_field_contract():
    # These are exposed development materials only. No request is dispatched,
    # rewritten or retried, and no historical bytes are changed.
    base = Path('research_runs/QUERCETIN_HEPG2_EXHAUSTIVE_20261201/exhaustive/'
        'f32c990dafe241e94940df6a6f7b275c1aeb75445beceb0c2ac3ff5c4efdad49/papers/'
        '076f8be5f0bfee05a73f29f9a722577c872197d6ea413e1104544da6ba451b60/science/'
        'QUERCETIN_HEPG2_EXHAUSTIVE_20261201/machine_review_raw')
    requests = list(base.glob('*/request.json'))
    if not requests: pytest.skip('retained real development responses not installed')
    checked = 0
    for path in requests:
        body = json.loads(path.read_text())
        pending = json.loads(body['messages'][-1]['content'])
        if pending['kind'] != 'fact': continue
        response_path = path.with_name('response.raw')
        if not response_path.exists(): continue
        new_body = request_body(pending, model=body['model'], max_output_tokens=32768,
            field_audit_contract=VERSION)
        with pytest.raises(ValueError, match='field_audit'):
            derive(json.loads(response_path.read_bytes()), policy_version='v2',
                request_payload=json.loads(new_body['messages'][-1]['content']))
        checked += 1
    assert checked == 22
