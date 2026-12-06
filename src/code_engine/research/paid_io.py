"""Controller-owned attempt evidence and exact settled-response recovery."""
from pathlib import Path
from contextlib import contextmanager
import hashlib
import json
from code_engine.orchestration.pilot_attempt_evidence import AttemptEvidence
from code_engine.orchestration.pilot_budget import BudgetStop
from .storage import canonical, digest


class LogicalAttemptLimit(BudgetStop):
    """Controller-confirmed, pre-dispatch exhaustion of one logical request.

    This grants no retry, settlement or scientific permission. Only an explicit
    new review execution may preserve this as pending record work.
    """
    def __init__(self, logical_id, attempts_used, max_attempts, *, reason='paid_request_recovery_required:exhausted:retry_limit'):
        super().__init__(reason)
        self.logical_id = logical_id
        self.attempts_used = attempts_used
        self.max_attempts = max_attempts


def _attempt_limit(budget, logical, attempts_used, *, reason='paid_request_recovery_required:exhausted:retry_limit'):
    # Unknown sends anywhere in the unisolated case remain a global stop. A
    # local exhausted lineage cannot conceal another in-flight paid request.
    snap = budget.snapshot()
    if snap.get('blocked_reason'):
        raise BudgetStop(snap['blocked_reason'])
    unknown = snap.get('blocking_unknown_nusd', sum(row['reserved'] for row in snap['requests']
        if row['state'] in ('DISPATCHED', 'UNVERIFIABLE_SPEND')))
    if unknown:
        raise BudgetStop('UNKNOWN_SPEND_REQUIRES_RECONCILIATION')
    raise LogicalAttemptLimit(logical, attempts_used, budget.config['max_attempts'],reason=reason)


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


def _cache_logical_alias(row, budget, identity, logical_id, *, request_body=None):
    """A cache hit reuses original transport, never relabels its billing work.

    Only a current exact-body renderer can alias same-stage raw requests. The
    original receipt still needs its signed case/logical/attempt/usage proof.
    Planner IDs and unsigned historical caches retain exact-logical semantics.
    Source identity isolation remains the executor's source-entry guard.
    """
    original=row['logical_id']
    alias=logical_id is not None and original!=logical_id
    isolation=getattr(budget,'isolation',None)
    if isolation is not None:
        isolation.assert_logical_allowed(original)
        if logical_id is not None:isolation.assert_logical_allowed(logical_id)
    if alias:
        suffix=':'+digest(identity)
        stage=row['model_key']
        def raw_lane(value):
            if not isinstance(value,str) or not value.endswith(suffix):return None
            stem=value[:-len(suffix)]
            if stem.startswith('acceptance:'+stage+':') and stem[len('acceptance:'+stage+':'):]:
                return 'acceptance'
            if stem.startswith(stage+':') and stem[len(stage)+1:]:return 'ordinary'
            return None
        origin_lane=raw_lane(original)
        if (request_body is None or stage=='planner' or origin_lane is None or raw_lane(logical_id)!=origin_lane):
            raise BudgetStop('cached_response_verified_settled_receipt_required')
        root=Path(budget.path).parent/'attempt_evidence'
        if not (root/'requests'/hashlib.sha256(row['request_id'].encode()).hexdigest()).is_dir():
            raise BudgetStop('cache_alias_original_signed_transport_required')
    return alias


