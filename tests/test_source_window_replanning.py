"""Source replanning conserves exact text and never repairs science by slicing."""
import copy
import hashlib
import json
import socket
from pathlib import Path

import pytest

from code_engine.fulltext.source_windows import (
    plan_windows, extraction_block, mapped_evidence_segments, construction_window, verify_plan_accounting,
)
from code_engine.fulltext.source_window_replanning import (
    replan_source_windows, verify_child_partition, replanning_status, explicit_source_reference_scope,
)
from code_engine.fulltext.structural_table_source import (
    structural_jats_source_view, resolve_structural_source_segments,
)
from code_engine.construction.source_quote_localization import (
    context_from_window,localize_for_quality,localize_source_quote_segments,
)
from tests.test_structural_table_source import xml, materialize, IDENTITY, sha


@pytest.fixture(autouse=True)
def no_network_or_paid_transport(monkeypatch):
    def denied(*args,**kwargs):raise AssertionError('NO_NETWORK_OR_PAID_TRANSPORT')
    monkeypatch.setattr(socket.socket,'connect',denied)
    monkeypatch.setattr(socket,'getaddrinfo',denied)


def source(tmp_path,text):
    path=xml(tmp_path,'<sec><title>Results</title><p>'+text+'</p></sec>')
    return materialize(tmp_path,path)


def check(window):
    import re
    figures=set(re.findall(r'Figure \d+',window['text']))
    return {'preflight_decision':'split_before_provider_call' if len(figures)>1 else 'execute_as_is',
            'preflight_reasons':['multiple_figure_or_experiment_units'] if len(figures)>1 else []}


def test_semicolon_children_preserve_parent_spans_and_independent_accounting(tmp_path):
    article,digest=source(tmp_path,'Compound A decreased response (Figure 1); compound B increased response (Figure 2); compound C reduced response (Figure 3).')
    parent=plan_windows(article,digest)
    plan=replan_source_windows(article,parent,preflight=check)
    assert len(plan['windows'])==3
    assert all(w['source_planning_status']=='READY' for w in plan['windows'])
    assert verify_plan_accounting(article,plan)['accounting_percent']==100
    assert verify_child_partition(plan)
    assert plan==replan_source_windows(article,parent,preflight=check)
    states={w['window_id']:{s:{'status':'processed'} for s in ('builder_v4','quality_v2','experimental_v3_core')} for w in plan['windows']}
    wid=plan['windows'][0]['window_id'];states[wid]['experimental_v3_core']['status']='pending'
    row=replanning_status(plan,states)['parents'][0]['stages']['experimental_v3_core']
    assert not row['all_children_accounted'] and not row['all_children_processed']
    states[wid]['experimental_v3_core']['status']='failed_validation'
    row=replanning_status(plan,states)['parents'][0]['stages']['experimental_v3_core']
    assert row['all_children_accounted'] and not row['all_children_processed']
    # Tampering with lineage cannot be hidden by an asserted processed state.
    bad=copy.deepcopy(plan);bad['replanning']['nodes'][0]['child_window_ids']=[]
    with pytest.raises(ValueError,match='hash_drift'):verify_child_partition(bad)


def test_comparison_clause_not_sliced_at_figure_or_comparator(tmp_path):
    text='Cell viability (Figure 6F) was not increased compared to that at 4 h (Figure 5D).'
    article,digest=source(tmp_path,text);plan=replan_source_windows(article,plan_windows(article,digest),preflight=check)
    assert len(plan['windows'])==1
    assert plan['windows'][0]['text']==text
    assert plan['windows'][0]['source_planning_status']=='SOURCE_REPLAN_REQUIRED'
    assert not plan['windows'][0]['v3_dispatch_eligible']
    assert not plan['replanning']['model_retry_permission_granted']


def test_child_budget_bounded_and_remaining_work_visible(tmp_path):
    article,digest=source(tmp_path,'; '.join('Result (Figure '+str(i)+')' for i in range(1,20))+'.')
    plan=replan_source_windows(article,plan_windows(article,digest),preflight=check,max_children=4,max_depth=2)
    assert len(plan['windows'])<=4
    assert plan['blocked_window_ids']
    assert verify_plan_accounting(article,plan)['accounting_percent']==100


