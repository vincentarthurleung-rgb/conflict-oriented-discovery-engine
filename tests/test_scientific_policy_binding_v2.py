"""Scientific upgrades never replace spend approval or unresolved send state."""
from copy import deepcopy
from decimal import Decimal
import hashlib
import hmac
import json
from pathlib import Path
import socket
import sqlite3

import pytest

from code_engine.cli.research import build_parser, main
from code_engine.orchestration.pilot_budget import BudgetStop, ModelBudget, cost_nusd
from code_engine.research.budget import ResearchBudget
from code_engine.research.machine_policy import POLICY_ID, POLICY_SHA256, POLICY_V2
from code_engine.research.scientific_binding import issue_binding, resolve_policy, validate_task_binding
from code_engine.research.storage import atomic, canonical, digest, file_hash, lock
from tests.test_machine_projection_v2 import resource_pin
from tests.test_unified_research_cli import config


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    def denied(*args, **kwargs):
        raise AssertionError('NO_NETWORK_OR_MODEL_CALLS')
    monkeypatch.setattr(socket.socket, 'connect', denied)
    monkeypatch.setattr(socket, 'getaddrinfo', denied)


def financial_case(tmp_path, *, task_query=None):
    case = tmp_path / 'research' / 'CASE'
    case.mkdir(parents=True)
    path, values = config(tmp_path, cap='200')
    values['models']['machine_scientific_review'] = deepcopy(values['models']['experimental_v3_core'])
    values['scientific_policy'] = {'id': POLICY_ID, 'sha256': POLICY_SHA256}
    if task_query is not None:
        values['task_binding'] = {'query_sha256': digest(task_query), 'coverage_mode': 'exhaustive',
            'execution_profile': 'machine-reviewed-v1'}
    approval = tmp_path / 'budget.approval.json'
    atomic(approval, {'scope': 'single_case_research_model_spend', 'case_id': 'CASE', 'approved': True,
        'approved_budget_config_sha256': ModelBudget.pricing_fingerprint(values)})
    values.update(authorization_path=str(approval), authorization_sha256=file_hash(approval))
    atomic(path, values)
    budget = ResearchBudget(case / 'costs-offline.sqlite', values, offline=True, case_id='CASE')
    rid = budget.reserve('CASE', 'previous_settled_request', 1, 'planner', 100, 20)
    budget.dispatch(rid)
    amount = cost_nusd(100, 20, values['models']['planner'])
    budget.settle(rid, {'provider': 'DeepSeek', 'model': 'deepseek-flash',
        'input_tokens': 100, 'output_tokens': 20, 'cost_usd': str(Decimal(amount) / 10**9)})
    unknown = budget.reserve('CASE', 'unresolved_original_request', 1, 'planner', 1000, 1000)
    budget.dispatch(unknown)
    with sqlite3.connect(budget.path) as db:
        db.execute('PRAGMA wal_checkpoint(TRUNCATE)')
    return case, path, values, approval, budget, unknown


def ledger_state(path):
    with sqlite3.connect('file:' + str(path) + '?mode=ro', uri=True) as db:
        return {'metadata': db.execute('SELECT * FROM metadata ORDER BY key').fetchall(),
            'requests': db.execute('SELECT * FROM requests ORDER BY request_id').fetchall()}


