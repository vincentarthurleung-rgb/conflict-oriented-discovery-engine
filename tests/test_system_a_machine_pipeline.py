"""Synthetic-source engineering tests: real gates; only provider IO is replaced."""
import copy
import json
from pathlib import Path
import socket
import pytest

from code_engine.research.storage import atomic,digest,file_hash
from code_engine.research.machine_policy import POLICY_ID,POLICY_SHA256
from code_engine.research.machine_authority import MachineAuthority
from code_engine.research.machine_review import ReviewCapture
from code_engine.research.machine_pipeline import prepare_records,dispatch_machine
from code_engine.research.machine_publication import PublicationStore
from code_engine.orchestration.pilot_backend import ExistingStagesBackend
from code_engine.fulltext.experimental_projection_handoff import prepare_experimental_handoff
from code_engine.orchestration.pilot_context_assets import materialize_native_context
from code_engine.normalization.core_eligibility import core_graph_eligibility


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    def deny(*a,**kw):raise AssertionError('NO_NETWORK_OR_PAID_CALLS')
    for key in ('connect','connect_ex'):monkeypatch.setattr(socket.socket,key,deny)
    monkeypatch.setattr(socket,'getaddrinfo',deny)


def synthetic_record(root,index,direction):
    """New synthetic data; the historical source file is only a schema template."""
    template=Path('runs/20261014_code_first_source_grounded_figure1c_experimental_record_offline/record.json')
    old=json.loads(template.read_text());formal=old['ExperimentalObservationV3'];core=old['ExperimentalCore']
    root.mkdir(parents=True,exist_ok=True)
    text=f'Knockout of AKT1 {direction} TP53 versus vehicle in human skin cultured cells. AKT1 knockout in healthy AKT1-null cells was measured by immunoblotting at 24 h with 10 nM in culture medium.'
    article={'pmid':str(900000001+index),'pmcid':f'PMC{900000001+index}','title':'SYNTHETIC ENGINEERING FIXTURE',
        'sections':[{'section_title':'Results','text':text,'block_id':'SOFTWARE_BLOCK'}]}
    source=root/'article.json';atomic(source,article)
    old_oid=formal['observation_id'];old_scope=formal['experiment']['experiment_id']
    oid=f'SOFTWARE_OBSERVATION_{index}';scope=f'SOFTWARE_SCOPE_{index}'
    def replace(value):
        if isinstance(value,dict):return {k:replace(v) for k,v in value.items()}
        if isinstance(value,list):return [replace(x) for x in value]
        if value==old_oid:return oid
        if value==old_scope:return scope
        return value
    formal=replace(formal);core=replace(core)
    span=copy.deepcopy(formal['provenance']['evidence_spans'][0])
    span.update(evidence_span_id='SOFTWARE_ANCHOR',anchor_id='SOFTWARE_ANCHOR',block_id='SOFTWARE_BLOCK',
        text=text,text_hash=__import__('hashlib').sha256(text.encode()).hexdigest(),char_start=0,char_end=len(text))
    formal['evidence_span_ids']=['SOFTWARE_ANCHOR']
    formal['provenance'].update(paper_id=article['pmcid'],pmid=article['pmid'],pmcid=article['pmcid'],
        fulltext_source_hash=file_hash(source),evidence_spans=[span])
    formal['statement_role']='current_study_experiment'
    formal['experiment'].update(experiment_label_raw='AKT1 knockout',experimental_design_raw=text,
        design_type='in_vitro',design_type_raw='in_vitro',design_normalization_status='resolved',
        species_raw='human',model_system_raw='cultured cells',experimental_unit_raw='cells',tissue_raw='skin',
        disease_model_raw='healthy',genotype_raw='AKT1-null',control_arm_raw='vehicle',comparison_arm_raw='AKT1 knockout')
    i=formal['interventions'][0]
    i.update(role='primary',intervention_type='knockout',intervention_type_raw='Knockout',target_mention='AKT1',
        agent_mention='AKT1',dose_raw='10 nM',duration_raw='24 h',route_raw='culture medium',
        method_raw='Knockout',condition_raw=None,normalization_status='resolved',evidence_span_ids=['SOFTWARE_ANCHOR'])
    formal['interventions']=[i]
    formal['measurement'].update(measurement_dimension='abundance_expression',measurement_dimension_raw='TP53',
        measured_entity_mention='TP53',endpoint_raw='TP53',outcome_mention='TP53',
        assay_or_readout_raw='immunoblotting',normalization_status='resolved',evidence_span_ids=['SOFTWARE_ANCHOR'])
    formal['observation'].update(observed_result=f'{direction} TP53',comparison_raw='versus vehicle',evidence_span_ids=['SOFTWARE_ANCHOR'])
    formal['candidate_relation'].update(subject_mention='AKT1',object_mention='TP53',
        relation_raw='observed_decrease_after' if direction=='decreased' else 'observed_increase_after',
        lexical_direction='negative' if direction=='decreased' else 'positive')
    for group in ('factors','measurements','results','linkages'):
        for item in core[group]:item['evidence_anchor_ids']=['SOFTWARE_ANCHOR']
    core['measurements'][0]['method_raw']='immunoblotting'
    core['measurements'][0].update(measured_entity_raw='TP53',measured_entity_extracted='TP53',
        property_or_endpoint_raw='TP53',property_or_endpoint_extracted='TP53',measurement_semantic_level='abundance_expression')
    for n,factor in enumerate(core['factors']):factor.update(raw_text='AKT1 knockout' if n==0 else 'vehicle',extracted_value='AKT1 knockout' if n==0 else 'vehicle')
    for result in core['results']:result.update(qualitative_result=f'{direction} TP53',direction='negative' if direction=='decreased' else 'positive',statistical_statement=None)
    envelope={'ExperimentalObservationV3':formal,'ExperimentalCore':core,'scientific_authorization':False,'human_gold':False}
    cp=root/'core.json';atomic(cp,envelope)
    packet=root/'packet.json';atomic(packet,{'source':{'pmid':article['pmid'],'pmcid':article['pmcid']},
        'evidence_spans':[{**span,'section_index':0}]})
    record={'record_key':oid,'core':cp,'packet':packet,'source':{'identity':{'pmid':article['pmid'],'pmcid':article['pmcid']},
        'article_path':str(source),'binding':{'source_sha256':file_hash(source)}},
        'inclusion':{'assessment_state':'ASSESSED','decision':'INCLUDED'}}
    record['prepared']=prepare_experimental_handoff(envelope,cp)
    materialize_native_context(record,root)
    return record


