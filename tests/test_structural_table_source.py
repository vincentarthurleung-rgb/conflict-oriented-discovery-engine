"""Structural table source views never turn generated delimiters into evidence."""
import copy
import hashlib
import json
from pathlib import Path
import socket
import xml.etree.ElementTree as ET

import pytest

from code_engine.fulltext.structural_table_source import (
    VERSION, TableProjectionReviewRequired, structural_jats_source_view,
    verify_structural_source_view, resolve_structural_source_span,
    trace_structural_source_span,
)
from code_engine.fulltext.source_windows import (
    jats_source_view,plan_windows,construction_window,verify_plan_accounting,mapped_evidence_segments,
)
from code_engine.research.blind_source_projection import (
    project_own_identity_source,verify_projection,TABLE_IDENTITY_VERSION,resolve_original_span,
)
from code_engine.construction.source_quote_localization import context_from_window,localize_for_quality
from tests.test_acquisition_recovery_targeted import actual_config


IDENTITY={'pmid':'123','pmcid':'PMC123','doi':'10.1234/own'}


def sha(value):return hashlib.sha256(value.encode() if isinstance(value,str) else value).hexdigest()


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    def denied(*args,**kwargs):raise AssertionError('NO_NETWORK_OR_PAID_TRANSPORT')
    for name in ('connect','connect_ex'):monkeypatch.setattr(socket.socket,name,denied)
    for name in ('getaddrinfo','create_connection'):monkeypatch.setattr(socket,name,denied)


def xml(tmp_path,body=None):
    body=body or '''<sec><title>Results</title><p>Before table <italic>inline text</italic> remains.
      <table-wrap><label>Table 1</label><caption><p>Measured results.</p></caption><table>
       <thead><tr><th rowspan="2">Dose</th><th colspan="2">Response</th></tr>
        <tr><th>Value</th><th>SD</th></tr></thead>
       <tbody><tr><td>500</td><td>11.14</td><td>2.54</td></tr>
        <tr><td>1000</td><td>2.87</td><td>1.61</td></tr></tbody></table>
      </table-wrap> After table tail remains.</p><p>Untouched prose with <italic>source</italic> wording.</p></sec>'''
    text=f'<article><front><article-meta><article-title>Title</article-title></article-meta></front><body>{body}</body></article>'
    path=tmp_path/'source.xml';path.write_text(text);return path


def materialize(tmp_path,path,identity=IDENTITY):
    article=structural_jats_source_view(path,identity)
    target=tmp_path/'article.json';article['article_path']=str(target)
    target.write_text(json.dumps(article,ensure_ascii=False))
    return article,sha(target.read_bytes())


def test_rows_cells_spans_nested_table_and_inline_text_are_explicit(tmp_path):
    path=xml(tmp_path);old=jats_source_view(path,IDENTITY);before=path.read_bytes()
    view=structural_jats_source_view(path,IDENTITY)
    assert view['source_view_contract']==VERSION
    assert view['sections'][1]==old['sections'][1]
    text=view['sections'][0]['text']
    assert '500\t11.14\t2.54\n1000\t2.87\t1.61' in text
    assert 'Before table inline text remains.' in text and 'After table tail remains.' in text
    mapping=view['table_source_projection'];table=mapping['regions'][0]['tables'][0]
    assert len(table['rows'])==4 and len(table['cells'])==10
    header=table['cells'][0]
    assert (header['row'],header['column'],header['rowspan'],header['colspan'])==(1,1,2,1)
    assert table['cells'][1]['colspan']==2
    assert table['cells'][2]['column']==2
    assert not mapping['scientific_authorization'] and not mapping['experimental_linkage_inferred']
    assert path.read_bytes()==before and jats_source_view(path,IDENTITY)==old
    verify_structural_source_view(view)


def test_nested_table_inside_cell_retains_both_layouts_and_single_cell_quotes(tmp_path):
    path=xml(tmp_path,'<p><table><tr><td>Outer label<table><tr><td>Nested cell</td><td>9.2</td></tr></table> outer tail</td><td>12.3</td></tr></table></p>')
    view=structural_jats_source_view(path,IDENTITY);mapping=view['table_source_projection']['regions'][0]
    assert len(mapping['tables'])==2 and mapping['tables'][0]['cells'][0]['nested_table']
    section=view['sections'][0];start=section['text'].index('Nested cell')
    trace=resolve_structural_source_span(view,section['source_region_id'],start,start+len('Nested cell'))
    assert trace['source_xpath'].endswith('/td[1]/table[1]/tr[1]/td[1]')
    whole=mapping['tables'][0]['cells'][0]
    with pytest.raises(ValueError,match='not_verbatim'):
        resolve_structural_source_span(view,section['source_region_id'],whole['start'],whole['end'])


@pytest.mark.parametrize('body',[
 '<p><table><tr><td colspan="0">1</td></tr></table></p>',
 '<p><table><tr><td rowspan="9">1</td></tr></table></p>',
 '<p><table><thead><tr><td rowspan="2">1</td></tr></thead><tbody><tr><td>2</td></tr></tbody></table></p>',
 '<p><table>Unstructured numbers only</table></p>',
])
def test_ambiguous_table_is_pending_instead_of_silently_flattened(tmp_path,body):
    path=xml(tmp_path,body);before=path.read_bytes()
    with pytest.raises(TableProjectionReviewRequired):structural_jats_source_view(path,IDENTITY)
    assert path.read_bytes()==before


