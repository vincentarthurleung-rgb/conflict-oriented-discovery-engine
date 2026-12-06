"""Exact current-source masking; original evidence and authority stay immutable."""
import copy
import hashlib
import json
from pathlib import Path
import socket

import pytest

from code_engine.research.blind_source_projection import (
    OWN_IDENTITY_VERSION, mask_own_identity_text, project_own_identity_source,
    verify_projection, resolve_original_span, trace_original_span,
)
from code_engine.fulltext.source_windows import plan_windows, construction_window
from tests.test_acquisition_recovery_targeted import actual_config


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    def deny(*args, **kwargs):raise AssertionError('LOCAL_PROJECTION_MUST_NOT_SEND')
    for name in ('connect','connect_ex'):monkeypatch.setattr(socket.socket,name,deny)
    for name in ('getaddrinfo','create_connection'):monkeypatch.setattr(socket,name,deny)


def sha(value):
    return hashlib.sha256(value.encode() if isinstance(value,str) else value).hexdigest()


def selected_source():
    cfg, token, pilot = actual_config('26839752')
    root = pilot.parent / 'derived/26839752'
    article = root / 'article_text.json'
    envelope = root / 'construction_envelope.json'
    identity = {key:cfg.expected_identity[key] for key in ('pmid','pmcid','doi')}
    handoff = {'path':str(pilot/'journal/handoff.json'),'sha256':cfg.handoff_sha256}
    spec = {'identity':identity,'article_path':str(article),'handoff':handoff,
            'binding':{'article_path':str(article),'source_sha256':sha(article.read_bytes()),
                       'verified_identity':identity,'verification_basis':'NCBI_JATS_identity_binding',
                       'handoff':handoff,'construction_envelope':{
                           'path':str(envelope),'sha256':sha(envelope.read_bytes())}}}
    return cfg, token, pilot, spec


def test_exact_source_doi_and_glued_figure_context_only():
    identity={'doi':'10.7717/peerj.1628','pmid':'26839752','pmcid':'PMC4734433'}
    text=('10.7717/peerj.1628/fig-2Figure 2; 10.7717/peerj.1628. '
          'Other 10.1234/another and PMC9999999; 10.7717/peerj.16280 '
          '10.7717/peerj.1628-extra 10.7717/peerj.1628/other. '
          'Own PMC4734433 26839752.')
    masked, regions=mask_own_identity_text(text,identity)
    assert len(masked)==len(text) and len(regions)==4
    assert '10.7717/peerj.1628/fig' not in masked
    for preserved in ('10.1234/another','PMC9999999','10.7717/peerj.16280',
                      '10.7717/peerj.1628-extra','10.7717/peerj.1628/other'):
        assert preserved in masked
    assert '/fig-2Figure' in masked


def test_real_available_source_projection_preserves_original_and_all_windows(tmp_path):
    cfg, token, pilot, spec=selected_source()
    from code_engine.construction import handoff_adapter as adapter
    before=adapter.root_hash(pilot,cfg.pilot_marker)
    input_copy=copy.deepcopy(spec)
    original_bytes=Path(spec['article_path']).read_bytes()
    projected=project_own_identity_source(spec,tmp_path,repository_root=cfg.repository_root)
    assert spec==input_copy
    assert adapter.root_hash(pilot,cfg.pilot_marker)==before
    assert Path(spec['article_path']).read_bytes()==original_bytes
    assert projected['identity']==spec['identity']
    assert projected['binding']['acquisition_execution']=='verified_local_own_identity_projection_no_download'
    article=json.loads(Path(projected['article_path']).read_bytes())
    assert article['blinding_projection_version']==OWN_IDENTITY_VERSION
    original,mapping=verify_projection(article)
    assert mapping['verified_identity']==spec['identity']
    assert mapping['masking_policy']=='exact_current_source_identity_only_other_identifiers_unchanged'
    assert mapping['scientific_authorization'] is False
    region=next(r for r in mapping['regions'] if any(
        original['sections'][i]['text'][mask['start']:mask['end']]=='10.7717/peerj.1628'
        for i,orig in enumerate(original['sections']) if orig['source_region_id']==r['region_id']
        for mask in r['redactions']))
    section=next(s for s in article['sections'] if s['source_region_id']==region['region_id'])
    original_section=next(s for s in original['sections'] if s['source_region_id']==region['region_id'])
    assert len(section['text'])==len(original_section['text'])
    assert '10.7717/peerj.1628/fig-' not in section['text']
    plan=plan_windows(article,projected['binding']['source_sha256'])
    assert plan['windows']
    for window in plan['windows']:
        # All complete regions remain queued; no evidence is deleted or shifted.
        assert window['source_char_end']-window['source_char_start']==len(window['text'])
        construction_window(window,token['opaque_source_token'])
    quote='Cells (5 × 103 cells/well) were treated with gallic acid, BLE and BSE for 24 h and cellular antioxidant status was measured using FRAP assay.'
    sec=next(s for s in article['sections'] if quote in s['text'])
    start=sec['text'].index(quote)
    traced=resolve_original_span(article,sec['source_region_id'],start,start+len(quote),
                                 expected_projected_sha256=sha(quote))
    assert traced['text']==quote and traced['verbatim_evidence_eligible']
    mask=region['redactions'][0]
    masked=section['text'][mask['start']:mask['end']]
    trace=trace_original_span(article,region['region_id'],mask['start'],mask['end'],
                              expected_projected_sha256=sha(masked))
    assert trace['contains_masked_identity'] and not trace['verbatim_evidence_eligible']
    with pytest.raises(ValueError,match='not_verbatim'):
        resolve_original_span(article,region['region_id'],mask['start'],mask['end'],
                              expected_projected_sha256=sha(masked))
    assert project_own_identity_source(spec,tmp_path,repository_root=cfg.repository_root)==projected
    assert project_own_identity_source(projected,tmp_path,repository_root=cfg.repository_root)==projected