class ReviewTransport:
    fixture=True
    supports_raw_response_sink=True
    def __init__(self,fault=None):self.sends=[];self.fault=fault
    def send(self,provider,body,*,raw_response_sink=None):
        payload=json.loads(body['messages'][-1]['content']);self.sends.append(payload)
        refs=[x['review_evidence_id'] for x in payload['source_evidence']]
        value={'criteria':[{'name':n,'status':'PASS','rationale':'SYNTHETIC explicit bounded source support','evidence_refs':refs}
                for n in payload['required_criteria']],
            'factors':[{'factor_id':fid,'status':'assessed','severity':'minor' if i==0 else 'none',
                'explanation':'not_explanatory','caveat':'SYNTHETIC minor caveat' if i==0 else None,
                'rationale':'SYNTHETIC explicit source assessment','evidence_refs':refs} for i,fid in enumerate(payload['required_factor_ids'])],
            'overall':'PASS'}
        if payload['kind']=='core' and self.fault=='propose_links':
            core=payload['candidate']['ExperimentalCore'];measurement=core['measurements'][0];result=core['results'][0]
            proposals=[]
            for factor in core['factors']:
                role=factor['role']
                relation='result_compared_against_factor' if role in ('control','comparator','baseline') else 'factor_applies_to_measurement'
                proposals.append({'relation_type':relation,'source_ref':result['observed_result_id'] if relation.startswith('result_') else factor['factor_id'],
                    'target_ref':factor['factor_id'] if relation.startswith('result_') else measurement['measurement_id'],
                    'evidence_refs':refs,'rationale':'Explicit synthetic experimental relation in the supplied sentence.'})
            value['link_proposals']=proposals
        if self.fault=='disagree' and payload['review_lane']=='B':value['overall']='INSUFFICIENT'
        if self.fault in ('major','blocking','potentially_explanatory','sufficiently_explanatory') and value['factors']:
            field='severity' if self.fault in ('major','blocking') else 'explanation';value['factors'][0][field]=self.fault
        if self.fault=='whole_pair_fail' and payload['kind']=='pair':
            value['overall']='FAIL'
            next(c for c in value['criteria'] if c['name']=='direct_comparability')['status']='FAIL'
        raw={'model':body['model'],'usage':{'prompt_tokens':100,'completion_tokens':50},
            'choices':[{'finish_reason':'stop','message':{'content':json.dumps(value)}}]}
        if self.fault=='different_actual_model' and payload['review_lane']=='B':raw['model']='DIFFERENT_SYNTHETIC_REPORTED_MODEL'
        if raw_response_sink:raw_response_sink(json.dumps(raw).encode())
        return raw


