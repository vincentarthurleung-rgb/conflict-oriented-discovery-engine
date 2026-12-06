"""Incremental cache, source binding, budget and review boundaries; no live models."""
from copy import deepcopy
import json,os,shutil
from pathlib import Path
from types import SimpleNamespace
import pytest
from code_engine.molecular_editing.incremental_model import IncrementalModel
from code_engine.molecular_editing.incremental import build_nodes,export,patch_record


def cfg(tmp_path):
    env=tmp_path/'env';env.write_text('')
    return {'env_file':str(env),'paper_key':'test','node_cache':str(tmp_path/'cache'),'model':{'model':'fake','max_calls':1,'max_total_tokens':10000}}


def node():
    return {'id':'item','stage':'experimental_field_repair','request':{'text':'one exact bounded paragraph'},'schema':{'type':'object','required':['patches']},'schema_version':'v1','system':'Return packet JSON','prompt_version':'v1','contract_version':'v1','max_output_tokens':100,'source_provenance':[{'source_sha256':'a'*64,'window_sha256':'b'*64,'page':1}]}


class Client:
    calls=0
    def extract_json_result(self,*a,**kw):
        self.calls+=1;kw['raw_response_sink'](b'{"patches":[]}')
        return SimpleNamespace(payload={'patches':[]},usage={'total_tokens':10},finish_reason='stop')


def test_exact_window_cache_rebinds_provenance_and_stops_changed_input(tmp_path):
    c=cfg(tmp_path);n=node();client=Client();r=IncrementalModel(c)
    assert r.request(n,client=client)=={'patches':[]}
    # Same independently reselected page bytes in a changed container PDF are
    # reusable; the new full-file hash remains a separate provenance receipt.
    updated=deepcopy(n);updated['source_provenance'][0]['source_sha256']='c'*64
    assert IncrementalModel(c).request(updated,client=client)=={'patches':[]}
    assert client.calls==1
    changed=deepcopy(n);changed['request']['text']='changed paragraph'
    with pytest.raises(ValueError,match='budget_stop'):IncrementalModel(c).request(changed,client=client)
    assert client.calls==1 and (Path(c['node_cache'])/'budget_stop.json').exists()
    assert len(list(Path(c['node_cache']).glob('*.provenance.json')))==2


def test_uncertain_paid_dispatch_cannot_automatically_retry(tmp_path):
    c=cfg(tmp_path);c['model']['max_calls']=5
    class Timeout:
        calls=0
        def extract_json_result(self,*a,**kw):self.calls+=1;raise TimeoutError('uncertain')
    client=Timeout()
    with pytest.raises(TimeoutError):IncrementalModel(c).request(node(),client=client)
    with pytest.raises(Exception,match='unreconciled_prior_dispatch'):IncrementalModel(c).request(node(),client=client)
    assert client.calls==1


def test_patch_scope_and_attribution_fail_closed():
    record={'reaction_id':'r','species':[],'mapping':{'status':'unavailable'}}
    patch={'op':'replace','path':'/mapping/status','value':'complete','reason':'guess','evidence_ids':['e']}
    with pytest.raises(ValueError,match='outside'):patch_record(record,[patch],['/species'],{'e'})
    with pytest.raises(ValueError,match='unattributed'):patch_record(record,[{**patch,'path':'/species'}],['/species'],{'other'})
    assert record['mapping']['status']=='unavailable'


@pytest.fixture
def real():
    p=os.getenv('CHEMIR_INCREMENTAL_PROFILE')
    if not p:pytest.skip('set real incremental profile')
    return json.loads(Path(p).read_text())


def test_local_change_invalidates_only_its_model_node(real):
    nodes,_=build_nodes(real);runner=IncrementalModel(real)
    before={n['id']:runner.request(n,preview=True) for n in nodes}
    assert all(v['cache_hit'] for v in before.values())
    changed=deepcopy(nodes)
    target=next(n for n in changed if n['id']=='fields_2h')
    target['request']['source_windows'][0]['text']+=' selected source window changed'
    after={n['id']:runner.request(n,preview=True) for n in changed}
    assert [k for k in before if before[k]['key']!=after[k]['key']]==['fields_2h']
    assert runner.dispatched==0


