"""Budgeted exact-request client for bounded acceptance and System A recovery."""
from pathlib import Path
from .storage import digest,file_hash
from code_engine.orchestration.pilot_budget import BudgetStop
from code_engine.orchestration.pilot_attempt_evidence import sanitized_exception
from code_engine.orchestration.pilot_model_cache import SourceModelCache
from code_engine.orchestration.pilot_extraction_assets import ExtractionCapture
from .machine_review import ReviewCapture


class MachineClient:
    def __init__(self,root,backend,budget,*,cache_root,continue_work=lambda:True):
        self.root=Path(root);self.backend=backend;self.budget=budget
        self.cache=SourceModelCache(cache_root);self.continue_work=continue_work

    def __call__(self,stage,key,payload):
        m=self.budget.models[stage]
        body=self.backend.prepare_model_request(stage,payload,provider=m['provider'],model=m['model'],max_output_tokens=m['max_output_tokens'])
        identity=self.backend.raw_request_identity(m['provider'],body);cache_key='raw_v1_'+digest(identity)
        def capture(rid,reused=False,attempt=1):
            if stage=='machine_scientific_review':return ReviewCapture(self.root/'reviews',key,rid,body,fixture=self.backend.fixture,reused=reused)
            return ExtractionCapture(self.root/'extraction',self.cache.root/'extraction_archive_v1',stage,key,payload,body,identity,
                request_id=rid,fixture=self.backend.fixture,reused=reused,attempt_sequence=attempt)
        parse=lambda raw:self.backend.derive_response(stage,payload,raw,request_body=body)
        with self.cache.locked(cache_key):
            self.cache.check_unbound_legacy_dispatches()
            from .paid_io import recover_cache,next_action,trace_attempt,dispatch,protect_result
            logical='acceptance:'+stage+':'+key+':'+digest(identity)
            if hasattr(self.budget,'isolation'):self.budget.isolation.assert_logical_allowed(logical)
            reserved_rid=recover_cache(self.cache,cache_key,self.budget,identity,logical_id=logical,request_body=body)
            cached=self.cache.load(cache_key,reserved_request_id=reserved_rid)
            if cached is not None:
                if cached['raw_request_identity']!=identity or cached['settlement']!='verified':raise ValueError('acceptance_raw_cache_binding_mismatch')
                usage=self.backend.response_usage(stage,cached['raw_provider_response'],provider=m['provider'],model=m['model'])
                if usage['model']!=m['model']:raise ValueError('cached_model_not_accepted')
                cap=capture(cached['request_id'],True)
                pin=cached.get('extraction_raw_pin')
                if pin:
                    if file_hash(pin['path'])!=pin['sha256']:raise ValueError('acceptance_raw_hash_drift')
                    cap.received(Path(pin['path']).read_bytes())
                return cap.finish(cached['raw_provider_response'],parse)
            if self.backend.input_upper_bound(stage,payload)>m['max_input_tokens']:raise BudgetStop('acceptance_input_bound_exceeded')
            while True:
                action=next_action(self.budget,logical);attempt=action['attempt']
                if not self.continue_work():raise BudgetStop('cancel_requested')
                expected_rid,trace=trace_attempt(self.budget,self.budget.case_id,logical,attempt,stage,identity,body)
                rid=action['request_id'] if action['action']=='reuse_reserved' else self.budget.reserve(self.budget.case_id,logical,attempt,stage,m['max_input_tokens'],m['max_output_tokens'])
                if rid!=expected_rid:raise BudgetStop('request_evidence_ledger_identity_mismatch')
                cap=capture(rid,attempt=attempt)
                self.cache.intent(cache_key,self.budget.case_id,rid);self.budget.dispatch(rid)
                try:raw=dispatch(self.backend,m['provider'],body,trace,cap.received)
                except TimeoutError as error:
                    cap.failed(error)
                    if getattr(error,'safe_to_retry',False) and getattr(error,'http_status',None)==429:
                        self.budget.record_rejected_attempt(rid,{'provider':m['provider'],'model':m['model'],'http_status':429,'reason':sanitized_exception(error)['exception_chain'][0]['message']})
                        self.cache.rejected_attempt(cache_key)
                        if attempt<self.budget.config['max_attempts']:
                            if hasattr(self.backend,'retry_wait'):self.backend.retry_wait(error)
                            continue
                    raise
                except Exception as error:
                    cap.failed(error);raise
                with protect_result(trace):
                    usage=self.backend.response_usage(stage,raw,provider=m['provider'],model=m['model'])
                    value={'origin_case_id':self.budget.case_id,'request_id':rid,'raw_request_identity':identity,
                        'request_body':body,'raw_provider_response':raw,'usage':usage,'extraction_raw_pin':cap.raw_pin}
                    self.cache.capture_raw(cache_key,value);self.budget.settle(rid,usage)
                    self.cache.store(cache_key,{**value,'settlement':'verified'})
                    trace.completed('verified')
                    return cap.finish(raw,parse)
