"""Actual V11 retained path; only synthetic external transport is substituted."""
from copy import deepcopy
import json
from pathlib import Path
import socket

import pytest

from code_engine.orchestration.pilot_backend import ExistingStagesBackend
from code_engine.orchestration.pilot_case import PilotCaseExecutor
from code_engine.research.machine_authority import MachineAuthority
from code_engine.research.machine_policy import POLICY_V2
from code_engine.research.record_store import load_records
from code_engine.research.storage import atomic, file_hash
from tests.test_consolidated_transport_chain import execute_chain, ChainTransport
from tests.test_system_a_layered_v2 import identity_pin


@pytest.fixture(autouse=True)
def no_external_io(monkeypatch):
    def deny(*args, **kwargs):
        raise AssertionError('SYNTHETIC_TRANSPORT_ONLY_NO_NETWORK')
    monkeypatch.setattr(socket.socket, 'connect', deny)
    monkeypatch.setattr(socket, 'getaddrinfo', deny)


@pytest.mark.parametrize('fault, expected_facts', [(None, 2), ('fact_disagreement', 0)])
def test_v11_retained_scope_v2_skips_extraction_clears_old_auth_and_runs_current_review(
        tmp_path, fault, expected_facts):
    # Generate honest native extraction bytes through the actual transport path;
    # the first pass is an engineering record batch, not a fabricated ready flag.
    package, old_authority, initial_transport, budget, initial_executor, original = execute_chain(
        tmp_path / 'initial', request_updates={'exhaustive_phase': 'records'})
    assert package['terminal_state'] == 'EXHAUSTIVE_RECORD_BATCH_COMPLETED', package['reason']
    retained = package['run_manifest']['retained_record_manifest']
    assert len(load_records(retained)) == 2
    assert initial_transport.external_stages.count('experimental_v3_core') == 2
    old_calls, old_accounting = len(initial_transport.external_stages), budget.snapshot()
    with old_authority.active():
        assert initial_executor.run(original) == package
    assert len(initial_transport.external_stages) == old_calls
    assert budget.snapshot() == old_accounting

    # Simulate serialized historical claims. They must not be authenticated,
    # inherited, or even read as usable receipts in the new V11 execution.
    doc = json.loads(Path(retained['path']).read_text())
    stale = {'path': str(tmp_path / 'DOES_NOT_EXIST_OLD_APPROVAL.json'), 'sha256': '0' * 64}
    for record in doc['records']:
        record['scientific_authorization'] = record['fact_eligible'] = True
        for permission in ('experimental_fact_authorization', 'machine_review_authorization',
                'context_review_authorization'):
            record[permission] = deepcopy(stale)
            record.setdefault('prepared', {})[permission] = deepcopy(stale)
    path = tmp_path / 'retained_with_stale_claims.json'
    atomic(path, doc)
    pin = {'path': str(path), 'sha256': file_hash(path)}

    transport = ChainTransport(fault)
    backend = ExistingStagesBackend(repository=Path.cwd(), catalog=initial_executor.backend.catalog,
        transport=transport, pricing=initial_executor.backend.pricing, machine_reviewed=True,
        scientific_policy=POLICY_V2['id'], live_quality_contract=True, consolidated_repair=True,
        extraction_scope_contract='literal-experiment-scope-v2')
    # Default backend retains the old extraction scope and fingerprint contract;
    # only the new backend explicitly selects v2. No retained V3 request is sent.
    assert initial_executor.backend.extraction_scope_contract == 'literal-experiment-scope-v1'
    assert backend.extraction_scope_contract == 'literal-experiment-scope-v2'
    authority_root = tmp_path / 'current_authority'
    authority_root.mkdir()
    authority = MachineAuthority(authority_root, fixture=True, policy_id=POLICY_V2['id'],
        identity_resources=identity_pin(authority_root))
    request = {**original, 'case_id': 'CURRENT_RETAINED_SCOPE_V2', 'retained_record_manifest': pin}
    executor = PilotCaseExecutor(tmp_path / 'current_cases', initial_executor.seen, budget, backend)
    before = budget.snapshot()
    with authority.active():
        current = executor.run(request)
    admission = current['run_manifest']['machine_admission_summary']
    assert admission['fact_admitted_records'] == expected_facts, current['reason']
    assert set(transport.external_stages) <= {'machine_scientific_review:fact',
        'machine_scientific_review:core', 'machine_scientific_review:context'}
    assert transport.external_stages.count('machine_scientific_review:fact') == 4
    statuses = {row['stage']: row['status'] for row in current['run_manifest']['stages']}
    assert statuses['builder_v4'] == statuses['quality_v2'] == 'skipped'
    assert not any(stage in transport.external_stages
        for stage in ('builder_v4', 'quality_v2', 'experimental_v3_core'))
    fact_requests = [row for row in transport.sends if row['kind'] == 'fact']
    assert len(fact_requests) == 4
    assert all(row['source_evidence'][0]['source_scope_context']['usage'] == 'noncitable_scope_context_only'
        for row in fact_requests)
    assert all('DOES_NOT_EXIST_OLD_APPROVAL' not in json.dumps(row) for row in transport.sends)
    if expected_facts:
        assert transport.external_stages.count('machine_scientific_review:context') == 4
        assert all(row['fact_gate']['eligible'] for row in admission['observations'])
        assert all(row['context_review']['status'] == 'APPROVED' for row in admission['observations'])
    else:
        assert all(row['fact_review']['status'] != 'APPROVED' for row in admission['observations'])
    # Existing charges remain cumulative; rerunning the same retained execution
    # reuses its sealed result and adds neither external sends nor ledger rows.
    after = budget.snapshot()
    assert len(after['requests']) > len(before['requests'])
    assert after['accounted_nusd'] > before['accounted_nusd']
    calls = len(transport.external_stages)
    with authority.active():
        assert executor.run(request) == current
    assert len(transport.external_stages) == calls
    assert budget.snapshot() == after
    assert len(load_records(pin)) == 2  # Retained bytes remain intact.
