"""Durable diagnostics only: signed transport fixtures grant no science/retry rights."""
import hashlib
import json
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from pydantic import BaseModel, Field, ValidationError

from code_engine.orchestration.pilot_attempt_evidence import AttemptEvidence
from code_engine.research import machine_admission_progress as module
from code_engine.research.machine_admission_progress import (
    checkpoint_record_progress, paid_review_failure_inventory, read_record_progress,
)
from code_engine.research.storage import atomic, canonical, digest, file_hash
from code_engine.research.execution_accounting import ledger_delta
from code_engine.research.status_projection import execution_owner
from code_engine.research.storage import lock

POLICY = 'a' * 64


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    import socket
    def denied(*args, **kwargs):
        raise AssertionError('NO_REAL_NETWORK_OR_PAID_MODELS')
    monkeypatch.setattr(socket.socket, 'connect', denied)
    monkeypatch.setattr(socket, 'getaddrinfo', denied)


def record(tmp_path, name='one'):
    root=tmp_path/name
    atomic(root/'core.json', {'ExperimentalObservationV3': {'observation_id': name}})
    atomic(root/'packet.json', {'software_test_only': True})
    atomic(root/'article.json', {'sections': [{'text': 'Original literal evidence.'}]})
    return {'record_key': name, 'core': str(root/'core.json'), 'packet': str(root/'packet.json'),
            'source': {'article_path': str(root/'article.json'),
                       'binding': {'source_sha256': file_hash(root/'article.json')}}}


def checkpoint(root, rec, row=None, **kwargs):
    return checkpoint_record_progress(root, rec, row or {'status': 'PENDING_REVIEW'},
        case_id='CASE', run_id='RUN', policy_sha256=POLICY, **kwargs)


def environment(tmp_path, baseline_rows=()):
    case=tmp_path/'CASE';run=case/'runs'/'RUN'
    request={'case_id':'CASE','run_id':'RUN','controls':{'offline':False}}
    atomic(run/'request.json',request)
    atomic(run/'state.json',{'status':'CANCELLED','request_sha256':digest(request)})
    baseline={'schema_version':'research_ledger_start_v1','rows':list(baseline_rows),'financial_authority':False}
    baseline['identity']=digest(baseline);atomic(run/'execution_ledger_start.json',baseline)
    with sqlite3.connect(case/'costs.sqlite') as db:
        db.execute('CREATE TABLE requests(request_id TEXT PRIMARY KEY, case_id TEXT, logical_id TEXT, attempt INTEGER, model_key TEXT, reserved INTEGER, charged INTEGER, state TEXT, input_tokens INTEGER, output_tokens INTEGER)')
    return case,run


def add_attempt(case, *, suffix='one', state='SETTLED', failure=True, phase='postresponse',
                usage=(10,3), ledger_usage=None, original=True, body_sha=None, raw_override=None):
    payload={'kind':'fact','review_lane':'A','policy_sha256':POLICY,
        'field_audit_contract':'candidate-field-audit-v1',
        'candidate':{'ExperimentalObservationV3':{'observation_id':'observation_'+suffix}}}
    body={'model':'test-model','messages':[{'role':'user','content':canonical(payload)}]}
    identity={'schema_version':'exact_provider_request_v1','provider':'test',
        'endpoint':'https://invalid.test/chat/completions','body_sha256':body_sha or digest(body)}
    logical='machine_scientific_review:PMC123_'+suffix+':'+digest(identity)
    rid=hashlib.sha256(canonical(['CASE',logical,1]).encode()).hexdigest()
    trace=AttemptEvidence(case/'attempt_evidence',case_id='CASE',request_id=rid,
        logical_id=logical,stage='machine_scientific_review',attempt=1,
        request_identity=identity,request_body=body)
    trace.prepared()
    if state=='SETTLED':
        raw={'model':'test-model','usage':{'prompt_tokens':usage[0],'completion_tokens':usage[1]},
             'choices':[{'message':{'content':'{"field_audit": []}'}}]}
        trace.received_http(200,{},json.dumps(raw).encode() if raw_override is None else raw_override,
                            original_provider_bytes=original)
        trace.completed({'usage_verified':True})
        if failure:
            class Schema(BaseModel):
                field_audit:list[str]=Field(min_length=1)
            try:Schema.model_validate({'field_audit':[]})
            except ValidationError as error:trace.failed(error,phase=phase)
    lu=ledger_usage or usage
    row={'request_id':rid,'case_id':'CASE','logical_id':logical,'attempt':1,
         'model_key':'machine_scientific_review','reserved':78643200,
         'charged':4892100 if state=='SETTLED' else None,'state':state,
         'input_tokens':lu[0] if state=='SETTLED' else None,'output_tokens':lu[1] if state=='SETTLED' else None}
    with sqlite3.connect(case/'costs.sqlite') as db:
        db.execute('INSERT INTO requests VALUES(:request_id,:case_id,:logical_id,:attempt,:model_key,:reserved,:charged,:state,:input_tokens,:output_tokens)',row)
    return row,trace


