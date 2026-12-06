"""Known logical exhaustion is pending work, never a fresh send or approval."""
from copy import deepcopy
from decimal import Decimal
import json
import socket

import pytest

from code_engine.orchestration.pilot_budget import BudgetStop, ModelBudget, cost_nusd
from code_engine.orchestration.pilot_case import ResourcePause
from code_engine.research.budget import ResearchBudget
from code_engine.research.machine_authority import MachineAuthority
from code_engine.research.machine_pipeline import prepare_records
from code_engine.research.machine_review import ReviewCapture, derive, request_body
from code_engine.research.paid_io import LogicalAttemptLimit, next_action
from code_engine.research.review_field_audit import VERSION
from code_engine.research.storage import digest
from tests.test_system_a_layered_v2 import identity_pin, ReviewTransportV2
from tests.test_system_a_machine_pipeline import synthetic_record
from tests.test_unified_research_cli import config


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    def deny(*args, **kwargs): raise AssertionError('NO_REAL_NETWORK_OR_MODEL_CALLS')
    monkeypatch.setattr(socket.socket, 'connect', deny)
    monkeypatch.setattr(socket, 'getaddrinfo', deny)


def budget_for(root):
    root.mkdir(parents=True, exist_ok=True)
    _, cfg = config(root)
    cfg['max_attempts'] = 2
    cfg['models']['machine_scientific_review'] = deepcopy(cfg['models']['quality_v2'])
    return ResearchBudget(root / 'costs.sqlite', cfg, offline=True, case_id='CASE')


def settle(budget, rid):
    model = budget.models['machine_scientific_review']
    budget.settle(rid, {'provider': model['provider'], 'model': model['model'],
        'input_tokens': 100, 'output_tokens': 50,
        'cost_usd': str(Decimal(cost_nusd(100, 50, model)) / 10**9)})


def seed_exhausted(budget, record_key, kind='fact'):
    for lane in ('A', 'B'):
        for attempt in (1, 2):
            logical = f'machine_scientific_review:{record_key}_{kind}_{lane}:' + digest(['OLD', attempt])
            rid = budget.reserve('CASE', logical, attempt, 'machine_scientific_review', 500000, 32768)
            budget.dispatch(rid)
            settle(budget, rid)


class FieldTransport(ReviewTransportV2):
    def send(self, provider, body, *, raw_response_sink=None):
        response = super().send(provider, body)
        payload = json.loads(body['messages'][-1]['content'])
        if 'required_field_audit' in payload:
            value = json.loads(response['choices'][0]['message']['content'])
            value['field_audit'] = [{'field_path': item['field_path'],
                'observed_candidate_value': item['candidate_value'], 'status': 'PASS',
                'rationale': 'SYNTHETIC engineering source check, not scientific gold',
                'evidence_refs': [payload['source_evidence'][0]['review_evidence_id']]}
                for item in payload['required_field_audit']]
            response['choices'][0]['message']['content'] = json.dumps(value)
        if raw_response_sink: raw_response_sink(json.dumps(response).encode())
        return response


def invoke_for(root, budget, transport, *, contract=VERSION):
    def invoke(stage, key, pending):
        body = request_body(pending, model='deepseek-flash', max_output_tokens=32768,
            field_audit_contract=contract)
        logical = stage + ':' + key + ':' + digest(body)
        action = next_action(budget, logical)
        rid = budget.reserve('CASE', logical, action['attempt'], 'machine_scientific_review', 500000, 32768)
        budget.dispatch(rid)
        cap = ReviewCapture(root, key, rid, body, fixture=True)
        response = transport.send('DeepSeek', body, raw_response_sink=cap.received)
        settle(budget, rid)
        return cap.finish(response, lambda raw: derive(raw, policy_version='v2',
            request_payload=json.loads(body['messages'][-1]['content'])))
    return invoke


def store_for(root, *, new_contract=True, contract=VERSION):
    return MachineAuthority(root / 'authority', fixture=True, policy_id='machine-dual-review-v2',
        identity_resources=identity_pin(root), review_field_contract=contract if new_contract else None)


@pytest.mark.parametrize('contract', ['candidate-field-audit-v1', 'candidate-field-audit-v2'])
def test_exhausted_fact_is_pending_and_other_source_can_pass_real_gates(tmp_path, contract):
    records = [synthetic_record(tmp_path / 'first', 0, 'decreased'),
               synthetic_record(tmp_path / 'second', 1, 'increased')]
    budget = budget_for(tmp_path / 'budget')
    seed_exhausted(budget, records[0]['record_key'])
    baseline = budget.snapshot()
    transport = FieldTransport()
    authority = store_for(tmp_path, contract=contract)
    invoke = invoke_for(tmp_path / 'raw', budget, transport, contract=contract)
    with authority.active():
        result = prepare_records(records, invoke, tmp_path / 'admission')
    first, second = result['observations']
    assert first['failure_class'] == 'REVIEW_ATTEMPTS_EXHAUSTED'
    assert first['fact_status'] == first['status'] == 'PENDING_REVIEW'
    assert first['review_attempt_limit']['attempts_used'] == 2
    assert first['review_items'][0]['kind'] == 'fact'
    assert not records[0].get('experimental_fact_authorization')
    assert second['fact_status'] == 'ADMITTED_EXPERIMENTAL_FACT', second
    assert result['fact_admitted_records'] == 1
    assert not any(row['binding'].get('observation_id', row['binding'].get('native',{}).get('observation_id'))
        == records[0]['record_key'] for row in transport.sends)
    after = budget.snapshot()
    assert all(row in after['requests'] for row in baseline['requests'])
    assert after['accounted_nusd'] > baseline['accounted_nusd']
    # Re-examining exhausted pending work remains a zero-send, zero-charge read.
    sends = len(transport.sends)
    with authority.active():
        again = prepare_records([records[0]], invoke, tmp_path / 'again')
    assert again['observations'][0]['failure_class'] == 'REVIEW_ATTEMPTS_EXHAUSTED'
    assert len(transport.sends) == sends and budget.snapshot() == after