def test_cross_cell_mapping_returns_separate_original_cells_and_headers(tmp_path):
    article,digest=materialize(tmp_path,xml(tmp_path))
    window=next(w for w in plan_windows(article,digest)['windows'] if '500\t11.14' in w['text'])
    quote='500\t11.14';start=window['text'].index(quote)
    span={'text':quote,'text_hash':sha(quote),'char_start':start,'char_end':start+len(quote),'evidence_span_id':'value'}
    pieces=mapped_evidence_segments(window,span,segmented_structural=True)
    assert [p['text'] for p in pieces]==['500','11.14']
    assert len({p['evidence_segment_id'] for p in pieces})==2
    assert all(not p['continuous_parent_quote'] for p in pieces)
    context=pieces[1]['structural_source_lineage']['table_context']
    assert context['cell']['column']==2
    assert [c['text'] for c in context['header_cells']]==['Dose','Response','Value','SD']
    assert not context['experimental_arm_linkage_verified']
    assert all(article['sections'][p['section_index']]['text'][p['char_start']:p['char_end']]==p['text'] for p in pieces)
    with pytest.raises(ValueError,match='not_verbatim'):mapped_evidence_segments(window,span)


def test_segmented_quality_contract_retains_raw_quote_without_continuous_source_quote(tmp_path):
    article,digest=materialize(tmp_path,xml(tmp_path));window=plan_windows(article,digest)['windows'][0]
    document=construction_window(window,'src_'+'a'*64)
    context=context_from_window(document,window,source_artifact=article['article_path'],expected_source_sha256=digest,
                                authorized_anchor_ids=[p['span_id'] for p in document['paragraphs']])
    quote='500\t11.14'
    with pytest.raises(ValueError,match='NOT_VERBATIM'):localize_for_quality(quote,document,context=context)
    located=localize_source_quote_segments(quote,document,context)
    assert located['matching_policy_version']=='source_quote_segments_v1'
    assert not located['continuous_quote'] and 'original_source_text' not in located
    assert [s['original_source_text'] for s in located['source_quote_segments']]==['500','11.14']
    assert located['omitted_controller_formatting'][0]['text']=='\t'
    assert not located['scientific_authorization']


def test_explicit_xrefs_report_same_figure_without_experiment_equivalence(tmp_path):
    article,digest=source(tmp_path,'Cell viability <xref ref-type="fig" rid="F6">Figure 6F</xref> was unchanged versus <xref ref-type="fig" rid="F6">Figure 6D</xref>.<fig id="F6"><caption>Assay results.</caption></fig>')
    window=plan_windows(article,digest)['windows'][0]
    result=explicit_source_reference_scope(article,window)
    assert result['single_source_container'] and result['all_observed_references_bound']
    assert result['source_container_ids']==['F6']
    assert not result['experiment_equivalence_inferred'] and not result['scientific_authorization']
    Path(article['original_xml_path']).write_text('changed')
    with pytest.raises(ValueError,match='xml_hash_drift'):explicit_source_reference_scope(article,window)


def test_parenthesized_reference_list_is_not_a_clause_boundary(tmp_path):
    text='Both extracts showed activity (Table 4; Figure 5).'
    article,digest=source(tmp_path,text)
    def blocked(window):return {'preflight_decision':'split_before_provider_call','preflight_reasons':['multiple_figure_or_experiment_units']}
    plan=replan_source_windows(article,plan_windows(article,digest),preflight=blocked)
    assert len(plan['windows'])==1 and plan['windows'][0]['text']==text
    assert plan['windows'][0]['source_planning_status']=='SOURCE_REPLAN_REQUIRED'


