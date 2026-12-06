"""Offline recovery invariants for durable paper execution and shared failures."""
import json
import sqlite3
import subprocess
import sys

import pytest

from code_engine.orchestration.pilot_budget import BudgetStop
from code_engine.orchestration.pilot_case import CaseIntegrity, ModelFailure
from code_engine.acquisition.pilot_corpus import ResourcePause
from code_engine.research.exhaustive import (
    _check_package_stop, _execution_lease_scope, _perform_paper,
)
from code_engine.research.reconciliation import ledger_rows
from code_engine.research.storage import atomic
from code_engine.research.work_queue import WorkQueue
from tests.test_paid_io_recovery import make_budget, request


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    import socket
    def denied(*args, **kwargs):raise AssertionError('NO_NETWORK_OR_PAID_SENDS')
    monkeypatch.setattr(socket.socket,'connect',denied)
    monkeypatch.setattr(socket,'getaddrinfo',denied)


def prepare(tmp_path):
    case,budget=make_budget(tmp_path)
    queue=WorkQueue(case/'queue.sqlite')
    for i in range(4):queue.put('paper',{'identity':{'pmid':str(i+1)}})
    run=case/'run';run.mkdir()
    def progress():atomic(run/'exhaustive_progress.json',{'queue':queue.snapshot()})
    return case,budget,queue,run,progress


def test_known_model_failure_preserves_evidence_and_other_papers_continue(tmp_path,monkeypatch):
    case,budget,queue,run,progress=prepare(tmp_path)
    monkeypatch.setenv('DEEPSEEK_API_KEY','private-error-value')
    before=ledger_rows(budget)
    with _execution_lease_scope(queue,run,progress):
        batch=queue.claim('paper',4)
        def broken(*args):
            try:raise ValueError('Authorization: Bearer private-error-value')
            except ValueError as cause:raise ModelFailure('known malformed response') from cause
        first=batch[0]
        assert _perform_paper(broken,json.loads(first['payload']),case/'failed',queue=queue,
            identity=first['identity'],budget=budget,cid='CASE') is None
        for row in batch[1:]:queue.settle('paper',row['identity'],'DONE')
    assert queue.snapshot()['paper']=={'FAILED':1,'DONE':3}
    error=json.loads((case/'failed'/'execution_failure.json').read_text())
    assert len(error['error']['exception_chain'])==2
    assert 'private-error-value' not in json.dumps(error)
    assert error['scientific_authorization'] is False
    assert not queue.claim('paper',4)
    queue.recover()
    assert queue.snapshot()['paper']=={'FAILED':1,'DONE':3}
    assert ledger_rows(budget)==before


@pytest.mark.parametrize('error',[ValueError('case_stage_chain_invalid'),CaseIntegrity('source_hash_drift'),OSError('disk failed'),RuntimeError('unknown implementation fault')])
def test_shared_failures_stop_release_unstarted_leases_and_keep_global_diagnostics(tmp_path,error):
    case,budget,queue,run,progress=prepare(tmp_path)
    before=ledger_rows(budget)
    with pytest.raises(type(error),match=str(error)):
        with _execution_lease_scope(queue,run,progress):
            rows=queue.claim('paper',4)
            queue.settle('paper',rows[0]['identity'],'DONE')
            def fail(*args):raise error
            _perform_paper(fail,json.loads(rows[1]['payload']),case/'failed',queue=queue,
                identity=rows[1]['identity'],budget=budget,cid='CASE')
    assert queue.snapshot()['paper']=={'DONE':1,'PENDING':3}
    diagnostic=json.loads((run/'exhaustive_failure.json').read_text())
    assert diagnostic['scope']=='GLOBAL_STOP'
    assert diagnostic['queue_before_release']['paper']['LEASED']==3
    assert json.loads((run/'exhaustive_progress.json').read_text())['queue']==queue.snapshot()
    with sqlite3.connect(queue.path) as db:
        assert db.execute("SELECT count(*) FROM work_lease_history WHERE reason=?",('execution_failed:'+type(error).__name__,)).fetchone()[0]==3
    assert ledger_rows(budget)==before


def test_unknown_paid_request_never_becomes_local_model_failure_or_resets_fee(tmp_path):
    case,budget,queue,run,progress=prepare(tmp_path)
    _,_,logical,_=request(budget)
    rid=budget.reserve('CASE',logical,1,'quality_v2',100,10);budget.dispatch(rid)
    before=ledger_rows(budget)
    with pytest.raises(BudgetStop,match='UNKNOWN_SPEND'):
        with _execution_lease_scope(queue,run,progress):
            row=queue.claim('paper',4)[0]
            def fail(*args):raise ModelFailure('provider response lost')
            _perform_paper(fail,json.loads(row['payload']),case/'failed',queue=queue,
                identity=row['identity'],budget=budget,cid='CASE')
    assert queue.snapshot()['paper']=={'PENDING':4}
    assert not (case/'failed'/'execution_failure.json').exists()
    assert ledger_rows(budget)==before
    assert budget.snapshot('CASE')['unknown_nusd']>0


def test_graceful_cancel_releases_batch_without_requeueing_failed_or_review(tmp_path):
    case,budget,queue,run,progress=prepare(tmp_path)
    with _execution_lease_scope(queue,run,progress):
        rows=queue.claim('paper',4)
        queue.settle('paper',rows[0]['identity'],'FAILED',reason='known local failure')
        queue.settle('paper',rows[1]['identity'],'PENDING_REVIEW',reason='authorized quarantine')
        try:raise ResourcePause('cancel_requested')
        except ResourcePause:pass  # controller returns a partial summary
    assert queue.snapshot()['paper']=={'FAILED':1,'PENDING_REVIEW':1,'PENDING':2}
    assert not (run/'exhaustive_failure.json').exists()
    queue.recover();queue.recover()
    assert len(queue.claim('paper',10))==2


def test_abrupt_process_exit_recovers_leases_once_and_preserves_results(tmp_path):
    queue=WorkQueue(tmp_path/'queue.sqlite')
    for i in range(3):queue.put('paper',{'i':i})
    code="""import os,sys
from code_engine.research.work_queue import WorkQueue
q=WorkQueue(sys.argv[1]);rows=q.claim('paper',3)
q.settle('paper',rows[0]['identity'],'DONE',{'preserved':'original'})
os._exit(7)
"""
    result=subprocess.run([sys.executable,'-c',code,str(queue.path)],capture_output=True)
    assert result.returncode==7,result.stderr
    assert queue.snapshot()['paper']=={'DONE':1,'LEASED':2}
    assert queue.recover()==2
    assert queue.recover()==0
    assert queue.snapshot()['paper']=={'DONE':1,'PENDING':2}
    assert json.loads(next(queue.rows('paper','DONE'))['result'])=={'preserved':'original'}
    with sqlite3.connect(queue.path) as db:
        assert db.execute("SELECT count(*) FROM work_lease_history WHERE reason='execution_restart_recovered_lease'").fetchone()[0]==2


@pytest.mark.parametrize('state,expected',[
    ('INTEGRITY_FAILED',CaseIntegrity),('BUDGET_STOP',BudgetStop),('MODEL_FAILED',None),
])
def test_packaged_integrity_and_budget_fail_globally_even_with_retained_records(tmp_path,state,expected):
    _,budget,_,_,_=prepare(tmp_path)
    package={'terminal_state':state,'reason':'upstream outcome',
             'run_manifest':{'retained_record_manifest':{'path':'retained'}}}
    if expected:
        with pytest.raises(expected):_check_package_stop(package,budget,'CASE',lambda:True)
    else:_check_package_stop(package,budget,'CASE',lambda:True)
