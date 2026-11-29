"""Offline production adapters with authentic exposed sources; no scientific authority.

SOFTWARE_FIXTURE qualification checks below exercise existing services only.
Their signals/normalization cannot be reused as scientific records.
"""
import copy
import json
import socket
from pathlib import Path
import pytest

from code_engine.orchestration.pilot_assessment_generation import (
    generate_inclusion,generate_comparison,native_evidence,accept_inclusion_proposal,accept_comparison_proposal)
from code_engine.orchestration.pilot_inclusion import InclusionLedger
from code_engine.orchestration.pilot_comparison import run_comparison,AXES
from code_engine.orchestration.pilot_formal_dispatch import dispatch_eligible, _l3,context_endpoint
from code_engine.fulltext.experimental_projection_handoff import prepare_experimental_handoff
from code_engine.discovery.ai_review_shadow import file_hash
from tests.pilot_offline_support import replay_manifest
from tests.pilot_inclusion_support import write

@pytest.fixture(autouse=True)
def zero_network(monkeypatch):
    def deny(*a,**kw): raise AssertionError('NETWORK_OR_PAID_MODEL_FORBIDDEN')
    for key in ('connect','connect_ex'):monkeypatch.setattr(socket.socket,key,deny)
    monkeypatch.setattr(socket,'getaddrinfo',deny)


def records(tmp_path):
    rows=[]
    for source in replay_manifest()['sources']:
        packet=json.loads(Path(source['packet']).read_text());p=packet['source']
        core=Path(source['core']); article=Path(p['article_path'])
        row={'packet':Path(source['packet']),'core':core,'record_key':source['pmcid'],
             'source':{'identity':{k:p.get(k) for k in ('pmid','pmcid','doi')},'article_path':str(article),
                       'binding':{'source_sha256':file_hash(article)}}}
        row['prepared']=prepare_experimental_handoff(json.loads(core.read_text()),core)
        rows.append(row)
    return rows


def evaluate(tmp_path,rows,scope=None):
    req={'case_id':'SOURCE-CHAIN','question':'How does oxygen exposure affect HIF-1α?',
         'scope':scope or {},'assessment_generation':'native_source_assessment_generation_v1','max_pairs':3}
    ledger=InclusionLedger(req)
    for r in rows:
        a=generate_inclusion(req,r);ledger.assessments.append(a)
        f=json.loads(r['core'].read_text())['ExperimentalObservationV3']
        r['inclusion']=ledger.decide(r['source'],scope_level='observation',scope_identity=f['observation_id'],observation=f)
    generated=generate_comparison(req,ledger.export(),rows)
    path=write(tmp_path/'comparison.json',generated)
    req['scientific_comparison_assessments']={'path':str(path),'sha256':file_hash(path)}
    comparison=run_comparison(req,ledger.export(),rows,bindings={'scope':'SOFTWARE_FIXTURE_OFFLINE_CHAIN'})
    return req,ledger,generated,comparison,dispatch_eligible(req,comparison,rows)


def test_authentic_two_source_auto_generation_to_real_formal_gate(tmp_path):
    rows=records(tmp_path)
    req,ledger,g,c,f=evaluate(tmp_path,rows,{'entity':'HIF-1α'})
    assert len(g['propositions'])==2 and len(g['pairs'])==1
    assert len(c['pairs'][0]['axes'])==8
    assert all(r['assessment_state']=='ASSESSED' for r in ledger.export()['rows'])
    assert all(r['inclusion']['decision']=='INCLUDED' for r in rows)
    assert g['propositions'][0]['facets']['entity']['value']=='HIF-1α'
    assert c['pairs'][0]['independent_publications'] is True
    assert not f['formal_conflict_authorized']
    # Authentic incomplete observations cannot be promoted to formal authority.
    assert f['stages']['L3']['diagnosis'] in ('BLOCKED_AUTHORIZATION','BLOCKED_SCIENTIFIC_QUALIFICATION','BLOCKED_MISSING_EVIDENCE')


@pytest.mark.parametrize('failure',['hash','coordinates','identity','text','block'])
def test_wrong_source_fails_closed(tmp_path,failure):
    r=records(tmp_path)[0];p=json.loads(r['packet'].read_text());c=json.loads(r['core'].read_text())
    if failure=='hash':r['source']['binding']['source_sha256']='0'*64
    elif failure=='identity':r['source']['identity']['pmcid']='PMC7749157'
    elif failure=='coordinates':p['evidence_spans'][0]['char_start']+=1
    elif failure=='block':p['evidence_spans'][0]['block_id']='wrong-source-block'
    else:p['evidence_spans'][0]['text']='fabricated'
    r['packet']=write(tmp_path/'packet.json',p)
    with pytest.raises((ValueError,KeyError,IndexError)):native_evidence(r)


