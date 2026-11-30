"""Offline extraction asset and candidate-path integration; no scientific authority."""
import copy
import json
import re
import socket
from pathlib import Path
from unittest.mock import patch

import httpx
import pytest

from code_engine.discovery.ai_review_shadow import content_hash, file_hash
from code_engine.fulltext.source_windows import grouped_plan_windows, extraction_block
from code_engine.orchestration.pilot_backend import ExistingStagesBackend, PilotProviderTransport
from code_engine.orchestration.pilot_extraction_assets import ExtractionCapture
from code_engine.orchestration.pilot_joint_extraction import derive, request_body
from code_engine.orchestration.pilot_context_assets import materialize_native_context, materialize_authorized_context
from code_engine.research.runner import ResearchRunner
from code_engine.system_b.annotation_schemas.registry import canonical_json
from tests.test_unified_research_cli import NonemptyExternalTransport, config, controls


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    def deny(*a, **kw):raise AssertionError("NETWORK_OR_PAID_CALL_FORBIDDEN")
    for name in ('connect','connect_ex'):monkeypatch.setattr(socket.socket,name,deny)
    for name in ('create_connection','getaddrinfo'):monkeypatch.setattr(socket,name,deny)


def source_payload(tmp_path):
    text = "Drug α at 80 μM reduced the measured response versus vehicle."
    article = {'pmid':'900000001','pmcid':'PMC900000001','title':'SOFTWARE_FIXTURE',
               'sections':[{'section_title':'Results','text':text}]}
    path=tmp_path/'article.json';path.write_text(canonical_json(article))
    window=grouped_plan_windows(article,file_hash(path))['windows'][0]
    return {'article':article,'source_artifact':str(path),'source_sha256':file_hash(path),'window':window}


def capture(tmp_path, *, reused=False):
    payload=source_payload(tmp_path)
    settings={'model':'deepseek-flash','max_input_tokens':131072,'max_output_tokens':32768}
    backend=ExistingStagesBackend(repository=Path.cwd(),catalog=object(),transport=None,
                                 pricing={'experimental_v3_core':settings})
    body=backend.prepare_model_request('experimental_v3_core',payload,provider='DeepSeek',model=settings['model'],max_output_tokens=32768)
    identity=backend.raw_request_identity('DeepSeek',body)
    asset=ExtractionCapture(tmp_path/'assets',tmp_path/'archive','experimental_v3_core','source',payload,body,identity,
                            request_id='SOFTWARE_REQUEST',fixture=True,reused=reused)
    from code_engine.schemas.fulltext_observation_draft import DRAFT_SCHEMA_VERSION
    raw={'model':settings['model'],'choices':[{'finish_reason':'stop','message':{'content':canonical_json(
        {'schema_version':DRAFT_SCHEMA_VERSION,'experimental_observations':[]})}}]}
    parser=lambda response:backend.derive_response('experimental_v3_core',payload,response,request_body=body)
    return asset,raw,parser


def test_transport_archives_exact_bytes_before_outer_json_parser(tmp_path,monkeypatch):
    asset,raw,parser=capture(tmp_path)
    wire=('  '+json.dumps(raw,ensure_ascii=False,indent=2)+'\n').encode()
    request=httpx.Request('POST','https://api.deepseek.com/v1/chat/completions')
    response=httpx.Response(200,content=wire,request=request)
    monkeypatch.setenv('DEEPSEEK_API_KEY','SOFTWARE_FIXTURE')
    transport=PilotProviderTransport(execute_authorized=True,post=lambda *a,**kw:response)
    real_json=response.json
    def read_json(*a,**kw):
        assert Path(asset.raw_pin['path']).read_bytes()==wire
        return real_json(*a,**kw)
    with patch.object(response,'json',side_effect=read_json):
        parsed=transport.send('DeepSeek',{'model':'deepseek-flash'},raw_response_sink=asset.received)
    asset.finish(parsed,parser)
    assert Path(asset.raw_pin['path']).read_bytes()==wire
    assert asset.summary['representation']=='original_provider_bytes'
    assert asset.summary['replayability_status']=='fully_replayable_zero_api'
    assert not asset.summary['real_api_call']