def model_call(root,transport):
    settings={'provider':'DeepSeek','model':'deepseek-flash','max_output_tokens':8192,'max_input_tokens':131072}
    backend=ExistingStagesBackend(repository=Path.cwd(),catalog=object(),transport=transport,pricing={'machine_scientific_review':settings})
    cache={}
    def invoke(stage,key,payload):
        body=backend.prepare_model_request(stage,payload,provider='DeepSeek',model=settings['model'],max_output_tokens=8192)
        ident=digest(body)
        cap=ReviewCapture(root,key,ident,body,fixture=True,reused=ident in cache)
        if ident not in cache:cache[ident]=backend.dispatch_raw('DeepSeek',body,raw_response_sink=cap.received)
        else:cap.received(json.dumps(cache[ident]).encode())
        return cap.finish(cache[ident],lambda raw:backend.derive_response(stage,payload,raw,request_body=body))
    return invoke


def comparison(records):
    ids=[json.loads(r['core'].read_text())['ExperimentalObservationV3']['observation_id'] for r in records]
    return {'propositions':[{'key':k,'result':{'comparator_orientation':'tested_vs_reference'}} for k in ids],
        'pairs':[{'pair_id':'SOFTWARE_PAIR','proposition_keys':ids,'independent_publications':True,
                  'axes':[{'dimension':d,'decision':'MATCH'} for d in ('biological_entity','intervention','contrast','endpoint','assay','system','conditions','source_support')]}]}


def execute(root,fault=None):
    records=[synthetic_record(root/'a',0,'decreased'),synthetic_record(root/'b',1,'increased')]
    store=MachineAuthority(root/'authority',fixture=True);transport=ReviewTransport(fault);call=model_call(root/'raw',transport)
    with store.active():
        admission=prepare_records(records,call,root/'admission')
        gates=[core_graph_eligibility(r['prepared']) for r in records]
        dispatch=dispatch_machine({},comparison(records),records,call,root/'decisions')
    return records,store,transport,call,admission,gates,dispatch


def test_real_native_gates_context_l4_decision_and_idempotent_publication(tmp_path):
    records,store,transport,call,admission,gates,dispatch=execute(tmp_path)
    assert all(g['eligible'] and g['conflict_eligible'] for g in gates),gates
    assert all(r.get('observation_context_pin') for r in records),dispatch
    assert dispatch['decisions'][0]['status']=='FORMAL_CONFLICT_CONFIRMED',dispatch
    assert dispatch['decisions'][0]['caveats']==['SYNTHETIC minor caveat']
    publisher=PublicationStore(tmp_path/'results',store)
    result=publisher.publish(dispatch['decisions'])
    assert len(result['formal_conflicts'])==1 and len(result['hypotheses'])==1
    assert result['hypotheses'][0]['status']=='UNVALIDATED_HYPOTHESIS'
    assert not result['production_publication'] and not result['human_gold']
    assert publisher.publish(dispatch['decisions'])['history_count']==1
    # A live issuer cannot consume test receipts or publish test credentials.
    live=MachineAuthority(tmp_path/'live_authority',fixture=False)
    assert not PublicationStore(tmp_path/'live_results',live).valid(dispatch['decisions'][0])
    records[0]['source']['article_path'] and Path(records[0]['source']['article_path']).write_text('{}')
    assert not publisher.publish([])['formal_conflicts']


@pytest.mark.parametrize('fault,expected',[('disagree','PENDING_REVIEW'),('major','NOT_SUFFICIENTLY_COMPARABLE'),
    ('blocking','NOT_SUFFICIENTLY_COMPARABLE'),('potentially_explanatory','CONDITIONALLY_COMPARABLE_DISAGREEMENT'),
    ('sufficiently_explanatory','CONTEXT_EXPLAINED_DIVERGENCE'),('whole_pair_fail','NOT_SUFFICIENTLY_COMPARABLE')])
def test_negative_reviews_never_publish_a_conflict(tmp_path,fault,expected):
    *_,dispatch=execute(tmp_path,fault)
    assert dispatch['decisions'][0]['status']==expected,dispatch
    assert not dispatch['formal_conflict_authorized']


def test_flags_forgery_and_system_b_annotations_cannot_authorize_or_change_a(tmp_path):
    records,store,transport,call,admission,gates,dispatch=execute(tmp_path)
    assert gates[0]['eligible'],gates
    row=copy.deepcopy(records[0]['prepared'])
    # No active issuer: existing rejection-only behavior is unchanged.
    assert not core_graph_eligibility(row)['eligible']
    row['machine_review_authorization']['sha256']='0'*64
    with store.active():assert not core_graph_eligibility(row)['eligible']
    # B's quality scores/Gold/comments are not read by either gate or publication.
    with store.active():
        before=core_graph_eligibility(records[0]['prepared'])
        records[0]['prepared'].update(system_b_annotations={'score':0,'human_gold':True,'final_label':'INCORRECT'},candidate_notes=['reject'])
        after=core_graph_eligibility(records[0]['prepared'])
    assert before==after


