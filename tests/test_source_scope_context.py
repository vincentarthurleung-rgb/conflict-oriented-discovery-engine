"""Original source scope is context only, never another admissible anchor."""
import copy
import hashlib
import json
from pathlib import Path
import socket

import pytest

from code_engine.fulltext.source_windows import jats_source_view,plan_windows,mapped_evidence_segments
from code_engine.research.source_scope_context import source_scope_context,MAX_CONTEXT_CHARACTERS
from tests.test_structural_table_source import xml,materialize,IDENTITY,sha


@pytest.fixture(autouse=True)
def no_network_or_paid_calls(monkeypatch):
    def denied(*args,**kwargs):raise AssertionError('NO_NETWORK_OR_PAID_CALLS')
    monkeypatch.setattr(socket.socket,'connect',denied)
    monkeypatch.setattr(socket,'getaddrinfo',denied)


def fixture(tmp_path,body,quote):
    path=xml(tmp_path,body);article,digest=materialize(tmp_path,path)
    index=next(i for i,s in enumerate(article['sections']) if quote in s['text'])
    sec=article['sections'][index];start=sec['text'].index(quote)
    span={'evidence_span_id':'original-anchor','evidence_segment_id':'physical-segment',
          'text':quote,'text_hash':sha(quote),'section_index':index,
          'region_id':sec['source_region_id'],'source_xpath':sec['source_xpath'],
          'char_start':start,'char_end':start+len(quote),'source_section_text_sha256':sha(sec['text'])}
    record={'source':{'article_path':article['article_path'],'identity':IDENTITY,'binding':{'source_sha256':digest}},
            'B_gold':'NEVER_COPY','extraction_reasoning':'NEVER_COPY','scientific_authorization':True}
    return record,span,article


def test_enclosing_paragraph_restores_cell_and_time_qualifiers_without_nearby_join(tmp_path):
    body='<sec><title>Results</title><p>In Colon26 cells, we seeded cells 4 h before treatment; HepG2 assays used late seeding. Treatment reduced viability only in Colon26 cells.</p><p>Neighboring prose states 24 h and a different result. MUST_NOT_ADD_NEIGHBOR.</p></sec>'
    record,span,_=fixture(tmp_path,body,'reduced viability')
    original=copy.deepcopy((record,span))
    result=source_scope_context(record,[{**span,'reasoning':'NEVER_COPY','quality_pass':True}])
    assert len(result['contexts'])==1
    context=result['contexts'][0]
    assert context['text'].startswith('In Colon26 cells') and 'HepG2 assays used late seeding' in context['text']
    assert '4 h before treatment' in context['text']
    assert 'MUST_NOT_ADD_NEIGHBOR' not in str(result)
    assert not result['scope_unknown'] and not context['citable']
    assert not result['creates_component_anchors'] and not result['creates_experimental_links']
    assert result['span_context_links'][0]['verified_source_span_id']=='physical-segment'
    assert all(word not in str(result) for word in ('NEVER_COPY','quality_pass','extraction_reasoning','scientific_authorization','B_gold'))
    assert (record,span)==original


def test_only_explicit_xref_targets_caption_never_same_figure_word_or_nearby_methods(tmp_path):
    body='<sec><title>Results</title><p>Measured viability <xref ref-type="fig" rid="F1">Figure 1B</xref> decreased.</p><p>Figure 2 is mentioned without an xref. OTHER_PARA.</p><fig id="F1"><label>Figure 1</label><caption><p>Panels A and B are Colon26 and HepG2, respectively; duration was 48 h.</p></caption><p>Not caption. NOT_CAPTION.</p></fig><fig id="F2"><caption><p>UNLINKED_CAPTION.</p></caption></fig></sec><sec><title>Methods</title><p>ADJACENT_METHODS.</p></sec>'
    record,span,_=fixture(tmp_path,body,'viability')
    result=source_scope_context(record,[span])
    assert [c['kind'] for c in result['contexts']]==['containing_source_paragraph','explicit_xref_target_caption']
    assert 'Panels A and B' in result['contexts'][1]['text']
    assert len(result['explicit_reference_relationships'])==1
    relation=result['explicit_reference_relationships'][0]
    assert relation['target_id']=='F1' and relation['reference_text']=='Figure 1B'
    assert all(word not in str(result) for word in ('OTHER_PARA','NOT_CAPTION','UNLINKED_CAPTION','ADJACENT_METHODS'))


