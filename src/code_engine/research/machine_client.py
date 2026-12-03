"""Budgeted exact-request client for bounded acceptance and System A recovery."""
from pathlib import Path
from .storage import digest,file_hash
from code_engine.orchestration.pilot_budget import BudgetStop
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
            cached=self.cache.load(cache_key)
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
            for attempt in range(1,self.budget.config['max_attempts']+1):
                if not self.continue_work():raise BudgetStop('cancel_requested')
                rid=self.budget.reserve(self.budget.case_id,'acceptance:'+stage+':'+key+':'+digest(identity),attempt,stage,m['max_input_tokens'],m['max_output_tokens'])
                cap=capture(rid,attempt=attempt)
                self.cache.intent(cache_key,self.budget.case_id,rid);self.budget.dispatch(rid)
                try:raw=self.backend.dispatch_raw(m['provider'],body,raw_response_sink=cap.received)
                except TimeoutError as error:
                    cap.failed(error)
                    if getattr(error,'safe_to_retry',False) and getattr(error,'http_status',None)==429:
                        self.budget.record_rejected_attempt(rid,{'provider':m['provider'],'model':m['model'],'http_status':429,'reason':str(error)})
                        self.cache.rejected_attempt(cache_key)
                        if attempt<self.budget.config['max_attempts']:
                            if hasattr(self.backend,'retry_wait'):self.backend.retry_wait(error)
                            continue
                    raise
                except Exception as error:
                    cap.failed(error);raise
                usage=self.backend.response_usage(stage,raw,provider=m['provider'],model=m['model'])
                value={'origin_case_id':self.budget.case_id,'request_id':rid,'raw_request_identity':identity,
                    'request_body':body,'raw_provider_response':raw,'usage':usage,'extraction_raw_pin':cap.raw_pin}
                self.cache.capture_raw(cache_key,value);self.budget.settle(rid,usage)
                self.cache.store(cache_key,{**value,'settlement':'verified'})
                return cap.finish(raw,parse)