def test_native_evidence_rederives_segments_and_rejects_missing_or_swapped_cells(tmp_path):
    from tests.test_research_scientific_chain import records
    from code_engine.orchestration.pilot_assessment_generation import native_evidence
    template=records(tmp_path)[0]
    formal=json.loads(template['core'].read_text())['ExperimentalObservationV3']
    article,digest=materialize(tmp_path,xml(tmp_path))
    window=plan_windows(article,digest)['windows'][0];block=extraction_block(window,'PMC123','123')
    quote='500\t11.14';start=block['text'].index(quote)
    old_ids=[span['evidence_span_id'] for span in formal['provenance']['evidence_spans']]
    evidence_id=old_ids[0]
    def rewrite(value):
        if isinstance(value,list):return [rewrite(v) for v in value]
        if isinstance(value,dict):return {k:rewrite(v) for k,v in value.items()}
        return evidence_id if isinstance(value,str) and value in old_ids else value
    formal=rewrite(formal)
    span={**formal['provenance']['evidence_spans'][0],'block_id':block['block_id'],'text':quote,'text_hash':sha(quote),
          'char_start':start,'char_end':start+len(quote),'evidence_span_id':evidence_id}
    formal['provenance'].update(evidence_spans=[span],fulltext_source_hash=digest,pmid='123',pmcid='PMC123')
    mapped=mapped_evidence_segments(window,span,block=block,segmented_structural=True)
    core=tmp_path/'core.json';core.write_text(json.dumps({'ExperimentalObservationV3':formal}))
    packet=tmp_path/'packet.json';packet.write_text(json.dumps({'evidence_spans':mapped}))
    record={'core':core,'packet':packet,'source':{'identity':IDENTITY,'article_path':article['article_path'],'binding':{'source_sha256':digest}},
            'v3_lineage_material':{'window':window,'source_blocks':{block['block_id']:block['text']}}}
    assert [s['text'] for s in native_evidence(record)[1]]==['500','11.14']
    for bad in (mapped[:1],list(reversed(mapped))):
        packet.write_text(json.dumps({'evidence_spans':bad}))
        with pytest.raises(ValueError,match='mapping_mismatch'):native_evidence(record)


def test_actual_retained_first_five_plans_are_conserved_and_limits_remain_explicit():
    root=Path('research_runs/QUERCETIN_HEPG2_EXHAUSTIVE_20261201/exhaustive/ea4825e2a82cb409fb442af6c889495ad312d0d987b20876f1c9d8d2f6e22b76/papers')
    paths=sorted(root.glob('*/science/*/*source_window_plan.json'))
    assert len(paths)==5
    before={path:hashlib.sha256(path.read_bytes()).hexdigest() for path in paths}
    old_blocked=0;pending=0;new_children=0
    for path in paths:
        plan=json.loads(path.read_bytes());article=json.loads(next(path.parent.glob('*_article.json')).read_bytes())
        new=replan_source_windows(article,plan)
        assert verify_plan_accounting(article,new)['accounting_percent']==100
        assert verify_child_partition(new)
        old_blocked+=len(plan['blocked_window_ids']);pending+=len(new['blocked_window_ids'])
        new_children+=len(new['windows'])-len(plan['windows'])
        assert all(w['source_planning_status']=='SOURCE_REPLAN_REQUIRED' for w in new['windows'] if not w['v3_dispatch_eligible'])
    assert old_blocked==10 and pending==9 and new_children==6
    assert before=={path:hashlib.sha256(path.read_bytes()).hexdigest() for path in paths}


def test_contextual_headers_use_blinded_visible_text_without_revealing_original_identity():
    from code_engine.fulltext.structural_table_source import visible_table_lineage
    cell={'start':0,'end':6,'text':'PMC123','text_sha256':sha('PMC123')}
    lineage={'table_context':{'cell':cell,'explicit_header_references':[],
                            'header_cells':[copy.deepcopy(cell)],'source_row_cells':[]}}
    safe=visible_table_lineage(lineage,'██████')
    assert safe['table_context']['cell']['text']=='██████'
    assert safe['table_context']['header_cells'][0]['source_text_masked']
    assert lineage['table_context']['cell']['text']=='PMC123'
