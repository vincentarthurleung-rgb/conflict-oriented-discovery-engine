"""Boundary tests for source-native extraction and append-only candidate integration."""
from copy import deepcopy
import json
import os
from pathlib import Path
import shutil
import sqlite3
from types import SimpleNamespace

import pytest
from code_engine.molecular_editing.model import ModelRunner
from code_engine.molecular_editing.source_trial import apply_patches, canonical_snapshot, integrate
from code_engine.molecular_editing.upstream import ChemIR, readonly


def test_model_packet_survives_json_roundtrip_and_image_change_invalidates(tmp_path):
    image=tmp_path/'page.png';image.write_bytes(b'original source image')
    class Client:
        calls=0
        def extract_json_result(self,messages,**kw):
            self.calls+=1
            assert messages[1]['content'][2]['type']=='image_url'
            assert messages[1]['content'][2]['image_url']['url'].startswith('data:image/png;base64,')
            kw['raw_response_sink'](b'{"packet":{"records":[]}}')
            return SimpleNamespace(payload={'packet':{'records':[]}},usage={'total_tokens':5},finish_reason='stop')
    client=Client();cfg={'model':'test-model','max_calls':1}
    task={'paper_key':'paper','item_key':'entry','z':{'z':2,'a':1},'source_sha256':'a'*64}
    runner=ModelRunner(tmp_path/'cache',cfg)
    args={'system':'bounded source-only','images':[{'path':str(image),'label':'p1'}],'client':client}
    assert runner.extract_packet(task,{},**args)=={'records':[]}
    reordered=json.loads(json.dumps(task,sort_keys=True))
    resumed=ModelRunner(tmp_path/'cache',cfg)
    assert resumed.extract_packet(reordered,{},**args)=={'records':[]}
    assert client.calls==1 and resumed.stats()['cache_hits_this_invocation']==1
    image.write_bytes(b'changed source image')
    with pytest.raises(ValueError,match='persistent_model_call_limit'):resumed.extract_packet(task,{},**args)
    assert client.calls==1


def test_corrections_reject_drift_and_never_modify_raw():
    records=[{'reaction_id':'r','outcome':{'yield':None}}]
    patch={'reaction_id':'r','pointer':'/outcome/yield','before':None,'after':0,
           'reason':'literal zero yield in source','source_refs':[{'page':2}]}
    assert apply_patches(records,[patch])[0]['outcome']['yield']==0
    assert records[0]['outcome']['yield'] is None
    with pytest.raises(ValueError,match='base drift'):apply_patches(records,[{**patch,'before':99}])
    with pytest.raises(ValueError,match='unattributed'):apply_patches(records,[{**patch,'source_refs':[]}])


@pytest.fixture
def real_cfg():
    path=os.getenv('CHEMIR_SOURCE_TRIAL_CONFIG')
    if not path:pytest.skip('real source trial config required')
    return json.loads(Path(path).read_text())


def test_real_source_index_and_candidates_keep_uncertainty(real_cfg):
    out=Path(real_cfg['output']);index=json.loads((out/'independent_source_index.json').read_text())
    assert index['database_read_for_inventory'] is False
    assert len(index['entries'])==120
    assert {e['compound_labels'][0] for e in index['entries'] if e['category']=='negative_scope'}=={'1u','1v','1w','1x'}
    rows=[json.loads(l) for l in (out/'all_candidates.jsonl').read_text().splitlines()]
    u=ChemIR(real_cfg['upstream']);assert len(rows)==7
    for r in rows:
        assert u.validate(r)==[]
        assert r['curation_status']=='draft'
        assert not any(r['extensions']['extraction']['task_masks'].values())
        assert r['mapping']['status']=='unavailable' and r['net_edits']==[]
    by={r['extensions']['source_extraction']['entry_key']:r for r in rows}
    assert by['control:TEMPO']['outcome']['measurements']==[]
    assert by['control:TEMPO']['outcome']['target_status']=='not_detected'
    clock=by['control:CLOCK'];m={x['measurement_id']:x for x in clock['outcome']['measurements']}
    assert m['m-5']['basis']=='NMR' and m['m-5p']['basis']=='unknown'
    opt=by['main:table1:2']
    assert opt['outcome']['measurements'][0]['quantity']['value']==0
    assert not any('dipea' in s['species_id'] for s in opt['species'])
    assert opt['extensions']['extraction']['conflicts']==[] # no cross-case invented conflict
    assert all(by[k]['extensions']['source_trial']['experimental_binding']=='unresolved_shared_variant' for k in ('prep:1o','prep:1p'))


def test_staging_preserves_canonical_history_review_states_and_rejects_updates(real_cfg,tmp_path):
    u=ChemIR(real_cfg['upstream']);cfg=deepcopy(real_cfg);out=tmp_path/'export';out.mkdir()
    for name in ('provider_scope.json','provider_controls.json','provider_precursors.json'):
        shutil.copy(Path(cfg['output'])/name,out/name)
    cfg['output']=str(out);cfg['database']=str(tmp_path/'original.sqlite3');cfg['output_database']=str(tmp_path/'review.sqlite3')
    # Use exact source-bound original records with real heterogeneous review states.
    bindings=json.loads(Path(cfg['bindings']).read_text());packet=json.loads(Path(cfg['model_tasks']).read_text())
    base_ids={bindings[c['source_entry_key']][0] for g in packet['groups'] for c in g['task']['cases']}
    with readonly(real_cfg['database']) as src:
        originals=[json.loads(src.execute('SELECT record_json FROM reactions WHERE paper_key=? AND reaction_id=?',(cfg['paper_key'],rid)).fetchone()[0]) for rid in base_ids]
    con=u.manage.connect(Path(cfg['database']),tmp_path)
    with con:
        for r in originals:u.manage.save_record(con,cfg['paper_key'],r,cfg['paper_key']+'/reaction_records/all_records.jsonl','test fixture import')
    before=canonical_snapshot(con);con.close()
    result=integrate(cfg)
    assert result['candidate_revisions_total']==7 and result['canonical_records_replaced']==0
    with readonly(cfg['database']) as src:assert canonical_snapshot(src)==before
    with sqlite3.connect(cfg['output_database']) as dst:
        assert canonical_snapshot(dst)==before
        for sql in ('UPDATE code_extraction_candidate_revisions SET authority=authority','DELETE FROM code_extraction_candidate_revisions'):
            with pytest.raises(sqlite3.IntegrityError,match='append-only'):dst.execute(sql)
    assert integrate(cfg)['inserted_candidate_revisions_this_run']==0
    # A target with different canonical review status must not be silently accepted.
    with sqlite3.connect(cfg['output_database']) as dst:
        changed_status='draft' if originals[0]['curation_status']!='draft' else 'reviewed'
        dst.execute("UPDATE reactions SET record_json=json_set(record_json,'$.curation_status',?) WHERE reaction_id=?",(changed_status,originals[0]['reaction_id']))
    with pytest.raises(ValueError,match='canonical data drift'):integrate(cfg)