def snapshot_files(root):
    return {str(path.relative_to(root)):file_hash(path) for path in root.rglob('*') if path.is_file()}


def seal(case,run):
    with sqlite3.connect(case/'costs.sqlite') as db:
        db.row_factory=sqlite3.Row
        rows=[dict(row) for row in db.execute('SELECT * FROM requests')]
    baseline=json.loads((run/'execution_ledger_start.json').read_text())
    atomic(run/'report.json',{'counts':{'applicability_technical_failures':0,'processing_failed':0},
        'execution_accounting':ledger_delta(baseline['rows'],rows),
        'artifacts':[{'path':'execution_ledger_start.json','sha256':file_hash(run/'execution_ledger_start.json')}]})
    atomic(run/'sealed.json',{'report_sha256':file_hash(run/'report.json'),'state_sha256':file_hash(run/'state.json')})


def test_missing_checkpoint_is_readonly_and_not_completed(tmp_path):
    root=tmp_path/'missing'
    result=read_record_progress(root)
    assert result['status']=='NOT_RECORDED' and not root.exists()
    assert not result['scientific_authorization']


def test_progress_preserves_history_and_does_not_issue_permissions(tmp_path):
    rec=record(tmp_path);root=tmp_path/'progress'
    first=checkpoint(root,rec,phase='IN_PROGRESS')
    row={'observation_id':'one','status':'PENDING_REVIEW','failure_class':'TECHNICAL_VALIDATION_FAILURE',
         'reason':'machine_review_response_invalid Bearer secret-token',
         'fact_preflight':{'blockers':['component_evidence_missing']},
         'fact_gate':{'reasons':['comparison_missing']},'fact_review':{'status':'PASS'},
         'scientific_authorization':True,'B':{'gold':'PASS'},'confidence':1,'reasoning':'omit'}
    second=checkpoint(root,rec,row)
    assert checkpoint(root,rec,row)==second
    assert first!=second and Path(first['path']).exists()
    index=json.loads((root/'index.json').read_text())
    assert len(next(iter(index['records'].values()))['history'])==2
    value=read_record_progress(root,case_id='CASE',run_id='RUN',policy_sha256=POLICY)
    assert value['technical_failure_records']==1 and value['incomplete_records']==0
    saved=value['records'][0]
    assert not saved['scientific_authorization'] and not saved['financial_authority']
    assert not saved['automatic_retry_authorized']
    assert saved['diagnostic']['recorded_review_status_not_authority']=='PASS'
    assert saved['binding']['formal_sha256']==digest({'observation_id':'one'})
    assert 'secret-token' not in json.dumps(saved)
    assert not {'B','confidence','reasoning','scientific_authorization'} & saved['diagnostic'].keys()


def test_checkpoint_rejects_wrong_identity_policy_and_nonscalar_diagnostics(tmp_path):
    rec=record(tmp_path);root=tmp_path/'progress'
    with pytest.raises(ValueError,match='observation_mismatch'):
        checkpoint(root,rec,{'observation_id':'other'})
    with pytest.raises(ValueError,match='diagnostic_scalar_required'):
        checkpoint(root,rec,{'status':{'authorizations':['fake']}})
    with pytest.raises(ValueError,match='policy_hash_required'):
        checkpoint_record_progress(root,rec,{},case_id='CASE',run_id='RUN',policy_sha256='not-a-hash')
    checkpoint(root,rec)
    for kw in ({'run_id':'OTHER'},{'case_id':'OTHER'},{'policy_sha256':'b'*64}):
        with pytest.raises(ValueError,match='run_binding_drift'):
            read_record_progress(root,**kw)