def test_empty_unknown_scope_does_not_become_scientific_inclusion(tmp_path):
    _,ledger,_,c,f=evaluate(tmp_path,records(tmp_path))
    assert all(r['decision']=='UNCERTAIN' for r in ledger.export()['rows'])
    assert f['stages']['L3']['diagnosis']=='BLOCKED_MISSING_EVIDENCE'


def test_same_publication_missing_pair_and_endpoint_mismatch(tmp_path):
    rows=records(tmp_path);req,l,g,c,f=evaluate(tmp_path,rows,{'entity':'HIF-1α'})
    c['pairs'][0]['independent_publications']=False
    assert 'independent_publications_not_established' in dispatch_eligible(req,c,rows)['stages']['L3']['blockers']
    c['pairs'][0]['independent_publications']=True
    next(a for a in c['pairs'][0]['axes'] if a['dimension']=='endpoint')['decision']='INCOMPATIBLE'
    assert 'proposition_measurement_or_comparator_unqualified' in dispatch_eligible(req,c,rows)['stages']['L3']['blockers']
    assert dispatch_eligible(req,{'pairs':[]},rows)['stages']['L3']['diagnosis']=='NOT_EVALUABLE'


def test_legal_software_fixture_calls_real_alignment_signal_qualification_and_l4_gate(tmp_path):
    from code_engine.context_attribution.context_difference.entry_gate.service import authorize_entry
    from code_engine.context_attribution.conflict_candidate.qualification.service import build_authority_sidecar
    rows=records(tmp_path)
    # Explicit test contract, not a production admission override. No file or
    # model output is changed; these gates are SOFTWARE_FIXTURE normalization.
    ga={'subject_effective_canonical_id':'SOFTWARE_FIXTURE:subject','object_effective_canonical_id':'SOFTWARE_FIXTURE:endpoint',
        'relation_family':'SOFTWARE_FIXTURE:relation','sign':1,'measurement_dimension':'SOFTWARE_FIXTURE:measurement'}
    gb={**ga,'sign':-1}
    views,q,outputs=_l3(*rows,ga,gb)
    assert outputs['alignment']['alignment_status']=='aligned'
    assert outputs['signal']['signal_status']=='validated' and q.qualified_for_l4
    entry=authorize_entry(qualification=q,authority=build_authority_sidecar(q),endpoint_a=context_endpoint(rows[0],q,'a'),
        endpoint_b=context_endpoint(rows[1],q,'b'),policy_identity='SOFTWARE_FIXTURE:isolated_context_contract')
    assert entry.entry_status=='blocked_context_both_unavailable'
    # The same real native records are still rejected by production dispatch.
    *_,formal=evaluate(tmp_path,rows,{'entity':'HIF-1α'})
    assert formal['stages']['L3']['diagnosis']!='ELIGIBLE_AND_EXECUTED'


def test_model_empty_schema_and_unauthorized_pair_changes_rejected(tmp_path):
    r=records(tmp_path)[0];req={'case_id':'x','question':'question','scope':{}}
    candidate=generate_inclusion(req,r)
    for invalid in ({},None,{'dimension_assessments':[]}):
        with pytest.raises(ValueError):accept_inclusion_proposal(candidate,invalid)
    with pytest.raises(ValueError):accept_comparison_proposal({'pairs':[]},{'pairs':[{}]})
    from code_engine.orchestration.pilot_backend import ExistingStagesBackend
    backend=object.__new__(ExistingStagesBackend)
    for raw in ({}, {'choices':[{'finish_reason':'stop','message':{'content':' '}}]},
                {'choices':[{'finish_reason':'length','message':{'content':'{}'}}]},
                {'choices':[{'finish_reason':'stop','message':{'content':'not JSON'}}]}):
        with pytest.raises(ValueError):backend.derive_response('scientific_comparison_model',{},raw)