@pytest.mark.parametrize('fault',['cell_position','cell_xpath','separator','text','extra_mapping','source_identity','xml'])
def test_all_mapping_coordinates_and_original_source_are_verified(tmp_path,fault):
    path=xml(tmp_path);view=structural_jats_source_view(path,IDENTITY)
    if fault=='cell_position':view['table_source_projection']['regions'][0]['tables'][0]['cells'][0]['column']=7
    elif fault=='cell_xpath':view['table_source_projection']['regions'][0]['tables'][0]['cells'][0]['source_xpath']='/forged'
    elif fault=='separator':view['table_source_projection']['regions'][0]['segments'][2]['end']+=1
    elif fault=='text':view['sections'][0]['text']+='injected'
    elif fault=='extra_mapping':view['table_source_projection']['untrusted']='extra'
    elif fault=='source_identity':view['pmid']='999'
    else:path.write_text(path.read_text().replace('11.14','11.15'))
    # Source identity belongs to upstream handoff; this projection must still
    # bind it in original-view digest. Do not accept a copied view relabel.
    with pytest.raises(ValueError,match='drift'):verify_structural_source_view(view)


def test_cell_quote_allowed_cross_cell_and_controller_formatting_rejected_in_consumers(tmp_path):
    path=xml(tmp_path);article,source_sha=materialize(tmp_path,path);plan=plan_windows(article,source_sha)
    assert verify_plan_accounting(article,plan)['accounting_percent']==100
    window=next(w for w in plan['windows'] if '500\t11.14' in w['text']);token='src_'+'a'*64
    document=construction_window(window,token)
    context=context_from_window(document,window,source_artifact=article['article_path'],
        expected_source_sha256=source_sha,authorized_anchor_ids=[p['span_id'] for p in document['paragraphs']])
    localized=localize_for_quality('11.14',document,context=context)
    assert localized['original_source_text']=='11.14'
    start=window['text'].index('11.14')
    span={'text':'11.14','text_hash':sha('11.14'),'char_start':start,'char_end':start+5,'evidence_span_id':'cell'}
    mapped=mapped_evidence_segments(window,span)[0]
    assert mapped['structural_source_lineage']['verbatim_evidence_eligible']
    quote='500\t11.14';start=window['text'].index(quote)
    with pytest.raises(ValueError,match='not_verbatim'):
        mapped_evidence_segments(window,{**span,'text':quote,'text_hash':sha(quote),'char_start':start,'char_end':start+len(quote)})
    with pytest.raises(ValueError,match='NOT_VERBATIM'):
        localize_for_quality(quote,document,context=context)
    altered=copy.deepcopy(plan);altered['windows'][0].pop('structural_source_artifact')
    with pytest.raises(ValueError,match='structural_window_source_binding_drift'):verify_plan_accounting(article,altered)


def real_spec(pmid):
    cfg,token,pilot=actual_config(pmid);root=pilot.parent/'derived'/pmid
    article=root/'article_text.json';envelope=root/'construction_envelope.json'
    identity={key:cfg.expected_identity[key] for key in ('pmid','pmcid','doi')}
    handoff={'path':str(pilot/'journal/handoff.json'),'sha256':cfg.handoff_sha256}
    return cfg,pilot,{'identity':identity,'article_path':str(article),'handoff':handoff,
        'binding':{'article_path':str(article),'source_sha256':sha(article.read_bytes()),
                   'verified_identity':identity,'handoff':handoff,'construction_envelope':{
                       'path':str(envelope),'sha256':sha(envelope.read_bytes())}}}


@pytest.mark.parametrize('pmid,cell_value,bogus',[('42270871','11.14','5450011'),('27066046','319.0453','0453319')])
def test_actual_two_verified_sources_are_local_versioned_and_numbers_not_hidden(tmp_path,pmid,cell_value,bogus):
    cfg,pilot,spec=real_spec(pmid)
    from code_engine.construction import handoff_adapter as adapter
    before=adapter.root_hash(pilot,cfg.pilot_marker);original_bytes=Path(spec['article_path']).read_bytes()
    old=json.loads(original_bytes)
    assert any(bogus in sec['text'] for sec in old['sections'])
    result=project_own_identity_source(spec,tmp_path,repository_root=cfg.repository_root,structural_tables=True)
    assert result['article_path']!=spec['article_path']
    article=json.loads(Path(result['article_path']).read_bytes())
    assert article['blinding_projection_version']==TABLE_IDENTITY_VERSION
    original,mapping=verify_projection(article)
    assert original['source_view_contract']==VERSION
    assert not any(bogus in s['text'] for s in article['sections'])
    section=next(s for s in article['sections'] if cell_value in s['text']);start=section['text'].index(cell_value)
    trace=resolve_original_span(article,section['source_region_id'],start,start+len(cell_value),
        expected_projected_sha256=sha(cell_value))
    assert trace['text']==cell_value and trace['verbatim_evidence_eligible']
    assert '/td[' in trace['structural_source_lineage']['source_xpath']
    assert Path(spec['article_path']).read_bytes()==original_bytes
    assert adapter.root_hash(pilot,cfg.pilot_marker)==before
    assert project_own_identity_source(spec,tmp_path,repository_root=cfg.repository_root,structural_tables=True)==result
    assert project_own_identity_source(result,tmp_path,repository_root=cfg.repository_root,structural_tables=True)==result


