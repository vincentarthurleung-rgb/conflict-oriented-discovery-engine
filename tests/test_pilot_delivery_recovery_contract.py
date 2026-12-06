"""Versioned delivery integration; real gates, external transport fixtures only."""
import copy
import json
import socket
from pathlib import Path

import pytest

from code_engine.discovery.ai_review_shadow import content_hash
from code_engine.orchestration.pilot_delivery import (
    CASE_STAGE_CONTRACTS, STAGES_V1, expected_case_stages,
    make_case_package, validate_case_package, case_review_rows,
)


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    def deny(*args, **kwargs):
        raise AssertionError('NO_REAL_NETWORK_OR_PAID_MODEL')
    for name in ('connect', 'connect_ex'):
        monkeypatch.setattr(socket.socket, name, deny)
    for name in ('getaddrinfo', 'create_connection'):
        monkeypatch.setattr(socket, name, deny)


def manifest(version):
    value = dict(case_id='CASE', question='Engineering contract fixture',
                 evidence_mode='authentic_seen_replay', input_sha256='a' * 64,
                 sources=[], stages=[], terminal_state='NOT_EVALUABLE',
                 terminal_reason='No scientific evidence in this contract fixture')
    if version is not None:
        value['stage_contract_version'] = version
    if version == 'case_stages_v9_recovery':
        value['execution_profile'] = 'machine-reviewed-v1'
    if version in ('case_stages_v10_scientific_layers','case_stages_v11_consolidated_repair'):
        value['execution_profile'] = 'machine-reviewed-v2'
    tip = value['input_sha256']
    for stage in expected_case_stages(version):
        row = dict(case_id='CASE', stage=stage, status='blocked',
                   reason=value['terminal_reason'], previous_sha256=tip,
                   output_sha256=None)
        row['stage_sha256'] = content_hash(row)
        tip = row['stage_sha256']
        value['stages'].append(row)
    value['stage_chain_tip'] = tip
    return value


def package(version):
    return make_case_package(manifest(version), pairs=[], artifacts=[],
                             costs={'requests': [], 'accounted_nusd': 0})


def repin(value):
    value['package_sha256'] = content_hash({k: v for k, v in value.items()
                                         if k != 'package_sha256'})
    return value


@pytest.mark.parametrize('version', [None, *CASE_STAGE_CONTRACTS])
def test_known_contracts_preserve_historical_envelopes(version):
    value = package(version)
    validate_case_package(value)
    machine = version in ('case_stages_v7', 'case_stages_v9_recovery', 'case_stages_v10_scientific_layers','case_stages_v11_consolidated_repair')
    assert value['schema_version'] == ('system_a_machine_case_attempt_v1'
                                       if machine else 'ai_provisional_case_attempt_v1')
    assert value['scientific_authorization'] is False
    assert value['human_gold'] is False
    assert expected_case_stages(None) == STAGES_V1
    if version in ('case_stages_v10_scientific_layers','case_stages_v11_consolidated_repair'):
        assert value['namespace']=='system_a_machine_review_v2'


@pytest.mark.parametrize('profile',[None,'machine-reviewed-v1','development',True])
def test_layered_contract_requires_explicit_v2_profile(profile):
    value=package('case_stages_v10_scientific_layers')
    value['run_manifest']['execution_profile']=profile
    with pytest.raises(ValueError,match='layered_case_requires_explicit_v2_profile'):
        validate_case_package(repin(value))


@pytest.mark.parametrize('version', ['case_stages_v10', '', False, 9, ['case_stages_v1']])
def test_unknown_versions_do_not_fall_back_to_legacy(version):
    value = package(None)
    value['run_manifest']['stage_contract_version'] = version
    with pytest.raises(ValueError, match='unknown_case_stage_contract'):
        validate_case_package(repin(value))
    with pytest.raises(ValueError, match='unknown_case_stage_contract'):
        make_case_package(value['run_manifest'], pairs=[], artifacts=[], costs={})