def test_real_pilot_orchestrates_two_sources_without_work_assessments(tmp_path):
    from tests.test_pilot_unlimited_integration import existing_backend
    from code_engine.research.adapters import DevelopmentSources
    from code_engine.research.budget import ResearchBudget
    from code_engine.orchestration.pilot_case import PilotCaseExecutor
    backend,cfg=existing_backend(tmp_path)
    cfg.update(case_id='TWO-SOURCE',max_dispatches=20,max_request_usd='2',max_attempts=1)
    budget=ResearchBudget(tmp_path/'ledger.sqlite',cfg,offline=True,case_id='TWO-SOURCE')
    # This is the same single-case Research scope used by the real CLI.
    request={'case_id':'TWO-SOURCE','question':'How does oxygen exposure affect HIF-1α?',
        'scope':{'review_scope':'DEVELOPMENT_RESEARCH_RUN'},'scientific_scope':{'entity':'HIF-1α'},
        'evidence_mode':'development_research_run','assessment_generation':'native_source_assessment_generation_v1',
        'max_pairs':3,'model_stages':{s:'batch' for s in ('builder_v4','quality_v2','experimental_v3_core')}}
    p=PilotCaseExecutor(tmp_path/'science',DevelopmentSources(),budget,backend).run(request)
    stages={s['stage']:s for s in p['run_manifest']['stages']}
    assert p['run_manifest']['stage_contract_version']=='case_stages_v6'
    assert stages['observation_applicability']['status']=='executed',p['reason']
    assert stages['scientific_comparison_generation']['status']=='executed',p['reason']
    assert stages['formal_qualification_dispatch']['status']=='executed',p['reason']
    d=tmp_path/'science/TWO-SOURCE'
    comparison=json.loads((d/'scientific_comparison.json').read_text())
    assert len(comparison['propositions'])==2 and len(comparison['pairs'])==1
    assert set(a['dimension'] for a in comparison['pairs'][0]['axes'])==set(AXES)
    assert all(r['assessment_state']=='ASSESSED' for r in json.loads((d/'observation_applicability.json').read_text())['rows'])
    formal=json.loads((d/'formal_qualification_dispatch.json').read_text())
    assert not formal['scientific_authorization']
    assert formal['stages']['L4']['diagnosis']!='ELIGIBLE_AND_EXECUTED'
    # Immutable completion reuses exact package, does not dispatch more fixtures.
    before=len(backend.transport.calls)
    assert PilotCaseExecutor(tmp_path/'science',DevelopmentSources(),budget,backend).run(request)==p
    assert len(backend.transport.calls)==before


def test_genuine_ar_and_fmnt_hydration_then_b3_b4_dispatch(tmp_path):
    """Two genuine historical HTTP outputs, actual current hydrator, no inference."""
    from code_engine.fulltext.fulltext_l1_draft_hydration_v3 import TrustedDraftContextV3,hydrate_draft_response_v3
    from code_engine.orchestration.pilot_backend import parse_draft_response
    from code_engine.orchestration.pilot_assessment_generation import native_evidence
    from tests.pilot_linkage_support import inputs
    _,arlineage,_,_,ar,payload=inputs(tmp_path/'ar_inputs')
    ar_material={'raw_provider_response':json.loads(Path(arlineage['response']['path']).read_text()),
        'hydration_context':arlineage['hydration_context'],'source_blocks':arlineage['source_blocks'],'window':arlineage['window']}
    base=Path('runs/20261108_code_owner_authorized_fmnt_genuine_v3_only_live_extraction')
    assert file_hash(base/'attempt/experimental_v3_core_http_body.bin')=='6c30681f5a4454c413839de0705163007ce2bb24efe5d3f40bc7d6ec3bb90ff8'
    fmnt=json.loads((base/'attempt/V3_derivation.json').read_text())['output']['records'][0]
    rows=[]
    for name,r,material in [('AR',ar,ar_material),('FMNT',fmnt,fmnt['v3_lineage_material'])]:
        raw=material['raw_provider_response']
        batch=hydrate_draft_response_v3(parse_draft_response(json.loads(raw['choices'][0]['message']['content'])),TrustedDraftContextV3(**material['hydration_context']))
        formal=json.loads(r['core_utf8'])['ExperimentalObservationV3']
        assert not batch.rejected
        assert next(f for f in batch.formal_response['experimental_observations'] if f['observation_id']==formal['observation_id'])==formal
        d=tmp_path/name;d.mkdir();core=write(d/'core.json',json.loads(r['core_utf8']));packet=write(d/'packet.json',json.loads(r['packet_utf8']))
        source=json.loads(r['packet_utf8'])['source']
        record={'core':core,'packet':packet,'record_key':name,'v3_lineage_material':material,
                'source':{'identity':{k:source.get(k) for k in ('pmid','pmcid','doi')},
                          'article_path':source['article_path'],'binding':{'source_sha256':source['article_sha256']}}}
        record['prepared']=prepare_experimental_handoff(json.loads(core.read_text()),core)
        assert native_evidence(record)[1]
        rows.append(record)
    _,l,g,c,f=evaluate(tmp_path,rows)
    assert len(l.export()['rows'])==2 and len(g['pairs'])==1
    assert c['pairs'][0]['qualification']=='INSUFFICIENT_EVIDENCE'
    assert f['stages']['L3']['diagnosis']=='BLOCKED_MISSING_EVIDENCE'


