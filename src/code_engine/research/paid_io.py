"""Controller-owned attempt evidence and exact settled-response recovery."""
from pathlib import Path
from contextlib import contextmanager
import hashlib
import json
from code_engine.orchestration.pilot_attempt_evidence import AttemptEvidence
from code_engine.orchestration.pilot_budget import BudgetStop
from .storage import canonical, digest


def trace_attempt(budget, case_id, logical, attempt, stage, identity, body):
    request_id = hashlib.sha256(canonical([case_id, logical, attempt]).encode()).hexdigest()
    trace = AttemptEvidence(Path(budget.path).parent/'attempt_evidence', case_id=case_id,
        request_id=request_id, logical_id=logical, stage=stage, attempt=attempt,
        request_identity=identity, request_body=body)
    trace.prepared()  # Failure here must precede any reservation or dispatch.
    return request_id, trace


def dispatch(backend, provider, body, trace, raw_response_sink=None):
    def received(status, headers, raw):
        trace.received_http(status, headers, raw, original_provider_bytes=not backend.fixture)
        if not backend.fixture and (trace.directory/'http-body.bin').read_bytes()!=raw:
            raise BudgetStop('provider_response_sensitive_material_redacted; unknown_send_requires_reconciliation')
    try:
        return backend.dispatch_raw(provider, body, raw_response_sink=raw_response_sink,
                                    attempt_evidence_sink=received)
    except BaseException as error:
        trace.failed(error, phase='transport')
        raise


@contextmanager
def protect_result(trace,phase='postresponse'):
    try:yield
    except BaseException as error:
        trace.failed(error,phase=phase)
        raise


def send_transport(transport, provider, body, trace, *, fixture=False):
    fixture_mode=fixture or bool(getattr(transport,'fixture',False))
    class Backend:
        fixture=fixture_mode
        def dispatch_raw(self,provider,body,**kwargs):
            sink=kwargs['attempt_evidence_sink']
            if getattr(transport,'supports_attempt_evidence_sink',False):
                return transport.send(provider,body,attempt_evidence_sink=sink)
            if not self.fixture:raise BudgetStop('live_transport_requires_attempt_evidence_capture')
            raw=transport.send(provider,body)
            sink(200,{'x-code-fixture-response':'true'},canonical(raw).encode())
            return raw
    return dispatch(Backend(),provider,body,trace)


def recover_cache(cache, key, budget, identity, *, logical_id=None):
    """No new sends; settlement plus exact response/usage identity is mandatory."""
    if (cache.root/(key+'.json')).exists():
        value=cache.load(key)
        if hasattr(budget,'case_id'):
            _validate_cached(value,key,budget,identity,logical_id=logical_id)
        return
    if not (cache.root/(key+'.pending')).exists():
        return
    pending=json.loads((cache.root/(key+'.pending')).read_text())
    rows=budget.snapshot(pending['case_id'])['requests']
    row=next((r for r in rows if r['request_id']==pending['request_id']),None)
    if not row or row['state'] not in ('SETTLED','RESERVED'):return
    if (row['case_id']!=pending['case_id'] or getattr(budget,'case_id',row['case_id'])!=row['case_id']
        or key!='raw_v1_'+digest(identity)
        or row['request_id']!=hashlib.sha256(canonical([row['case_id'],row['logical_id'],row['attempt']]).encode()).hexdigest()
        or (row['logical_id']!=logical_id if logical_id is not None else hasattr(budget,'isolation') and not row['logical_id'].endswith(':'+digest(identity)))):
        raise BudgetStop('settled_response_request_identity_mismatch')
    if row['state']=='RESERVED':return row['request_id']
    captured=cache.root/(key+'.captured')
    evidence_root=Path(budget.path).parent/'attempt_evidence'
    if (evidence_root/'requests'/hashlib.sha256(row['request_id'].encode()).hexdigest()).exists():
        from .reconciliation import recover_settled_response
        value=recover_settled_response(budget,row['request_id'],evidence_root=evidence_root,expected_identity=identity)
        value.pop('transport_response_bytes',None)
    elif captured.exists():
        value=json.loads(captured.read_text())
        if value.get('sha256')!=digest({k:v for k,v in value.items() if k!='sha256'}):
            raise BudgetStop('captured_response_hash_drift')
        value.pop('sha256')
        usage=value.get('usage',{})
        from code_engine.orchestration.pilot_budget import cost_nusd, money_nusd
        model=budget.models[row['model_key']]
        i,o=usage.get('input_tokens'),usage.get('output_tokens')
        raw=value.get('raw_provider_response',{})
        provider_usage=raw.get('usage') or {}
        if (value.get('origin_case_id')!=pending['case_id'] or value.get('request_id')!=row['request_id']
            or value.get('raw_request_identity')!=identity or identity.get('body_sha256')!=digest(value.get('request_body'))
            or usage.get('provider')!=model['provider'] or usage.get('model')!=model['model']
            or (i,o)!=(row['input_tokens'],row['output_tokens'])
            or (provider_usage.get('prompt_tokens'),provider_usage.get('completion_tokens'))!=(i,o)
            or raw.get('model') not in {model['model'],*model.get('accepted_response_models',[])}
            or cost_nusd(i,o,model)!=row['charged'] or money_nusd(usage['cost_usd'])!=row['charged']):
            raise BudgetStop('captured_response_settlement_binding_mismatch')
        pin=value.get('extraction_raw_pin') or {}
        from .storage import file_hash
        if (not pin.get('original_provider_bytes') or not Path(pin.get('path','')).is_file()
            or file_hash(pin['path'])!=pin.get('sha256')
            or json.loads(Path(pin['path']).read_bytes())!=raw):
            raise BudgetStop('legacy_captured_original_response_required')
    else:
        from .reconciliation import recover_settled_response
        value=recover_settled_response(budget,row['request_id'],evidence_root=Path(budget.path).parent/'attempt_evidence',expected_identity=identity)
        value.pop('transport_response_bytes',None)
    cache.store(key,{**value,'settlement':'verified'})


