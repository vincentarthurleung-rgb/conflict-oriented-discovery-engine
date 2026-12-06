"""Operational reads cannot grant scientific authority or repair history."""
import json
import os
from pathlib import Path
import sqlite3
from types import SimpleNamespace

import pytest

from code_engine.research.storage import atomic, digest, file_hash, lock
from code_engine.research.status_projection import execution_owner, inspect_execution_config, project_status
from code_engine.orchestration.pilot_budget import ModelBudget


@pytest.fixture
def run(tmp_path):
    case = tmp_path / 'CASE'; path = case / 'runs' / 'RUN'; path.mkdir(parents=True)
    config = {'kind':'offline_billing_fixture','case_id':'CASE','total_cap_usd':'200','case_cap_usd':'200',
              'max_request_usd':'0.10','max_dispatches':50000,'max_attempts':2,
              'models':{'planner':{'provider':'test','model':'test','verification_basis':'fixture',
                                  'input_usd_per_million':'1','output_usd_per_million':'1',
                                  'max_input_tokens':10,'max_output_tokens':10}}}
    cp = tmp_path / 'config.json'; atomic(cp, config)
    request = {'case_id':'CASE','run_id':'RUN','controls':{'offline':True,'execution_config':str(cp),'model_budget_usd':'200'}}
    atomic(path/'request.json', request)
    atomic(path/'state.json', {'status':'RUNNING','request_sha256':digest(request),
                              'stages':{'modern_pipeline':{'status':'RUNNING','reason':'started'}}})
    return SimpleNamespace(case=case,path=path,config=config,cp=cp,request=request)


def ledger(run, states):
    path = run.case/'costs-offline.sqlite'
    with sqlite3.connect(path) as db:
        db.execute('CREATE TABLE metadata(key TEXT,value TEXT)')
        db.execute('INSERT INTO metadata VALUES(?,?)', ('config_hash',ModelBudget.pricing_fingerprint(run.config)))
        db.execute("INSERT INTO metadata VALUES('blocked','')")
        db.execute('CREATE TABLE requests(request_id TEXT,case_id TEXT,logical_id TEXT,attempt INTEGER,model_key TEXT,reserved INTEGER,charged INTEGER,state TEXT,input_tokens INTEGER,output_tokens INTEGER)')
        for index, (state, reserved, charged) in enumerate(states):
            db.execute('INSERT INTO requests VALUES(?,?,?,?,?,?,?,?,?,?)',
                       (str(index),'CASE','quality:PMC1:hash',1,'planner',reserved,charged,state,None,None))
    return path


def seal(run):
    state = json.loads((run.path/'state.json').read_text()); state['status']='PARTIAL_WITH_BLOCKERS'
    atomic(run.path/'state.json',state)
    atomic(run.path/'report.json',{'case_id':'CASE','run_id':'RUN','status':'PARTIAL_WITH_BLOCKERS',
                                 'exhaustive':{'counts':{'experimental_records':4,'formal_admitted_records':1,'L4_decisions':0,'published_conflicts':0}}})
    atomic(run.path/'sealed.json',{'report_sha256':file_hash(run.path/'report.json'),'state_sha256':file_hash(run.path/'state.json')})


def snapshot(root):
    return {str(p.relative_to(root)):p.read_bytes() for p in root.rglob('*') if p.is_file()}


def test_no_ledger_or_queue_creation_and_interrupted_not_running(run):
    before = snapshot(run.case)
    value = project_status(run.case,run.path)
    assert value['effective_status']=='INTERRUPTED'
    assert value['activity']['state']=='inactive'
    assert value['budget']['status']=='NOT_CREATED'
    assert value['queue']['status']=='NOT_CREATED'
    assert before == snapshot(run.case)
    assert value['mutations']==value['network_probes']==value['model_sends']==0


def test_sealed_terminal_overrides_stale_running_without_rewriting(run):
    seal(run); before=snapshot(run.case)
    value=project_status(run.case,run.path)
    assert value['seal_integrity']=='VALID'
    assert value['effective_status']=='PARTIAL_WITH_BLOCKERS'
    assert value['activity']['state']=='inactive'
    assert value['stages']['modern_pipeline']['recorded_status']=='RUNNING'
    assert value['stages']['modern_pipeline']['effective_status']=='STOPPED_WITH_RUN'
    assert value['scientific']['recorded_counts']['formal_admitted_records']==1
    assert not value['scientific']['scientific_authorization_granted_by_projection']
    assert snapshot(run.case)==before


