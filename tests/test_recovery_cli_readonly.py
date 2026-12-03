"""Recovery/readiness entrypoints inspect original artifacts without mutation."""
import json
import socket
import sqlite3

import pytest

from code_engine.cli.research import main
from code_engine.orchestration.pilot_budget import ModelBudget
from code_engine.research.budget import ResearchBudget
from code_engine.research.storage import RunStore, atomic, digest, file_hash
from tests.test_unified_research_cli import config, controls


@pytest.fixture
def original_case(tmp_path):
    root=tmp_path/'research'; cfg,c=config(tmp_path,cap='200')
    store=RunStore(root,'CASE')
    path=store.create('Original research question',controls(execution_config=str(cfg),model_budget_usd='200'))
    budget=ResearchBudget(store.case/'costs-offline.sqlite',c,offline=True,case_id='CASE')
    rid=ModelBudget.reserve(budget,'CASE','quality_v2:PMC7144025_window_test:'+'a'*64,1,'quality_v2',100,100)
    budget.dispatch(rid)
    atomic(store.case/'shared_model_cache'/('raw_v1_'+'a'*64+'.pending'),{'case_id':'CASE','request_id':rid})
    state=json.loads((path/'state.json').read_text())
    state.update(status='PARTIAL_WITH_BLOCKERS',stages={'modern_pipeline':{'status':'RUNNING','reason':'historic'}})
    atomic(path/'state.json',state)
    atomic(path/'report.json',{'case_id':'CASE','run_id':path.name,'status':'PARTIAL_WITH_BLOCKERS','exhaustive':{'counts':{'experimental_records':0,'formal_admitted_records':0,'L4_decisions':0,'published_conflicts':0}}})
    atomic(path/'sealed.json',{'report_sha256':file_hash(path/'report.json'),'state_sha256':file_hash(path/'state.json')})
    return store,path,rid


def files(case):
    # WAL readers coordinate SQLite read marks in -shm; those lock bytes are
    # transient concurrency metadata, not budget/cache/evidence mutations.
    return {str(p.relative_to(case)):p.read_bytes() for p in case.rglob('*')
            if p.is_file() and not p.name.endswith('-shm')}


@pytest.fixture(autouse=True)
def deny_network(monkeypatch):
    def deny(*args,**kwargs): raise AssertionError('UNEXPECTED_NETWORK_OR_PAID_CALL')
    monkeypatch.setattr(socket.socket,'connect',deny)
    monkeypatch.setattr(socket,'getaddrinfo',deny)


@pytest.mark.parametrize('command',['status','report','readiness','reconcile-request','recover-acquisition'])
def test_default_cli_readonly_original_case(command,original_case,capsys,monkeypatch):
    store,path,rid=original_case; before=files(store.case)
    connect=sqlite3.connect
    def readonly_connect(database,*args,**kwargs):
        assert kwargs.get('uri') is True and '?mode=ro' in str(database), 'CLI attempted writing SQLite connection'
        return connect(database,*args,**kwargs)
    monkeypatch.setattr(sqlite3,'connect',readonly_connect)
    argv=[command,'--root',str(store.root),'--case-id','CASE','--run-id',path.name]
    if command=='reconcile-request':argv+=['--request-id',rid]
    assert main(argv)==0
    value=json.loads(capsys.readouterr().out)
    assert files(store.case)==before
    if command=='status':
        assert value['status']=='PARTIAL_WITH_BLOCKERS'
        assert value['activity']['state']=='inactive'
        assert value['stages']['modern_pipeline']['effective_status']=='STOPPED_WITH_RUN'
        assert value['budget']['blocking_unknown_nusd']>0
    elif command=='report':
        assert value['runtime_projection']['activity']['state']=='inactive'
    elif command=='readiness':
        assert value['status']=='BLOCKED'
        assert 'UNKNOWN_SPEND_REQUIRES_RECONCILIATION' in value['blockers']
    elif command=='reconcile-request':
        assert value['request']['request_id']==rid
        assert not value['ledger_changed'] and not value['can_settle']
    else:
        assert value['mode']=='READ_ONLY'
        assert value['network_probes']==value['model_sends']==0