def test_dispatcher_eligible_test_contract_reaches_existing_l3_and_l4_entry(tmp_path,monkeypatch):
    """Isolated SOFTWARE_FIXTURE admission contract; never installed in CLI."""
    import code_engine.orchestration.pilot_formal_dispatch as formal
    rows=records(tmp_path);req,_,_,c,_=evaluate(tmp_path,rows,{'entity':'HIF-1α'})
    # This local test contract verifies control flow, not source equivalence.
    # No source, native observation, canonical registry or production gate changes.
    for axis in c['pairs'][0]['axes']:axis['decision']='MATCH'
    for prop in c['propositions']:prop['result']['comparator_orientation']='tested_vs_reference'
    index=[0]
    def fixture_admission(record):
        index[0]+=1
        return {'eligible':True,'conflict_eligible':True,'reasons':[],
                'subject_effective_canonical_id':'SOFTWARE_FIXTURE:subject',
                'object_effective_canonical_id':'SOFTWARE_FIXTURE:endpoint',
                'relation_family':'SOFTWARE_FIXTURE:relation','measurement_dimension':'SOFTWARE_FIXTURE:measurement',
                'sign':1 if index[0]%2 else -1,'test_authority':'SOFTWARE_FIXTURE_ONLY'}
    with monkeypatch.context() as m:
        m.setattr(formal,'core_graph_eligibility',fixture_admission)
        result=formal.dispatch_eligible(req,c,rows)
    assert result['stages']['L2_5']['diagnosis']=='ELIGIBLE_AND_EXECUTED'
    assert result['stages']['L3']['diagnosis']=='ELIGIBLE_AND_EXECUTED'
    q=result['pairs'][0]['L3']['artifacts']['qualification']
    assert q['qualified_for_l4']
    assert result['pairs'][0]['L4']['artifacts']['entry_authorization']['entry_status']=='blocked_context_both_unavailable'
    assert not result['scientific_authorization'] and not result['formal_conflict_authorized']
    # Actual production admission is restored and rejects these exact records.
    real=formal.dispatch_eligible(req,c,rows)
    assert real['stages']['L3']['diagnosis']=='BLOCKED_AUTHORIZATION'
    assert 'independent_scientific_review_unverified' in real['stages']['L3']['blockers']
    assert 'scientific_authorization_not_granted' in real['stages']['L3']['blockers']