def test_no_table_and_legacy_views_remain_byte_identical(tmp_path):
    path=xml(tmp_path,'<p>Exact source prose <italic>with inline</italic> spacing.</p>')
    assert structural_jats_source_view(path,IDENTITY)==jats_source_view(path,IDENTITY)


def test_public_oa_explicit_structural_contract_and_cached_source_upgrade(tmp_path):
    from tests.test_public_source_adapter import package
    from tests.test_public_oa import xml as public_xml,META
    from code_engine.research.public_source_adapter import materialize_public_oa
    raw=public_xml().replace(b'</p>',b'</p><table-wrap><table><tr><th>Dose</th><th>Value</th></tr><tr><td>500</td><td>11.14</td></tr></table></table-wrap>')
    source=package(tmp_path,raw=raw)
    old=materialize_public_oa(source,META,tmp_path/'old')
    oldbytes=Path(old['article_path']).read_bytes()
    spec={'identity':old['verified_identity'],'article_path':old['article_path'],
          'handoff':old['handoff'],'binding':copy.deepcopy(old)}
    result=project_own_identity_source(spec,tmp_path/'new',repository_root=Path.cwd(),structural_tables=True)
    assert result['article_path']!=old['article_path']
    article=json.loads(Path(result['article_path']).read_bytes())
    original,mapping=verify_projection(article)
    assert original['source_view_contract']==VERSION
    assert article['pmcid'] is None and article['publication_key']=='pubmed:123'
    assert any('500\t11.14' in s['text'] for s in article['sections'])
    assert not result['binding']['scientific_authorization']
    assert Path(old['article_path']).read_bytes()==oldbytes
    assert materialize_public_oa(source,META,tmp_path/'old')==old


def test_new_public_table_view_keeps_third_party_identity_gate(tmp_path):
    from tests.test_public_source_adapter import package
    from tests.test_public_oa import xml as public_xml,META
    from code_engine.research.public_source_adapter import materialize_public_oa
    raw=public_xml().replace(b'</p>',b'</p><table-wrap><table><tr><td>PMC999</td><td>11.14</td></tr></table></table-wrap>')
    source=package(tmp_path,raw=raw)
    with pytest.raises(ValueError,match='model_identity_leak'):
        materialize_public_oa(source,META,tmp_path/'new',structural_tables=True)


def test_no_table_source_still_receives_existing_own_identity_v2_projection(tmp_path,monkeypatch):
    from code_engine.acquisition.pilot_source_adapter import ProspectiveSourceAcquirer
    from tests.test_prospective_acquisition_integration_offline import SyntheticTransport,OA,JATS
    from scripts.run_code_post_pilot_handoff_to_construction_adapter_offline import CONFIG
    # Isolated implementation copies can read the original immutable physical
    # baseline root. Validators still verify every original byte and policy pin.
    from code_engine.acquisition import prospective_workflow,prospective_transport
    monkeypatch.setattr(prospective_workflow,'ROOT',CONFIG.repository_root)
    monkeypatch.setattr(prospective_transport,'ROOT',CONFIG.repository_root)
    raw=JATS.replace(b'<permissions>',b'<article-id pub-id-type="doi">10.1234/own</article-id><permissions>')
    # Reproduce an AVAILABLE source whose initial 60k construction window is
    # clean, while a later full-source figure caption still contains its DOI.
    late=b'<p>'+b'Neutral fixture context. '*3000+b'</p>'
    raw=raw.replace(b'</body>',late+b'<fig><caption><p>10.1234/own/fig-1Figure 1 reports the source figure.</p></caption></fig></body>')
    transport=SyntheticTransport([OA,raw])
    metadata={**IDENTITY,'publication_types':['Journal Article'],'correction_relationships':[]}
    result=ProspectiveSourceAcquirer(tmp_path/'sources',repository=CONFIG.repository_root,
        transport=transport)(metadata)
    original_bytes=Path(result['article_path']).read_bytes()
    spec={'identity':IDENTITY,'article_path':result['article_path'],
          'handoff':result['handoff'],'binding':copy.deepcopy(result)}
    sends=transport.calls
    projected=project_own_identity_source(spec,tmp_path/'projection',
        repository_root=CONFIG.repository_root,structural_tables=True)
    article=json.loads(Path(projected['article_path']).read_bytes())
    assert article['blinding_projection_version']=='verified_own_identity_blinding_projection_v2'
    assert not article.get('source_view_contract')
    assert not any('10.1234/own' in section['text'] for section in article['sections'])
    assert transport.calls==sends and Path(spec['article_path']).read_bytes()==original_bytes
    verify_projection(article)