def test_parse_failure_keeps_raw_and_ledger_for_zero_api_replay(tmp_path):
    asset,raw,_=capture(tmp_path)
    wire=canonical_json(raw).encode();asset.received(wire)
    def broken(value):raise ValueError('SOFTWARE_PARSER_FAILURE')
    with pytest.raises(ValueError,match='SOFTWARE_PARSER_FAILURE'):asset.finish(raw,broken)
    assert Path(asset.raw_pin['path']).read_bytes()==wire
    attempt=json.loads((asset.root/'attempt_result.json').read_text())
    ledger=json.loads((asset.root/'call_ledger.json').read_text())
    assert attempt['status']=='parse_failed' and ledger['reusable_raw_identity']
    assert asset.summary['parse_status']=='parse_failed'


def test_cached_json_is_not_relabelled_as_original_response_bytes(tmp_path):
    asset,raw,parser=capture(tmp_path,reused=True)
    asset.finish(raw,parser)
    assert asset.summary['reused'] and not asset.summary['raw_response']['original_provider_bytes']
    assert asset.summary['replayability_status']=='replayable_from_parsed_candidate_only'
    assert not asset.summary['real_api_call']


def joint_value(payload):
    from code_engine.fulltext.evidence_anchors import generate_evidence_anchors
    block=extraction_block(payload['window'],payload['article']['pmcid'],payload['article']['pmid'])
    anchor=generate_evidence_anchors(block_id=block['block_id'],source_document_id=payload['article']['pmcid'],block_text=block['text'])[0].anchor_id
    return {'experiment_scopes':[{'scope_local_id':'scope1','shared_context':{}}], 'observations':[{
        'observation_local_id':'observation1','observation_type_candidate':'interventional_experiment','experiment_scope_ref':'scope1',
        'experimental_factors':[{'factor_local_id':'treated','role':'treatment','raw_text':'Drug α','order':1,'evidence_refs':[anchor]},
                                {'factor_local_id':'control','role':'control','raw_text':'vehicle','order':2,'evidence_refs':[anchor]}],
        'measurements':[{'measurement_local_id':'measurement1','target_raw':None,'endpoint_raw':'response','method_raw':None,'evidence_refs':[anchor]}],
        'observed_results':[{'result_local_id':'result1','measurement_ref':'measurement1','comparison_status':'comparative',
            'comparison_factor_refs':['control'],'baseline_ref':None,'qualitative_result':'reduced the measured response versus vehicle',
            'direction':'negative','evidence_refs':[anchor]}],
        'local_context':{'dose':{'value':'80 μM','evidence_refs':[anchor]}},'evidence_refs':[anchor]}]}


def response(value):
    return {'choices':[{'finish_reason':'stop','message':{'content':canonical_json(value)}}]}


def test_joint_v2_candidates_preserve_components_context_and_staging_boundary(tmp_path):
    payload=source_payload(tmp_path);value=joint_value(payload)
    before=copy.deepcopy(value)
    result=derive(payload,response(value))
    assert result['candidate']==before and result['candidate']['observations'][0]['experimental_factors'][0]['order']==1
    assert result['context_assets'][0]['field_evidence'][0]['raw_text']=='80 μM'
    assert result['production_status']=='not_activated' and not result['scientific_authorization']
    assert 'NOT_AUTHORIZED' in result['native_core_conversion']
    assert 'production contract remains not_activated' in request_body(payload,model='SOFTWARE_MODEL',max_output_tokens=100)['messages'][0]['content']