def test_atlas_b3_b4_candidate_notes_preserve_binding_history_and_authority(tmp_path,monkeypatch):
    import argparse
    from code_engine.cli.research import init_review
    from code_engine.research.reporting import evidence_inventory
    from code_engine.system_b.persistence.database import create_atlas_engine,session_factory,session_scope
    from code_engine.system_b.persistence.services.research_review_service import deliver,RUBRIC
    from code_engine.system_b.explorer.explorer_server import create_app
    from code_engine.research.storage import canonical,digest
    from code_engine.system_b.persistence.models import GoldRecord,AnnotationEvent
    from sqlalchemy import select,func
    req,ledger,g,comparison,formal=evaluate(tmp_path,records(tmp_path),{'entity':'HIF-1α'})
    artifacts=[]
    for name,value in [('observation_applicability.json',{'rows':ledger.export()['rows']}),
                       ('scientific_comparison.json',comparison),('formal_qualification_dispatch.json',formal)]:
        text=canonical(value);artifacts.append({'path':'science/test/'+name,'sha256':__import__('hashlib').sha256(text.encode()).hexdigest(),'utf8':text})
    inv=evidence_inventory(artifacts)
    report={'scope':'DEVELOPMENT_RESEARCH_RUN','scientific_authorization':False,'case_id':'OFFLINE','run_id':'SOFTWARE_FIXTURE',
            'question':req['question'],'artifacts':artifacts,'evidence_inventory':inv}
    monkeypatch.setenv('CODE_TEST_REVIEW_PASSWORD','Software Fixture review 123456!')
    monkeypatch.delenv('ATLAS_DATABASE_URL',raising=False)
    result=init_review(argparse.Namespace(database_path=tmp_path/'atlas/atlas.db',owner_username='owner',display_name='SOFTWARE_FIXTURE',password_env='CODE_TEST_REVIEW_PASSWORD'))
    engine=create_atlas_engine(result['database_url']);factory=session_factory(engine)
    with session_scope(factory) as session: row=deliver(session,report,'owner')
    app=create_app(result['display_root'],require_auth=True,database_url=result['database_url'],secret_key='SOFTWARE_FIXTURE_REVIEW_SECRET',testing=True,require_database=True)
    client=app.test_client();client.get('/login')
    with client.session_transaction() as s: token=s['csrf_token']
    assert client.post('/login',data={'csrf_token':token,'username':'owner','password':'Software Fixture review 123456!'}).status_code==302
    token=client.get('/api/session').get_json()['csrf_token'];headers={'X-CSRF-Token':token}
    url='/api/research-runs/'+row['item_id'];detail=client.get(url).get_json()
    assert len(detail['report']['evidence_inventory']['comparison']['pairs'][0]['axes'])==8
    page=client.get(row['review_path']).get_data(as_text=True)
    assert 'B3' in page and 'B4' in page and 'candidate_notes' in page
    candidate=inv['observation_applicability']['rows'][0]
    note={'candidate_id':candidate['scope_identity'],'source_revision_sha256':candidate['source_content_sha256'],'note':'SOFTWARE_FIXTURE: request clarification; not scientific approval'}
    payload={'expected_revision':0,'final_label':'NOT_ASSESSABLE','scores':{k:'NOT_ASSESSABLE' for k in RUBRIC},'source_refs':[],'candidate_notes':[note]}
    bad=copy.deepcopy(payload);bad['candidate_notes'][0]['source_revision_sha256']='stale'
    assert client.post(url,json=bad,headers=headers).status_code==400
    saved=client.post(url,json=payload,headers=headers)
    assert saved.status_code==200,saved.get_data(as_text=True)
    fields=saved.get_json()['structured_fields']
    assert fields['candidate_notes']==[note] and not fields['scientific_authorization'] and not fields['human_gold']
    assert client.post(url,json=payload,headers=headers).status_code==409
    pair=inv['comparison']['pairs'][0];payload['expected_revision']=1
    payload['candidate_notes']=[{'candidate_id':pair['pair_id'],'source_revision_sha256':digest(pair),'note':'SOFTWARE_FIXTURE: comparator unresolved'}]
    assert client.post(url,json=payload,headers=headers).status_code==200
    with session_scope(factory) as session:
        assert session.scalar(select(func.count()).select_from(GoldRecord))==0
        assert session.scalar(select(func.count()).select_from(AnnotationEvent))==2
    engine.dispose();app.extensions['atlas_db_engine'].dispose()