def test_table_cell_context_keeps_one_original_cell_and_explicit_table_caption(tmp_path):
    body='<p><table-wrap id="T1"><caption><p>Table caption: different rows have different compounds.</p></caption><table><tr><th>Compound</th><th>Value</th></tr><tr><td>Quercetin <xref ref-type="table" rid="T1">Table 1</xref></td><td>52</td></tr></table></table-wrap></p>'
    record,span,article=fixture(tmp_path,body,'Quercetin')
    window=plan_windows(article,record['source']['binding']['source_sha256'])['windows'][0]
    start=window['text'].index('Quercetin')
    mapped=mapped_evidence_segments(window,{'evidence_span_id':'cell','text':'Quercetin','text_hash':sha('Quercetin'),
        'char_start':start,'char_end':start+len('Quercetin')},segmented_structural=True)
    result=source_scope_context(record,mapped)
    cell=next(c for c in result['contexts'] if c['kind']=='containing_source_cell')
    assert cell['text']=='Quercetin Table 1'
    assert '52' not in cell['text'] and 'Compound' not in cell['text']
    assert result['explicit_reference_relationships'][0]['target_id']=='T1'
    assert not any(c['citable'] for c in result['contexts'])


@pytest.mark.parametrize('fault',['article_hash','xml_hash','coordinates','text_hash','identity','section_hash'])
def test_changed_source_or_span_fails_closed(tmp_path,fault):
    record,span,article=fixture(tmp_path,'<p>Cells exposed for 24 h showed reduced viability.</p>','reduced viability')
    if fault=='article_hash':Path(record['source']['article_path']).write_text('{}')
    elif fault=='xml_hash':Path(article['original_xml_path']).write_text('<article/>')
    elif fault=='coordinates':span['char_start']+=1
    elif fault=='text_hash':span['text_hash']='0'*64
    elif fault=='identity':record['source']['identity']={**IDENTITY,'pmcid':'PMC999'}
    else:span['source_section_text_sha256']='0'*64
    with pytest.raises(ValueError,match='scope_context_'):source_scope_context(record,[span])


def test_long_context_is_contiguous_bounded_and_explicitly_unknown(tmp_path):
    text='A'*7000+' Cells exposed for 24 h showed reduced viability. '+'B'*7000
    record,span,_=fixture(tmp_path,'<p>'+text+'</p>','reduced viability')
    result=source_scope_context(record,[span]);context=result['contexts'][0]
    assert len(context['text'])==MAX_CONTEXT_CHARACTERS
    assert context['truncated'] and context['scope_unknown'] and result['scope_unknown']
    assert context['focus_fully_visible'] and context['prefix_omitted'] and context['suffix_omitted']
    a,b=context['source_coordinates']['char_start'],context['source_coordinates']['char_end']
    assert context['text']==text[a:b] and context['source_text_sha256']==sha(text[a:b])


def test_missing_or_ambiguous_xref_is_unknown_not_new_link(tmp_path):
    body='<p>Viability <xref ref-type="fig" rid="F1 absent">Figure 1</xref> decreased.</p><fig id="F1"><caption><p>First.</p></caption></fig><fig id="F1"><caption><p>Second.</p></caption></fig>'
    record,span,_=fixture(tmp_path,body,'Viability')
    result=source_scope_context(record,[span])
    assert result['scope_unknown'] and len(result['contexts'])==1
    assert not result['explicit_reference_relationships']
    assert len(result['unknown_scope'])==2