def _validate_cached(value,key,budget,identity, *, logical_id=None):
    rows=budget.snapshot(budget.case_id)['requests']
    row=next((r for r in rows if r['request_id']==value.get('request_id')),None)
    raw=value.get('raw_provider_response') or {};tokens=raw.get('usage') or {};usage=value.get('usage') or {}
    if (not row or row['state']!='SETTLED' or value.get('origin_case_id')!=budget.case_id
        or value.get('settlement')!='verified' or value.get('raw_request_identity')!=identity
        or key!='raw_v1_'+digest(identity)
        or identity.get('body_sha256')!=digest(value.get('request_body'))
        or (row['logical_id']!=logical_id if logical_id is not None else hasattr(budget,'isolation') and not row['logical_id'].endswith(':'+digest(identity)))
        or row['request_id']!=hashlib.sha256(canonical([row['case_id'],row['logical_id'],row['attempt']]).encode()).hexdigest()
        or (tokens.get('prompt_tokens'),tokens.get('completion_tokens'))!=(row['input_tokens'],row['output_tokens'])
        or (usage.get('input_tokens'),usage.get('output_tokens'))!=(row['input_tokens'],row['output_tokens'])):
        raise BudgetStop('cached_response_verified_settled_receipt_required')
    from code_engine.orchestration.pilot_budget import cost_nusd,money_nusd
    model=budget.models[row['model_key']]
    if (usage.get('provider')!=model['provider'] or usage.get('model')!=model['model']
        or raw.get('model') not in {model['model'],*model.get('accepted_response_models',[])}
        or cost_nusd(row['input_tokens'],row['output_tokens'],model)!=row['charged']
        or money_nusd(usage['cost_usd'])!=row['charged']):raise BudgetStop('cached_response_usage_mismatch')
    root=Path(budget.path).parent/'attempt_evidence'
    if (root/'requests'/hashlib.sha256(row['request_id'].encode()).hexdigest()).exists():
        from code_engine.orchestration.pilot_attempt_evidence import read_verified
        evidence=read_verified(root,row['request_id'],expected_identity=identity)
        verified_raw=evidence['raw_provider_response']
        if budget.offline and evidence.get('response',{}).get('representation')=='reconstructed_or_fixture_bytes':
            verified_raw=json.loads(Path(evidence['response']['body']['path']).read_bytes())
        if verified_raw!=raw:raise BudgetStop('cached_response_transport_drift')
        if not budget.offline and evidence.get('verified_transport_original') is not True:
            raise BudgetStop('cached_response_original_transport_required')


def next_action(budget, logical):
    if hasattr(budget,'isolation'):
        budget.isolation.assert_logical_allowed(logical)
        from .reconciliation import attempt_action
        action=attempt_action(budget,logical)
    else:
        rows=[r for r in budget.snapshot()['requests'] if r['logical_id']==logical]
        if any(r['state'] in ('DISPATCHED','UNVERIFIABLE_SPEND') for r in rows):
            raise BudgetStop('unknown_lineage_send')
        reserved=[r for r in rows if r['state']=='RESERVED']
        action=({'action':'reuse_reserved','attempt':reserved[0]['attempt'],'request_id':reserved[0]['request_id']}
                if reserved else {'action':'first_attempt','attempt':len(rows)+1})
    if action['action'] in ('blocked','exhausted','recover_settled'):
        raise BudgetStop('paid_request_recovery_required:'+action['action']+':'+action.get('reason','missing_verified_cache'))
    if action['attempt']>budget.config['max_attempts']:raise BudgetStop('retry_limit')
    return action