@pytest.mark.parametrize('profile', [None, 'development', True])
def test_version_or_self_reported_machine_flag_cannot_select_machine_contract(profile):
    value = package('case_stages_v9_recovery')
    value['run_manifest']['execution_profile'] = profile
    value['run_manifest']['machine_reviewed'] = True
    with pytest.raises(ValueError, match='recovery_case_requires_explicit_machine_profile'):
        validate_case_package(repin(value))


@pytest.mark.parametrize('fault', ['sequence', 'hash', 'lineage', 'tip', 'provisional_envelope'])
def test_recovery_contract_keeps_stage_integrity_checks(fault):
    value = package('case_stages_v9_recovery')
    stages = value['run_manifest']['stages']
    if fault == 'sequence':
        stages[0]['stage'] = 'invented_stage'
        # A self-consistent hash chain still cannot change the stage contract.
        tip = value['run_manifest']['input_sha256']
        for row in stages:
            row['previous_sha256'] = tip
            row['stage_sha256'] = content_hash({k: v for k, v in row.items() if k != 'stage_sha256'})
            tip = row['stage_sha256']
        value['run_manifest']['stage_chain_tip'] = tip
    elif fault == 'hash':
        stages[0]['output_sha256'] = 'f' * 64
    elif fault == 'lineage':
        stages[1]['previous_sha256'] = 'f' * 64
    elif fault == 'tip':
        value['run_manifest']['stage_chain_tip'] = 'f' * 64
    else:
        value['schema_version'] = 'ai_provisional_case_attempt_v1'
    with pytest.raises(ValueError, match={
        'sequence': 'case_stage_chain_invalid', 'hash': 'case_stage_hash_mismatch',
        'lineage': 'case_stage_lineage_invalid', 'tip': 'case_stage_chain_invalid',
        'provisional_envelope': 'invalid_machine_package_authority',
    }[fault]):
        validate_case_package(repin(value))