def test_explicit_signed_upgrade_preserves_config_approval_ledger_and_unknown(tmp_path):
    case, path, values, approval, budget, unknown = financial_case(tmp_path)
    before = {str(p): file_hash(p) for p in (path, approval, budget.path)}
    before_rows = ledger_state(budget.path)
    resources = resource_pin(tmp_path)
    binding = issue_binding(case, path, authorization_ref='USER_APPROVED_LAYERED_SCIENTIFIC_REPAIR', identity_resources=resources)
    controls = {'execution_profile': 'machine-reviewed-v2', 'scientific_policy_binding': binding}
    result = resolve_policy(case, values, controls)
    assert result == {'policy_id': POLICY_V2['id'], 'identity_resources': resources, 'policy_binding': binding}
    assert {str(p): file_hash(p) for p in (path, approval, budget.path)} == before
    assert ledger_state(budget.path) == before_rows
    assert issue_binding(case, path, authorization_ref='USER_APPROVED_LAYERED_SCIENTIFIC_REPAIR', identity_resources=resources) == binding
    snap = budget.snapshot('CASE')
    assert len(snap['requests']) == 2
    pending = next(row for row in snap['requests'] if row['request_id'] == unknown)
    assert pending['state'] == 'DISPATCHED' and pending['charged'] is None
    assert snap['unknown_nusd'] == snap['blocking_unknown_nusd'] == pending['reserved'] > 0
    with pytest.raises(BudgetStop, match='IN_FLIGHT_UNKNOWN_RECONCILIATION_REQUIRED'):
        budget.reserve('CASE', 'not_allowed_to_auto_resend', 1, 'planner', 1, 1)
    assert len(budget.snapshot('CASE')['requests']) == 2


def test_no_implicit_upgrade_or_issuer_key_creation_on_resolution(tmp_path):
    case, path, values, approval, budget, _ = financial_case(tmp_path)
    assert resolve_policy(case, values, {'execution_profile': 'machine-reviewed-v1'})['policy_id'] == POLICY_ID
    with pytest.raises(ValueError, match='explicit_binding_required'):
        resolve_policy(case, values, {'execution_profile': 'machine-reviewed-v2'})
    assert not (case / '.scientific_policy_bindings').exists()


@pytest.mark.parametrize('failure', ['tampered_signature', 'other_case', 'budget_change', 'base_file_change', 'resource_change'])
def test_forged_drifted_or_cross_case_bindings_rejected(tmp_path, failure):
    case, path, values, approval, budget, _ = financial_case(tmp_path)
    resources = resource_pin(tmp_path)
    binding = issue_binding(case, path, authorization_ref='EXPLICIT_TEST_AUTHORIZATION', identity_resources=resources)
    selected_case, selected_values = case, deepcopy(values)
    if failure == 'tampered_signature':
        doc = json.loads(Path(binding['path']).read_text())
        doc['authorization_ref'] = 'ATTACKER_REWROTE_APPROVAL'
        atomic(binding['path'], doc)
        binding['sha256'] = file_hash(binding['path'])
    elif failure == 'other_case':
        selected_case = case.parent / 'OTHER_CASE'
    elif failure == 'budget_change':
        selected_values['total_cap_usd'] = '201'
    elif failure == 'base_file_change':
        changed = deepcopy(values)
        changed['max_dispatches'] += 1
        atomic(path, changed)
    elif failure == 'resource_change':
        doc = json.loads(Path(resources['path']).read_text())
        doc['version'] = '2'
        atomic(resources['path'], doc)
    before_rows = ledger_state(budget.path)
    with pytest.raises(ValueError):
        resolve_policy(selected_case, selected_values,
            {'execution_profile': 'machine-reviewed-v2', 'scientific_policy_binding': binding})
    assert ledger_state(budget.path) == before_rows


def test_active_execution_blocks_policy_binding_and_does_not_create_key(tmp_path):
    case, path, _, _, _, _ = financial_case(tmp_path)
    with lock(case / '.execution.lock'):
        with pytest.raises(ValueError, match='cannot_change_active_execution'):
            issue_binding(case, path, authorization_ref='USER_AUTHORIZED_BUT_ACTIVE')
    assert not (case / '.scientific_policy_bindings').exists()


