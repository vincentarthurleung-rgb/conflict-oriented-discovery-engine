"""Table layout reaches A review without carrying upstream decisions or B data."""
import copy
import socket

import pytest

from code_engine.research.machine_pipeline import evidence_for, validate_component_sources


@pytest.fixture(autouse=True)
def no_network_or_paid_calls(monkeypatch):
    def denied(*args,**kwargs):raise AssertionError("NO_NETWORK_OR_PAID_CALLS")
    monkeypatch.setattr(socket.socket,"connect",denied)
    monkeypatch.setattr(socket,"getaddrinfo",denied)


def test_nested_table_layout_retained_with_strict_whitelist_and_stable_refs(monkeypatch):
    cell={'text':'Quercetin','row':2,'column':1,'rowspan':1,'colspan':1,
          'rowspan_raw':None,'colspan_raw':None,'scope_raw':'row','headers_raw':'drug',
          'source_xpath':'/article/body/table/tr[2]/td[1]','tag':'td',
          'attributes':{'id':'cell1','developer_note':'DROP'},
          'authority':'PASS','confidence':0.99,'B_gold':'DROP','reasoning':'DROP'}
    table={'table_xpath':'/article/body/table','cell':cell,
           'header_cells':[{**cell,'text':'Drug','tag':'th','row':1}],
           'source_row_cells':[cell], 'explicit_header_references':[{**cell,'text':'Drug'}],
           'source_headers_attribute':'drug','unresolved_header_ids':[],
           'experimental_arm_linkage_verified':True,'review_status':'PASS',
           'developer_note':'DROP','B_annotations':{'quality':1},'author_interpretation':'DROP'}
    spans=[{'evidence_span_id':'parent','evidence_segment_id':'segment1','text':'Quercetin',
            'source_xpath':cell['source_xpath'],'char_start':10,'char_end':19,
            'structural_source_lineage':{'table_context':table,'review_authorization':'DROP'},
            'table_context':{'table_xpath':'/forged/top/level'},'B_gold':'DROP'},
           {'evidence_span_id':'parent','evidence_segment_id':'segment2','text':'50',
            'source_xpath':'/article/body/table/tr[2]/td[2]','char_start':20,'char_end':22}]
    original=copy.deepcopy(spans)
    monkeypatch.setattr('code_engine.orchestration.pilot_assessment_generation.native_evidence',lambda record:({},spans))
    record={'source':{'binding':{'source_sha256':'f'*64}}}
    evidence=evidence_for(record,'observation')
    assert [row['review_evidence_id'] for row in evidence]==['observation:segment1','observation:segment2']
    assert [row['anchor_id'] for row in evidence]==['parent','parent']
    assert [row['text'] for row in evidence]==['Quercetin','50']
    layout=evidence[0]['table_context']
    assert layout['table_xpath']=='/article/body/table'
    assert layout['cell']=={key:cell[key] for key in ('text','row','column','rowspan','colspan',
        'rowspan_raw','colspan_raw','scope_raw','headers_raw','source_xpath','tag')}
    assert layout['header_cells'][0]['text']=='Drug'
    assert layout['source_row_cells'][0]['row']==2
    assert layout['explicit_header_references'][0]['text']=='Drug'
    assert 'table_context' not in evidence[1]
    text=str(evidence)
    assert all(word not in text for word in ('DROP','PASS','B_gold','B_annotations','review_status','authority','reasoning','confidence'))
    assert spans==original


def test_layout_header_never_substitutes_for_missing_component_quote(monkeypatch):
    import pytest
    spans=[{'evidence_span_id':'parent','evidence_segment_id':'value','text':'50',
            'structural_source_lineage':{'table_context':{'header_cells':[{'text':'Quercetin','tag':'th'}]}}}]
    monkeypatch.setattr('code_engine.orchestration.pilot_assessment_generation.native_evidence',lambda record:({},spans))
    evidence=evidence_for({'source':{'binding':{'source_sha256':'f'*64}}},'a')
    envelope={'ExperimentalCore':{'factors':[{'raw_text':'Quercetin','evidence_anchor_ids':['parent']}], 'measurements':[]}}
    with pytest.raises(ValueError,match='not_literal_source_bound'):
        validate_component_sources(envelope,evidence)


