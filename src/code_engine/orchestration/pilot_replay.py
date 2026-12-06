"""Pinned authentic-source offline replay adapter. Never a live model client.

Builder/Quality responses are explicit source-bound engineering stubs. Native
experimental packets and AI reviews are replayed byte-for-byte from pinned files.
"""
from pathlib import Path
from dataclasses import dataclass
import copy,json,hashlib
from code_engine.discovery.ai_review_shadow import content_hash,file_hash
from code_engine.orchestration.pilot_budget import cost_nusd
from code_engine.system_b.annotation_schemas.registry import canonical_json
from scripts import search_plan_v24_alpha318b_post_builder_prechecks as prechecks
from scripts.search_plan_v24_alpha317c_reconcile_builder_offline import candidate_id
from scripts.search_plan_v24_alpha320a_v4_localizer import localize_exact_body_quote
from code_engine.construction.source_quote_localization import localize_for_quality, VERSION as LOCALIZATION_VERSION
from code_engine.construction.builder_quality_bridge import prepare_quality_candidates

@dataclass(frozen=True)
class QualityNoReviewableCandidates:
 """Controller-only no-request disposition; never a model judgment or PASS."""
 audit: dict

def validate_complete_builder_quality_input(b,bm,br,*,expected_model=None):
 """The new no-request path requires completed, bound Builder output first."""
 if len(br['choices'])!=1 or br['choices'][0].get('finish_reason')!='stop':raise ValueError('INCOMPLETE_BUILDER_PROVIDER_RESPONSE')
 # Live receipts bind the configured model, which may differ from the frozen
 # prompt template's model name. Never compare against the template by default.
 if expected_model is not None and br.get('model')!=expected_model:raise ValueError('BUILDER_PROVIDER_MODEL_MISMATCH')
 parsed=prechecks.validate_builder_response(br['choices'][0]['message']['content'].encode(),b['token'],bm['expected_response_schema'])
 if bm['request_sha256']!=content_hash(bm['request']) or bm['construction_document_sha256']!=content_hash(b['document']):raise ValueError('QUALITY_DISPOSITION_BUILDER_BINDING_MISMATCH')
 return parsed