@pytest.mark.parametrize('fault',['identity','source_hash','envelope_hash','view','handoff'])
def test_wrong_identity_or_bound_source_drift_cannot_gain_projection(tmp_path,fault):
    cfg,_,_,spec=selected_source()
    if fault=='identity':spec['identity']['doi']='10.1234/forged'
    elif fault=='source_hash':spec['binding']['source_sha256']='0'*64
    elif fault=='envelope_hash':spec['binding']['construction_envelope']['sha256']='0'*64
    elif fault=='handoff':spec['handoff']['sha256']='0'*64
    else:
        article=json.loads(Path(spec['article_path']).read_bytes())
        article['sections'][0]['text']+=' altered source view'
        replacement=tmp_path/'tampered_article.json'
        article['article_path']=str(replacement)
        replacement.write_text(json.dumps(article))
        spec['article_path']=str(replacement)
        spec['binding']['source_sha256']=sha(replacement.read_bytes())
    with pytest.raises(ValueError,match='drift'):
        project_own_identity_source(spec,tmp_path/'out',repository_root=cfg.repository_root)
    assert not (tmp_path/'out').exists()


def test_v2_projection_rejects_relabelled_source_or_changed_map(tmp_path):
    cfg,_,_,spec=selected_source()
    result=project_own_identity_source(spec,tmp_path,repository_root=cfg.repository_root)
    article=json.loads(Path(result['article_path']).read_bytes())
    article['doi']='10.1234/forged'
    with pytest.raises(ValueError,match='source_identity_drift'):verify_projection(article)
    article=json.loads(Path(result['article_path']).read_bytes())
    article['sections'][0]['section_title']+=' shifted'
    with pytest.raises(ValueError,match='source_mapping_drift'):verify_projection(article)


@pytest.mark.parametrize('field',['source_xpath','section_index','paragraph_id','section_id','injected_field',
                                  'source_region_id','section_path','kind'])
def test_all_v2_section_coordinates_and_metadata_are_bound(tmp_path,field):
    cfg,_,_,spec=selected_source()
    result=project_own_identity_source(spec,tmp_path,repository_root=cfg.repository_root)
    article=json.loads(Path(result['article_path']).read_bytes())
    article['sections'][0][field]='injected'
    with pytest.raises(ValueError,match='source_mapping_drift'):verify_projection(article)


@pytest.mark.parametrize('field',['abstract','title','source_dispositions','injected_top_field'])
def test_v2_top_level_evidence_cannot_be_injected(tmp_path,field):
    cfg,_,_,spec=selected_source()
    result=project_own_identity_source(spec,tmp_path,repository_root=cfg.repository_root)
    article=json.loads(Path(result['article_path']).read_bytes())
    article[field]='injected'
    with pytest.raises(ValueError,match='source_mapping_drift'):verify_projection(article)
