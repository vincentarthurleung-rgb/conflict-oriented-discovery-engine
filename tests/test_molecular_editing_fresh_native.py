"""New-paper source fields, chemical quarantine and scientific authority boundaries."""
from copy import deepcopy
from pathlib import Path
import json,os,sqlite3
import pytest
from code_engine.molecular_editing import fresh_native
from code_engine.molecular_editing.upstream import ChemIR

@pytest.fixture(scope='module')
def real_fresh():
    path=os.getenv('CHEMIR_FRESH_PROFILE')
    if not path:pytest.skip('bounded real-paper profile required')
    cfg=json.loads(Path(path).read_text());out=Path(cfg['output'])
    records=[json.loads(l) for l in (out/'source_native_before_database_match.jsonl').read_text().splitlines()]
    return cfg,out,records

def test_native_source_fields_and_authority_do_not_depend_on_old_database(real_fresh):
    cfg,out,records=real_fresh;u=ChemIR(cfg['upstream'])
    assert records
    for r in records:
        assert not u.validate(r)
        x=r['extensions']['fresh_source']
        assert x['source_only_fields'] and x['base_record_id'] is None and x['human_verified'] is False
        assert r['curation_status']=='draft' and not any(r['extensions']['extraction']['task_masks'].values())
        assert r['mapping']['status']=='unavailable' and r['net_edits']==[]
        for s in r['species']:
            if s.get('smiles'):assert s['claim']['kind']=='project_inferred'

def test_trace_conflicting_yield_and_assay_do_not_gain_invented_facts(real_fresh):
    cfg,out,records=real_fresh;by={r['extensions']['source_extraction']['entry_key']:r for r in records}
    trace=by['main:fig3:1']
    assert trace['outcome']['target_status']=='detected'
    assert trace['outcome']['measurements'][0]['quantity']['value'] is None
    assert not any('catalyst' in i['roles'] for i in trace['inputs'])
    assert not any(o['kind'] in ('quench','workup') for o in trace['operations'])
    bad=by['control:no_catalyst:60']
    assert bad['outcome']['target_status']=='detected' and bad['outcome']['measurements'][0]['quantity']['value'] is None
    assert bad['extensions']['extraction']['conflicts']
    for k in ('fig9_abno','fig9_azado','fig9_keto_champo'):
        f=by[k]['extensions']['fresh_source']['source_fact']
        assert f['isolated_yield_percent'] is not None and f['measurement_basis']=='NMR'

def test_invalid_or_unchecked_bulk_graphs_are_quarantined_and_source_spans_bounded(real_fresh):
    cfg,out,records=real_fresh
    graphs=json.loads((out/'shared_structure_index.json').read_text())
    assert graphs['4']['smiles'] is None and graphs['31']['smiles'] is None
    assert (out/'rejected_graph_proposals.jsonl').read_text().strip()
    from rdkit import Chem
    mol=Chem.MolFromSmiles(graphs['60']['smiles']);assert sum(a.GetSymbol()=='Cl' for a in mol.GetAtoms())==3
    for key in ('DCDMH','DBDMH','DIDMH'):
        m=Chem.MolFromSmiles(graphs[key]['smiles'])
        assert all(a.GetNeighbors()[0].GetSymbol()=='N' for a in m.GetAtoms() if a.GetSymbol() in ('Cl','Br','I'))
    # The source's para-tolyl substrate closes to6-methyl quinoline. A
    #7-methyl positional isomer has the same formula and parses equally well.
    for key in ('1','2','3'):
        m=Chem.MolFromSmiles(graphs[key]['smiles'])
        n=next(a for a in m.GetAtoms() if a.GetSymbol()=='N')
        fused=next(a for a in n.GetNeighbors() if a.GetIsAromatic())
        methyl_aryl=[a for a in m.GetAtoms() if a.GetIsAromatic() and any(x.GetSymbol()=='C' and not x.GetIsAromatic() and x.GetTotalNumHs()==3 for x in a.GetNeighbors())]
        paths=[Chem.GetShortestPath(m,fused.GetIdx(),a.GetIdx()) for a in methyl_aryl]
        aryl_paths=[p for p in paths if all(m.GetAtomWithIdx(i).GetIsAromatic() for i in p)]
        assert len(aryl_paths)==1 and len(aryl_paths[0])-1==3
    w=json.loads((out/'scope_source_windows.json').read_text())['entry_1_p8']
    assert w['char_end']-w['char_start']==len(w['text']) and 'The reaction of S1' not in w['text']
    assert len(w['text'])<150 # cross-page continuation cannot absorb neighboring entry2

def test_same_graphs_different_conditions_are_not_merged(real_fresh,tmp_path,monkeypatch):
    cfg,out,records=real_fresh;cfg=deepcopy(cfg);r=deepcopy(records[0]);old=deepcopy(r)
    old['reaction_id']='previous-experiment'
    old['extensions']['fresh_source']['paper_doi']='different-paper'
    old['extensions']['fresh_source']['source_event_key']='different-event'
    for op in old['operations']:
        if op['kind']=='hold':op['parameters'][1]['quantity']['value']=999
    db=tmp_path/'old.sqlite3'
    with sqlite3.connect(db) as c:
        c.execute('create table reactions(reaction_id text, record_json text, deleted int)')
        c.execute('insert into reactions values(?,?,0)',('previous-experiment',json.dumps(old).replace(cfg['doi'],'different-paper')))
    cfg['database']=str(db);cfg['output']=str(tmp_path)
    monkeypatch.setattr(fresh_native,'write_review_exports',lambda *a:None)
    result=fresh_native.match_and_export(cfg,[r])
    assert result['exported_candidates']==1
    m=json.loads((tmp_path/'database_matches.jsonl').read_text())
    assert m['classification']=='same_transformation_experimental_identity_unresolved'
    assert m['exact_source_record_ids']==[]

@pytest.mark.parametrize('promotion',['reviewed','human_verified','task_open'])
def test_revision_seed_never_overwrites_review_authority(real_fresh,tmp_path,promotion):
    cfg,out,records=real_fresh;cfg=deepcopy(cfg);r=deepcopy(records[0]);old=deepcopy(r)
    if promotion=='reviewed':old['curation_status']='reviewed'
    if promotion=='human_verified':old['extensions']['fresh_source']['human_verified']=True
    if promotion=='task_open':old['extensions']['extraction']['task_masks']['yield']=True
    u=ChemIR(cfg['upstream']);db=tmp_path/'seed.sqlite3'
    with sqlite3.connect(db) as c:
        c.execute('create table reactions(paper_key text,reaction_id text,record_json text,record_hash text)')
        c.execute('insert into reactions values(?,?,?,?)',(cfg['paper_key'],r['reaction_id'],json.dumps(old),u.manage.record_hash(old)))
    cfg.update(output=str(tmp_path),seed_review_database=str(db),output_database=str(tmp_path/'new.sqlite3'),allow_own_draft_revisions=True)
    (tmp_path/'chemir_candidates.jsonl').write_text(json.dumps(r)+'\n')
    with pytest.raises(ValueError,match='only explicitly authorized own unreviewed'):fresh_native.integrate(cfg)
    assert not (tmp_path/'new.sqlite3').exists()