class FrozenReplayBackend:
 fixture=True
 def __init__(self,manifest,pricing,*,fail_stage=None,incomplete=False):
  self.pricing=copy.deepcopy(pricing)
  if manifest.get('kind')!='authentic_seen_offline_replay':raise ValueError('explicit_offline_fixture_manifest_required')
  self.fail_stage=fail_stage;self.incomplete=incomplete;self.calls=[]
  self.files={s['pmcid']:{k:Path(s[k]) for k in ('packet','core','review','prompt')} for s in manifest['sources']}
  self.candidates={s['pmcid']:s['stub_candidate'] for s in manifest['sources']}
  self.bmfile=Path(manifest['builder_manifest']);self.qmfile=Path(manifest['quality_manifest'])
  self.pins=dict(manifest['pins'])
  needed={str(p) for f in self.files.values() for p in f.values()}|{str(self.bmfile),str(self.qmfile)}
  for f in self.files.values():
   packet=json.loads(f['packet'].read_text());needed.add(packet['source']['article_path'])
  if not needed<=self.pins.keys():raise ValueError('replay_input_hash_pin_missing')
  self._check_pins()
  self.fingerprint=content_hash({'manifest':manifest,'fail_stage':fail_stage,'incomplete':incomplete})
 def _check_pins(self):
  for p,h in self.pins.items():
   if file_hash(Path(p))!=h:raise RuntimeError('frozen_fixture_changed')
 def select_sources(self,req):
  result=[]
  for pmc in list(self.files)[:req.get('source_count',len(self.files))]:
   f=self.files[pmc];p=json.loads(f['packet'].read_text());source=p['source'];a=Path(source['article_path'])
   result.append({'identity':{'pmid':str(source['pmid']),'pmcid':pmc,'doi':None},'binding':{'verified_identity':{'pmid':str(source['pmid']),'pmcid':pmc,'doi':None},'source_sha256':file_hash(a),'verification_basis':'verified_frozen_source_identity'},'fixture_article':str(a)})
  return result
 def acquire(self,spec):return Path(spec['fixture_article'])
 def builder_request(self,b):
  m=copy.deepcopy(json.loads(self.bmfile.read_text()));doc=b['document'];token=b['token']
  m['request']['model']='deterministic-source-replay';m['provider']='offline-test';m['construction_document_sha256']=content_hash(doc);m['scientific_source_input_sha256']=content_hash({'abstract_text':doc['abstract_text'],'body_text':doc['body_text']});m['opaque_source_token_sha256']=hashlib.sha256(token.encode()).hexdigest()
  m['request']['messages'][1]['content']='Source token: '+token+'\nAbstract: '+doc['abstract_text']+'\nBody: '+doc['body_text']+'\nOutput schema: '+canonical_json(m['expected_response_schema'])+'\n';m['request_sha256']=content_hash(m['request'])
  return m
 def candidate(self,pmc):return copy.deepcopy(self.candidates[pmc])
 def quality_request(self,b,bm,br,*,allow_empty=False,segmented=False):
  if allow_empty:
   # Only the new live contract can classify a validated empty post-gate set.
   # Historical fixture behavior, frozen templates and prechecks stay strict.
   configured=self.pricing.get('builder_v4',{})
   parsed=validate_complete_builder_quality_input(b,bm,br,expected_model=configured.get('model') if isinstance(configured,dict) else None)
  else:parsed=json.loads(br['choices'][0]['message']['content'])
  context=b.get('source_localization_context')
  if segmented:
   from code_engine.construction.segmented_quality_bridge import prepare_segmented_quality_candidates,build_segmented_quality_payload,VERSION as SEGMENTED_VERSION
  prepare=prepare_segmented_quality_candidates if segmented else prepare_quality_candidates
  by_id,survivors,localizations=prepare(parsed,b['document'],b['token'],b['private_identity'],localization_context=context)
  if allow_empty and not survivors:
   return QualityNoReviewableCandidates({'schema_version':'quality_candidate_disposition_v1',
    'status':'NOT_APPLICABLE','reason':'NO_REVIEWABLE_CANDIDATES_AFTER_EXISTING_GATES',
    'raw_candidate_count':len(parsed['candidates']),'unique_candidate_count':len(by_id),'reviewable_candidate_count':0,
    'rejected_candidates':[{'candidate_id':cid,'candidate_payload_sha256':content_hash(record['candidate']),
     'original_array_positions':record['original_array_positions'],'reason':'LEXICAL_LEAKAGE_FAILED'} for cid,record in sorted(by_id.items())],
    'source_quote_localizations':localizations,'source_identity':copy.deepcopy(b['source']['identity']),
    'construction_document_sha256':content_hash(b['document']),'builder_request_sha256':bm['request_sha256'],
    'builder_response_sha256':content_hash(br),'private_source_token_sha256':hashlib.sha256(b['token'].encode()).hexdigest(),
    'source_localization_context_sha256':content_hash(context) if context is not None else None,
    'quality_request_created':False,'quality_review_performed':False,'quality_accepted_claims':0,
    'scientific_authorization':False})
  payload_builder=build_segmented_quality_payload if segmented else prechecks.build_quality_payload
  payload=payload_builder(b['token'],survivors,b['document'],b['private_identity']);m=copy.deepcopy(json.loads(self.qmfile.read_text()));m.update(construction_document_sha256=content_hash(b['document']),builder_request_sha256=bm['request_sha256'],builder_response_sha256=content_hash(br),private_source_token_sha256=hashlib.sha256(b['token'].encode()).hexdigest(),quality_payload=payload)
  if context is not None:
   m.update(source_quote_localization_policy=SEGMENTED_VERSION if segmented else LOCALIZATION_VERSION,source_localization_context=copy.deepcopy(context),source_localization_context_sha256=content_hash(context),source_quote_localizations=localizations)
  m['request']['model']='deterministic-source-replay';m['request']['messages'][1]['content']=canonical_json(payload['candidate_packets'])+'\n'+canonical_json(m['expected_response_schema']);m['request_sha256']=content_hash(m['request']);return m
 def complete(self,stage,key,payload,*,provider,model,max_output_tokens):
  self.calls.append((stage,key))
  if stage==self.fail_stage:raise RuntimeError('OFFLINE_INJECTED_MODEL_FAILURE')
  self._check_pins()
  if stage=='builder_v4':
   token=payload['messages'][1]['content'].split('\n',1)[0].split(': ',1)[1];result={'source_record_token':token,'candidates':[self.candidate(key)]}
   output={'model':model,'choices':[{'finish_reason':'stop','message':{'content':canonical_json(result)}}]}
  elif stage=='quality_v2':
   packets=json.JSONDecoder().raw_decode(payload['messages'][1]['content'])[0];q=json.loads(self.qmfile.read_text());criteria=q['expected_response_schema']['properties']['judgments']['items']['properties']['criteria']['required']
   # Source group ID is reproducible from the opaque source token; saved by builder call.
   token=self._tokens[key];group=prechecks.quality.source_group_id(token)
   result={'schema_version':'PropositionQualityAdjudicationV2','source_group_id':group,'judgments':[{'schema_version':'PropositionQualityAdjudicationV2','candidate_id':c['candidate_id'],'criteria':{f:'PASS' for f in criteria},'evidence_support_reference':c['evidence']['exact_evidence_span'][:200]} for c in packets]}
   output={'model':model,'choices':[{'finish_reason':'stop','message':{'content':canonical_json(result)}}]}
  elif stage=='experimental_v3_core':
   f=self.files[key];output=None if self.incomplete else {'packet_utf8':f['packet'].read_text(),'core_utf8':f['core'].read_text(),'review_prompt_utf8':f['prompt'].read_text()}
  elif stage=='ai_review':output=json.loads(self.files[key]['review'].read_text())
  else:raise RuntimeError('unknown_stub_stage')
  if stage=='builder_v4':
   if not hasattr(self,'_tokens'):self._tokens={}
   self._tokens[key]=token
  cfg=self.pricing;cost=cost_nusd(100,50,cfg)
  usage={'provider':provider,'model':model,'input_tokens':100,'output_tokens':50,'cost_usd':str(cost/10**9)}
  return output,usage
