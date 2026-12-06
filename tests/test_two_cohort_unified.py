"""Real two-cohort controller with acquisition/model transports replaced only."""
import copy
import json
from pathlib import Path

import pytest

from code_engine.research.runner import ResearchRunner
from code_engine.research.machine_policy import POLICY_V2
from code_engine.research.storage import atomic, digest
from tests.test_question_answer_unified import SixSources
from tests.test_research_exhaustive import exhaustive_controls, no_real_network
from tests.test_unified_research_cli import config


class TwelveSources(SixSources):
    def search_page(self,query,*,cursor,page_size):
        end=min(12,cursor+page_size)
        return {'records':[{'pmid':str(880000000+i)} for i in range(cursor,end)],
                'total':12,'next_cursor':end if end<12 else None}

    def send(self,provider,body):
        value=super().send(provider,body)
        if 'OUTPUT_JSON_SCHEMA:' in body['messages'][0]['content']:
            from code_engine.schemas.fulltext_observation_draft import LIVE_DRAFT_SCHEMA_VERSION
            # An empty experimental result is a legitimate external response.
            payload=json.loads(value['choices'][0]['message']['content'])
            payload['schema_version']=LIVE_DRAFT_SCHEMA_VERSION
            value['choices'][0]['message']['content']=json.dumps(payload)
        return value


def test_two_cohorts_retain_remaining_work_and_do_not_turn_empty_into_fact(tmp_path,monkeypatch):
    cfg,values=config(tmp_path)
    values['models']['machine_scientific_review']=copy.deepcopy(values['models']['experimental_v3_core'])
    values['scientific_policy']={'id':POLICY_V2['id'],'sha256':digest(POLICY_V2)};atomic(cfg,values)
    transport=TwelveSources()
    monkeypatch.setattr('code_engine.research.runner.get_transport',lambda *a,**kw:transport)
    runner=ResearchRunner(tmp_path/'research','CASE')
    run=runner.store.create('androgen receptor affects skeletal muscle regeneration',exhaustive_controls(
        execution_profile='machine-reviewed-v2',validation_mode='two-cohort-v1',
        execution_config=str(cfg),offline_recording=str(tmp_path/'recording.json')))
    report=runner.execute(run);summary=report['exhaustive']
    assert summary,report
    assert summary['counts']['download_success']==12
    assert summary['queue']['paper']=={'DONE':10,'PENDING':2},summary
    gate=summary['answer_pilot']
    assert gate['schema_version']=='question_answer_two_cohort_v1'
    assert gate['active_cohort']=='GENERALIZATION' and gate['status']=='BLOCKED'
    assert 'no_current_question_supported_fact' in gate['blockers']
    assert not report['question_evidence_answer']['evidence_rows']
    assert report['execution_accounting']['new_dispatches']>0
    sends=len(transport.sends);cost=report['costs']['settled_nusd']
    _,resumed=runner.resume(run)
    assert len(transport.sends)==sends and resumed['costs']['settled_nusd']==cost
    assert resumed['execution_accounting']['new_dispatches']==0
    assert resumed['exhaustive']['queue']['paper']=={'DONE':10,'PENDING':2}