def test_default_config_and_policy_approval_are_separate(tmp_path,capsys):
    from code_engine.cli.research import main
    proof=tmp_path/'pricing.json';atomic(proof,{'models':{'deepseek-flash':{
        'input_ceiling_usd_per_million':'0.30','output_ceiling_usd_per_million':'1.20'}}})
    config=tmp_path/'config.json'
    assert main(['configure','--case-id','TEST','--output',str(config),'--pricing-proof',str(proof),
        '--model-budget-usd','20','--max-request-usd','2','--max-dispatches','40','--max-attempts','2',
        '--scientific-policy',POLICY_ID])==0
    value=json.loads(config.read_text())
    assert value['scientific_policy']=={'id':POLICY_ID,'sha256':POLICY_SHA256}
    assert 'machine_scientific_review' in value['models']
    assert value['authorization_sha256']=='NOT_APPROVED'
    assert not config.with_suffix('.approval.json').exists()


def test_authenticated_decision_cannot_be_modified(tmp_path):
    *_,store,transport,call,admission,gates,dispatch=execute(tmp_path)
    decision=copy.deepcopy(dispatch['decisions'][0])
    decision['caveats']=[]
    publisher=PublicationStore(tmp_path/'results',store)
    with pytest.raises(ValueError,match='authenticated_current_decision'):publisher.publish([decision])


def test_system_a_operator_queue_is_version_bound_and_independent_of_b(tmp_path):
    from code_engine.research.machine_operator import queue_items,submit
    records=[synthetic_record(tmp_path/'a',0,'decreased')]
    case=tmp_path/'case';store=MachineAuthority(case/'.machine_authority_offline',fixture=True)
    transport=ReviewTransport('disagree');call=model_call(tmp_path/'raw',transport)
    with store.active():admission=prepare_records(records,call,tmp_path/'admission')
    PublicationStore(case/'machine_results_offline',store).pending(admission['pending_review'])
    item=queue_items(case,fixture=True)[0]
    valid=copy.deepcopy(admission['observations'][0]['core_review']['reviews'][0])
    review_file=tmp_path/'operator.json';atomic(review_file,{'queue_item_id':item['queue_item_id'],'review':valid})
    assert submit(case,review_file,'SYNTHETIC_OPERATOR',fixture=True)['status']=='RECORDED_NEW_RESUME_REQUIRED'
    with store.active():
        approved=store.manual_for('core',store.register(records[0]))
        assert approved['review_mode']=='SYSTEM_A_OPERATOR_RESOLUTION'
        records[0]['prepared']['machine_review_authorization']=approved['authorization']
        assert core_graph_eligibility(records[0]['prepared'])['eligible']
    # A different revision cannot borrow an operator approval.
    binding={**item['binding'],'core_sha256':'0'*64}
    assert store.manual_for('core',binding) is None


def test_atlas_snapshot_is_one_way_and_filters_invalidated_sources(tmp_path):
    from code_engine.system_b.explorer.machine_results import read_results
    records,store,transport,call,admission,gates,dispatch=execute(tmp_path/'fixture')
    decision=copy.deepcopy(dispatch['decisions'][0])
    # Read-only rendering test; this fixture is not issued production authority.
    snapshot={'namespace':'system_a_machine_review','runtime_sha256':store.runtime_sha256,'formal_conflicts':[decision]}
    path=tmp_path/'research'/'CASE'/'machine_results'/'atlas_snapshot.json';atomic(path,snapshot)
    for name in ('source_frontier.json','revision_frontier.json'):
        atomic(path.parents[1]/'.machine_authority'/name,json.loads((store.root/name).read_text()))
    assert len(read_results(tmp_path/'research')['items'])==1
    Path(records[0]['source']['article_path']).write_text('{}')
    result=read_results(tmp_path/'research')
    assert not result['items'] and result['unavailable_snapshots']


def test_budgeted_machine_client_replays_raw_without_new_send_or_charge(tmp_path):
    from code_engine.research.machine_client import MachineClient
    from code_engine.research.machine_review import dual_review
    from code_engine.research.budget import ResearchBudget
    from tests.test_unified_research_cli import config
    cfg,value=config(tmp_path)
    value['models']['machine_scientific_review']=copy.deepcopy(value['models']['experimental_v3_core'])
    budget=ResearchBudget(tmp_path/'costs.sqlite',value,offline=True,case_id='CASE')
    transport=ReviewTransport()
    backend=ExistingStagesBackend(repository=Path.cwd(),catalog=object(),transport=transport,pricing=budget.models)
    authority=MachineAuthority(tmp_path/'authority',fixture=True)
    evidence=[{'review_evidence_id':'observation:S1','endpoint':'observation','text':'SYNTHETIC bounded evidence.'}]
    first=MachineClient(tmp_path/'first',backend,budget,cache_root=tmp_path/'cache')
    assert dual_review('core',{'revision':'SYNTHETIC'}, {},evidence,first,authority,'example')['status']=='APPROVED'
    sends=len(transport.sends);costs=budget.snapshot('CASE')['accounted_nusd']
    second=MachineClient(tmp_path/'second',backend,budget,cache_root=tmp_path/'cache')
    assert dual_review('core',{'revision':'SYNTHETIC'}, {},evidence,second,authority,'example')['status']=='APPROVED'
    assert len(transport.sends)==sends==2 and budget.snapshot('CASE')['accounted_nusd']==costs
    raw=next((tmp_path/'first').rglob('response.raw'));raw.write_text('{}')
    with pytest.raises(ValueError,match='raw_hash_drift'):
        dual_review('core',{'revision':'SYNTHETIC'}, {},evidence,second,authority,'example')
    assert len(transport.sends)==sends


