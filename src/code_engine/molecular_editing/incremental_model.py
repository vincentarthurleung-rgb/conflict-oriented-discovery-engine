"""Per-node exact-input model receipts, persistent budgets and provenance aliases."""
from __future__ import annotations
import base64,json,math,os,hashlib
from pathlib import Path
from code_engine.corpus.io import atomic_write_json
from code_engine.extraction.client_factory import build_json_client_from_config
from code_engine.extraction.llm_cache import compute_llm_cache_key
from code_engine.orchestration.pilot_model_cache import SourceModelCache
from .sources import digest
from .model import load_env


class IncrementalModel:
    def __init__(self,cfg):
        self.cfg=cfg;load_env(cfg['env_file']);self.root=Path(cfg['node_cache']);self.root.mkdir(parents=True,exist_ok=True)
        self.cache=SourceModelCache(self.root/'receipts');self.ledger_path=self.root/'ledger.json'
        self.ledger=json.loads(self.ledger_path.read_text()) if self.ledger_path.exists() else {'attempts':[]}
        self.hits=0;self.dispatched=0
    def request(self,node,*,client=None,preview=False):
        if preview:return self._request(node,client=client,preview=True)
        with self.cache.locked('__persistent_budget_ledger__'):
            if self.ledger_path.exists():self.ledger=json.loads(self.ledger_path.read_text())
            return self._request(node,client=client)

    def _request(self,node,*,client=None,preview=False):
        model=self.cfg['model'].get('model') or os.getenv('MODEL_NAME') or 'deepseek-flash'
        provider=self.cfg['model'].get('provider') or os.getenv('L1_PROVIDER','deepseek')
        # Provenance source-file hashes are in the receipt manifest. Semantic
        # identity uses ONLY exact selected text/image bytes + prompt/schema/model.
        # A changed PDF can reuse an unaffected page only after local selection
        # has independently regenerated identical text and image hashes.
        packet=node['request'];text=json.dumps({'task':packet,'schema':node['schema']},ensure_ascii=False,sort_keys=True)
        images=[{'label':x['label'],'sha256':hashlib.sha256(Path(x['path']).read_bytes()).hexdigest()} for x in node.get('images',[])]
        deps={'text':text,'system':node['system'],'images':images,'dependencies':node.get('model_dependencies',{}),'schema_version':node['schema_version']}
        key=compute_llm_cache_key(self.cfg['paper_key'],digest(deps),node['prompt_version'],model,digest(node['schema']),chunk_id=node['id'],model_family=provider,extraction_policy_version=node['contract_version'])
        receipt=self.cache.load(key)
        provenance_key=digest({'paid_key':key,'source_provenance':node['source_provenance']})
        upper=len(text.encode())+len(node['system'].encode())+node['max_output_tokens']+len(images)*self.cfg['model'].get('image_token_reservation',12000)
        estimate={'text_tokens_estimate':math.ceil((len(text)+len(node['system']))/3),'text_estimate_method':'character_count/3; heuristic, not provider usage','image_tokens_estimate':None if images else 0,'output_token_cap':node['max_output_tokens'],'conservative_budget_reservation':upper,'monetary_estimate':None,'pricing_available':False}
        view={'node':node['id'],'stage':node['stage'],'key':key,'cache_hit':bool(receipt),'estimate':estimate,'source_provenance':node['source_provenance']}
        if preview:return view
        if receipt:
            self.hits+=1
            atomic_write_json(self.root/(provenance_key+'.provenance.json'),{'key':key,'sources':node['source_provenance'],'reuse_basis':'exact selected text/images/prompt/schema/model dependencies; source hashes preserved separately'})
            return receipt['packet']
        with self.cache.locked(key):
            receipt=self.cache.load(key)
            if receipt:self.hits+=1;return receipt['packet']
            used=sum(a.get('usage',{}).get('total_tokens',a['reservation']) for a in self.ledger['attempts'])
            if len(self.ledger['attempts'])>=self.cfg['model']['max_calls'] or used+upper>self.cfg['model']['max_total_tokens']:
                atomic_write_json(self.root/'budget_stop.json',{'node':node['id'],'used_or_reserved_tokens':used,'next_reservation':upper,'dispatches':len(self.ledger['attempts']),'progress_preserved':True})
                raise ValueError('persistent_incremental_budget_stop')
            if len(text)>self.cfg['model'].get('max_input_chars',35000):raise ValueError('bounded_input_limit')
            messages=[{'role':'system','content':node['system']}]
            content=[{'type':'text','text':text}]
            for image in node.get('images',[]):
                content.extend([{'type':'text','text':image['label']},{'type':'image_url','image_url':{'url':'data:image/png;base64,'+base64.b64encode(Path(image['path']).read_bytes()).decode(),'detail':'high'}}])
            messages.append({'role':'user','content':content if images else text})
            attempt={'node':node['id'],'stage':node['stage'],'key':key,'status':'intent','reservation':upper,'source_provenance':node['source_provenance'],'usage':{}}
            self.ledger['attempts'].append(attempt);atomic_write_json(self.ledger_path,self.ledger);self.cache.intent(key,self.cfg['paper_key'],node['id']);self.dispatched+=1
            try:
                if client is None:client=build_json_client_from_config(provider,model,max_retries=0,read_timeout_seconds=180)
                if client is None:raise ValueError('authorized_client_unavailable')
                result=client.extract_json_result(messages,max_tokens=node['max_output_tokens'],max_retries=0,thinking_mode='disabled',raw_response_sink=lambda raw:self.cache.capture_raw(key,{'raw_response':raw.decode()}))
                attempt.update(status='received',usage=result.usage,finish_reason=result.finish_reason);atomic_write_json(self.ledger_path,self.ledger)
                if result.finish_reason not in ('stop',None):raise ValueError('incomplete_node_output')
                value=result.payload.get('packet',result.payload)
                import jsonschema
                jsonschema.validate(value,node['schema'])
                if node['stage']=='experimental_field_repair' and not isinstance(value.get('patches'),list):raise ValueError('missing field patch list')
                self.cache.store(key,{'packet':value,'usage':result.usage})
                atomic_write_json(self.root/(provenance_key+'.provenance.json'),{'key':key,'sources':node['source_provenance']})
                return value
            except Exception as e:
                attempt.update(status='failed_or_uncertain_no_auto_retry',error_type=type(e).__name__,usage=getattr(e,'usage',attempt.get('usage',{})) or {});atomic_write_json(self.ledger_path,self.ledger);raise
    def stats(self):
        totals={};stages={}
        for a in self.ledger['attempts']:
            stage=stages.setdefault(a['stage'],{'calls':0,'usage':{}});stage['calls']+=1
            for k,v in a.get('usage',{}).items():
                if isinstance(v,(int,float)):totals[k]=totals.get(k,0)+v;stage['usage'][k]=stage['usage'].get(k,0)+v
        return {'actual_calls_total':len(self.ledger['attempts']),'actual_calls_this_invocation':self.dispatched,'cache_hits_this_invocation':self.hits,'provider_reported_usage':totals,'stage_usage_actual':stages,'mixed_stage_token_attribution':'No within-call split: source image/text/formatting tokens are not separately metered.','billing_amount':None,'usage_complete':all('total_tokens' in a.get('usage',{}) for a in self.ledger['attempts']),'missing_usage_nodes':[a['node'] for a in self.ledger['attempts'] if 'total_tokens' not in a.get('usage',{})]}
