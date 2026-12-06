"""Scientific boundary regression tests for incremental production tracking."""
from copy import deepcopy
import json,sqlite3
from pathlib import Path
import pytest
from code_engine.molecular_editing.production import identity,run,track


def test_stable_gap_id_survives_array_reordering_and_dependency_changes():
    record={'operations':[{'operation_id':'hold','parameters':[{'name':'temperature'}]}]}
    gap={'paper_key':'a','reaction_id':'b','field':'/operations/0/parameters/0/quantity','gap_kind':'temperature','base_hash':'old'}
    first=identity(gap,record)
    record['operations'].insert(0,{'operation_id':'charge','parameters':[]});gap['field']='/operations/1/parameters/0/quantity';gap['base_hash']='new'
    assert identity(gap,record)==first
    gap['reaction_id']='different';assert identity(gap,record)!=first


def test_preflight_rejects_duplicate_pending_proposal_before_model_call(tmp_path):
    db=tmp_path/'review.db'
    with sqlite3.connect(db) as c:
        c.execute('create table code_extraction_latest_candidates(paper_key,base_reaction_id,candidate_id)');c.execute('insert into code_extraction_latest_candidates values(?,?,?)',('paper','base','old-pending'))
    profile=tmp_path/'profile.json';profile.write_text(json.dumps({'paper_key':'paper','cases':[{'base_id':'base','candidate_id':'new-duplicate'}]}))
    cfg={'output':str(tmp_path/'out'),'review_database':str(db),'profiles':[str(profile)]}
    with pytest.raises(ValueError,match='existing pending proposal'):run(cfg,dry_run=True)


def test_append_only_gap_history_and_search_hits_never_promote_review(tmp_path,monkeypatch):
    import code_engine.molecular_editing.production as p
    db=tmp_path/'db';record={'operations':[],'outcome':{'claim':{'evidence_ids':[]}},'evidence':[]}
    with sqlite3.connect(db) as c:
        c.execute('create table reactions(paper_key,reaction_id,record_hash,record_json,deleted)');c.execute('insert into reactions values(?,?,?,?,0)',('paper','r','hash',json.dumps(record)))
    gap={'paper_key':'paper','reaction_id':'r','base_hash':'hash','field':'/operations','gap_kind':'operation','source_refs':[{'sha256':'pdf'}],'existing_pending_candidate_ids':[]}
    inv=tmp_path/'gaps';inv.write_text(json.dumps(gap)+'\n');cfg={'database':str(db),'output':str(tmp_path/'out'),'gap_inventory':str(inv)}
    monkeypatch.setattr(p,'source_search',lambda *a:{'searched_sources':[],'leads':[{'quote':'following GP A'}],'binding_confirmed':False})
    s=track(cfg);assert s['states']=={'searched_binding_unresolved':1};assert s['reviewed_promotions']==0
    assert track(cfg)['gap_history_events']==1
    with sqlite3.connect(tmp_path/'out/gap_ledger.sqlite3') as c:
        with pytest.raises(sqlite3.IntegrityError,match='append-only'):c.execute('delete from gap_events')
    with sqlite3.connect(db) as c:c.execute('update reactions set record_hash=?',('drift',))
    s=track(cfg);assert s['states']=={'stale_base_requires_rebinding':1};assert s['gap_history_events']==2


def test_real_production_repairs_keep_source_overrides_and_review_boundary():
    import os
    root=os.getenv('CHEMIR_PRODUCTION_OUTPUT')
    if not root:pytest.skip('real production outputs required')
    from code_engine.molecular_editing.upstream import ChemIR
    root=Path(root);cfg=json.loads((root/'profile.json').read_text());native=ChemIR(cfg['upstream'])
    records=[json.loads(x) for name in ('orglett','ammonia','jacs') for x in (root/name/'chemir_candidates.jsonl').read_text().splitlines()]
    assert len(records)==7 and all(not native.validate(r) for r in records)
    by_id={r['reaction_id']:r for r in records};r=by_id['CODE-PROD-ORG23-28']
    assert next(p['quantity']['value'] for p in r['operations'][3]['parameters'] if p['name']=='duration')==17
    assert next(p['quantity']['value'] for p in r['operations'][3]['parameters'] if p['name']=='temperature') is None
    solvent=next(s for s in r['species'] if s['species_id']==r['inputs'][2]['species_id'])
    assert solvent['name']=='TFE' and solvent['smiles'] is None
    assert next(a['quantity']['value'] for a in r['inputs'][0]['amounts'] if a['kind']=='mass')==58.9
    for r in records:
        assert r['curation_status']=='draft' and not any(r['extensions']['extraction']['task_masks'].values())
        assert r['mapping']['status']=='unavailable'
        assert len({o['operation_id'] for o in r['operations']})==len(r['operations'])
    electro=by_id['CODE-PROD-NC22-2a'];assert electro['operations'][0]['kind']=='charge'
    stage=next(o for o in electro['operations'] if o['kind']=='electrolyze')
    assert next(p['quantity']['value'] for p in stage['parameters'] if p['name']=='cell_potential')==4
    assert next(p['quantity']['value'] for p in stage['parameters'] if p['name']=='duration') is None