def test_unresolved_native_identity_cannot_be_filled_by_review_or_root_flags(tmp_path):
    record=synthetic_record(tmp_path/'a',0,'decreased')
    envelope=json.loads(record['core'].read_text())
    envelope['ExperimentalObservationV3']['candidate_relation']['subject_mention']='culture medium'
    envelope['subject_canonical_id']='FORGED:subject';envelope['subject_normalization_status']='resolved'
    atomic(record['core'],envelope)
    record['prepared']=prepare_experimental_handoff(envelope,record['core'])
    materialize_native_context(record,tmp_path/'new_context')
    authority=MachineAuthority(tmp_path/'authority',fixture=True);transport=ReviewTransport()
    with authority.active():
        prepare_records([record],model_call(tmp_path/'raw',transport),tmp_path/'admission')
        gate=core_graph_eligibility(record['prepared'])
    assert not gate['eligible'] and gate['subject_effective_canonical_id'] is None


def test_unbound_core_component_is_pending_without_spending_on_review(tmp_path):
    record=synthetic_record(tmp_path/'a',0,'decreased')
    envelope=json.loads(record['core'].read_text());envelope['ExperimentalCore']['factors'][0]['raw_text']='FABRICATED FACTOR'
    atomic(record['core'],envelope)
    authority=MachineAuthority(tmp_path/'authority',fixture=True);transport=ReviewTransport()
    with authority.active():result=prepare_records([record],model_call(tmp_path/'raw',transport),tmp_path/'admission')
    assert result['pending_review'] and not transport.sends


def test_same_valid_direction_is_a_bounded_non_conflict_outcome(tmp_path):
    records=[synthetic_record(tmp_path/'a',0,'decreased'),synthetic_record(tmp_path/'b',1,'decreased')]
    store=MachineAuthority(tmp_path/'authority',fixture=True);transport=ReviewTransport();call=model_call(tmp_path/'raw',transport)
    with store.active():
        prepare_records(records,call,tmp_path/'admission')
        result=dispatch_machine({},comparison(records),records,call,tmp_path/'decisions')
    decision=result['decisions'][0]
    assert decision['status']=='NO_DIRECTIONAL_CONTRADICTION' and not decision['formal_conflict_confirmed']
    assert not any(p['kind']=='pair' for p in transport.sends)
    published=PublicationStore(tmp_path/'results',store).publish([decision])
    assert len(published['decisions'])==1 and not published['formal_conflicts']


def test_missing_context_factor_cannot_be_overruled_by_dual_pass(tmp_path):
    records=[synthetic_record(tmp_path/'a',0,'decreased'),synthetic_record(tmp_path/'b',1,'increased')]
    envelope=json.loads(records[0]['core'].read_text());envelope['ExperimentalObservationV3']['experiment']['genotype_raw']=None
    atomic(records[0]['core'],envelope)
    records[0]['prepared']=prepare_experimental_handoff(envelope,records[0]['core'])
    materialize_native_context(records[0],tmp_path/'updated_context')
    store=MachineAuthority(tmp_path/'authority',fixture=True);transport=ReviewTransport();call=model_call(tmp_path/'raw',transport)
    with store.active():
        prepare_records(records,call,tmp_path/'admission')
        result=dispatch_machine({},comparison(records),records,call,tmp_path/'decisions')
    assert not result['formal_conflict_authorized']
    assert 'required_factor_source_value_missing' in result['decisions'][0]['reason']
    assert not any(p['kind']=='pair' for p in transport.sends)