@pytest.mark.parametrize('filename',['state.json','report.json'])
def test_seal_drift_never_projects_success(run,filename):
    seal(run)
    with (run.path/filename).open('a') as stream: stream.write(' ')
    value=project_status(run.case,run.path)
    assert value['seal_integrity']=='INVALID'
    assert value['effective_status']=='UNVERIFIED'
    assert value['readiness']['resume']=='BLOCKED'
    assert value['scientific']['recorded_counts']['formal_admitted_records'] is None


def test_valid_lock_and_process_bound_owner_only(run):
    with lock(run.case/'.execution.lock'):
        value=project_status(run.case,run.path)
        assert value['activity']['state']=='unverified'
        with execution_owner(run.case,run.path):
            value=project_status(run.case,run.path)
            assert value['activity']['state']=='active'
            assert value['activity']['owner_verified']
            assert value['readiness']['resume']=='BLOCKED'
        assert project_status(run.case,run.path)['activity']['state']=='unverified'
    assert project_status(run.case,run.path)['activity']['state']=='inactive'


def test_owner_requires_preexisting_lock_and_finishes_on_exception(run):
    with pytest.raises(ValueError,match='existing_case_lock'):
        with execution_owner(run.case,run.path): pass
    assert not (run.path/'execution_owner.json').exists()
    with lock(run.case/'.execution.lock'):
        with pytest.raises(RuntimeError):
            with execution_owner(run.case,run.path): raise RuntimeError('crash simulation')
        assert json.loads((run.path/'execution_owner.json').read_text())['state']=='INACTIVE'


def test_pid_reuse_or_owner_rebind_not_active(run):
    with lock(run.case/'.execution.lock'):
        with execution_owner(run.case,run.path):
            for name in (run.path/'execution_owner.json',run.case/'.execution_owner.json'):
                owner=json.loads(name.read_text()); owner['process']['start_ticks']='0'; atomic(name,owner)
            assert project_status(run.case,run.path)['activity']['state']=='unverified'


def test_real_ledger_not_empty_temporary_budget(run):
    ledger(run,[('SETTLED',90,30),('DISPATCHED',78,None),('REJECTED',11,None)])
    before=snapshot(run.case)
    value=project_status(run.case,run.path)
    assert value['budget']['accounted_nusd']==119
    assert value['budget']['settled_nusd']==30
    assert value['budget']['unknown_nusd']==78
    assert value['budget']['blocking_unknown_nusd']==78
    assert value['readiness']['resume']=='BLOCKED'
    assert 'UNKNOWN_SPEND_REQUIRES_RECONCILIATION' in value['readiness']['blockers']
    assert before==snapshot(run.case)


def test_validated_isolation_only_releases_other_papers(run,monkeypatch):
    ledger(run,[('DISPATCHED',78,None)])
    from code_engine.research.reconciliation import IsolationRegistry
    monkeypatch.setattr(IsolationRegistry,'validated',lambda self:[{'request':{'request_id':'0'},'source_identity':{'pmcid':'PMC1'}}])
    value=project_status(run.case,run.path)
    assert value['budget']['unknown_nusd']==value['budget']['isolated_unknown_nusd']==78
    assert value['budget']['blocking_unknown_nusd']==0
    assert value['readiness']['resume']=='OTHER_PAPERS_ONLY'
    assert value['readiness']['quarantined_sources']==[{'pmcid':'PMC1'}]


def test_future_unknown_still_blocks_with_existing_isolation(run,monkeypatch):
    ledger(run,[('DISPATCHED',78,None),('DISPATCHED',20,None)])
    from code_engine.research.reconciliation import IsolationRegistry
    monkeypatch.setattr(IsolationRegistry,'validated',lambda self:[{'request':{'request_id':'0'},'source_identity':{'pmcid':'PMC1'}}])
    value=project_status(run.case,run.path)
    assert value['budget']['blocking_unknown_nusd']==20
    assert value['readiness']['resume']=='BLOCKED'


def test_forged_isolation_fails_closed(run):
    ledger(run,[('DISPATCHED',78,None)])
    recovery=run.case/'request_recovery'; recovery.mkdir()
    atomic(recovery/'fake.isolation.json',{'payload':{'request':{'request_id':'0'}},'signature':'fake'})
    value=project_status(run.case,run.path)
    assert value['budget']['status']=='UNVERIFIED'
    assert value['budget']['blocking_unknown_nusd']==78
    assert value['readiness']['resume']=='BLOCKED'


