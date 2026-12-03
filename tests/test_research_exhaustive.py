"""Exhaustive contracts, durable coverage and real scientific replay boundaries."""
import copy
import json
import sqlite3
from pathlib import Path
import pytest

from code_engine.research.storage import DownloadLedger, RunStore, atomic, file_hash
from code_engine.research.work_queue import WorkQueue
from code_engine.research.exhaustive import pair_payloads
from tests.test_unified_research_cli import controls, config, artifact

@pytest.fixture(autouse=True)
def no_real_network(monkeypatch):
    import socket
    def deny(*a,**kw):raise AssertionError('NO_REAL_NETWORK_OR_PAID_MODELS')
    for name in ('connect','connect_ex'):monkeypatch.setattr(socket.socket,name,deny)
    for name in ('create_connection','getaddrinfo'):monkeypatch.setattr(socket,name,deny)


def exhaustive_controls(**kwargs):
    return controls(coverage_mode='exhaustive',max_downloads=None,max_deep_papers=None,max_pairs=None,batch_size=7,**kwargs)


@pytest.mark.parametrize('subject,cell',[('compound-X','Cell-Y'),('quercetin','HepG2')])
def test_exhaustive_plan_preserves_primary_scope_without_background_restrictions(subject,cell):
    from code_engine.search.discovery_planning import build_neutral_discovery_plan
    from code_engine.query.search_planner import LiteratureSearchPlan
    original={'subject':{'name':subject,'type':'compound'},'object':{'name':cell,'type':'cell_line'},
              'confidence':0.8}
    plan=LiteratureSearchPlan(intent_id='software',seed_triple=original,semantic_confidence=0.8)
    semantic={'research_intent':{'primary_entities':[subject,cell],
        'disease_or_condition':['cancer (in vitro model)'],'comparison_entities':['different doses'],
        'outcome_entities':['cell viability','IC50'],'context_terms':['72 hours','MTT']}}
    result,_,quality=build_neutral_discovery_plan(plan,query='natural question',semantic_intake=semantic,
        semantic_search_intent={'seed_triple':original},preserve_primary_scope=True)
    core=next(q.query_string for q in result.pubmed_queries if q.query_group=='entity_pair_core')
    assert subject in core and cell in core and ' AND ' in core
    assert all(term not in core for term in ('cancer','biology','72 hours','MTT','IC50','viability'))
    assert result.seed_triple['object']['name']==cell
    assert quality['coverage_plan_contract']=='primary-scope-v2'
    assert quality['discovery_query_balance_valid']


def test_exhaustive_cell_line_spelling_is_search_expansion_only():
    from code_engine.search.discovery_planning import build_neutral_discovery_plan
    from code_engine.query.search_planner import LiteratureSearchPlan
    seed={'subject':{'name':'compound-X'},'object':{'name':'HepG2','aliases':['Hep-G2'],'type':'cell_line'}}
    plan=LiteratureSearchPlan(intent_id='software',seed_triple=copy.deepcopy(seed),semantic_confidence=0.8)
    result,_,_=build_neutral_discovery_plan(plan,query='natural question',
        semantic_intake={'research_intent':{'primary_entities':['compound-X','HepG2']}},
        semantic_search_intent={'seed_triple':seed},preserve_primary_scope=True)
    assert '"Hep G2 Cells"[MeSH Terms]' in result.pubmed_queries[0].query_string
    assert result.seed_triple['object']['name']=='HepG2'
    assert not result.seed_triple['object']['canonical_id']


def test_unlimited_download_ledger_exceeds_499_preserves_old_contract(tmp_path):
    ledger=DownloadLedger(tmp_path/'new.sqlite',None)
    for i in range(505):
        key,cached=ledger.reserve({'pmid':str(i+1)});assert cached is None
        ledger.settle(key,artifact(tmp_path,i))
    assert ledger.snapshot()['success_count']==505
    ledger=DownloadLedger(tmp_path/'new.sqlite',None)
    assert ledger.reserve({'pmid':'501'})[1] is not None
    assert ledger.snapshot()['success_count']==505
    DownloadLedger(tmp_path/'old.sqlite',499)
    with pytest.raises(ValueError,match='increase'):DownloadLedger(tmp_path/'old.sqlite',None)