def test_binding_does_not_upgrade_old_core_review_or_allow_cross_kind(tmp_path):
    from code_engine.research.machine_authority import MachineAuthority
    from code_engine.research.machine_review import dual_review
    from code_engine.research.machine_pipeline import evidence_for
    from tests.test_system_a_machine_pipeline import synthetic_record, ReviewTransport, model_call
    case, path, values, _, _, _ = financial_case(tmp_path)
    binding = issue_binding(case, path, authorization_ref='LAYERED_REPAIR_ONLY')
    policy = resolve_policy(case, values, {'execution_profile': 'machine-reviewed-v2', 'scientific_policy_binding': binding})
    record = synthetic_record(tmp_path / 'record', 0, 'decreased')
    root = tmp_path / 'machine_authority'
    old = MachineAuthority(root, fixture=True)
    with old.active():
        native = old.register(record)
        review = dual_review('core', native, json.loads(record['core'].read_text()), evidence_for(record, 'observation'),
            model_call(tmp_path / 'raw', ReviewTransport()), old, record['record_key'])
    new = MachineAuthority(root, fixture=True, **policy)
    new.register(record)
    assert old.verify(review['authorization'], kind='core', binding=native)
    assert not new.verify(review['authorization'], kind='core', binding=native)
    assert not new.verify(review['authorization'], kind='fact', binding=native)
    with pytest.raises(ValueError, match='upstream_review_not_authorized'):
        new.from_review('fact', native, review['authorization'])


def test_cli_new_policy_configure_and_binding_interfaces(tmp_path, capsys):
    proof = tmp_path / 'price.json'
    atomic(proof, {'models': {'deepseek-flash': {
        'input_ceiling_usd_per_million': '0.30', 'output_ceiling_usd_per_million': '1.20'}}})
    output = tmp_path / 'new-budget.json'
    resource = resource_pin(tmp_path)
    assert main(['configure', '--case-id', 'NEW_CASE', '--output', str(output), '--pricing-proof', str(proof),
        '--scientific-policy', 'machine-dual-review-v2', '--identity-resources', resource['path'],
        '--model-budget-usd', '200', '--max-request-usd', '0.10', '--max-dispatches', '50000', '--max-attempts', '2']) == 0
    configured = json.loads(output.read_text())
    assert configured['scientific_policy'] == {'id': POLICY_V2['id'], 'sha256': digest(POLICY_V2)}
    assert 'machine_scientific_review' in configured['models']
    assert configured['scientific_identity_resources'] == resource
    assert configured['authorization_sha256'] == 'NOT_APPROVED'
    capsys.readouterr()
    case, path, values, approval, budget, _ = financial_case(tmp_path)
    original = {str(p): file_hash(p) for p in (path, approval, budget.path)}
    assert main(['bind-scientific-policy', '--root', str(case.parent), '--case-id', 'CASE',
        '--execution-config', str(path), '--owner-authorization-ref', 'CLI_EXPLICIT_LAYERED_REPAIR',
        '--identity-resources', resource['path']]) == 0
    response = json.loads(capsys.readouterr().out)
    assert response['status'] == 'SCIENTIFIC_POLICY_BOUND_NO_SPEND_OR_RECOVERY_PERMISSION'
    assert {str(p): file_hash(p) for p in (path, approval, budget.path)} == original
    args = build_parser().parse_args(['run', '--case-id', 'CASE', '--query', 'fixture question',
        '--execution-profile', 'machine-reviewed-v2', '--scientific-policy-binding', response['scientific_policy_binding']['path']])
    assert args.execution_profile == 'machine-reviewed-v2'