def test_queue_observation_does_not_recover_lease(run):
    work=run.case/'exhaustive'/'WORK'; work.mkdir(parents=True)
    with sqlite3.connect(work/'queue.sqlite') as db:
        db.execute('CREATE TABLE work(kind TEXT,state TEXT)')
        db.executemany('INSERT INTO work VALUES(?,?)',[('paper','LEASED'),('paper','PENDING_REVIEW'),('pair','DONE')])
    atomic(run.path/'exhaustive_progress.json',{'work_directory':str(work),'queue':{'paper':{'DONE':999}}})
    before=snapshot(run.case); value=project_status(run.case,run.path)
    assert value['queue']['counts']=={'pair':{'DONE':1},'paper':{'LEASED':1,'PENDING_REVIEW':1}}
    assert value['queue']['incomplete']
    assert value['activity']['state']=='inactive'
    assert snapshot(run.case)==before


def test_config_validation_creates_no_database_and_rejects_unapproved(run):
    before=snapshot(run.cp.parent)
    assert inspect_execution_config(run.cp,case_id='CASE',cli_cap='200',offline=True)['status']=='VALID'
    assert snapshot(run.cp.parent)==before
    assert inspect_execution_config(run.cp,case_id='CASE',cli_cap='200',offline=False)['status']=='INVALID'
    assert inspect_execution_config(run.cp,case_id='OTHER',cli_cap='200',offline=True)['status']=='INVALID'


def test_historical_snapshot_and_b_annotations_no_permission(run):
    from code_engine.research.machine_policy import POLICY_SHA256
    results=run.case/'machine_results_offline'; results.mkdir()
    atomic(results/'atlas_snapshot.json',{'runtime_sha256':'old','policy_sha256':POLICY_SHA256,'formal_conflicts':[{'fake':True}]})
    a=project_status(run.case,run.path)
    assert a['scientific']['publication']['status']=='HISTORICAL_RUNTIME_OR_POLICY'
    assert a['scientific']['publication']['active_formal_conflicts']==0
    b=run.case/'system_b'; b.mkdir(); atomic(b/'gold.json',{'score':100,'approved':True})
    c=project_status(run.case,run.path)
    for key in ('scientific','readiness','budget','activity'):
        assert a[key]==c[key]


def test_run_binding_drift_blocks(run):
    request=json.loads((run.path/'request.json').read_text()); request['query']='changed'; atomic(run.path/'request.json',request)
    value=project_status(run.case,run.path)
    assert value['effective_status']=='UNVERIFIED'
    assert not value['request_binding_valid']
    assert value['readiness']['resume']=='BLOCKED'


@pytest.fixture
def partial_job(run):
    from tests.test_system_a_machine_pipeline import synthetic_record
    from code_engine.research.record_store import export_records
    from code_engine.orchestration.pilot_delivery import expected_case_stages
    work=run.case/'exhaustive'/'WORK'; work.mkdir(parents=True)
    record=synthetic_record(run.case/'source',0,'decreased')
    record['source']['binding']['verified_identity']=record['source']['identity']
    record['prompt']=run.case/'source'/'prompt.txt';record['prompt'].write_text('Fixture prompt')
    source=record['source'];key=digest(source)
    dest=work/'papers'/key/'science'/'CASE';dest.mkdir(parents=True)
    pin=export_records([record],dest)
    previous='frozen-input';stages=[]
    for name in expected_case_stages('case_stages_v9_recovery'):
        stage={'case_id':'CASE','stage':name,'status':'executed','reason':'Fixture transport output',
               'previous_sha256':previous,'output_sha256':None}
        stage['stage_sha256']=digest(stage);previous=stage['stage_sha256'];stages.append(stage)
    manifest={'case_id':'CASE','sources':[{'identity':source['identity'],'source_sha256':source['binding']['source_sha256']}],
              'input_sha256':'frozen-input','stage_contract_version':'case_stages_v9_recovery',
              'stages':stages,'stage_chain_tip':previous,'retained_record_manifest':pin,
              'terminal_state':'PARTIAL_RESOURCE_STOP',
              'machine_admission_summary':{'observations':[{'status':'AUTHORIZED_MACHINE_CORE_AND_CONTEXT_REVIEWED'}]}}
    mp=dest/'final_manifest.json';atomic(mp,manifest)
    with sqlite3.connect(work/'queue.sqlite') as db:
        db.execute('CREATE TABLE work(kind TEXT,identity TEXT,payload TEXT,state TEXT,result TEXT)')
        db.execute('INSERT INTO work VALUES(?,?,?,?,?)',('paper',key,json.dumps(source),'LEASED',None))
    atomic(run.path/'exhaustive_progress.json',{'work_directory':str(work)})
    return SimpleNamespace(work=work,manifest=manifest,path=mp,record=record)