def test_dual_explicit_source_links_create_a_new_native_core_revision(tmp_path):
    from code_engine.extraction_assets.experimental_core.assembly import assemble_v3
    record=synthetic_record(tmp_path/'a',0,'decreased')
    original=json.loads(record['core'].read_text());formal=original['ExperimentalObservationV3']
    article=json.loads(Path(record['source']['article_path']).read_text())
    assembled=assemble_v3(formal,source_artifact=record['source']['article_path'],source_blocks={'SOFTWARE_BLOCK':article['sections'][0]['text']},separate_raw_values=True)
    path=tmp_path/'unlinked'/'core.json';atomic(path,assembled['envelope']);record['core']=path
    record['prepared']=prepare_experimental_handoff(assembled['envelope'],path)
    materialize_native_context(record,tmp_path/'unlinked_context')
    assert record['prepared']['experimental_core_handoff_audit']['linkage']['full_machine_reuse_linkage']!='complete'
    authority=MachineAuthority(tmp_path/'authority',fixture=True);transport=ReviewTransport('propose_links')
    with authority.active():
        reviewed=prepare_records([record],model_call(tmp_path/'raw',transport),tmp_path/'admission')
        gate=core_graph_eligibility(record['prepared'])
        from code_engine.orchestration.pilot_context_assets import materialize_authorized_context
        from code_engine.context_attribution.observation_semantics.projection import project_observation_semantic_views
        view=project_observation_semantic_views(observation_id=formal['observation_id'],
            normalized_claim_identity=digest({'core':record['prepared']['experimental_core']['revision']['identity'],'gate':gate}),
            subject=gate['subject_effective_canonical_id'],relation_family='regulation',endpoint=gate['object_effective_canonical_id'],
            direction='positive',measurement_level=gate['measurement_dimension'],compartments=[],observation_context=None)
        context=materialize_authorized_context(record,view,tmp_path/'context')
        assert context['status']=='AUTHORIZED_MACHINE_CONTEXT',context
    assert gate['eligible'] and gate['conflict_eligible'],reviewed
    assert record['core']!=path
    revised=json.loads(record['core'].read_text())
    assert revised['ExperimentalObservationV3']==formal
    assert revised['ExperimentalCore']['revision']['identity']!=assembled['envelope']['ExperimentalCore']['revision']['identity']
    assert json.loads(path.read_text())==assembled['envelope']


def test_structured_factor_value_is_not_stringified_as_comparator():
    from code_engine.extraction_assets.experimental_core.comparator_linkage import recover_comparator
    result={'identity':'r','comparison_factor_refs':[],'baseline_ref':None,'provenance':{},'evidence_anchor_ids':[]}
    edges,recovery=recover_comparator(result,[{'identity':'f','raw_text':None,'extracted_value':{'dose_raw':'10 nM'}}],
        {'identity':'semantics','comparison_required':True},['compared with dose_raw 10 nM'])
    assert not edges[0]['exact_text_evidence'] and recovery['recovery_status']=='unresolved'


def test_authenticated_native_projection_reaches_real_strict_core_without_flag_overrides(tmp_path):
    from code_engine.fulltext.evidence_projection import project_fulltext_run
    records,store,*_=execute(tmp_path/'fixture')
    row=json.loads(records[0]['core'].read_text());original=copy.deepcopy(row)
    row['machine_review_authorization']=records[0]['machine_review_authorization']
    artifacts=tmp_path/'input/artifacts';artifacts.mkdir(parents=True)
    (artifacts/'l35_fulltext_l1_claims.jsonl').write_text(json.dumps(row)+'\n')
    with store.active():summary=project_fulltext_run(artifacts.parent,tmp_path/'projection')
    assert summary['strict_core_observations_after']==1,summary
    assert json.loads(records[0]['core'].read_text())==original
    # Serialized flags alone still fail outside the authenticated A run.
    output=Path(summary['output_run'])/'artifacts/fulltext_projected_observations.jsonl'
    projected=json.loads(output.read_text())
    assert projected['formal_core_graph_eligible'] and not projected['human_gold']
    assert not core_graph_eligibility(projected)['eligible']