def test_changed_repository_v2_contract_cannot_silently_use_old_adapter(tmp_path,monkeypatch):
    import code_engine.orchestration.pilot_joint_extraction as module
    payload=source_payload(tmp_path)
    changed=tmp_path/'changed_contract.json';changed.write_text('{}')
    monkeypatch.setattr(module,'CONTRACT_PATH',changed)
    with pytest.raises(ValueError,match='contract_changed_requires_adapter_review'):
        request_body(payload,model='SOFTWARE_MODEL',max_output_tokens=100)
    with pytest.raises(ValueError,match='contract_changed_requires_adapter_review'):
        derive(payload,response(joint_value(payload)))


@pytest.mark.parametrize('fault',['anchor','literal','scope','measurement','comparator','duplicate','derived','atomicity'])
def test_joint_v2_rejects_unsupported_data_and_broken_references(tmp_path,fault):
    payload=source_payload(tmp_path);value=joint_value(payload);obs=value['observations'][0]
    if fault=='anchor':obs['evidence_refs']=['OTHER_WINDOW:S0001']
    elif fault=='literal':obs['local_context']['dose']['value']='800 μM'
    elif fault=='scope':obs['experiment_scope_ref']='other_scope'
    elif fault=='measurement':obs['observed_results'][0]['measurement_ref']='other_observation_measurement'
    elif fault=='comparator':obs['observed_results'][0]['comparison_factor_refs']=[]
    elif fault=='duplicate':obs['experimental_factors'][1]['factor_local_id']='treated'
    elif fault=='derived':obs['local_context']['formal_conflict']={'value':'yes','evidence_refs':[]}
    else:
        duplicate=copy.deepcopy(obs['observed_results'][0]);duplicate['result_local_id']='result2';obs['observed_results'].append(duplicate)
    with pytest.raises(ValueError):derive(payload,response(value))


class BytesTransport(NonemptyExternalTransport):
    supports_raw_response_sink=True
    invalid_joint=False
    def send(self,provider,body,*,raw_response_sink=None):
        text=body['messages'][-1]['content']
        if text.startswith('research_grade_joint_v2_candidate_adapter_v1'):
            self.sends.append(body)
            anchors=re.findall(r'^\[([^\]]+)\] (.+)$',text,re.M)
            value={'experiment_scopes':[], 'observations':[]}
            if anchors:
                anchor,quote=anchors[0]
                value['observations']=[{'observation_local_id':'software_candidate','observation_type_candidate':'unresolved',
                    'experiment_scope_ref':None,'experimental_factors':[],'measurements':[],'observed_results':[],
                    'local_context':{'model_system':{'value':quote,'evidence_refs':[anchor]}},'evidence_refs':[anchor]}]
            if self.invalid_joint:value['unsupported_derived_output']=True
            raw={**response(value),'model':body['model'],'usage':{'prompt_tokens':100,'completion_tokens':50}}
        else:raw=super().send(provider,body)
        wire=(' '+json.dumps(raw,ensure_ascii=False)+'\n').encode()
        if raw_response_sink:raw_response_sink(wire)
        return json.loads(wire)


@pytest.mark.parametrize('joint',[False,True,'invalid'])
def test_unified_runner_materializes_assets_and_context_with_optional_v2(tmp_path,monkeypatch,joint):
    cfg,values=config(tmp_path)
    if joint:
        values['models']['joint_extraction_v2_candidate']=copy.deepcopy(values['models']['experimental_v3_core'])
        cfg.write_text(canonical_json(values))
    transport=BytesTransport()
    transport.invalid_joint=joint=='invalid'
    monkeypatch.setattr('code_engine.research.runner.get_transport',lambda *a,**kw:transport)
    runner=ResearchRunner(tmp_path/'research','CASE')
    run=runner.store.create('androgen receptor affects skeletal muscle regeneration',controls(
        execution_config=str(cfg),offline_recording=str(tmp_path/'recording.json'),max_downloads=1,max_deep_papers=1))
    report=runner.execute(run)
    inv=report['evidence_inventory']
    assert inv['retained_core_record_count']>0
    assert inv['extraction_assets']['captures']
    assert inv['context_assets']['observations']
    assert all(r.get('authority',{}).get('semantic_authority')=='candidate_only' for r in inv['context_assets']['observations'])
    assert any(c['field_count']>0 for c in inv['extraction_assets']['captures'])
    if joint is True:
        assert all(c['field_count']>0 for c in inv['extraction_assets']['captures'] if c['stage']=='joint_extraction_v2_candidate')
    for captured in inv['extraction_assets']['captures']:
        pin=captured['raw_response']
        assert file_hash(Path(pin['path']))==pin['sha256'] and pin['original_provider_bytes']
    assert bool(inv['joint_extraction_v2']) is bool(joint)
    assert bool([b for b in transport.sends if b['messages'][-1]['content'].startswith('research_grade_joint_v2_candidate_adapter_v1')]) is bool(joint)
    if joint=='invalid':
        assert all(c['status']=='FAILED_VALIDATION' for c in inv['joint_extraction_v2']['candidates'])
    assert not report['scientific_authorization'] and not report['human_gold']
    sends=len(transport.sends)
    continued,second=runner.resume(run)
    assert len(transport.sends)==sends
    assert all(c['reused'] for c in second['evidence_inventory']['extraction_assets']['captures'])
    assert not second['scientific_authorization']


