"""Versioned admission diagnostics that survive cancellation before packaging.

Checkpoints and signed-transport failure projections never issue or verify a
scientific permission. Financial states are read only; settled parse failures
are not unknown sends and never authorize another attempt.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import sqlite3
import re

from .storage import atomic, digest, file_hash, lock

VERSION='machine_admission_record_progress_v1'
FAILURE_VERSION='paid_review_failure_inventory_v1'


def _pin(path):
    path=Path(path).resolve()
    return {'path':str(path),'sha256':file_hash(path)}


def _verify_pin(pin):
    if set(pin)!={'path','sha256'} or file_hash(pin['path'])!=pin['sha256']:
        raise ValueError('admission_progress_artifact_pin_drift')


def _verified_document(path):
    value=json.loads(Path(path).read_bytes())
    if value.get('identity')!=digest({k:v for k,v in value.items() if k!='identity'}):
        raise ValueError('admission_progress_document_hash_drift')
    return value


def checkpoint_record_progress(directory, record, row, *, case_id, run_id,
                               policy_sha256, phase='FINISHED', attempt_pins=()):
    """Atomically checkpoint one diagnostic row under the caller's case lock.

    Old checkpoints remain immutable history. Only the latest pointer changes.
    ``attempt_pins`` are optional provenance, not a claim about billing state;
    paid failure counts come exclusively from signed transport + actual ledger.
    """
    if phase not in ('IN_PROGRESS','FINISHED','INTERRUPTED'):
        raise ValueError('admission_progress_phase_invalid')
    if not all(isinstance(v,str) and v for v in (case_id,run_id,policy_sha256)):
        raise ValueError('admission_progress_run_binding_required')
    if not re.fullmatch('[0-9a-f]{64}',policy_sha256):
        raise ValueError('admission_progress_policy_hash_required')
    core=Path(record['core']);envelope=json.loads(core.read_bytes())
    oid=envelope['ExperimentalObservationV3']['observation_id']
    if row.get('observation_id') not in (None,oid):raise ValueError('admission_progress_observation_mismatch')
    source=record['source'];source_pin=_pin(source['article_path'])
    if source_pin['sha256']!=source['binding']['source_sha256']:
        raise ValueError('admission_progress_source_hash_drift')
    pins=[_pin(core),_pin(record['packet']),source_pin]
    refs=[{key:pin[key] for key in ('path','sha256')} for pin in attempt_pins]
    for pin in refs:_verify_pin(pin)
    # Drop candidates, authorizations, reviewer reasoning and B material.
    fields=('observation_id','status','fact_status','causal_status','failure_class','reason')
    diagnostic={key:row[key] for key in fields if key in row}
    if any(value is not None and not isinstance(value,str) for value in diagnostic.values()):
        raise ValueError('admission_progress_diagnostic_scalar_required')
    if 'reason' in diagnostic:
        from code_engine.orchestration.pilot_attempt_evidence import sanitized_exception
        diagnostic['reason']=sanitized_exception(ValueError(str(diagnostic['reason'])))['exception_chain'][0]['message']
    if row.get('fact_preflight'):
        diagnostic['fact_preflight_blockers']=list(row['fact_preflight'].get('blockers',[]))
    if row.get('fact_gate'):
        diagnostic['fact_gate_reasons']=list(row['fact_gate'].get('reasons',[]))
    if row.get('fact_review'):
        diagnostic['recorded_review_status_not_authority']=row['fact_review'].get('status')
    if any(not isinstance(value,list) or any(not isinstance(item,str) for item in value)
           for key,value in diagnostic.items() if key in ('fact_preflight_blockers','fact_gate_reasons')):
        raise ValueError('admission_progress_diagnostic_reason_list_required')
    binding={'case_id':case_id,'run_id':run_id,'record_key':record['record_key'],
        'observation_id':oid,'source_sha256':source_pin['sha256'],
        'core_sha256':pins[0]['sha256'],'formal_sha256':digest(envelope['ExperimentalObservationV3']),
        'policy_sha256':policy_sha256}
    value={'schema_version':VERSION,'binding':binding,'phase':phase,'diagnostic':diagnostic,
        'artifact_pins':pins,'attempt_pins':refs,'scientific_authorization':False,
        'financial_authority':False,'automatic_retry_authorized':False}
    value['identity']=digest(value)
    root=Path(directory);path=root/'checkpoints'/(value['identity']+'.json')
    key=digest({k:binding[k] for k in ('case_id','run_id','record_key','source_sha256')})
    with lock(root/'.progress.lock'):
        if path.exists():
            if _verified_document(path)!=value:raise ValueError('immutable_admission_checkpoint_drift')
        else:atomic(path,value)
        index_path=root/'index.json'
        index=_verified_document(index_path) if index_path.exists() else {
            'schema_version':VERSION,'case_id':case_id,'run_id':run_id,
            'policy_sha256':policy_sha256,'records':{},'scientific_authorization':False}
        if any(index[k]!=v for k,v in (('case_id',case_id),('run_id',run_id),('policy_sha256',policy_sha256))):
            raise ValueError('admission_progress_index_binding_drift')
        index.pop('identity',None)
        existing=index['records'].get(key,{'history':[]})
        ref=_pin(path)
        if ref not in existing['history']:existing['history'].append(ref)
        existing['latest']=ref;index['records'][key]=existing
        index['identity']=digest(index);atomic(index_path,index)
    return _pin(path)


def read_record_progress(directory, *, case_id=None, run_id=None, policy_sha256=None):
    """Read verified diagnostics, never promote a recorded PASS to authority."""
    root=Path(directory);index_path=root/'index.json'
    if not index_path.exists():
        return {'schema_version':VERSION,'status':'NOT_RECORDED','records':[],
                'technical_failure_records':0,'incomplete_records':0,'scientific_authorization':False}
    index=_verified_document(index_path)
    if index.get('schema_version')!=VERSION:raise ValueError('admission_progress_contract_mismatch')
    for key,expected in (('case_id',case_id),('run_id',run_id),('policy_sha256',policy_sha256)):
        if expected is not None and index[key]!=expected:raise ValueError('admission_progress_run_binding_drift')
    records=[]
    for entry in index['records'].values():
        if entry['latest'] not in entry['history']:raise ValueError('admission_progress_latest_not_in_history')
        latest=None
        for pin in entry['history']:
            _verify_pin(pin)
            if not Path(pin['path']).resolve().is_relative_to((root/'checkpoints').resolve()):
                raise ValueError('admission_progress_checkpoint_outside_root')
            value=_verified_document(pin['path'])
            if value.get('schema_version')!=VERSION:raise ValueError('admission_progress_contract_mismatch')
            for key in ('case_id','run_id','policy_sha256'):
                if value['binding'][key]!=index[key]:raise ValueError('admission_progress_run_binding_drift')
            for artifact in [*value['artifact_pins'],*value['attempt_pins']]:_verify_pin(artifact)
            if pin==entry['latest']:latest=value
        records.append(latest)
    return {'schema_version':VERSION,'status':'VERIFIED_DIAGNOSTICS','records':records,
        'technical_failure_records':sum(r['diagnostic'].get('failure_class')=='TECHNICAL_VALIDATION_FAILURE' for r in records),
        'incomplete_records':sum(r['phase']!='FINISHED' for r in records),
        'scientific_authorization':False,'financial_authority':False,'automatic_retry_authorized':False}


def paid_review_failure_inventory(case, run):
    """Project settled postresponse failures even without model receipt/package.

    Bound to this run's actual dispatch delta, original signed attempt chain,
    response bytes and ledger token counts. Cancellation and transport unknowns
    remain separate. Unverified/missing evidence is reported, never counted as 0
    successful work or granted a right to resend.
    """
    from code_engine.orchestration.pilot_attempt_evidence import read_verified
    from .execution_accounting import ledger_delta
    from .status_projection import _activity
    case=Path(case).resolve();run=Path(run).resolve()
    if run.parent!=case/'runs':raise ValueError('review_failure_run_outside_case')
    request=json.loads((run/'request.json').read_bytes())
    if request['case_id']!=case.name or request['run_id']!=run.name:
        raise ValueError('review_failure_run_identity_drift')
    state_path=run/'state.json'
    if state_path.exists():
        state=json.loads(state_path.read_bytes())
        if state.get('request_sha256')!=digest(request):
            raise ValueError('review_failure_run_request_hash_drift')
    baseline_path=run/'execution_ledger_start.json'
    if not baseline_path.exists():
        return {'schema_version':FAILURE_VERSION,'status':'UNKNOWN_BASELINE_NOT_RECORDED',
            'failures':[],'unverified':[],'review_technical_failures':None,
            'settled_parse_failures':None,'scientific_authorization':False}
    baseline=_verified_document(baseline_path)
    seal_path=run/'sealed.json'
    sealed_rows=None;activity=None
    if seal_path.exists():
        seal=json.loads(seal_path.read_bytes())
        if seal['report_sha256']!=file_hash(run/'report.json') or seal['state_sha256']!=file_hash(run/'state.json'):
            raise ValueError('review_failure_sealed_run_drift')
        report=json.loads((run/'report.json').read_bytes())
        pins=[p for p in report['artifacts'] if p['path']=='execution_ledger_start.json']
        if len(pins)!=1 or pins[0]['sha256']!=file_hash(baseline_path):
            raise ValueError('review_failure_sealed_baseline_drift')
        accounting=report.get('execution_accounting') or {}
        sealed_rows=accounting.get('new_dispatch_rows')
        if not isinstance(sealed_rows,list):
            return {'schema_version':FAILURE_VERSION,'status':'UNKNOWN_SEALED_DISPATCH_BOUND_NOT_RECORDED',
                'failures':[],'unverified':[],'review_technical_failures':None,
                'settled_parse_failures':None,'scientific_authorization':False}
        ids=[row['request_id'] for row in sealed_rows]
        if len(set(ids))!=len(ids) or any(row['case_id']!=case.name for row in sealed_rows):
            raise ValueError('review_failure_sealed_dispatch_identity_drift')
        dispatched=ledger_delta(baseline['rows'],sealed_rows)['new_dispatch_rows']
        if {row['request_id'] for row in dispatched}!=set(ids):
            raise ValueError('review_failure_sealed_dispatch_baseline_mismatch')
    else:
        activity=_activity(case,run,request,False)
        if not activity.get('owner_verified'):
            return {'schema_version':FAILURE_VERSION,'status':'UNKNOWN_RUN_DISPATCH_OWNERSHIP',
                'failures':[],'unverified':[],'review_technical_failures':None,
                'settled_parse_failures':None,'scientific_authorization':False}
    ledger=case/('costs-offline.sqlite' if request['controls'].get('offline') else 'costs.sqlite')
    with sqlite3.connect('file:'+str(ledger)+'?mode=ro',uri=True) as db:
        db.row_factory=sqlite3.Row
        rows=[dict(row) for row in db.execute('SELECT * FROM requests WHERE case_id=?',(case.name,))]
    if activity is not None:
        after=_activity(case,run,request,False)
        if not after.get('owner_verified') or after.get('owner_token')!=activity.get('owner_token'):
            return {'schema_version':FAILURE_VERSION,'status':'UNKNOWN_RUN_DISPATCH_OWNERSHIP_CHANGED',
                'failures':[],'unverified':[],'review_technical_failures':None,
                'settled_parse_failures':None,'scientific_authorization':False}
    sent=sealed_rows if sealed_rows is not None else ledger_delta(baseline['rows'],rows)['new_dispatch_rows']
    failures=[];unverified=[]
    current={row['request_id']:row for row in rows}
    evidence_root=case/'attempt_evidence'
    for row in sent:
        if row['model_key']!='machine_scientific_review' or row['state']!='SETTLED':continue
        rid=row['request_id'];directory=evidence_root/'requests'/hashlib.sha256(rid.encode()).hexdigest()
        try:
            if current.get(rid)!=row:
                raise ValueError('review_failure_sealed_ledger_row_drift')
            evidence=read_verified(evidence_root,rid)
            binding=evidence['binding']
            for key in ('case_id','request_id','logical_id','attempt'):
                if binding[key]!=row[key]:raise ValueError('review_failure_original_ledger_binding_mismatch')
            if binding['stage']!=row['model_key']:raise ValueError('review_failure_stage_binding_mismatch')
            events=[event for event in evidence['events'] if event['kind']=='failed' and event['payload'].get('phase')=='postresponse']
            if not events:continue
            if not evidence.get('verified_transport_original') and not request['controls'].get('offline'):
                raise ValueError('review_failure_original_transport_required')
            if not evidence.get('request_material_original'):
                raise ValueError('review_failure_original_request_material_required')
            raw=evidence['raw_provider_response']
            if not isinstance(raw,dict) or not isinstance(raw.get('usage'),dict):
                raise ValueError('review_failure_original_response_usage_required')
            if evidence['response']['http_status']!=200:
                raise ValueError('review_failure_settled_http_status_mismatch')
            usage=raw['usage']
            if (usage.get('prompt_tokens'),usage.get('completion_tokens'))!=(row['input_tokens'],row['output_tokens']):
                raise ValueError('review_failure_ledger_usage_mismatch')
            body=evidence['request_body']
            if digest(body)!=evidence['request_identity']['body_sha256']:
                raise ValueError('review_failure_request_body_hash_drift')
            payload=json.loads(body['messages'][-1]['content'])
            if not isinstance(payload,dict):raise ValueError('review_failure_original_payload_required')
            oid=payload.get('candidate',{}).get('ExperimentalObservationV3',{}).get('observation_id')
            errors=[{'phase':event['payload']['phase'],'exception_chain':event['payload'].get('exception_chain',[])} for event in events]
            parse_failure=any(item.get('type') in ('ValidationError','JSONDecodeError') or
                (item.get('type') in ('ValueError','TypeError','KeyError') and any(marker in item.get('message','') for marker in ('machine_review_','machine_field_audit_','review_response_')))
                for error in errors for item in error['exception_chain'])
            event_pins=[_pin(path) for path in sorted(directory.glob('*.json'))]
            failures.append({'request_id':rid,'logical_id':row['logical_id'],'attempt':row['attempt'],
                'model_key':row['model_key'],'ledger_state':'SETTLED','charged_nusd':row['charged'],
                'observation_id':oid,'review_kind':payload.get('kind'),'review_lane':payload.get('review_lane'),
                'policy_sha256':payload.get('policy_sha256'),'field_audit_contract':payload.get('field_audit_contract'),
                'request_body_sha256':evidence['request_identity']['body_sha256'],
                'response_pin':evidence['response']['body'],'attempt_event_pins':event_pins,
                'failure_class':'SETTLED_RESPONSE_PARSE_OR_VALIDATION_FAILURE' if parse_failure else 'SETTLED_POSTRESPONSE_TECHNICAL_FAILURE',
                'settled_parse_failure':parse_failure,'errors':errors,
                'scientific_authorization':False,'automatic_retry_authorized':False})
        except (OSError,ValueError,KeyError,TypeError) as error:
            unverified.append({'request_id':rid,'reason':str(error),'scientific_authorization':False})
    return {'schema_version':FAILURE_VERSION,'status':'PARTIALLY_VERIFIED' if unverified else 'VERIFIED_DIAGNOSTICS',
        'case_id':case.name,'run_id':run.name,'baseline_pin':_pin(baseline_path),
        'failures':failures,'unverified':unverified,'review_technical_failures':len(failures),
        'settled_parse_failures':sum(f['settled_parse_failure'] for f in failures),
        'scientific_authorization':False,'financial_authority':False,'automatic_retry_authorized':False,
        'new_model_sends':0,'new_model_cost_usd':'0'}