def test_case_contract_and_explicit_bounded_compatibility(tmp_path):
    store=RunStore(tmp_path,'CASE'); run=store.create('question',exhaustive_controls())
    assert json.loads((run/'request.json').read_text())['controls']['max_pairs'] is None
    with pytest.raises(ValueError,match='immutable'):store.create('question',controls())
    with pytest.raises(ValueError,match='forbids_selection'):RunStore(tmp_path,'BAD').create('question',exhaustive_controls()|{'max_pairs':100})
    old=RunStore(tmp_path,'OLD');old.create('question',controls())
    with pytest.raises(ValueError,match='immutable'):old.create('question',exhaustive_controls())


def test_durable_batches_over_20_failure_isolation_cancel_and_recovery(tmp_path):
    queue=WorkQueue(tmp_path/'queue.sqlite')
    for i in range(27):queue.put('paper',{'i':i})
    first=queue.claim('paper',7)
    for row in first[:3]:queue.settle('paper',row['identity'],'DONE')
    queue.settle('paper',first[3]['identity'],'FAILED',reason='isolated validation error')
    # Simulate cancellation/crash with remaining leases. No work is lost.
    queue=WorkQueue(queue.path);queue.recover()
    while batch:=queue.claim('paper',7):
        for row in batch:queue.settle('paper',row['identity'],'DONE')
    assert queue.snapshot()['paper']=={'DONE':26,'FAILED':1}
    assert not queue.claim('paper',7)
    for i in range(27):queue.put('paper',{'i':i})
    assert queue.snapshot()['paper']=={'DONE':26,'FAILED':1}