def test_automatic_assembly_inclusion_comparison_reviewed_revision_and_publication(tmp_path):
    from code_engine.extraction_assets.experimental_core.assembly import assemble_v3
    from code_engine.orchestration.pilot_assessment_generation import generate_inclusion,generate_comparison
    from code_engine.orchestration.pilot_inclusion import InclusionLedger
    from code_engine.orchestration.pilot_comparison import run_comparison
    records=[synthetic_record(tmp_path/'a',0,'decreased'),synthetic_record(tmp_path/'b',1,'increased')]
    for record in records:
        formal=json.loads(record['core'].read_text())['ExperimentalObservationV3']
        article=json.loads(Path(record['source']['article_path']).read_text())
        rebuilt=assemble_v3(formal,source_artifact=record['source']['article_path'],
            source_blocks={'SOFTWARE_BLOCK':article['sections'][0]['text']},separate_raw_values=True)
        record['core']=record['core'].with_name('assembled_core.json');atomic(record['core'],rebuilt['envelope'])
        record['prepared']=prepare_experimental_handoff(rebuilt['envelope'],record['core'])
        materialize_native_context(record,record['core'].parent/'assembled_context')
    request={'case_id':'SOFTWARE','question':'How does AKT1 knockout affect TP53?',
        'scientific_scope':{'entity':'TP53'},'assessment_generation':'native_source_assessment_generation_v1','max_pairs':1}
    authority=MachineAuthority(tmp_path/'authority',fixture=True);transport=ReviewTransport('propose_links')
    with authority.active():admitted=prepare_records(records,model_call(tmp_path/'raw',transport),tmp_path/'admission')
    ledger=InclusionLedger(request)
    for record in records:
        ledger.assessments.append(generate_inclusion(request,record))
        formal=json.loads(record['core'].read_text())['ExperimentalObservationV3']
        record['inclusion']=ledger.decide(record['source'],scope_level='observation',scope_identity=formal['observation_id'],observation=formal)
    candidate=generate_comparison(request,ledger.export(),records)
    cp=tmp_path/'comparison.json';atomic(cp,candidate)
    request['scientific_comparison_assessments']={'path':str(cp),'sha256':file_hash(cp)}
    compared=run_comparison(request,ledger.export(),records,bindings={'scope':'SYNTHETIC ENGINEERING'})
    with authority.active():
        dispatched=dispatch_machine(request,compared,records,model_call(tmp_path/'raw_pair',transport),tmp_path/'decision')
    assert all(r['status']=='AUTHORIZED_MACHINE_CORE_AND_CONTEXT_REVIEWED' for r in admitted['observations']),admitted
    assert dispatched['decisions'][0]['status']=='FORMAL_CONFLICT_CONFIRMED',dispatched
    assert len(PublicationStore(tmp_path/'results',authority).publish(dispatched['decisions'])['formal_conflicts'])==1
    # Extractor rationale and eligibility flags never enter either review lane.
    for request_payload in transport.sends:
        serialized=json.dumps(request_payload['candidate'])
        assert 'review_reasons' not in serialized and '"eligibility"' not in serialized


def test_new_core_revision_deactivates_old_results_even_before_new_decision(tmp_path):
    records,authority,transport,call,admission,gates,dispatch=execute(tmp_path/'fixture')
    publisher=PublicationStore(tmp_path/'results',authority)
    assert len(publisher.publish(dispatch['decisions'])['formal_conflicts'])==1
    record=records[0]
    revised=json.loads(record['core'].read_text())
    revised['ExperimentalCore']['results'][0]['qualitative_result']='Different revision requiring new source review'
    record={**record,'core':tmp_path/'new_revision/core.json'};atomic(record['core'],revised)
    # A new run observes the new upstream revision; old files remain unchanged.
    refreshed=MachineAuthority(authority.root,fixture=True);refreshed.register(record)
    assert not PublicationStore(tmp_path/'results',refreshed).publish([])['formal_conflicts']
    assert PublicationStore(tmp_path/'results',refreshed).publish([])['history_count']==1


@pytest.mark.parametrize('fault',['cancel_between_lanes','unknown_send'])
def test_machine_review_recovery_keeps_budget_and_never_retries_unknown(tmp_path,fault):
    from code_engine.research.machine_client import MachineClient
    from code_engine.research.machine_review import dual_review
    from code_engine.research.budget import ResearchBudget
    from code_engine.orchestration.pilot_budget import BudgetStop
    from tests.test_unified_research_cli import config
    _,value=config(tmp_path)
    value['models']['machine_scientific_review']=copy.deepcopy(value['models']['experimental_v3_core'])
    budget=ResearchBudget(tmp_path/'costs.sqlite',value,offline=True,case_id='CASE')
    transport=ReviewTransport()
    if fault=='unknown_send':
        def unknown(provider,body,*,raw_response_sink=None):
            transport.sends.append(body);raise TimeoutError('SYNTHETIC_UNKNOWN_SEND')
        transport.send=unknown
    backend=ExistingStagesBackend(repository=Path.cwd(),catalog=object(),transport=transport,pricing=budget.models)
    authority=MachineAuthority(tmp_path/'authority',fixture=True)
    evidence=[{'review_evidence_id':'observation:S1','endpoint':'observation','text':'SYNTHETIC bounded evidence.'}]
    client=MachineClient(tmp_path/'first',backend,budget,cache_root=tmp_path/'cache',
        continue_work=lambda:not transport.sends)
    with pytest.raises((BudgetStop,TimeoutError)):
        dual_review('core',{'revision':'SYNTHETIC'}, {},evidence,client,authority,'recovery')
    snapshot=budget.snapshot('CASE');assert len(snapshot['requests'])==1
    resumed=MachineClient(tmp_path/'second',backend,budget,cache_root=tmp_path/'cache')
    if fault=='unknown_send':
        with pytest.raises((BudgetStop,ValueError)):
            dual_review('core',{'revision':'SYNTHETIC'}, {},evidence,resumed,authority,'recovery')
        assert budget.snapshot('CASE')['unknown_nusd']>0 and len(transport.sends)==1
    else:
        assert dual_review('core',{'revision':'SYNTHETIC'}, {},evidence,resumed,authority,'recovery')['status']=='APPROVED'
        assert len(transport.sends)==len(budget.snapshot('CASE')['requests'])==2
        assert budget.snapshot('CASE')['accounted_nusd']>=snapshot['accounted_nusd']