def test_recovery_records_executor_package_queue_and_export(tmp_path):
    """Run the actual failing records request, not a manufactured stage chain."""
    from code_engine.research.runner import ResearchRunner
    from code_engine.research.budget import ResearchBudget, PlannerClient
    from code_engine.research.adapters import make_catalog, frozen_scientific_inputs
    from code_engine.research.machine_policy import POLICY_ID, POLICY_SHA256
    from code_engine.research.machine_authority import MachineAuthority
    from code_engine.research.storage import atomic
    from code_engine.research.task_scope import build_task_scope
    from code_engine.orchestration.pilot_case import PilotCaseExecutor
    from code_engine.orchestration.pilot_backend import ExistingStagesBackend
    from code_engine.orchestration.pilot_dataset import verify_dataset, atlas_review_records
    from code_engine.search.search_plan_replay import load_frozen_search_plan
    from tests.test_unified_research_cli import config
    from tests.test_research_exhaustive import exhaustive_controls
    from tests.test_system_a_unified_machine_run import MachineTransport

    cfg, values = config(tmp_path)
    values['models']['machine_scientific_review'] = copy.deepcopy(values['models']['experimental_v3_core'])
    values['scientific_policy'] = {'id': POLICY_ID, 'sha256': POLICY_SHA256}
    atomic(cfg, values)
    transport = MachineTransport()
    runner = ResearchRunner(tmp_path / 'research', 'CASE')
    controls = exhaustive_controls(execution_profile='machine-reviewed-v1',
                                  execution_config=str(cfg))
    query = 'androgen receptor affects skeletal muscle regeneration'
    run = runner.store.create(query, controls)
    request = json.loads((run / 'request.json').read_text())
    budget = ResearchBudget(runner.store.case / 'costs-offline.sqlite', values,
                            offline=True, case_id='CASE')
    runner.plan(run, client=PlannerClient(budget, transport, runner.store.case / 'planner_requests', lambda: True))
    plan, _ = load_frozen_search_plan(run / 'plan/CASE/search_plan.frozen.json', fail_if_drift=True)
    semantic = json.loads((run / 'plan/CASE/semantic_intake.json').read_text())['research_intent']
    frozen = dict(case_id='CASE', question=query, scope={'review_scope': 'DEVELOPMENT_RESEARCH_RUN'},
                  paper_count_limit=None, queries=[q.model_dump(mode='json') for q in plan.pubmed_queries
                                                   if q.allowed_for_l1_acquisition and q.passed_query_guard],
                  retrieval_terms={'primary': semantic['primary_entities'],
                                   'secondary': semantic.get('outcome_entities', []) + semantic.get('context_terms', [])},
                  inclusion_criteria=['Frozen candidate requires source review'], exclusion_criteria=['Source gates'])
    catalog, registry, _ = make_catalog(runner.store.case, run, request, frozen, controls,
                                       offline=True, metadata_client=transport, source_transport=transport)
    pins = frozen_scientific_inputs(run, request)
    scope = build_task_scope(json.loads(Path(pins['frozen_semantic_intake']['path']).read_text()))
    pricing = {s: budget.models[s] for s in budget.models if s != 'planner'}
    backend = ExistingStagesBackend(repository=Path.cwd(), catalog=catalog, transport=transport,
                                    pricing=pricing, machine_reviewed=True)
    actual = dict(case_id='CASE', question=query, scope=frozen['scope'],
                  evidence_mode='development_research_run', model_stages={s: s for s in pricing},
                  assessment_generation='native_source_assessment_generation_v1', preserve_extraction_assets=True,
                  execution_profile='machine-reviewed-v1', recovery_contract='targeted_pipeline_recovery_v1',
                  exhaustive_phase='records', max_pairs=None, **pins,
                  scientific_scope=scope['scientific_scope'], unresolved_scientific_scope=scope['unresolved_scientific_scope'])
    executor = PilotCaseExecutor(run / 'science', registry, budget, backend)
    authority = MachineAuthority(runner.store.case / '.machine_authority_offline', fixture=True)
    with authority.active():
        result = executor.run(actual)
    assert result['run_manifest']['stage_contract_version'] == 'case_stages_v9_recovery'
    assert result['schema_version'] == 'system_a_machine_case_attempt_v1'
    stages = {row['stage']: row for row in result['run_manifest']['stages']}
    assert stages['experimental_v3_core']['status'] == 'executed', result['reason']
    assert result['terminal_state'] == 'EXHAUSTIVE_RECORD_BATCH_COMPLETED', result['reason']
    validate_case_package(result)
    dataset = verify_dataset(run / 'science/CASE/dataset')
    assert dataset['scientific_counts']['experimental_observations'] > 0
    queue = case_review_rows(result)
    assert queue == [json.loads((run / 'science/CASE/manual_review_queue.jsonl').read_text())]
    # Actual export consumer validates the queue hash but does not grant A authority.
    from code_engine.system_b.annotation_schemas.registry import canonical_json
    import hashlib
    exported = {'items': [dict(case_id='CASE', review_item_id=queue[0]['review_item_id'],
        review_item_source_hash=hashlib.sha256(canonical_json(queue[0]).encode()).hexdigest(),
        reviewer_user_id='ENGINEERING_FIXTURE', schema_hash='fixture', instructions_hash='fixture')]}
    exported['page_sha256'] = content_hash(exported)
    assert len(atlas_review_records(exported, result)) == 1
    assert not result['scientific_authorization']
    sends, accounted = len(transport.sends), budget.snapshot()['accounted_nusd']
    with authority.active():
        assert executor.run(actual)['package_sha256'] == result['package_sha256']
    assert len(transport.sends) == sends
    assert budget.snapshot()['accounted_nusd'] == accounted
