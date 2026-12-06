"""Actual A fact gates with provider transport replaced; no self-report passes."""
from copy import deepcopy
from pathlib import Path
import json
import socket

import pytest

from code_engine.research.question_answer import build_answer, render_answer, quantity
from code_engine.research.machine_authority import MachineAuthority
from code_engine.research.machine_pipeline import prepare_records
from code_engine.research.machine_publication import PublicationStore
from code_engine.research.storage import atomic, file_hash
from tests.test_system_a_layered_v2 import drug_record, refresh, ReviewTransportV2
from tests.test_system_a_machine_pipeline import model_call


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    def denied(*args,**kwargs):raise AssertionError('NO_REAL_NETWORK_OR_MODEL')
    monkeypatch.setattr(socket.socket,'connect',denied)
    monkeypatch.setattr(socket,'getaddrinfo',denied)


def intake(root,question='fixture question'):
    path=root/'intake.json'
    atomic(path,{'research_intent':{'raw_user_input':question,'primary_entities':['Quercetin','cultured cells'],
        'outcome_entities':['cell viability']},'search_concepts':[
        {'text':'Quercetin','concept_type':'compound'}, {'text':'cultured cells','concept_type':'cell_line'},
        {'text':'cell viability','concept_type':'endpoint'}]})
    return {'path':str(path),'sha256':file_hash(path)}


def fixture(root,mutate=None,count=1):
    records=[drug_record(root/str(i),index=i) for i in range(count)]
    if mutate:
        formal=json.loads(records[0]['core'].read_text());mutate(formal)
        refresh(records[0],formal)
    authority=MachineAuthority(root/'authority',fixture=True,policy_id='v2')
    transport=ReviewTransportV2()
    with authority.active():
        admission=prepare_records(records,model_call(root/'raw',transport),root/'admission')
    assert admission['fact_admitted_records']==count,admission
    snapshot=PublicationStore(root/'results',authority).publish_facts(records)
    return records,authority,snapshot['experimental_facts'],intake(root)


def test_reviewed_fact_can_answer_without_causal_or_conflict_permission(tmp_path):
    records,authority,facts,pin=fixture(tmp_path)
    answer=build_answer('fixture question',authority=authority,facts=facts,intake_pin=pin)
    assert answer['answer_status']=='PARTIAL_EVIDENCE',answer
    assert len(answer['evidence_rows'])==1
    assert answer['claims'][0]['evidence_refs']
    assert '下降 1 条' in answer['summary_zh']
    assert answer['evidence_rows'][0]['cells']['dose']['value']=='10 nM'
    assert not answer['scientific_permissions']['causal_granted_by_answer']
    assert not answer['comparisons']
    assert '原文与位置' in render_answer(answer)


def test_duplicate_copies_do_not_inflate_evidence_or_independent_sources(tmp_path):
    _,authority,facts,pin=fixture(tmp_path)
    answer=build_answer('fixture question',authority=authority,facts=[*facts,*facts],intake_pin=pin)
    assert len(answer['evidence_rows'])==answer['independent_papers']==1


def test_missing_dose_time_stays_unknown_not_recovered_from_nearby_text(tmp_path):
    _,authority,facts,pin=fixture(tmp_path,lambda e:e['ExperimentalObservationV3']['interventions'][0].update(dose_raw=None,duration_raw=None))
    answer=build_answer('fixture question',authority=authority,facts=facts,intake_pin=pin)
    row=answer['evidence_rows'][0]
    assert row['cells']['dose']['value'] is row['cells']['time']['value'] is None
    assert not answer['comparisons']


@pytest.mark.parametrize('fault',['fake_receipt','swapped_cell','wrong_quote','version','self_report'])
def test_unverified_fact_or_citation_never_becomes_answer_evidence(tmp_path,fault):
    records,authority,facts,pin=fixture(tmp_path)
    fact=deepcopy(facts[0])
    if fault=='fake_receipt':fact['experimental_fact_authorization']['sha256']='0'*64
    elif fault=='swapped_cell':fact['source_fields']['dose']=deepcopy(fact['source_fields']['time'])
    elif fault=='wrong_quote':fact['source_evidence'][0]['char_start']+=1
    elif fault=='self_report':fact={'identity':'fake','scientific_authorization':True,'fact_status':'ADMITTED_EXPERIMENTAL_FACT'}
    else:
        p=Path(records[0]['source']['article_path']);p.write_text(p.read_text()+' ')
    answer=build_answer('fixture question',authority=authority,facts=[fact],intake_pin=pin)
    assert answer['answer_status']=='INSUFFICIENT_EVIDENCE'
    assert not answer['claims'] and not answer['evidence_rows']