def test_legacy_non_table_review_evidence_shape_unchanged(monkeypatch):
    span={'evidence_span_id':'evidence','text':'Drug reduced viability.','source_xpath':'/p',
          'char_start':0,'char_end':23}
    monkeypatch.setattr('code_engine.orchestration.pilot_assessment_generation.native_evidence',lambda record:({},[span]))
    assert evidence_for({'source':{'binding':{'source_sha256':'f'*64}}},'b')==[{
        'review_evidence_id':'b:evidence','endpoint':'b','anchor_id':'evidence',
        'text':'Drug reduced viability.','source_sha256':'f'*64,'source_xpath':'/p','char_start':0,'char_end':23}]


def pair_material():
    return {'context_difference':{'factor_differences':[{'factor_id':'dose',
        'claim_a_value':'10 uM','claim_b_value':'20 uM',
        'claim_a_anchor_ids':['parent-a'],'claim_b_anchor_ids':['parent-b']}]}}


def test_pair_factor_review_accepts_own_physical_child_evidence(tmp_path):
    from code_engine.research.machine_authority import MachineAuthority
    from code_engine.research.machine_review import dual_review
    from tests.test_system_a_machine_pipeline import model_call, ReviewTransport
    evidence=[{'review_evidence_id':'a:segment-a','endpoint':'a','anchor_id':'parent-a',
               'evidence_segment_id':'segment-a','text':'10 uM'},
              {'review_evidence_id':'b:segment-b','endpoint':'b','anchor_id':'parent-b',
               'evidence_segment_id':'segment-b','text':'20 uM'}]
    store=MachineAuthority(tmp_path/'authority',fixture=True)
    result=dual_review('pair',{'fixture':'physical-segments'},pair_material(),evidence,
        model_call(tmp_path/'raw',ReviewTransport()),store,'pair',factor_ids=['dose'])
    assert result['status']=='APPROVED'
    assert all(set(review['factors'][0]['evidence_refs'])=={'a:segment-a','b:segment-b'} for review in result['reviews'])


def test_pair_factor_review_rejects_other_parent_even_with_both_source_endpoints(tmp_path):
    import pytest
    from code_engine.research.machine_authority import MachineAuthority
    from code_engine.research.machine_review import dual_review
    from tests.test_system_a_machine_pipeline import model_call, ReviewTransport
    evidence=[{'review_evidence_id':'a:segment-a','endpoint':'a','anchor_id':'unrelated-parent',
               'evidence_segment_id':'segment-a','text':'10 uM'},
              {'review_evidence_id':'b:segment-b','endpoint':'b','anchor_id':'parent-b',
               'evidence_segment_id':'segment-b','text':'20 uM'}]
    store=MachineAuthority(tmp_path/'authority',fixture=True)
    with pytest.raises(ValueError,match='factor_review_missing_own_source_anchor'):
        dual_review('pair',{'fixture':'wrong-parent'},pair_material(),evidence,
            model_call(tmp_path/'raw',ReviewTransport()),store,'pair',factor_ids=['dose'])


def test_pair_factor_review_keeps_legacy_parent_reference_contract(tmp_path):
    from code_engine.research.machine_authority import MachineAuthority
    from code_engine.research.machine_review import dual_review
    from tests.test_system_a_machine_pipeline import model_call, ReviewTransport
    evidence=[{'review_evidence_id':'a:parent-a','endpoint':'a','text':'10 uM'},
              {'review_evidence_id':'b:parent-b','endpoint':'b','text':'20 uM'}]
    store=MachineAuthority(tmp_path/'authority',fixture=True)
    assert dual_review('pair',{'fixture':'legacy'},pair_material(),evidence,
        model_call(tmp_path/'raw',ReviewTransport()),store,'pair',factor_ids=['dose'])['status']=='APPROVED'