@pytest.mark.parametrize('outcome',['valid','empty','unknown','budget'])
def test_optional_semantic_stages_use_existing_budget_raw_capture_and_stop(tmp_path,monkeypatch,outcome):
    from tests.test_pilot_unlimited_integration import existing_backend
    from code_engine.research.adapters import DevelopmentSources
    from code_engine.research.budget import ResearchBudget
    from code_engine.orchestration.pilot_case import PilotCaseExecutor
    from code_engine.orchestration.pilot_assessment_generation import recovered_facets
    backend,cfg=existing_backend(tmp_path)
    cid='SEMANTIC-'+outcome.upper()
    cfg.update(case_id=cid,max_dispatches=4 if outcome=='budget' else 10,max_request_usd='2',max_attempts=1)
    for stage in ('scientific_inclusion_model','scientific_comparison_model'):
        cfg['models'][stage]=copy.deepcopy(cfg['models']['batch']);backend.pricing[stage]=cfg['models'][stage]
    original=backend.transport.send;semantic_calls=[]
    def send(provider,body):
        system=body['messages'][0]['content']
        if 'propose observation applicability' in system:
            semantic_calls.append('B3')
            if outcome=='unknown': raise TimeoutError('SOFTWARE_FIXTURE_UNKNOWN_DISPATCH')
            if outcome=='empty': content=' '
            else:
                data=json.loads(body['messages'][1]['content']);fields=recovered_facets(data['observation'],data['source_evidence'])
                entity=fields['entity']
                proposal={'dimension_assessments':[{'dimension':'entity','question_value':'HIF-1α','source_value':entity['value'],
                    'assessment':'SUPPORTED','evidence_refs':entity['evidence_refs']}],
                    'source_fields':fields,'reason':'SOFTWARE_FIXTURE: source-bound candidate only','uncertainty':['SOFTWARE_FIXTURE: not scientific validation']}
                content=json.dumps(proposal)
        elif 'Assess all eight semantic axes' in system:
            semantic_calls.append('B4');data=json.loads(body['messages'][1]['content'])
            content=json.dumps({'pairs':data['pairs_to_assess']})
        else:return original(provider,body)
        return {'model':body['model'],'usage':{'prompt_tokens':100,'completion_tokens':50},'choices':[{'finish_reason':'stop','message':{'content':content}}]}
    backend.transport.send=send
    budget=ResearchBudget(tmp_path/'ledger.sqlite',cfg,offline=True,case_id=cid)
    req={'case_id':cid,'question':'How does oxygen affect HIF-1α?',
        'scope':{'review_scope':'DEVELOPMENT_RESEARCH_RUN'},'scientific_scope':{'entity':'HIF-1α'},
        'evidence_mode':'development_research_run','assessment_generation':'native_source_assessment_generation_v1','max_pairs':2,
        'model_stages':{**{s:'batch' for s in ('builder_v4','quality_v2','experimental_v3_core')},
                        'scientific_inclusion_model':'scientific_inclusion_model','scientific_comparison_model':'scientific_comparison_model'}}
    executor=PilotCaseExecutor(tmp_path/'science',DevelopmentSources(),budget,backend)
    package=executor.run(req);d=tmp_path/'science'/cid
    if outcome=='valid':
        assert semantic_calls==['B3','B3','B4'],package['reason']
        assert (d/'scientific_comparison_assessments.generated.json').is_file()
        assert package['run_manifest']['formal_dispatch_summary']['L4']['diagnosis']!='ELIGIBLE_AND_EXECUTED'
        assert len(budget.snapshot(cid)['requests'])==7
        assert list(d.glob('scientific_inclusion_model_*_model_receipt.json'))
    elif outcome=='budget':
        assert semantic_calls==[]
        assert package['terminal_state']=='BUDGET_STOP',package['reason']
    elif outcome=='unknown':
        assert semantic_calls==['B3'] and package['terminal_state']=='MODEL_FAILED'
        assert budget.snapshot(cid)['unknown_nusd']>0
    else:
        assert semantic_calls==['B3']
        assert package['terminal_state']=='INTEGRITY_FAILED'
        assert not (d/'scientific_comparison_assessments.generated.json').exists()
    before=list(semantic_calls)
    assert executor.run(req)==package
    assert semantic_calls==before
    assert not package['scientific_authorization']


def test_unrepresented_intake_constraints_never_inherit_inclusion(tmp_path):
    row=records(tmp_path)[0]
    req={'case_id':'SCOPE','question':'An ambiguous question','scope':{'entity':'HIF-1α'},
         'unresolved_scientific_scope':{'intervention':{'state':'UNKNOWN_OR_AMBIGUOUS','intake_values':['a','b']}}}
    ledger=InclusionLedger(req);ledger.assessments.append(generate_inclusion(req,row))
    formal=json.loads(row['core'].read_text())['ExperimentalObservationV3']
    result=ledger.decide(row['source'],scope_level='observation',scope_identity=formal['observation_id'],observation=formal)
    assert result['assessment_state']=='ASSESSED' and result['decision']=='UNCERTAIN'
    assert result['unresolved_question_scope']


def test_publication_aliases_do_not_create_independent_pairs():
    from code_engine.orchestration.pilot_comparison import publication_identity_distinct
    a={'pmcid':'PMC4024011','pmid':'24835245','doi':'10.1234/example'}
    b={'pmcid':'PMC7749157','pmid':'33339852','doi':'https://doi.org/10.1234/example'}
    assert publication_identity_distinct(a,b) is False
    assert publication_identity_distinct(a,{'pmid':'24835245','pmcid':'PMC1'}) is False
    assert publication_identity_distinct(a,{'pmcid':'PMC2'}) is None