def test_matching_direction_across_papers_does_not_establish_consistency(tmp_path):
    _,authority,facts,pin=fixture(tmp_path,count=2)
    answer=build_answer('fixture question',authority=authority,facts=facts,intake_pin=pin)
    assert answer['independent_papers']==2
    assert answer['answer_status']=='PARTIAL_EVIDENCE'
    assert '一致性尚未建立' in answer['summary_zh']


def test_question_mismatch_and_frozen_scope_drift_are_rejected(tmp_path):
    _,authority,facts,pin=fixture(tmp_path)
    with pytest.raises(ValueError,match='question_mismatch'):
        build_answer('another question',authority=authority,facts=facts,intake_pin=pin)
    pin['sha256']='0'*64
    with pytest.raises(ValueError,match='hash_drift'):
        build_answer('fixture question',authority=authority,facts=facts,intake_pin=pin)


def test_other_endpoint_does_not_answer_viability_question(tmp_path):
    _,authority,facts,pin=fixture(tmp_path)
    # Scope is a different frozen question, not an edit to the reviewed fact.
    p=tmp_path/'other_intake.json'
    original=json.loads(open(pin['path']).read());original['research_intent']['outcome_entities']=['apoptosis']
    original['search_concepts'][-1]['text']='apoptosis';atomic(p,original)
    answer=build_answer('fixture question',authority=authority,facts=facts,intake_pin={'path':str(p),'sha256':file_hash(p)})
    assert not answer['evidence_rows'] and len(answer['related_endpoint_rows'])==1


def test_B_annotations_outside_A_do_not_affect_answer(tmp_path):
    records,authority,facts,pin=fixture(tmp_path)
    before=build_answer('fixture question',authority=authority,facts=facts,intake_pin=pin)
    atomic(tmp_path/'B_annotations.json',{'Gold':True,'score':0,'notes':'reject all'})
    records[0]['B_annotations']={'score':0,'Gold':False}
    assert build_answer('fixture question',authority=authority,facts=facts,intake_pin=pin)==before


def test_only_authenticated_full_comparability_can_support_conditional_comparison(tmp_path):
    from tests.test_system_a_layered_v2 import execute
    records=[drug_record(tmp_path/'a',index=0),drug_record(tmp_path/'b',index=1,direction='increased')]
    records,authority,transport,invoke,admission,gates,dispatch=execute(tmp_path,records=records)
    publisher=PublicationStore(tmp_path/'results',authority)
    snapshot=publisher.publish_facts(records)
    answer=build_answer('fixture question',authority=authority,facts=snapshot['experimental_facts'],
        decisions=dispatch['decisions'],intake_pin=intake(tmp_path))
    assert dispatch['decisions'][0]['status']=='FORMAL_CONFLICT_CONFIRMED',dispatch
    assert answer['answer_status']=='SUPPORTED_WITHIN_REVIEWED_COMPARISONS',answer
    assert len(answer['comparisons'])==1 and answer['comparisons'][0]['caveats']
    fake=deepcopy(dispatch['decisions']);fake[0]['caveats']=[]
    assert not build_answer('fixture question',authority=authority,facts=snapshot['experimental_facts'],
        decisions=fake,intake_pin=intake(tmp_path))['comparisons']


def test_combination_fact_is_retained_without_single_agent_attribution(tmp_path):
    _,authority,facts,pin=fixture(tmp_path,lambda e:e['ExperimentalObservationV3'].update(combination_mode='concurrent'))
    answer=build_answer('fixture question',authority=authority,facts=facts,intake_pin=pin)
    assert not answer['evidence_rows']
    assert answer['scope_pending_rows'][0]['combination_effect']


@pytest.mark.parametrize('raw',['varying concentrations','10 and 20 μM','10–20 μM','10','not reported'])
def test_unresolved_dose_lists_or_absent_units_do_not_become_single_dose(raw):
    assert quantity(raw,'dose')['status']=='UNRESOLVED_RAW'


def test_quantity_zero_and_units_are_explicit_not_inferred():
    assert quantity(None,'dose')['status']=='UNKNOWN'
    assert quantity('0 nM','dose')['normalized_value']=='0.000'
    assert quantity('1 mM','dose')['normalized_value']=='1000'
    assert quantity('24 h','time')['normalized_value']=='24'