@pytest.mark.parametrize('command',['status','report','readiness','reconcile-request','recover-acquisition'])
def test_wrong_run_id_fails_closed_without_creation(command,original_case,capsys):
    store,path,rid=original_case; before=files(store.case)
    argv=[command,'--root',str(store.root),'--case-id','CASE','--run-id','WRONG']
    if command=='reconcile-request':argv+=['--request-id',rid]
    assert main(argv)==2
    assert json.loads(capsys.readouterr().out)['status']=='BLOCKED'
    assert files(store.case)==before
    assert not (store.case/'runs'/'WRONG').exists()


def test_wrong_request_id_reconciliation_fails_closed(original_case,capsys):
    store,path,_=original_case; before=files(store.case)
    assert main(['reconcile-request','--root',str(store.root),'--case-id','CASE','--request-id','f'*64])==2
    value=json.loads(capsys.readouterr().out)
    assert value['status']=='BLOCKED'
    assert 'recovery_request_not_in_case' in value['error']
    assert files(store.case)==before


@pytest.mark.parametrize('command',['status','report','readiness','reconcile-request','recover-acquisition'])
def test_missing_case_never_created(tmp_path,capsys,command):
    root=tmp_path/'nonexistent'
    argv=[command,'--root',str(root),'--case-id','MISSING']
    if command=='reconcile-request':argv+=['--request-id','a'*64]
    assert main(argv)==2
    assert json.loads(capsys.readouterr().out)['status']=='BLOCKED'
    assert not root.exists()


def test_sealed_drift_status_unverified_report_rejected(original_case,capsys):
    store,path,_=original_case
    with (path/'report.json').open('a') as stream:stream.write(' ')
    before=files(store.case)
    assert main(['status','--root',str(store.root),'--case-id','CASE'])==0
    value=json.loads(capsys.readouterr().out)
    assert value['status']=='UNVERIFIED'
    assert value['seal_integrity']=='INVALID'
    assert main(['report','--root',str(store.root),'--case-id','CASE'])==2
    assert json.loads(capsys.readouterr().out)['status']=='BLOCKED'
    assert files(store.case)==before


def test_missing_ledger_reconcile_does_not_create_it(original_case,capsys):
    store,path,rid=original_case
    ledger=store.case/'costs-offline.sqlite'
    ledger.unlink()
    before=files(store.case)
    assert main(['reconcile-request','--root',str(store.root),'--case-id','CASE','--request-id',rid])==2
    value=json.loads(capsys.readouterr().out)
    assert value['status']=='BLOCKED'
    assert not ledger.exists()
    assert files(store.case)==before


def test_readiness_never_promotes_forged_runtime_matching_snapshot(original_case,capsys):
    from code_engine.research.machine_authority import runtime_fingerprint
    from code_engine.research.machine_policy import POLICY_SHA256
    store,path,_=original_case
    request=json.loads((path/'request.json').read_text())
    request['controls'].update(offline=False,execution_profile='machine-reviewed-v1')
    atomic(path/'request.json',request)
    state=json.loads((path/'state.json').read_text());state['request_sha256']=digest(request)
    atomic(path/'state.json',state)
    atomic(path/'sealed.json',{'report_sha256':file_hash(path/'report.json'),'state_sha256':file_hash(path/'state.json')})
    atomic(store.case/'machine_results'/'atlas_snapshot.json',{'runtime_sha256':runtime_fingerprint(),
        'policy_sha256':POLICY_SHA256,'namespace':'system_a_machine_review','formal_conflicts':[{'approved':True}]})
    before=files(store.case)
    assert main(['readiness','--root',str(store.root),'--case-id','CASE'])==0
    value=json.loads(capsys.readouterr().out)
    assert not value['production_activation']
    assert value['recorded_active_formal_conflicts']==0
    assert files(store.case)==before


def test_readiness_exposes_resume_seal_integrity_block(original_case,capsys):
    store,path,_=original_case
    with (path/'report.json').open('a') as stream:stream.write(' ')
    assert main(['readiness','--root',str(store.root),'--case-id','CASE'])==0
    value=json.loads(capsys.readouterr().out)
    assert value['status']=='BLOCKED' and value['resume_status']=='BLOCKED'
    assert 'sealed_report_or_state_hash_drift' in value['blockers']