def test_operator_resolution_cannot_replace_required_dual_machine_consensus(tmp_path):
    records,authority,transport,call,admission,gates,dispatch=execute(tmp_path)
    record=records[0];oid=json.loads(record['core'].read_text())['ExperimentalObservationV3']['observation_id']
    pin=authority.submit_manual('core',authority.bindings[oid],admission['observations'][0]['core_review']['reviews'][0],reviewer='SOFTWARE_OPERATOR')
    record['machine_review_authorization']=pin;record['prepared']['machine_review_authorization']=pin
    assert not authority.has_machine_consensus(pin)
    with authority.active():
        result=dispatch_machine({},comparison(records),records,call,tmp_path/'operator_decision')
    decision=result['decisions'][0]
    assert decision['status']=='PENDING_REVIEW' and not decision['formal_conflict_confirmed'],result
    assert 'automatic_publication_requires_dual_machine_reviews_for_core_context_and_pair' in decision['blockers']


def test_fresh_run_artifact_paths_do_not_duplicate_scientific_publication(tmp_path):
    records,authority,transport,call,admission,gates,dispatch=execute(tmp_path/'first')
    publisher=PublicationStore(tmp_path/'results',authority)
    assert publisher.publish(dispatch['decisions'])['history_count']==1
    records=[synthetic_record(tmp_path/'second/a',0,'decreased'),synthetic_record(tmp_path/'second/b',1,'increased')]
    continued=MachineAuthority(authority.root,fixture=True)
    repeated_call=model_call(tmp_path/'second/raw',transport)
    with continued.active():
        prepare_records(records,repeated_call,tmp_path/'second/admission')
        dispatch=dispatch_machine({},comparison(records),records,repeated_call,tmp_path/'second/decisions')
    result=PublicationStore(tmp_path/'results',continued).publish(dispatch['decisions'])
    assert len(result['formal_conflicts'])==1 and result['history_count']==1


def test_bounded_acceptance_report_and_resume_cannot_start_generic_research(tmp_path):
    from code_engine.research.runner import ResearchRunner
    from code_engine.research.storage import RunStore
    runner=ResearchRunner(tmp_path/'research','CASE')
    run=runner.store.create('SYNTHETIC bounded acceptance',{'max_downloads':2,'max_deep_papers':2,'max_pairs':1,
        'source_manifest_sha256':'SYNTHETIC_MANIFEST','execution_profile':'machine-reviewed-v1'})
    expected={'status':'BOUNDED_ACCEPTANCE_EXECUTED','sources':[]};artifact=run/'acceptance_report.json';atomic(artifact,expected)
    RunStore.event(run,'bounded_acceptance','COMPLETED',outputs=[artifact])
    assert runner.report(run)==expected
    with pytest.raises(ValueError,match='same_pinned_manifest'):runner.resume(run)
    assert len(list(runner.store.case.glob('runs/*')))==1
    atomic(artifact,{'status':'FORGED_PASS'})
    with pytest.raises(ValueError,match='report_hash_drift'):runner.report(run)


def test_reported_model_identity_must_match_between_review_lanes(tmp_path):
    records,authority,transport,call,admission,gates,dispatch=execute(tmp_path,'different_actual_model')
    assert all(r['status']=='PENDING_REVIEW' and r['reason']=='same_model_policy_required' for r in admission['observations'])
    assert not dispatch['formal_conflict_authorized']


def test_machine_backend_explicitly_rejects_legacy_annotation_and_work_reuse(tmp_path):
    for inputs in ({'annotations':{'PMC1':{}}},{'linkage_replays':{'PMC1':{}}}):
        with pytest.raises(ValueError,match='machine_mode_forbids_legacy'):
            ExistingStagesBackend(repository=Path.cwd(),catalog=object(),transport=ReviewTransport(),pricing={},
                machine_reviewed=True,**inputs)


def test_new_source_version_invalidates_publication_without_any_new_native_record(tmp_path):
    records,authority,transport,call,admission,gates,dispatch=execute(tmp_path/'fixture')
    publisher=PublicationStore(tmp_path/'results',authority)
    assert len(publisher.publish(dispatch['decisions'])['formal_conflicts'])==1
    source=copy.deepcopy(records[0]['source']);path=tmp_path/'new_source/article.json'
    article=json.loads(Path(source['article_path']).read_text());article['title']='NEW SOURCE VERSION WITHOUT RETAINED EXTRACTION'
    atomic(path,article);source['article_path']=str(path);source['binding']['source_sha256']=file_hash(path)
    authority.observe_source(source)
    assert not publisher.publish([])['formal_conflicts'] and publisher.publish([])['history_count']==1