def test_native_context_assets_do_not_bypass_actual_core_admission(tmp_path):
    from tests.test_research_scientific_chain import records
    record=records(tmp_path)[0]
    bundle=materialize_native_context(record,tmp_path/'context')
    assert bundle['authority']['semantic_authority']=='candidate_only'
    assert all(r['canonical_value'] is None for r in bundle['normalization'])
    result=materialize_authorized_context(record,None,tmp_path/'authorized')
    assert result['status']=='BLOCKED_CORE_ADMISSION'
    assert not (tmp_path/'authorized'/'observation_context.json').exists()


def test_even_software_core_admission_does_not_create_independent_context_authority(tmp_path,monkeypatch):
    from types import SimpleNamespace
    from tests.test_research_scientific_chain import records
    record=records(tmp_path)[0]
    materialize_native_context(record,tmp_path/'context')
    # This isolated software gate never exists in a CLI or application configuration.
    monkeypatch.setattr('code_engine.normalization.core_eligibility.core_graph_eligibility',lambda value:{
        'eligible':True,'conflict_eligible':True,'reasons':[],
        'subject_effective_canonical_id':'SOFTWARE_ONLY:subject','object_effective_canonical_id':'SOFTWARE_ONLY:endpoint',
        'relation_family':'SOFTWARE_ONLY:relation','sign':1})
    view=SimpleNamespace(proposition_core_view=SimpleNamespace(normalized_claim_identity='SOFTWARE_ONLY:claim'))
    result=materialize_authorized_context(record,view,tmp_path/'candidate')
    assert result['status']=='BLOCKED_INDEPENDENT_CONTEXT_REVIEW'
    assert 'observation_context_source_not_validated' in result['blockers']
    assert 'observation_context_pin' not in record
    value=json.loads(Path(result['candidate_pin']['path']).read_text())
    assert value['validation_status']=='rejected'


@pytest.mark.parametrize('enable',[False,True])
def test_configure_joint_candidate_requires_a_new_explicit_config_and_approval(tmp_path,capsys,enable):
    from code_engine.cli.research import main
    proof=tmp_path/'pricing.json';proof.write_text(canonical_json({'models':{'deepseek-flash':{
        'input_ceiling_usd_per_million':'0.30','output_ceiling_usd_per_million':'1.20'}}}))
    target=tmp_path/'config.json'
    args=['configure','--case-id','CASE','--output',str(target),'--pricing-proof',str(proof),
          '--model-budget-usd','20','--max-request-usd','2','--max-dispatches','100']
    if enable:args.append('--enable-joint-extraction-v2-candidate')
    assert main(args)==0
    value=json.loads(target.read_text())
    assert ('joint_extraction_v2_candidate' in value['models']) is enable
    assert 'experimental_v3_core' in value['models']
    assert value['authorization_sha256']=='NOT_APPROVED'
    assert not target.with_suffix('.approval.json').exists()