def test_signed_task_profile_transition_preserves_original_query_coverage_and_finance(tmp_path):
    query = 'original natural-language question'
    case, path, values, approval, budget, _ = financial_case(tmp_path, task_query=query)
    originals = {str(p): file_hash(p) for p in (path, approval, budget.path)}
    rows = ledger_state(budget.path)
    binding = issue_binding(case, path, authorization_ref='APPROVED_V2_TASK_PROFILE_TRANSITION')
    controls = {'coverage_mode': 'exhaustive', 'execution_profile': 'machine-reviewed-v2',
        'scientific_policy_binding': binding}
    assert validate_task_binding(case, values, controls, query)
    transition = json.loads(Path(binding['path']).read_text())['execution_contract_transition']
    assert transition == {'from_execution_profile': 'machine-reviewed-v1',
        'to_execution_profile': 'machine-reviewed-v2', 'predecessor_task_binding': values['task_binding'],
        'query_and_coverage_unchanged': True, 'financial_contract_unchanged': True}
    assert {str(p): file_hash(p) for p in (path, approval, budget.path)} == originals
    assert ledger_state(budget.path) == rows
    # Old exact-profile execution remains governed by the original task contract.
    assert validate_task_binding(case, values,
        {'coverage_mode': 'exhaustive', 'execution_profile': 'machine-reviewed-v1'}, query)


@pytest.mark.parametrize('failure', ['query', 'coverage', 'profile', 'missing_binding', 'forged_binding', 'transition_tamper', 'transition_mismatch_signed', 'reverse_profile'])
def test_task_upgrade_rejects_unapproved_task_or_transition_changes(tmp_path, failure):
    query = 'immutable original question'
    case, path, values, _, budget, _ = financial_case(tmp_path, task_query=query)
    binding = issue_binding(case, path, authorization_ref='BOUNDED_TASK_PROFILE_UPGRADE')
    controls = {'coverage_mode': 'exhaustive', 'execution_profile': 'machine-reviewed-v2',
        'scientific_policy_binding': binding}
    if failure == 'query':
        query = 'different question'
    elif failure == 'coverage':
        controls['coverage_mode'] = 'bounded'
    elif failure == 'profile':
        controls['execution_profile'] = 'development'
    elif failure == 'missing_binding':
        controls.pop('scientific_policy_binding')
    elif failure == 'forged_binding':
        doc = json.loads(Path(binding['path']).read_text())
        doc['signature'] = '0' * 64
        atomic(binding['path'], doc)
        binding['sha256'] = file_hash(binding['path'])
    elif failure == 'transition_tamper':
        doc = json.loads(Path(binding['path']).read_text())
        doc['execution_contract_transition']['predecessor_task_binding']['coverage_mode'] = 'bounded'
        atomic(binding['path'], doc)
        binding['sha256'] = file_hash(binding['path'])
    elif failure == 'transition_mismatch_signed':
        # A deliberately malformed issuer fixture proves transition semantics
        # are checked independently from the signature and budget fingerprint.
        doc = json.loads(Path(binding['path']).read_text())
        doc.pop('signature')
        doc['execution_contract_transition']['from_execution_profile'] = 'development'
        key = (case / '.scientific_policy_bindings' / '.issuer_key').read_bytes()
        doc['signature'] = hmac.new(key, canonical(doc).encode(), hashlib.sha256).hexdigest()
        atomic(binding['path'], doc)
        binding['sha256'] = file_hash(binding['path'])
    elif failure == 'reverse_profile':
        values = deepcopy(values)
        values['task_binding']['execution_profile'] = 'machine-reviewed-v2'
        controls['execution_profile'] = 'machine-reviewed-v1'
    rows = ledger_state(budget.path)
    with pytest.raises(ValueError, match='approved_task_query_or_execution_contract_mismatch'):
        validate_task_binding(case, values, controls, query)
    assert ledger_state(budget.path) == rows


def test_same_profile_still_rejects_wrong_query_and_coverage(tmp_path):
    case, _, values, _, _, _ = financial_case(tmp_path, task_query='approved task')
    for query, coverage in [('other task', 'exhaustive'), ('approved task', 'bounded')]:
        with pytest.raises(ValueError, match='approved_task_query_or_execution_contract_mismatch'):
            validate_task_binding(case, values, {'execution_profile': 'machine-reviewed-v1', 'coverage_mode': coverage}, query)