@pytest.mark.parametrize('after_settlement', [False, True])
def test_known_worker_failure_none_result_immediately_stops_two_cohort_batch(tmp_path, monkeypatch, after_settlement):
    """Controller fault injection; all queue/ledger/pilot logic remains real.

    Provider failures usually produce a sealed failed package. This targets the
    distinct worker-exception boundary where _perform_paper returns None, with
    both no-work and already-settled-work scenarios. No scientific gate is
    replaced or made to pass by the injected worker failure.
    """
    from code_engine.orchestration.pilot_case import PilotCaseExecutor, ModelFailure
    cfg, values = config(tmp_path)
    values['models']['machine_scientific_review'] = copy.deepcopy(values['models']['experimental_v3_core'])
    values['scientific_policy'] = {'id': POLICY_V2['id'], 'sha256': digest(POLICY_V2)}
    atomic(cfg, values)
    transport = TwelveSources()
    monkeypatch.setattr('code_engine.research.runner.get_transport', lambda *a, **kw: transport)
    original = PilotCaseExecutor.run
    attempted = []
    def worker_failure(executor, request):
        assert request['exhaustive_phase'] == 'records'
        attempted.append(str(executor.root))
        if after_settlement:
            original(executor, request)
        raise ModelFailure('EXPLICIT_KNOWN_SPEND_WORKER_FAILURE')
    monkeypatch.setattr(PilotCaseExecutor, 'run', worker_failure)
    runner = ResearchRunner(tmp_path / 'research', 'CASE')
    run = runner.store.create('androgen receptor affects skeletal muscle regeneration', exhaustive_controls(
        execution_profile='machine-reviewed-v2', validation_mode='two-cohort-v1',
        execution_config=str(cfg), offline_recording=str(tmp_path / 'recording.json')))
    report = runner.execute(run)
    summary = report['exhaustive']
    assert summary['queue']['paper'] == {'FAILED': 1, 'PENDING': 11}, summary
    assert len(attempted) == 1
    pilot = summary['answer_pilot']
    assert pilot['status'] == 'BLOCKED' and pilot['active_cohort'] == 'DEVELOPMENT_REGRESSION'
    assert 'pilot_technical_or_response_contract_failure' in pilot['blockers']
    assert len(pilot['technical_failures']) == 1
    assert 'MODEL_FAILED' in pilot['technical_failures'][0]['reason']
    assert report['costs']['unknown_nusd'] == 0
    # Planner calls precede paper execution. Only the first paper may produce
    # construction requests; no other leased paper is allowed to start.
    tokens = {b['messages'][-1]['content'].splitlines()[0] for b in transport.sends
        if b['messages'][-1]['content'].startswith('Source token: ')}
    assert len(tokens) == (1 if after_settlement else 0)
    assert report['execution_accounting']['new_dispatches'] > (1 if after_settlement else 0)
    progress = json.loads((run / 'exhaustive_progress.json').read_text())
    assert 'LEASED' not in progress['queue']['paper']
    assert len(list(Path(summary['work_directory']).glob('papers/*/execution_failure.json'))) == 1
    sends, cost = len(transport.sends), report['costs']['settled_nusd']
    _, resumed = runner.resume(run)
    assert len(attempted) == 1 and len(transport.sends) == sends
    assert resumed['costs']['settled_nusd'] == cost
    assert resumed['execution_accounting']['new_dispatches'] == 0
    assert resumed['exhaustive']['queue']['paper'] == {'FAILED': 1, 'PENDING': 11}


def test_verified_reference_run_cannot_be_applied_to_changed_development_sources(tmp_path, monkeypatch):
    """A genuinely sealed first-five run cannot authorize a different cohort."""
    from code_engine.research.answer_pilot import development_reference, TwoCohortGate
    from code_engine.research.work_queue import WorkQueue
    cfg, values = config(tmp_path)
    values['models']['machine_scientific_review'] = copy.deepcopy(values['models']['experimental_v3_core'])
    values['scientific_policy'] = {'id': POLICY_V2['id'], 'sha256': digest(POLICY_V2)}
    atomic(cfg, values)
    transport = SixSources()
    monkeypatch.setattr('code_engine.research.runner.get_transport', lambda *a, **kw: transport)
    runner = ResearchRunner(tmp_path / 'research', 'CASE')
    run = runner.store.create('androgen receptor affects skeletal muscle regeneration', exhaustive_controls(
        execution_profile='machine-reviewed-v2', execution_config=str(cfg),
        offline_recording=str(tmp_path / 'recording.json')))
    report = runner.execute(run)
    assert report['exhaustive']['answer_pilot']['status'] == 'BLOCKED'
    reference = development_reference(tmp_path / 'research/CASE', run.name)
    assert len(reference['publication_identities']) == 5
    queue = WorkQueue(tmp_path / 'new_autonomous_queue.sqlite')
    for index in range(12):
        # Queue-planning fixtures only, deliberately different stable source
        # identities. No source retrieval/admission/permission is requested.
        queue.put('paper', {'identity': {'pmid': str(990000000 + index),
            'pmcid': 'PMC' + str(990000000 + index)},
            'binding': {'source_sha256': digest(['different-source', index])}})
    sends = len(transport.sends)
    with pytest.raises(ValueError, match='development_cohort_changed_after_autonomous_acquisition'):
        TwoCohortGate(tmp_path / 'new_gate', queue, development_reference=reference)
    assert len(transport.sends) == sends
    assert not (tmp_path / 'new_gate/selection.json').exists()
    assert queue.snapshot()['paper'] == {'PENDING': 12}
