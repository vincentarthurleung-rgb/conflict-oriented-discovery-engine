"""Closed-run intervals cannot absorb another run's sends or later settlements."""
from copy import deepcopy
import json

import pytest

from code_engine.research.execution_accounting import for_run, ledger_delta, pin_start
from code_engine.research.storage import atomic, digest, file_hash
from tests.test_execution_ledger_delta import row


def seal_fixture(run, before, closed, *, record_baseline=True, pin_baseline=True,
                 record_interval=True):
    run.mkdir(parents=True, exist_ok=True)
    if record_baseline:
        pin_start(run, before)
    atomic(run / 'state.json', {'status': 'CANCELLED', 'scientific_authorization': False})
    report = {'status': 'CANCELLED', 'artifacts': [], 'costs': {'requests': closed},
              'scientific_authorization': False}
    if pin_baseline and record_baseline:
        report['artifacts'].append({'path': 'execution_ledger_start.json',
            'sha256': file_hash(run / 'execution_ledger_start.json')})
    if record_interval:
        report['execution_accounting'] = ledger_delta(before, closed)
    atomic(run / 'report.json', report)
    reseal(run)
    return report


def reseal(run):
    atomic(run / 'sealed.json', {'report_sha256': file_hash(run / 'report.json'),
        'state_sha256': file_hash(run / 'state.json'), 'scientific_authorization': False})


def run_pins(run):
    return {path.name: file_hash(path) for path in run.iterdir() if path.is_file()}


class ForbiddenCurrentLedger:
    def __iter__(self):
        raise AssertionError('SEALED_INTERVAL_MUST_NOT_CONSUME_CURRENT_LEDGER')


def test_appending_another_runs_requests_cannot_extend_the_sealed_interval(tmp_path):
    before = [row('historical')]
    closed = [*before, row('this-run')]
    report = seal_fixture(tmp_path, before, closed)
    pins = run_pins(tmp_path)
    expected = report['execution_accounting']
    later = [*closed, row('another-run'), row('another-run-2')]

    value = for_run(tmp_path, later)

    assert all(value[key] == result for key, result in expected.items())
    assert value['new_dispatches'] == value['confirmed_new_model_responses'] == 1
    assert value['new_charge_nusd'] == 20
    assert value['accounting_scope'] == 'SEALED_RUN_INTERVAL'
    assert value['current_cumulative_budget_included'] is False
    assert for_run(tmp_path, ForbiddenCurrentLedger()) == value
    assert run_pins(tmp_path) == pins


@pytest.mark.parametrize('name', ['report.json', 'state.json'])
def test_sealed_report_or_state_drift_is_rejected(tmp_path, name):
    seal_fixture(tmp_path, [row('historical')], [row('historical'), row('new')])
    path = tmp_path / name
    path.write_text(path.read_text() + ' ')
    with pytest.raises(ValueError, match='seal_hash_drift'):
        for_run(tmp_path, [])


@pytest.mark.parametrize('recompute_self_identity', [False, True])
def test_baseline_drift_cannot_be_hidden_by_recomputing_its_self_hash(tmp_path, recompute_self_identity):
    seal_fixture(tmp_path, [row('historical')], [row('historical'), row('new')])
    path = tmp_path / 'execution_ledger_start.json'
    baseline = json.loads(path.read_text())
    baseline['rows'].append(row('forged-baseline-request'))
    if recompute_self_identity:
        baseline['identity'] = digest({k: v for k, v in baseline.items() if k != 'identity'})
    atomic(path, baseline)
    with pytest.raises(ValueError, match='execution_ledger_start_.*drift'):
        for_run(tmp_path, [])


@pytest.mark.parametrize('settled_before_close', [False, True])
def test_prior_unknown_later_settlement_does_not_rewrite_history(tmp_path, settled_before_close):
    before = [row('unknown-prior-send', 'DISPATCHED', None)]
    closed = [row('unknown-prior-send', 'SETTLED', 10)] if settled_before_close else deepcopy(before)
    report = seal_fixture(tmp_path, before, closed)
    pins = run_pins(tmp_path)
    later = [row('unknown-prior-send', 'SETTLED', 10), row('next-run-send', 'SETTLED', 40)]

    value = for_run(tmp_path, later)

    assert value['new_dispatches'] == 0
    assert value['confirmed_new_model_responses'] == 0
    assert value['prior_send_settlements'] == int(settled_before_close)
    assert value['new_charge_nusd'] == (10 if settled_before_close else 0)
    assert value['new_dispatch_rows'] == []
    assert json.loads((tmp_path / 'report.json').read_text()) == report
    assert run_pins(tmp_path) == pins


@pytest.mark.parametrize('fault, expected', [
    ('no_baseline', 'UNKNOWN_HISTORICAL_BASELINE_NOT_RECORDED'),
    ('unsealed_baseline', 'UNKNOWN_HISTORICAL_BASELINE_NOT_SEALED'),
    ('no_interval', 'UNKNOWN_HISTORICAL_CLOSED_INTERVAL_NOT_RECORDED'),
    ('unknown_interval', 'UNKNOWN_HISTORICAL_CLOSED_INTERVAL_NOT_RECORDED'),
])
def test_missing_closed_interval_evidence_is_unknown_not_zero(tmp_path, fault, expected):
    report = seal_fixture(tmp_path, [row('before')], [row('before'), row('closed')],
        record_baseline=fault != 'no_baseline', pin_baseline=fault != 'unsealed_baseline',
        record_interval=fault not in ('no_interval', 'unknown_interval'))
    if fault == 'unknown_interval':
        report['execution_accounting'] = {'status': 'UNKNOWN', 'financial_authority': False}
        atomic(tmp_path / 'report.json', report)
        reseal(tmp_path)
    pins = run_pins(tmp_path)

    value = for_run(tmp_path, [row('unrelated-live-send')])

    assert value['status'] == expected
    assert value['financial_authority'] is False
    assert 'new_dispatches' not in value and 'new_charge_nusd' not in value
    assert run_pins(tmp_path) == pins


def test_sealed_interval_is_checked_against_its_own_endpoint_not_current_rows(tmp_path):
    report = seal_fixture(tmp_path, [row('before')], [row('before'), row('closed')])
    report['execution_accounting']['new_charge_nusd'] = 999
    atomic(tmp_path / 'report.json', report)
    reseal(tmp_path)
    with pytest.raises(ValueError, match='sealed_interval_mismatch'):
        for_run(tmp_path, [row('unrelated-live-send')])


def test_incomplete_historical_counter_set_is_unknown_instead_of_assumed_valid(tmp_path):
    report = seal_fixture(tmp_path, [row('before')], [row('before'), row('closed')])
    report['execution_accounting']['new_dispatches'] = 999
    report['costs'] = None
    atomic(tmp_path / 'report.json', report)
    reseal(tmp_path)
    value = for_run(tmp_path, [row('unrelated-live-send')])
    assert value['status'] == 'UNKNOWN_HISTORICAL_CLOSED_INTERVAL_NOT_RECORDED'
    assert 'new_dispatches' not in value


def test_unsealed_runs_keep_live_delta_semantics(tmp_path):
    before = [row('old'), row('unknown', 'DISPATCHED', None)]
    pin_start(tmp_path, before)
    current = [row('old'), row('unknown', 'SETTLED', 10), row('new')]
    assert for_run(tmp_path, current) == ledger_delta(before, current)
    assert for_run(tmp_path, current)['prior_send_settlements'] == 1