def test_no_original_xml_is_explicit_unknown_not_whole_section_fallback(tmp_path):
    article={'pmid':'123','pmcid':'PMC123','doi':'10.1234/own','sections':[{'text':'Viability changed.','source_xpath':'/p'}]}
    path=tmp_path/'article.json';path.write_text(json.dumps(article))
    record={'source':{'identity':IDENTITY,'article_path':str(path),'binding':{'source_sha256':sha(path.read_bytes())}}}
    span={'evidence_span_id':'e1','text':'Viability','text_hash':sha('Viability'),'section_index':0,'char_start':0,'char_end':9}
    result=source_scope_context(record,[span])
    assert result['scope_unknown'] and not result['contexts']
    assert result['unknown_scope'][0]['reason']=='containing_original_paragraph_or_cell_unresolved'


def test_total_context_budget_caps_explicit_captions_and_reports_omissions(tmp_path):
    body='<p>Viability <xref ref-type="fig" rid="F1 F2 F3">Figures</xref> changed.</p>'
    body+=''.join('<fig id="F'+str(i)+'"><caption><p>'+str(i)+'A'*12000+'</p></caption></fig>' for i in range(1,4))
    record,span,_=fixture(tmp_path,body,'Viability')
    result=source_scope_context(record,[span])
    assert result['total_context_characters']==24000
    assert all(len(row['text'])<=12000 for row in result['contexts'])
    assert result['truncated'] and result['scope_unknown']
    assert any(row['entire_context_omitted'] for row in result['omitted_contexts'])
    assert len(result['explicit_reference_relationships'])==2


def test_xml_only_verified_span_gets_its_parent_paragraph_with_pinned_coordinates(tmp_path):
    record,span,article=fixture(tmp_path,'<p>At 24 h, reduced viability was observed in Colon26 cells.</p>','reduced viability')
    span.pop('section_index')
    span['source_xml_pin']={'path':article['original_xml_path'],'sha256':article['original_xml_sha256']}
    result=source_scope_context(record,[span])
    assert result['contexts'][0]['text'].startswith('At 24 h')
    assert result['contexts'][0]['source_xml_pin']==span['source_xml_pin']
    assert not result['scope_unknown']


def test_duplicate_context_does_not_consume_total_budget_twice(tmp_path):
    record,span,_=fixture(tmp_path,'<p>Cells showed reduced viability and reduced growth at 24 h.</p>','reduced viability')
    result=source_scope_context(record,[span,{**span,'evidence_segment_id':'another-physical-segment'}])
    assert len(result['contexts'])==1 and len(result['span_context_links'])==2
    assert result['total_context_characters']==len(result['contexts'][0]['text'])


def test_verified_blinded_source_keeps_contextual_identity_masks(tmp_path):
    from tests.test_public_source_adapter import package
    from tests.test_public_oa import xml as public_xml, META
    from code_engine.research.public_source_adapter import materialize_public_oa
    raw=public_xml().replace(b'A measured',b'PMC999 A measured',1)
    raw=raw.replace(b'</p>',b' <xref ref-type="fig" rid="F1">Figure 1</xref></p><fig id="F1"><caption><p>PMC999 original caption scope.</p></caption></fig>',1)
    result=materialize_public_oa(package(tmp_path,raw=raw),META,tmp_path/'derived')
    article=json.loads(Path(result['article_path']).read_bytes())
    section=article['sections'][0];quote='A measured';start=section['text'].index(quote)
    span={'evidence_span_id':'e1','text':quote,'text_hash':sha(quote),'section_index':0,
          'region_id':section['source_region_id'],'char_start':start,'char_end':start+len(quote)}
    record={'source':{'identity':result['verified_identity'],'article_path':result['article_path'],
                     'binding':{'source_sha256':sha(Path(result['article_path']).read_bytes())}}}
    context=source_scope_context(record,[span])
    assert len(context['contexts'])==2
    assert all(row['identity_masks_present'] for row in context['contexts'])
    assert 'PMC999' not in str(context)
    assert '█' in str(context)