def test_compilation_cache_dependency_scope_and_native_semantics(real,tmp_path):
    test=deepcopy(real);out=tmp_path/'out';out.mkdir();test['output']=str(out)
    for n in real['nodes']:shutil.copy(Path(real['output'])/(n['id']+'.json'),out/(n['id']+'.json'))
    assert export(test)['exported_candidates']==4
    assert export(test)['failed_tasks']==0
    progress=lambda:[json.loads(x) for x in (out/'compile_progress.jsonl').read_text().splitlines()]
    assert all(x['cache_hit'] for x in progress())
    p=out/'fields_2h.json';v=json.loads(p.read_text());v['unresolved']=['new local uncertainty'];p.write_text(json.dumps(v))
    export(test);assert [x['candidate'] for x in progress() if not x['cache_hit']]==['CODE-ORG23-2h']
    records={r['reaction_id']:r for r in map(json.loads,(out/'chemir_candidates.jsonl').read_text().splitlines())}
    h=records['CODE-ORG23-2h'];hold=next(o for o in h['operations'] if o['operation_id']=='hold_after_MSH')
    assert next(p['quantity']['value'] for p in hold['parameters'] if p['name']=='duration')==17
    assert next(p['quantity']['value'] for p in hold['parameters'] if p['name']=='temperature') is None
    assert hold['settings']['temperature_as_reported']=='rt'
    assert all(c.get('resolution')!='resolved' for c in h['extensions']['extraction']['conflicts'])
    assert len([m for m in h['outcome']['measurements'] if m['kind']=='yield'])==1
    assert len([m for m in h['outcome']['measurements'] if m['kind']=='other' and m['quantity']['value']==112])==1
    for r in records.values():
        assert r['curation_status']=='draft' and not any(r['extensions']['extraction']['task_masks'].values())
        assert r['mapping']['status']=='unavailable'
        assert next(s for s in r['species'] if s['species_id']=='species_3')['structure_id'] is None


def test_concurrent_nodes_cannot_overrun_persistent_call_budget(tmp_path):
    from concurrent.futures import ThreadPoolExecutor
    c=cfg(tmp_path);runners=[IncrementalModel(c),IncrementalModel(c)];client=Client()
    def go(i):
        n=node();n['id']='entry'+str(i)
        try:runners[i].request(n,client=client);return 'received'
        except ValueError as e:return str(e)
    with ThreadPoolExecutor(max_workers=2) as pool:results=list(pool.map(go,[0,1]))
    assert results.count('received')==1
    assert any('budget_stop' in x for x in results)
    assert client.calls==1


def test_catalog_does_not_inherit_reagent_preparation_and_reuses_only_hash_bound_proposals(tmp_path,monkeypatch):
    import sqlite3,hashlib
    from code_engine.molecular_editing import catalog
    source=tmp_path/'paper'/'supporting_information.pdf';source.parent.mkdir();source.write_bytes(b'local source fixture')
    h=hashlib.sha256(source.read_bytes()).hexdigest();db=tmp_path/'records.sqlite3'
    claim={'kind':'derived','availability':'pre_experiment','evidence_ids':['source'],'note':'Table reports rt; 25 is a normalized conventional value.'}
    q={'status':'known','value':25,'unit':'degC','relation':'eq','claim':claim}
    r={'species':[],'operations':[{'kind':'heat','claim':{'evidence_ids':['source']},'parameters':[{'name':'temperature','quantity':q}]}],
       'outcome':{'claim':{'evidence_ids':['source']}},'evidence':[{'evidence_id':'source','source':'supporting_information.pdf','locator':'PDF p1; Table1 entry1'},{'evidence_id':'reagent_structure','source':'supporting_information.pdf','locator':'PDF p2; reagent structure and synthesis'}]}
    fixed=deepcopy(r);fixed['operations'][0]['parameters'][0]['quantity']['status']='not_reported'
    with sqlite3.connect(db) as con:
        con.execute('create table reactions(paper_key,reaction_id,record_hash,record_json,deleted)');con.execute('insert into reactions values(?,?,?,?,0)',('paper','r','base',json.dumps(r)))
        con.execute('create table code_extraction_latest_candidates(paper_key,base_reaction_id,base_record_hash,candidate_id,record_json,source_manifest_json)')
        con.execute('insert into code_extraction_latest_candidates values(?,?,?,?,?,?)',('paper','r','base','candidate',json.dumps(fixed),json.dumps({'source_hashes':{'si':h}})))
    monkeypatch.setattr(catalog,'pdf_assets',lambda c:[{'paper_key':'paper','path':'paper/supporting_information.pdf','sha256':h}])
    monkeypatch.setattr(catalog,'parse_pdf',lambda *a:({'pages':[{'page':1,'text':'Table1 entry1 rt 0%'},{'page':2,'text':'Reagent was added to a flask during a separate synthesis.'}]},True))
    c={'database':str(db),'source_root':str(tmp_path),'output':str(tmp_path/'out'),'parse_cache':str(tmp_path/'parse'),'review_database':str(db)}
    result=catalog.census(c)
    assert result['field_gap_candidates']==1 # no false missing-operation inheritance from reagent page
    assert result['field_gaps_already_proposed_pending_review']==1
    with sqlite3.connect(db) as con:con.execute("update code_extraction_latest_candidates set base_record_hash='stale'")
    assert catalog.census(c)['field_gaps_already_proposed_pending_review']==0
