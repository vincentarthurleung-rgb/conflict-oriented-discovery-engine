import json, hashlib
from pathlib import Path
from copy import deepcopy
from code_engine.fulltext.fulltext_l1_v2 import parse_draft_response,reparse_retained_draft_v4
from code_engine.orchestration.pilot_quality_contract import validate_live_quality_response,render_live_quality_manifest,PACKETS_MARKER
from code_engine.orchestration.pilot_assessment_generation import accept_inclusion_proposal
from scripts import search_plan_v24_alpha317d_preregister_quality_v2_offline as quality
root=Path.cwd();case=root/'research_runs/QUERCETIN_HEPG2_EXHAUSTIVE_20261201'
work=case/'exhaustive/ea4825e2a82cb409fb442af6c889495ad312d0d987b20876f1c9d8d2f6e22b76'
out=root/'research_runs/consolidated_repair_20261206/contracts'
def pin(p):return {'path':str(p.resolve()),'sha256':hashlib.sha256(p.read_bytes()).hexdigest()}
cache={};byresponse={}
for f in (case/'shared_model_cache').glob('raw_v1_*.json'):
 x=json.loads(f.read_text());cache[x['request_id']]=(f,x)
 byresponse[x['raw_provider_response'].get('id')]=(f,x)
frozen=json.loads((root/'runs/20261012_code_pilot_bound_quality_v2_request_freeze_offline/quality_request_manifest.json').read_text())
quality_cases=[];v3_cases=[];inclusion_cases=[]
for directory in sorted(work.glob('papers/*/science/QUERCETIN_HEPG2_EXHAUSTIVE_20261201')):
 for f in sorted(directory.glob('*quality_v2_failure.json')):
  failure=json.loads(f.read_text())
  if failure['reason']!='ValueError:judgment shape mismatch':continue
  identity=failure['source']['pmcid']+'_'+failure['window_id']
  receipt=directory/('quality_v2_'+identity+'_reuse.json')
  if not receipt.exists():receipt=directory/('quality_v2_'+identity+'_model_receipt.json')
  r=json.loads(receipt.read_text());rawpath,raw=cache[r['request_id']]
  response=json.loads(raw['raw_provider_response']['choices'][0]['message']['content'])
  user=raw['request_body']['messages'][1]['content']
  packets=json.JSONDecoder().raw_decode(user.split(PACKETS_MARKER,1)[1] if PACKETS_MARKER in user else user)[0]
  bm=json.loads((directory/(identity+'_builder_request.json')).read_text())
  token=bm['request']['messages'][1]['content'].splitlines()[0].split(': ',1)[1]
  payload={'source_group_id':quality.source_group_id(token),'candidate_packets':packets}
  try:validate_live_quality_response(response,payload=payload,schema=frozen['expected_response_schema']);result='ACCEPTED'
  except Exception as e:result=type(e).__name__+':'+str(e).splitlines()[0]
  current=deepcopy(frozen);current['quality_payload']=payload
  live=render_live_quality_manifest(current,frozen)
  quality_cases.append({'failure':pin(f),'receipt':pin(receipt),'raw_cache':pin(rawpath),'request_id':r['request_id'],
    'classification':'TECHNICAL_MISSING_NESTED_SCHEMA_VERSION','missing_judgment_schema_version':sum('schema_version'not in j for j in response['judgments']),
    'replay_result':result,'new_request_sha256':live['request_sha256'],'scientific_authorization':False})
 for f in sorted(directory.glob('*incomplete_experimental_records.json')):
  item=json.loads(f.read_text());inc=item['output'].get('incomplete',{})
  if not inc.get('provider_parse_error'):continue
  raw=inc['raw_provider_response'];rawpath,cacheitem=byresponse[raw.get('id')]
  try:output=json.loads(raw['choices'][0]['message']['content'])
  except json.JSONDecodeError as error:
   v3_cases.append({'failure':pin(f),'raw_cache':pin(rawpath),'request_id':cacheitem['request_id'],
     'classification':'TECHNICAL_MALFORMED_JSON','legacy_replay_result':str(error),
     'v4_explicit_reparse_result':'REJECTED_MALFORMED_JSON_NO_AUTOMATIC_REPAIR','scientific_authorization':False})
   continue
  olderror=None; olderrors=[]
  try:parse_draft_response(output)
  except Exception as e:
   olderror=type(e).__name__+':'+str(e).splitlines()[0]
   olderrors=e.errors(include_url=False) if hasattr(e,'errors') else [{'reason':str(e)}]
  try:
   parsed,audit=reparse_retained_draft_v4(output)
   newresult='STRUCTURALLY_VALID_NEW_DERIVED_VERSION_SOURCE_VALIDATION_REQUIRED'
   retained=parsed.model_dump(mode='json')
  except Exception as e:
   newresult=type(e).__name__+':'+str(e).splitlines()[0];audit=None;retained=None
  evidence_shapes=sorted({key for row in output['experimental_observations'] for key in row['candidate_relation'] if key.startswith('evidence')})
  v3_cases.append({'failure':pin(f),'raw_cache':pin(rawpath),'request_id':cacheitem['request_id'],
   'classification':'TECHNICAL_DRAFT_SCHEMA_INVALID','evidence_shapes':evidence_shapes,'legacy_validation_errors':olderrors,
   'legacy_replay_result':olderror,'v4_explicit_reparse_result':newresult,'reparse_audit':audit,
   'retained_candidate_relation_material':[row['candidate_relation'] for row in retained['experimental_observations']] if retained else None,
   'scientific_authorization':False})
 applicability=json.loads((directory/'observation_applicability.json').read_text())
 for invalid in applicability['invalid']:
  receipt=directory/('scientific_inclusion_model_'+invalid['record_key']+'_model_receipt.json')
  r=json.loads(receipt.read_text());rawpath,raw=cache[r['request_id']]
  response=json.loads(raw['raw_provider_response']['choices'][0]['message']['content'])
  payload=json.loads(raw['request_body']['messages'][1]['content'])
  candidate={'evidence_spans':payload['source_evidence'],'dimension_assessments':payload['inclusion_contract']['frozen_dimensions'],'scientific_authorization':False}
  result={}
  for version in ('v2','v3'):
   try:accept_inclusion_proposal(candidate,response,contract_version=version);result[version]='STRUCTURALLY_VALID_SOURCE_LITERAL_CANDIDATE_NOT_SCIENTIFIC_AUTHORITY'
   except Exception as e:result[version]=type(e).__name__+':'+str(e).splitlines()[0]
  nonliteral=[];evidence={s['evidence_span_id']:s for s in payload['source_evidence']}
  for name,value in response.get('source_fields',{}).items():
   if value.get('value') is not None and not any(value['value'] in evidence[r]['text'] for r in value.get('evidence_refs',[]) if r in evidence):
    nonliteral.append({'field':name, 'value':value['value'],'cited_evidence_refs':value.get('evidence_refs',[])})
  inclusion_cases.append({'record_key':invalid['record_key'],'failure_reason':invalid['reason'],'receipt':pin(receipt),'raw_cache':pin(rawpath),
   'request_id':r['request_id'],'classification':'TECHNICAL_NONLITERAL_FIELD' if nonliteral else 'TECHNICAL_UNDECLARED_DIMENSION_UNCERTAINTY',
   'nonliteral_fields':nonliteral,'replay_result':result,'scientific_authorization':False})