@pytest.mark.parametrize('kind', ['core', 'context'])
def test_later_review_exhaustion_preserves_admitted_fact_and_credential(tmp_path, kind):
    record = synthetic_record(tmp_path / 'record', 0, 'decreased')
    budget = budget_for(tmp_path / 'budget')
    seed_exhausted(budget, record['record_key'], kind)
    authority, transport = store_for(tmp_path), FieldTransport()
    with authority.active():
        result = prepare_records([record], invoke_for(tmp_path / 'raw', budget, transport), tmp_path / 'admission')
    row = result['observations'][0]
    assert row['failure_class'] == 'REVIEW_ATTEMPTS_EXHAUSTED', row
    assert row['fact_status'] == 'ADMITTED_EXPERIMENTAL_FACT'
    assert row['status'] == 'FACT_ADMITTED_CAUSAL_PENDING'
    assert row['review_items'][0]['kind'] == kind
    assert record['experimental_fact_authorization'] == row['fact_review']['authorization']
    assert result['fact_admitted_records'] == 1 and result['formal_admitted_records'] == 0
    assert not any(payload['kind'] == kind for payload in transport.sends)


def test_legacy_mode_keeps_exhaustion_global(tmp_path):
    record = synthetic_record(tmp_path / 'record', 0, 'decreased')
    budget = budget_for(tmp_path / 'budget')
    seed_exhausted(budget, record['record_key'])
    authority = store_for(tmp_path, new_contract=False)
    transport = FieldTransport()
    with authority.active(), pytest.raises(LogicalAttemptLimit):
        prepare_records([record], invoke_for(tmp_path / 'raw', budget, transport), tmp_path / 'admission')
    assert transport.sends == []


@pytest.mark.parametrize('reason', ['retry_limit', 'case_financial_cap', 'overall_financial_cap',
    'UNKNOWN_SPEND_REQUIRES_RECONCILIATION', 'cached_response_transport_drift'])
def test_untyped_budget_or_unknown_errors_are_global_not_string_matched(tmp_path, reason):
    record = synthetic_record(tmp_path / 'record', 0, 'decreased')
    authority = store_for(tmp_path)
    def invoke(*args): raise BudgetStop(reason)
    with authority.active(), pytest.raises(BudgetStop, match=reason):
        prepare_records([record], invoke, tmp_path / 'admission')


def test_cancel_remains_global(tmp_path):
    record = synthetic_record(tmp_path / 'record', 0, 'decreased')
    authority = store_for(tmp_path)
    def invoke(*args): raise ResourcePause('cancel_requested')
    with authority.active(), pytest.raises(ResourcePause, match='cancel_requested'):
        prepare_records([record], invoke, tmp_path / 'admission')


def test_unknown_elsewhere_prevents_local_exhaustion_exception(tmp_path):
    budget = budget_for(tmp_path / 'budget')
    seed_exhausted(budget, 'EXHAUSTED_RECORD')
    other = 'machine_scientific_review:OTHER_RECORD_fact_A:' + 'f' * 64
    rid = budget.reserve('CASE', other, 1, 'machine_scientific_review', 500000, 32768)
    budget.dispatch(rid)
    before = budget.snapshot()
    logical = 'machine_scientific_review:EXHAUSTED_RECORD_fact_A:' + 'e' * 64
    with pytest.raises(BudgetStop, match='UNKNOWN_SPEND_REQUIRES_RECONCILIATION') as error:
        next_action(budget, logical)
    assert not isinstance(error.value, LogicalAttemptLimit)
    assert budget.snapshot() == before


def test_unrelated_typed_limit_cannot_be_misbound_to_current_record(tmp_path):
    record = synthetic_record(tmp_path / 'record', 0, 'decreased')
    authority = store_for(tmp_path)
    def invoke(*args):
        raise LogicalAttemptLimit('machine_scientific_review:OTHER_fact_A:' + 'a' * 64, 2, 2)
    with authority.active(), pytest.raises(LogicalAttemptLimit):
        prepare_records([record], invoke, tmp_path / 'admission')


def test_simple_budget_exhaustion_preserves_legacy_reason_and_all_charges(tmp_path):
    research = budget_for(tmp_path / 'research')
    budget = ModelBudget(tmp_path / 'simple.sqlite', research.config, offline=True)
    logical = 'machine_scientific_review:SIMPLE_fact_A:' + 'a' * 64
    for attempt in (1, 2):
        rid = budget.reserve('CASE', logical, attempt, 'machine_scientific_review', 500000, 32768)
        budget.dispatch(rid)
        settle(budget, rid)
    before = budget.snapshot()
    with pytest.raises(LogicalAttemptLimit) as error:
        next_action(budget, logical)
    assert str(error.value) == 'retry_limit'
    assert error.value.attempts_used == error.value.max_attempts == 2
    assert budget.snapshot() == before