def test_global_pairs_exceed_100_and_cross_batch_boundaries(tmp_path):
    entries=[{'key':str(i),'source_identity':{'pmid':str(i+1),'pmcid':'PMC'+str(i+1),'doi':None},'batch':i//3,'qualification_key':['quercetin','regulation','HepG2','viability']} for i in range(18)]
    queue=WorkQueue(tmp_path/'pairs.sqlite')
    for pair in pair_payloads(entries):queue.put('pair',pair)
    assert queue.snapshot()['pair']['PENDING']==153
    assert any(json.loads(r['payload'])['left']['batch']!=json.loads(r['payload'])['right']['batch'] for r in queue.rows('pair'))
    completed=0
    while batch:=queue.claim('pair',11):
        for row in batch:queue.settle('pair',row['identity'],'DONE');completed+=1
    assert completed==153
    mixed=copy.deepcopy(entries);mixed[0]['qualification_key'][-1]='apoptosis'
    assert len(list(pair_payloads(mixed)))==136
    mixed[1]['qualification_key']=None
    assert len(list(pair_payloads(mixed)))==120


def test_uncertain_candidates_are_acquired_and_not_confused_with_pending(tmp_path):
    from code_engine.acquisition.pilot_corpus import PilotCorpus
    from code_engine.research.adapters import DevelopmentSources
    class Metadata:
        def search_page(self,q,*,cursor,page_size):
            end=min(cursor+page_size,505)
            return {'records':[{'pmid':str(i+1)} for i in range(cursor,end)],'total':505,'next_cursor':end if end<505 else None}
        def metadata(self,r):return {**r,'pmcid':'PMC'+r['pmid'],'doi':None}
    def acquire(meta):
        if meta['pmid']=='3':return {'status':'unavailable','reason':'No supported licensed full text'}
        return artifact(tmp_path,int(meta['pmid']))
    corpus=PilotCorpus(tmp_path/'corpus.sqlite',seen=DevelopmentSources(),client=Metadata(),
        relevance=lambda *_:{'eligible':None,'reason':'Insufficient metadata'},acquire=acquire,include_uncertain=True,min_interval=0)
    request={'case_id':'CASE','question':'question','queries':[{'query_id':'q'}],'inclusion_criteria':['review full text'],
             'exclusion_criteria':['source gates'],'paper_count_limit':None}
    corpus.discover(request);result=corpus.download('CASE')
    assert result['search_exhausted'] and not result['partial']
    assert len(list(corpus.selected('CASE')))==504
    assert sum(p['status']=='unavailable' for p in result['papers'])==1


def test_authenticated_cross_batch_record_replay_runs_real_core_and_l4(tmp_path):
    from tests.test_system_a_machine_pipeline import synthetic_record, ReviewTransport, model_call, comparison
    from code_engine.research.machine_authority import MachineAuthority
    from code_engine.research.machine_pipeline import prepare_records,dispatch_machine
    from code_engine.research.record_store import export_records,load_records
    from code_engine.research.machine_publication import PublicationStore
    authority=MachineAuthority(tmp_path/'authority',fixture=True);transport=ReviewTransport()
    call=model_call(tmp_path/'raw',transport); pins=[]
    with authority.active():
        for i,direction in enumerate(('decreased','increased')):
            record=synthetic_record(tmp_path/str(i),i,direction)
            record['prompt']=tmp_path/str(i)/'prompt.txt';record['prompt'].write_text('Synthetic prompt')
            admission=prepare_records([record],call,tmp_path/f'admit{i}')
            assert not admission['pending_review']
            pins.append(export_records([record],tmp_path/str(i)))
    previous_sends=len(transport.sends)
    # New process/authority context, two records from different batches.
    authority=MachineAuthority(tmp_path/'authority',fixture=True)
    records=[record for pin in pins for record in load_records(pin)]
    with authority.active():
        reviewed=prepare_records(records,call,tmp_path/'restored')
        assert not reviewed['pending_review'],reviewed
        assert len(transport.sends)==previous_sends
        decision=dispatch_machine({},comparison(records),records,call,tmp_path/'dispatch')
        assert decision['decisions'][0]['status']=='FORMAL_CONFLICT_CONFIRMED',decision
        publication=PublicationStore(tmp_path/'published',authority)
        assert len(publication.publish(decision['decisions'])['formal_conflicts'])==1
        assert publication.publish(decision['decisions'])['history_count']==1
        # Forged serialized approval cannot survive credential validation.
        records[0]['machine_review_authorization']['sha256']='0'*64
        broken=prepare_records(records[:1],call,tmp_path/'forged')
        assert broken['pending_review'] and len(transport.sends)==previous_sends+2


def test_unified_exhaustive_mode_uses_real_pipeline_and_resume(tmp_path,monkeypatch):
    from code_engine.research.runner import ResearchRunner
    from tests.test_system_a_unified_machine_run import MachineTransport
    from code_engine.research.machine_policy import POLICY_ID,POLICY_SHA256
    cfg,values=config(tmp_path)
    values['models']['machine_scientific_review']=copy.deepcopy(values['models']['experimental_v3_core'])
    values['scientific_policy']={'id':POLICY_ID,'sha256':POLICY_SHA256};atomic(cfg,values)
    transport=MachineTransport();monkeypatch.setattr('code_engine.research.runner.get_transport',lambda *a,**kw:transport)
    runner=ResearchRunner(tmp_path/'research','CASE')
    run=runner.store.create('androgen receptor affects skeletal muscle regeneration',exhaustive_controls(
        execution_profile='machine-reviewed-v1',execution_config=str(cfg),offline_recording=str(tmp_path/'recording.json')))
    result=runner.execute(run)
    assert 'exhaustive' in result and result['exhaustive'],result
    summary=result['exhaustive'];assert summary['counts']['download_success']==1,summary
    assert sum(summary['queue']['paper'].values())==1
    package_paths=list(Path(summary['work_directory']).glob('papers/*/package.json'))
    assert package_paths
    package=json.loads(package_paths[0].read_text())
    stages={s['stage']:s for s in package['run_manifest']['stages']}
    assert stages['experimental_v3_core']['status']=='executed',package['reason']
    assert package['run_manifest']['stage_contract_version']=='case_stages_v8'
    calls=len(transport.sends);cost=result['costs']['settled_nusd']
    _,resumed=runner.resume(run)
    assert len(transport.sends)==calls
    assert resumed['costs']['settled_nusd']==cost
    assert resumed['exhaustive']['work_directory']==summary['work_directory']


def test_pubmed_primary_ids_and_abstract_ignore_cited_references():
    from code_engine.acquisition.literature_search import parse_pubmed_xml,NCBILiteratureClient
    xml='''<PubmedArticleSet><PubmedArticle><MedlineCitation><PMID>123</PMID><Article><ArticleTitle>Primary title</ArticleTitle><Abstract><AbstractText>Primary abstract</AbstractText></Abstract><PublicationTypeList><PublicationType>Journal Article</PublicationType></PublicationTypeList></Article></MedlineCitation><PubmedData><ArticleIdList><ArticleId IdType="pmc">PMC123</ArticleId><ArticleId IdType="doi">10.1000/primary</ArticleId></ArticleIdList><ReferenceList><Reference><ArticleIdList><ArticleId IdType="pmc">PMC999</ArticleId><ArticleId IdType="doi">10.1000/cited</ArticleId><ArticleId IdType="pubmed">999</ArticleId></ArticleIdList><Abstract><AbstractText>Wrong abstract</AbstractText></Abstract></Reference></ReferenceList></PubmedData></PubmedArticle></PubmedArticleSet>'''
    result=parse_pubmed_xml(xml)
    assert (result['pmid'],result['pmcid'],result['doi'])==('123','PMC123','10.1000/primary')
    assert result['abstract']=='Primary abstract'
    class Client(NCBILiteratureClient):
        def fetch(self,*a):return xml
    assert Client().metadata({'pmid':'123'})['pmcid']=='PMC123'
    with pytest.raises(ValueError,match='primary_pmid'):Client().metadata({'pmid':'999'})


@pytest.mark.parametrize('fault_window',[False,True])
def test_21_papers_are_deep_processed_through_real_unified_stages(tmp_path,monkeypatch,fault_window):
    from tests.test_unified_research_cli import ExternalTransport
    from tests.test_prospective_acquisition_integration_offline import SyntheticTransport
    from code_engine.research.runner import ResearchRunner
    from code_engine.research.machine_policy import POLICY_ID,POLICY_SHA256
    import urllib.parse
    class ManySources(ExternalTransport):
        def __init__(self):self.sends=[];self.metadata_calls=0;self.http_calls=0;self.failed_window=False
        def send(self,provider,body):
            if fault_window and not self.failed_window and 'Source token: ' in body['messages'][-1]['content']:
                self.failed_window=True;self.sends.append(body)
                return {'model':body['model'],'usage':{'prompt_tokens':100,'completion_tokens':50},
                    'choices':[{'finish_reason':'stop','message':{'content':'{"candidates":"INVALID_SYNTHETIC_SCHEMA"}'}}]}
            return super().send(provider,body)
        def search_page(self,query,*,cursor,page_size):
            end=min(21,cursor+page_size)
            return {'records':[{'pmid':str(880000000+i)} for i in range(cursor,end)],'total':21,'next_cursor':end if end<21 else None}
        def metadata(self,record):
            self.metadata_calls+=1;pmid=record['pmid']
            return {'pmid':pmid,'pmcid':'PMC'+pmid,'doi':'10.9999/engineering-'+pmid,
                'title':'SYNTHETIC androgen receptor skeletal muscle regeneration engineering fixture',
                'publication_types':['Journal Article'],'correction_relationships':[]}
        def open(self,url,*,timeout):
            self.http_calls+=1;params=urllib.parse.parse_qs(urllib.parse.urlparse(url).query)
            if 'esearch' in url:
                import re
                identifier=re.search(r'\d+',params['term'][0])[0]
                raw=json.dumps({'esearchresult':{'count':'1','retstart':'0','retmax':'1','idlist':[identifier]}}).encode()
            else:
                identifier=params['id'][0].removeprefix('PMC')
                raw=f'''<article article-type="research-article" xmlns:xlink="http://www.w3.org/1999/xlink"><front><article-meta><article-id pub-id-type="pmc">PMC{identifier}</article-id><article-id pub-id-type="pmid">{identifier}</article-id><article-id pub-id-type="doi">10.9999/engineering-{identifier}</article-id><title-group><article-title>Hidden acquisition title for provenance checks</article-title></title-group><permissions><license xlink:href="https://creativecommons.org/licenses/by/4.0/"/></permissions></article-meta></front><body><sec><title>Methods</title><p>Androgen receptor was studied in skeletal muscle regeneration using a synthetic engineering fixture for pipeline testing.</p></sec><sec><title>Results</title><p>The synthetic source reports an engineering result for validating complete processing of source windows without scientific authorization.</p></sec></body></article>'''.encode()
            return SyntheticTransport([raw]).open(url,timeout=timeout)
    cfg,values=config(tmp_path)
    values['models']['machine_scientific_review']=copy.deepcopy(values['models']['experimental_v3_core'])
    values['scientific_policy']={'id':POLICY_ID,'sha256':POLICY_SHA256};atomic(cfg,values)
    transport=ManySources();monkeypatch.setattr('code_engine.research.runner.get_transport',lambda *a,**kw:transport)
    runner=ResearchRunner(tmp_path/'research','CASE')
    run=runner.store.create('androgen receptor affects skeletal muscle regeneration',exhaustive_controls(
        execution_profile='machine-reviewed-v1',execution_config=str(cfg),offline_recording=str(tmp_path/'recording.json')))
    report=runner.execute(run);summary=report['exhaustive']
    assert summary is not None,report['stages']
    assert summary['counts']['download_success']==21,summary
    assert summary['counts']['processing_completed']==(20 if fault_window else 21),summary
    assert summary['counts']['processing_failed']==(1 if fault_window else 0),summary
    assert summary['counts']['processing_pending']==0 and summary['counts']['experimental_records']==0
    assert summary['search_exhausted']
    assert summary['queue']['window_stage']['DONE']>60
    if fault_window:
        assert summary['queue']['window_stage']['FAILED']==1
        assert summary['queue']['window_stage']['PENDING']==2
    assert transport.http_calls==42 and transport.metadata_calls==21
    calls=len(transport.sends);charged=report['costs']['settled_nusd']
    _,second=runner.resume(run)
    assert len(transport.sends)==calls and second['costs']['settled_nusd']==charged


def test_real_pilot_cross_batch_replay_reaches_publication(tmp_path):
    from tests.test_system_a_machine_pipeline import synthetic_record,ReviewTransport,model_call
    from code_engine.research.machine_authority import MachineAuthority
    from code_engine.research.machine_pipeline import prepare_records
    from code_engine.research.record_store import export_records
    from code_engine.research.machine_policy import POLICY_ID,POLICY_SHA256
    from code_engine.research.budget import ResearchBudget
    from code_engine.research.adapters import DevelopmentSources
    from code_engine.orchestration.pilot_backend import ExistingStagesBackend
    from code_engine.orchestration.pilot_case import PilotCaseExecutor
    cfg,values=config(tmp_path,cid='SOFTWARE')
    values['models']['machine_scientific_review']=copy.deepcopy(values['models']['experimental_v3_core'])
    values['scientific_policy']={'id':POLICY_ID,'sha256':POLICY_SHA256}
    budget=ResearchBudget(tmp_path/'costs.sqlite',values,offline=True,case_id='SOFTWARE')
    records=[synthetic_record(tmp_path/'a',0,'decreased'),synthetic_record(tmp_path/'b',1,'increased')]
    for record in records:
        record['prompt']=record['core'].parent/'prompt.txt';record['prompt'].write_text('Synthetic review prompt')
    authority=MachineAuthority(tmp_path/'authority',fixture=True);transport=ReviewTransport()
    with authority.active():prepare_records(records,model_call(tmp_path/'raw',transport),tmp_path/'admission')
    pin=export_records(records,tmp_path)
    class Sources:
        fingerprint='SYNTHETIC_SOURCE_BINDINGS';continue_work=staticmethod(lambda:True)
        def select_sources(self,request):return [r['source'] for r in records]
        def coverage(self,cid):return {'partial':False,'papers':[]}
    backend=ExistingStagesBackend(repository=Path.cwd(),catalog=Sources(),transport=transport,
        pricing={k:v for k,v in values['models'].items() if k!='planner'},machine_reviewed=True)
    request={'case_id':'SOFTWARE','question':'How does AKT1 knockout affect TP53?',
        'scope':{'review_scope':'DEVELOPMENT_RESEARCH_RUN'},'evidence_mode':'development_research_run',
        'execution_profile':'machine-reviewed-v1','assessment_generation':'native_source_assessment_generation_v1',
        'exhaustive_phase':'pairs','retained_record_manifest':pin,
        'comparison_pair_keys':[['SOFTWARE_OBSERVATION_0','SOFTWARE_OBSERVATION_1']],
        'scientific_scope':{'entity':'TP53'},'max_pairs':None,'preserve_extraction_assets':True,
        'model_stages':{k:k for k in values['models'] if k!='planner'}}
    with authority.active():package=PilotCaseExecutor(tmp_path/'science',DevelopmentSources(),budget,backend).run(request)
    assert package['terminal_state']=='MACHINE_FORMAL_CONFLICT_PUBLISHED',package['reason']
    assert len(package['run_manifest']['machine_publication_summary']['formal_conflicts'])==1
    for stage in package['run_manifest']['stages']:
        if stage['stage'] in ('builder_v4','quality_v2'):assert stage['status']=='skipped'
    assert len(budget.snapshot()['requests'])==2  # pair's two isolated reviews only


def test_new_exhaustive_unknown_planner_send_blocks_all_resume_sends(tmp_path,monkeypatch):
    from code_engine.research.runner import ResearchRunner
    from code_engine.research.machine_policy import POLICY_ID,POLICY_SHA256
    cfg,values=config(tmp_path)
    values['models']['machine_scientific_review']=copy.deepcopy(values['models']['experimental_v3_core'])
    values['scientific_policy']={'id':POLICY_ID,'sha256':POLICY_SHA256};atomic(cfg,values)
    class Unknown:
        fixture=True
        sends=0
        def send(self,*a,**kw):self.sends+=1;raise TimeoutError('EXPLICIT_UNKNOWN_SEND')
    transport=Unknown();monkeypatch.setattr('code_engine.research.runner.get_transport',lambda *a,**kw:transport)
    runner=ResearchRunner(tmp_path/'research','CASE')
    run=runner.store.create('question',exhaustive_controls(execution_profile='machine-reviewed-v1',execution_config=str(cfg),offline_recording=str(tmp_path/'fixture')))
    first=runner.execute(run);_,second=runner.resume(run)
    assert transport.sends==1
    assert first['costs']['unknown_nusd']==second['costs']['unknown_nusd']>0
    assert not second['scientific_authorization']


@pytest.mark.parametrize('second_valid',[True,False])
def test_planner_known_malformed_response_bounded_retry_and_cached_resume(tmp_path,second_valid):
    from code_engine.research.budget import PlannerClient,ResearchBudget
    _,values=config(tmp_path);values['max_attempts']=2
    budget=ResearchBudget(tmp_path/'costs.sqlite',values,offline=True,case_id='CASE')
    class Provider:
        calls=0
        def send(self,provider,body):
            self.calls+=1
            content='{"ok":true}' if second_valid and self.calls==2 else '{"ok":true'
            return {'model':body['model'],'choices':[{'message':{'content':content}}],
                    'usage':{'prompt_tokens':100,'completion_tokens':10}}
    transport=Provider();client=PlannerClient(budget,transport,tmp_path/'cache',lambda:True)
    for _ in range(2):
        if second_valid:assert client.extract_json('same prompt')=={'ok':True}
        else:
            with pytest.raises(json.JSONDecodeError):client.extract_json('same prompt')
    rows=budget.snapshot()['requests']
    assert transport.calls==2 and len(rows)==2
    assert sorted(r['attempt'] for r in rows)==[1,2]
    assert len({r['logical_id'] for r in rows})==1
    assert all(r['state']=='SETTLED' for r in rows)
    assert len(list((tmp_path/'cache').glob('*.intent.json')))==2


def test_planner_malformed_then_unknown_never_redispatches(tmp_path):
    from code_engine.research.budget import PlannerClient,ResearchBudget
    from code_engine.orchestration.pilot_budget import BudgetStop
    _,values=config(tmp_path);values['max_attempts']=2
    budget=ResearchBudget(tmp_path/'costs.sqlite',values,offline=True,case_id='CASE')
    class Provider:
        calls=0
        def send(self,provider,body):
            self.calls+=1
            if self.calls==2:raise TimeoutError('unknown second send')
            return {'model':body['model'],'choices':[{'message':{'content':'{'}}],
                    'usage':{'prompt_tokens':100,'completion_tokens':10}}
    transport=Provider();client=PlannerClient(budget,transport,tmp_path/'cache',lambda:True)
    with pytest.raises(TimeoutError):client.extract_json('same prompt')
    with pytest.raises(BudgetStop):client.extract_json('same prompt')
    assert transport.calls==2 and budget.snapshot()['unknown_nusd']>0


def test_more_than_100_native_candidates_use_actual_admission_and_b4(tmp_path):
    from tests.test_system_a_machine_pipeline import synthetic_record,ReviewTransport,model_call
    from code_engine.research.machine_authority import MachineAuthority
    from code_engine.research.machine_pipeline import prepare_records
    from code_engine.orchestration.pilot_assessment_generation import generate_inclusion,generate_comparison
    from code_engine.orchestration.pilot_inclusion import InclusionLedger
    from code_engine.orchestration.pilot_comparison import run_comparison
    records=[synthetic_record(tmp_path/str(i),i,'increased' if i%2 else 'decreased') for i in range(16)]
    authority=MachineAuthority(tmp_path/'authority',fixture=True);transport=ReviewTransport()
    request={'case_id':'SOFTWARE','question':'How does AKT1 knockout affect TP53?',
        'scientific_scope':{'entity':'TP53'},'assessment_generation':'native_source_assessment_generation_v1','max_pairs':None}
    with authority.active():admitted=prepare_records(records,model_call(tmp_path/'raw',transport),tmp_path/'admission')
    assert all(r['status']=='AUTHORIZED_MACHINE_CORE_AND_CONTEXT_REVIEWED' for r in admitted['observations'])
    ledger=InclusionLedger(request)
    for record in records:
        ledger.assessments.append(generate_inclusion(request,record))
        formal=json.loads(record['core'].read_text())['ExperimentalObservationV3']
        record['inclusion']=ledger.decide(record['source'],scope_level='observation',scope_identity=formal['observation_id'],observation=formal)
    candidate=generate_comparison(request,ledger.export(),records)
    assert len(candidate['pairs'])==120
    path=tmp_path/'candidate.json';atomic(path,candidate)
    request['scientific_comparison_assessments']={'path':str(path),'sha256':file_hash(path)}
    compared=run_comparison(request,ledger.export(),records,bindings={'scope':'SYNTHETIC ENGINEERING'})
    assert len(compared['pairs'])==120
    # A batch may choose an explicit slice only from the persisted global queue;
    # candidate generation itself still has no first-100 truncation.
    request['comparison_pair_keys']=[[p['left'],p['right']] for p in candidate['pairs'][101:]]
    assert len(generate_comparison(request,ledger.export(),records)['pairs'])==19


def test_provider_preflight_is_unpaid_and_blocks_price_or_credential_drift(tmp_path,monkeypatch):
    from code_engine.research.provider_preflight import check
    _,cfg=config(tmp_path)
    rows=[['MODEL','deepseek-flash','other'],['MODEL VERSION','TEST-FLASH','OTHER'],
        ['1M INPUT TOKENS(CACHE MISS)','OFF-PEAK','$0.15'],['PEAK','$0.3'],
        ['1M OUTPUT TOKENS','OFF-PEAK','$0.6'],['PEAK','$1.2']]
    html=('<table>'+''.join('<tr>'+''.join('<td>'+v+'</td>' for v in row)+'</tr>' for row in rows)+'</table>').encode()
    calls=[]
    def fetch(url,headers):
        calls.append(url)
        return json.dumps({'data':[{'id':'deepseek-flash','context_window':1000000,'max_output_tokens':100000}]}).encode() if url.endswith('/models') else html
    monkeypatch.setenv('DEEPSEEK_API_KEY','EXPLICIT_TEST_CREDENTIAL')
    result=check(cfg,tmp_path,fetch=fetch)
    assert result['model_sends']==0 and result['credential_validated']
    assert 'EXPLICIT_TEST_CREDENTIAL' not in (tmp_path/'provider_preflight.json').read_text()
    cfg['models']['planner']['input_usd_per_million']='0.1'
    with pytest.raises(ValueError,match='price_exceeds'):check(cfg,tmp_path,fetch=fetch)
    monkeypatch.delenv('DEEPSEEK_API_KEY')
    before=len(calls)
    with pytest.raises(ValueError,match='BEFORE_ANY_RESERVATION'):check(cfg,tmp_path,fetch=fetch)
    assert len(calls)==before


def test_pair_bulk_enqueue_recovers_without_losing_or_duplicating_candidates(tmp_path):
    queue=WorkQueue(tmp_path/'queue.sqlite')
    rows=[{'pair':i} for i in range(1205)]
    queue.put_many('pair',rows[:1000])
    # Simulate cancellation between bounded insert batches.
    queue=WorkQueue(queue.path);queue.recover();queue.put_many('pair',rows)
    assert queue.snapshot()['pair']=={'PENDING':1205}
    assert len(queue.claim('pair',1001))==1001


def test_budget_task_binding_blocks_wrong_natural_language_before_any_send(tmp_path,monkeypatch):
    from code_engine.research.runner import ResearchRunner
    from code_engine.research.storage import digest
    cfg,values=config(tmp_path)
    values['task_binding']={'query_sha256':digest('approved question'),'coverage_mode':'exhaustive','execution_profile':'machine-reviewed-v1'}
    atomic(cfg,values)
    runner=ResearchRunner(tmp_path/'research','CASE')
    run=runner.store.create('another question',exhaustive_controls(execution_profile='machine-reviewed-v1',execution_config=str(cfg),offline_recording=str(tmp_path/'fixture')))
    report=runner.execute(run)
    assert not report['costs']['requests']
    assert report['stages']['authorization']['reason']=='approved_task_query_or_execution_contract_mismatch'