result={'schema_version':'real_contract_failure_replay_v1','source_run_id':'20261206T043650_de4cbf8779fb','new_model_sends':0,'new_model_cost_usd':'0',
 'quality':quality_cases,'V3':v3_cases,'applicability':inclusion_cases,
 'counts':{'quality':len(quality_cases),'V3':len(v3_cases),'applicability':len(inclusion_cases)},
 'limitations':['V4 explicit reparse only validates structure; original source hydration, field linkage and A dual review remain mandatory.',
 'Original invalid responses and old schema versions remain unchanged; no review receipt is granted or reused.',
 'This is development replay of seen material, not independent scientific validation.'],'scientific_authorization':False}
(out/'real_response_replay.json').write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n')
print(result['counts']);print([(r['record_key'],r['classification'],r['replay_result']) for r in inclusion_cases])
print([(r['v4_explicit_reparse_result']) for r in v3_cases])

# The one real cross-cell failure had no Quality send; replay request preparation
# and source localization only. Never synthesize a successful provider judgment.
from types import SimpleNamespace
from code_engine.orchestration.pilot_replay import FrozenReplayBackend
from code_engine.orchestration.pilot_quality_contract import validate_live_quality_manifest
paper = work/'papers/44a5209ae345aa2686ce2304af7ded1bc0ac85cfc78f72e2158e805767172bdb/science/QUERCETIN_HEPG2_EXHAUSTIVE_20261201'
window_id = 'window_616aa473520c21616a1d23d1'
bundle = next(b for b in json.loads((paper/'immutable_handoff.json').read_text()) if b.get('window', {}).get('window_id') == window_id)
base = 'PMC13254148_' + window_id
bm = json.loads((paper/(base+'_builder_request.json')).read_text())
br = json.loads((paper/(base+'_builder.json')).read_text())['response']
frozen_path = root/'runs/20261012_code_pilot_bound_quality_v2_request_freeze_offline/quality_request_manifest.json'
backend = SimpleNamespace(pricing={}, qmfile=frozen_path)
manifest = FrozenReplayBackend.quality_request(backend, bundle, bm, br, segmented=True)
manifest = render_live_quality_manifest(manifest, frozen)
preflight = validate_live_quality_manifest(manifest, frozen, request_body=manifest['request'])
segmented = {'schema_version': 'actual_cross_cell_quality_request_replay_v1',
             'source_run_id': '20261206T043650_de4cbf8779fb', 'new_model_sends': 0, 'new_model_cost_usd': '0',
             'historical_failure': pin(paper/(base+'_quality_v2_failure.json')),
             'immutable_handoff': pin(paper/'immutable_handoff.json'),
             'derived_request_preflight': preflight, 'quality_payload': manifest['quality_payload'],
             'source_quote_localizations': manifest['source_quote_localizations'],
             'quality_review_performed': False, 'scientific_authorization': False,
             'limitation': 'Only source localization, rendering and preflight replayed. No real Quality result or scientific permission issued.'}
(out/'actual_cross_cell_quality_request_replay.json').write_text(json.dumps(segmented,ensure_ascii=False,indent=2)+'\n')