@pytest.mark.parametrize('drift',['source','core','packet','index','checkpoint'])
def test_progress_rejects_artifact_and_manifest_drift(tmp_path,drift):
    rec=record(tmp_path);root=tmp_path/'progress';pin=checkpoint(root,rec)
    path={'source':rec['source']['article_path'],'core':rec['core'],'packet':rec['packet'],
          'index':root/'index.json','checkpoint':pin['path']}[drift]
    Path(path).write_text('{}')
    with pytest.raises(ValueError,match='drift'):
        read_record_progress(root)


def test_crash_after_checkpoint_before_index_is_idempotently_recoverable(tmp_path,monkeypatch):
    rec=record(tmp_path);root=tmp_path/'progress';checkpoint(root,rec,phase='IN_PROGRESS')
    original=module.atomic
    def fail_index(path,value):
        if Path(path).name=='index.json':raise OSError('simulated interruption')
        return original(path,value)
    monkeypatch.setattr(module,'atomic',fail_index)
    with pytest.raises(OSError):checkpoint(root,rec,{'status':'PENDING_REVIEW'},phase='FINISHED')
    assert read_record_progress(root)['incomplete_records']==1
    monkeypatch.setattr(module,'atomic',original)
    checkpoint(root,rec,{'status':'PENDING_REVIEW'},phase='FINISHED')
    assert read_record_progress(root)['incomplete_records']==0
    assert len(list((root/'checkpoints').glob('*.json')))==2


def test_concurrent_records_do_not_overwrite_progress(tmp_path):
    records=[record(tmp_path,str(i)) for i in range(8)];root=tmp_path/'progress'
    with ThreadPoolExecutor(max_workers=4) as workers:
        list(workers.map(lambda item:checkpoint(root,item),records))
    assert len(read_record_progress(root)['records'])==8


def test_signed_settled_parse_failure_survives_cancellation_without_receipt_or_package(tmp_path):
    case,run=environment(tmp_path);row,trace=add_attempt(case)
    seal(case,run)
    before=snapshot_files(case)
    result=paid_review_failure_inventory(case,run)
    assert result==paid_review_failure_inventory(case,run)
    assert result['status']=='VERIFIED_DIAGNOSTICS'
    assert result['review_technical_failures']==result['settled_parse_failures']==1
    failure=result['failures'][0]
    assert failure['request_id']==row['request_id'] and failure['charged_nusd']==4892100
    assert failure['observation_id']=='observation_one'
    assert failure['ledger_state']=='SETTLED' and not failure['automatic_retry_authorized']
    assert failure['failure_class']=='SETTLED_RESPONSE_PARSE_OR_VALIDATION_FAILURE'
    assert failure['request_body_sha256']==trace.request['request_identity']['body_sha256']
    assert not (run/'machine_admission.json').exists()
    assert not list(case.rglob('*model_receipt*'))
    assert snapshot_files(case)==before
    assert result['new_model_sends']==0 and result['new_model_cost_usd']=='0'


def test_historical_dispatch_unknown_and_queue_cancel_are_not_current_parse_failure(tmp_path):
    case,run=environment(tmp_path)
    old,_=add_attempt(case,suffix='prior');new,_=add_attempt(case,suffix='new')
    add_attempt(case,suffix='unknown',state='DISPATCHED')
    add_attempt(case,suffix='successful',failure=False)
    add_attempt(case,suffix='cancelled_phase',phase='dispatch')
    baseline=json.loads((run/'execution_ledger_start.json').read_text())
    baseline['rows']=[old];baseline.pop('identity');baseline['identity']=digest(baseline)
    atomic(run/'execution_ledger_start.json',baseline)
    # A failed queue stage is cancellation bookkeeping, not paid parser evidence.
    atomic(run/'queue.json',{'window_stage':{'state':'FAILED','reason':'ResourcePause:processing_resource_pause'}})
    seal(case,run)
    result=paid_review_failure_inventory(case,run)
    assert [item['request_id'] for item in result['failures']]==[new['request_id']]
    assert result['unverified']==[]
    with sqlite3.connect(case/'costs.sqlite') as db:
        assert db.execute("SELECT reserved,state FROM requests WHERE state='DISPATCHED'").fetchone()==(78643200,'DISPATCHED')