def recover_cache(cache, key, budget, identity, *, logical_id=None, request_body=None):
    """Recover only settled exact requests; no new sends or ledger changes.

    Request bodies from captures/current rendering are candidates, authenticated
    against signed original binding digests before a redacted trace is reused.
    """
    if request_body is not None and (not isinstance(request_body,dict) or identity.get('body_sha256')!=digest(request_body)):
        raise BudgetStop('recovery_current_request_body_identity_mismatch')
    if (cache.root/(key+'.json')).exists():
        value=cache.load(key)
        if hasattr(budget,'case_id'):
            _validate_cached(value,key,budget,identity,logical_id=logical_id,request_body=request_body)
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
        or (row['state']=='RESERVED' and logical_id is not None and row['logical_id']!=logical_id)
        or (logical_id is None and hasattr(budget,'isolation') and not row['logical_id'].endswith(':'+digest(identity)))):
        raise BudgetStop('settled_response_request_identity_mismatch')
    if row['state']=='RESERVED':return row['request_id']
    _cache_logical_alias(row,budget,identity,logical_id,request_body=request_body)
    captured=cache.root/(key+'.captured')
    evidence_root=Path(budget.path).parent/'attempt_evidence'
    if (evidence_root/'requests'/hashlib.sha256(row['request_id'].encode()).hexdigest()).exists():
        from .reconciliation import recover_settled_response
        candidate_body=request_body
        if captured.exists():
            captured_value=json.loads(captured.read_text())
            if (captured_value.get('sha256')!=digest({k:v for k,v in captured_value.items() if k!='sha256'})
                or captured_value.get('origin_case_id')!=row['case_id']
                or captured_value.get('request_id')!=row['request_id']
                or captured_value.get('raw_request_identity')!=identity
                or identity.get('body_sha256')!=digest(captured_value.get('request_body'))
                or (request_body is not None and captured_value.get('request_body')!=request_body)):
                raise BudgetStop('captured_request_reconstruction_binding_mismatch')
            candidate_body=captured_value['request_body']
        value=recover_settled_response(budget,row['request_id'],evidence_root=evidence_root,
                                       expected_identity=identity,request_body=candidate_body)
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
        value=recover_settled_response(budget,row['request_id'],evidence_root=Path(budget.path).parent/'attempt_evidence',expected_identity=identity,request_body=request_body)
        value.pop('transport_response_bytes',None)
    cache.store(key,{**value,'settlement':'verified'})


def _validate_cached(value,key,budget,identity, *, logical_id=None, request_body=None):
    rows=budget.snapshot(budget.case_id)['requests']
    row=next((r for r in rows if r['request_id']==value.get('request_id')),None)
    raw=value.get('raw_provider_response') or {};tokens=raw.get('usage') or {};usage=value.get('usage') or {}
    if (not row or row['state']!='SETTLED' or value.get('origin_case_id')!=budget.case_id
        or value.get('settlement')!='verified' or value.get('raw_request_identity')!=identity
        or key!='raw_v1_'+digest(identity)
        or identity.get('body_sha256')!=digest(value.get('request_body'))
        or (logical_id is None and hasattr(budget,'isolation') and not row['logical_id'].endswith(':'+digest(identity)))
        or row['request_id']!=hashlib.sha256(canonical([row['case_id'],row['logical_id'],row['attempt']]).encode()).hexdigest()
        or (tokens.get('prompt_tokens'),tokens.get('completion_tokens'))!=(row['input_tokens'],row['output_tokens'])
        or (usage.get('input_tokens'),usage.get('output_tokens'))!=(row['input_tokens'],row['output_tokens'])):
        raise BudgetStop('cached_response_verified_settled_receipt_required')
    alias=_cache_logical_alias(row,budget,identity,logical_id,request_body=request_body)
    if request_body is not None and value['request_body']!=request_body:
        raise BudgetStop('cached_response_current_request_body_mismatch')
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
        binding=evidence['binding']
        if (binding.get('case_id')!=row['case_id'] or binding.get('request_id')!=row['request_id']
            or binding.get('logical_id')!=row['logical_id'] or binding.get('attempt')!=row['attempt']
            or binding.get('stage')!=row['model_key']):
            raise BudgetStop('cached_response_original_ledger_binding_mismatch')
        if evidence['binding'].get('request_body_sha256')!=digest(value['request_body']):
            raise BudgetStop('cached_response_original_request_body_drift')
        verified_raw=evidence['raw_provider_response']
        if budget.offline and evidence.get('response',{}).get('representation')=='reconstructed_or_fixture_bytes':
            verified_raw=json.loads(Path(evidence['response']['body']['path']).read_bytes())
        if verified_raw!=raw:raise BudgetStop('cached_response_transport_drift')
        if (alias or not budget.offline) and evidence.get('verified_transport_original') is not True:
            raise BudgetStop('cached_response_original_transport_required')
        if alias:
            from .reconciliation import recover_settled_response
            restored=recover_settled_response(budget,row['request_id'],evidence_root=root,
                                              expected_identity=identity,request_body=value['request_body'])
            if restored['raw_provider_response']!=raw:
                raise BudgetStop('cached_response_transport_drift')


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
    if action['action']=='exhausted' and action.get('reason')=='retry_limit':
        _attempt_limit(budget, logical, action['attempts_used'])
    if action['action'] in ('blocked','exhausted','recover_settled'):
        raise BudgetStop('paid_request_recovery_required:'+action['action']+':'+action.get('reason','missing_verified_cache'))
    if action['attempt']>budget.config['max_attempts']:
        if action['action']=='first_attempt':
            _attempt_limit(budget, logical, action.get('attempts_used',action['attempt']-1),reason='retry_limit')
        raise BudgetStop('retry_limit')
    return action