def test_partial_records_survive_missing_package_and_null_aggregate_without_authority(run,partial_job):
    seal(run)
    report=json.loads((run.path/'report.json').read_text());report['exhaustive']=None
    atomic(run.path/'report.json',report)
    atomic(run.path/'sealed.json',{'report_sha256':file_hash(run.path/'report.json'),'state_sha256':file_hash(run.path/'state.json')})
    before=snapshot(run.case);value=project_status(run.case,run.path)
    partial=value['scientific']['partial_progress']
    assert partial['status']=='PARTIAL_DIAGNOSTIC_ARTIFACTS'
    assert partial['retained_experimental_records']==1
    assert partial['artifacts'][0]['recorded_review_statuses_not_authority']=={'AUTHORIZED_MACHINE_CORE_AND_CONTEXT_REVIEWED':1}
    assert partial['formal_admitted_records'] is partial['L4_decisions'] is None
    assert not partial['scientific_authorization']
    assert not partial['paper_completion_inferred']
    assert value['scientific']['count_states']['formal_admitted_records']=='UNKNOWN_NOT_ZERO'
    assert value['queue']['lease_observation']['status']=='STALE_OR_ABANDONED'
    assert value['queue']['lease_observation']['recorded_leases']=={'paper':1}
    assert snapshot(run.case)==before


@pytest.mark.parametrize('mutation',['source','record','stage','version','case','record_source'])
def test_partial_progress_drift_never_counts_or_authorizes(run,partial_job,mutation):
    job=partial_job
    if mutation=='source':
        Path(job.record['source']['article_path']).write_text('{}')
    elif mutation=='record':
        job.record['core'].write_text('{}')
    elif mutation=='stage':
        job.manifest['stages'][0]['status']='blocked';atomic(job.path,job.manifest)
    elif mutation=='version':
        job.manifest['stage_contract_version']='case_stages_v999';atomic(job.path,job.manifest)
    elif mutation=='case':
        job.manifest['case_id']='OTHER';atomic(job.path,job.manifest)
    else:
        pin=job.manifest['retained_record_manifest'];path=Path(pin['path']);rows=json.loads(path.read_text())
        rows['records'][0]['source']['identity']['pmcid']='PMC_DIFFERENT'
        atomic(path,rows);pin['sha256']=file_hash(path);atomic(job.path,job.manifest)
    before=snapshot(run.case);value=project_status(run.case,run.path)
    partial=value['scientific']['partial_progress']
    assert partial['status']=='PARTIAL_WITH_UNVERIFIED_ARTIFACTS'
    assert partial['retained_experimental_records']==0
    assert partial['formal_admitted_records'] is None
    assert not partial['scientific_authorization']
    assert snapshot(run.case)==before


def test_new_failure_report_includes_partial_progress_without_aggregate_or_writes(run,partial_job):
    from code_engine.research.runner import ResearchRunner
    request={**run.request,'query':'Fixture task','controls':{**run.request['controls'],'coverage_mode':'exhaustive'}}
    atomic(run.path/'request.json',request)
    state=json.loads((run.path/'state.json').read_text());state.update(status='BLOCKED',request_sha256=digest(request))
    atomic(run.path/'state.json',state)
    runner=object.__new__(ResearchRunner)
    runner.store=SimpleNamespace(resolve=lambda name:run.path,case=run.case)
    before=snapshot(run.case)
    report=runner.build_report(run.path)
    assert report['exhaustive'] is None
    assert report['partial_progress']['retained_experimental_records']==1
    assert report['partial_progress']['formal_admitted_records'] is None
    assert not report['scientific_authorization']
    assert snapshot(run.case)==before


def test_active_owner_remains_running_after_partial_acquisition_substage(run):
    with lock(run.case/'.execution.lock'):
        with execution_owner(run.case,run.path):
            state=json.loads((run.path/'state.json').read_text())
            state['status']='PARTIAL_WITH_BLOCKERS'
            state['stages']['exhaustive_acquisition']={'status':'PARTIAL_WITH_BLOCKERS','reason':'some_sources_unavailable'}
            atomic(run.path/'state.json',state)
            before=snapshot(run.case)
            value=project_status(run.case,run.path)
            assert value['recorded_status']=='PARTIAL_WITH_BLOCKERS'
            assert value['effective_status']=='RUNNING'
            assert value['activity']['state']=='active'
            assert value['stages']['exhaustive_acquisition']['effective_status']=='PARTIAL_WITH_BLOCKERS'
            assert snapshot(run.case)==before