@pytest.mark.parametrize('corruption',['signature','body','usage','request_body','non_json','non_original'])
def test_unverified_paid_failure_is_not_counted_as_proven_failure_or_permission(tmp_path,corruption):
    case,run=environment(tmp_path)
    kwargs={'ledger_usage':(11,3)} if corruption=='usage' else {'body_sha':'b'*64} if corruption=='request_body' else {'raw_override':b'not json'} if corruption=='non_json' else {'original':False} if corruption=='non_original' else {}
    _,trace=add_attempt(case,**kwargs)
    if corruption=='signature':
        path=trace.directory/'00000003.json';value=json.loads(path.read_text());value['payload']['phase']='altered';atomic(path,value)
    if corruption=='body':(trace.directory/'http-body.bin').write_text('{}')
    seal(case,run)
    before=snapshot_files(case);result=paid_review_failure_inventory(case,run)
    assert result['status']=='PARTIALLY_VERIFIED' and len(result['unverified'])==1
    assert result['review_technical_failures']==0 and result['failures']==[]
    assert not result['scientific_authorization'] and not result['automatic_retry_authorized']
    assert snapshot_files(case)==before


def test_absent_baseline_is_unknown_not_zero_and_read_creates_nothing(tmp_path):
    case,run=environment(tmp_path);(run/'execution_ledger_start.json').unlink()
    before=snapshot_files(case);result=paid_review_failure_inventory(case,run)
    assert result['status']=='UNKNOWN_BASELINE_NOT_RECORDED'
    assert result['review_technical_failures'] is None and result['settled_parse_failures'] is None
    assert snapshot_files(case)==before


def test_sealed_report_or_baseline_tampering_rejected(tmp_path):
    case,run=environment(tmp_path);add_attempt(case)
    atomic(run/'report.json',{'artifacts':[{'path':'execution_ledger_start.json','sha256':'0'*64}]})
    atomic(run/'sealed.json',{'report_sha256':file_hash(run/'report.json'),'state_sha256':file_hash(run/'state.json')})
    with pytest.raises(ValueError,match='sealed_baseline_drift'):
        paid_review_failure_inventory(case,run)
    atomic(run/'report.json',{'artifacts':[]})
    with pytest.raises(ValueError,match='sealed_run_drift'):
        paid_review_failure_inventory(case,run)


def test_later_run_dispatch_cannot_pollute_sealed_failure_inventory(tmp_path):
    case,run=environment(tmp_path);old,_=add_attempt(case,suffix='first-run')
    seal(case,run);before=snapshot_files(run)
    add_attempt(case,suffix='later-run')
    result=paid_review_failure_inventory(case,run)
    assert result['review_technical_failures']==1
    assert [row['request_id'] for row in result['failures']]==[old['request_id']]
    assert snapshot_files(run)==before


def test_sealed_row_must_match_actual_ledger_exactly(tmp_path):
    case,run=environment(tmp_path);row,_=add_attempt(case);seal(case,run)
    with sqlite3.connect(case/'costs.sqlite') as db:
        db.execute('UPDATE requests SET charged=1 WHERE request_id=?',(row['request_id'],))
    result=paid_review_failure_inventory(case,run)
    assert result['status']=='PARTIALLY_VERIFIED' and result['failures']==[]
    assert result['unverified'][0]['reason']=='review_failure_sealed_ledger_row_drift'


def test_unsealed_delta_requires_verified_current_owner_and_held_lock(tmp_path):
    case,run=environment(tmp_path);add_attempt(case)
    assert paid_review_failure_inventory(case,run)['status']=='UNKNOWN_RUN_DISPATCH_OWNERSHIP'
    with lock(case/'.execution.lock'):
        with execution_owner(case,run):
            before=snapshot_files(case)
            result=paid_review_failure_inventory(case,run)
            assert result['review_technical_failures']==1
            assert snapshot_files(case)==before
        assert paid_review_failure_inventory(case,run)['status']=='UNKNOWN_RUN_DISPATCH_OWNERSHIP'


def test_other_run_owner_cannot_authorize_attribution(tmp_path):
    case,run=environment(tmp_path);add_attempt(case)
    other=case/'runs'/'OTHER'
    atomic(other/'request.json',{'case_id':'CASE','run_id':'OTHER','controls':{'offline':False}})
    with lock(case/'.execution.lock'):
        with execution_owner(case,other):
            result=paid_review_failure_inventory(case,run)
            assert result['status']=='UNKNOWN_RUN_DISPATCH_OWNERSHIP'
            assert result['review_technical_failures'] is None
