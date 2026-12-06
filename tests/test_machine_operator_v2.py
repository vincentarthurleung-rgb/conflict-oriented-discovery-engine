"""Versioned A operator actions and read-only result views; no paid transport."""
import copy
import json
from pathlib import Path
import socket

import pytest

from code_engine.research.storage import atomic, digest, file_hash, RunStore
from code_engine.research.machine_authority import MachineAuthority
from code_engine.research.machine_policy import POLICY_V2
from code_engine.research.machine_operator import queue_items, submit, read_results, operator_authority
from code_engine.research.machine_publication import PublicationStore
from code_engine.research.machine_pipeline import prepare_records, evidence_for
from tests.test_system_a_machine_pipeline import synthetic_record, model_call
from tests.test_system_a_layered_v2 import identity_pin, ReviewTransportV2
from tests.test_unified_research_cli import config, controls


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    def deny(*a, **kw):raise AssertionError('NO_NETWORK_OR_PAID_TRANSPORT')
    monkeypatch.setattr(socket.socket, 'connect', deny)
    monkeypatch.setattr(socket, 'getaddrinfo', deny)


def setup_case(tmp_path, *, fault=None):
    pin=identity_pin(tmp_path)
    path,cfg=config(tmp_path)
    cfg['models']['machine_scientific_review']=copy.deepcopy(cfg['models']['builder_v4'])
    cfg['scientific_policy']={'id':POLICY_V2['id'],'sha256':digest(POLICY_V2)}
    cfg['scientific_identity_resources']=pin
    atomic(path,cfg)
    control=controls(execution_profile='machine-reviewed-v2', execution_config=str(path))
    store=RunStore(tmp_path/'research','CASE')
    run=store.create('Synthetic source-bound engineering case',control)
    authority=MachineAuthority(store.case/'.machine_authority_offline',fixture=True,
        policy_id=POLICY_V2['id'],identity_resources=pin)
    record=synthetic_record(tmp_path/'paper',0,'decreased')
    transport=ReviewTransportV2(fault)
    call=model_call(tmp_path/'raw',transport)
    with authority.active():admission=prepare_records([record],call,tmp_path/'admission')
    return store.case,run,authority,record,admission,path


def tree_pins(root):
    return {str(p.relative_to(root)):file_hash(p) for p in root.rglob('*') if p.is_file()}


def test_results_read_is_v2_authenticated_and_creates_or_retires_nothing(tmp_path):
    case,run,authority,record,admission,_=setup_case(tmp_path)
    publisher=PublicationStore(case/'machine_results_offline',authority)
    assert publisher.publish_facts([record])['layer_counts']['reviewed_experimental_facts']==1
    before=tree_pins(case)
    result=read_results(case,fixture=True)
    assert result['mode']=='READ_ONLY' and result['policy_id']==POLICY_V2['id']
    assert result['layer_counts']['reviewed_experimental_facts']==1
    assert result['experimental_facts'][0]['causal_eligible'] is False
    assert tree_pins(case)==before
    assert read_results(case,fixture=True)==result
    assert tree_pins(case)==before


def test_results_no_database_does_not_create_one_or_snapshot(tmp_path):
    case,run,authority,record,admission,_=setup_case(tmp_path)
    before=tree_pins(case)
    result=read_results(case,fixture=True)
    assert result['layer_counts']['reviewed_experimental_facts']==0
    assert result['mode']=='READ_ONLY'
    assert tree_pins(case)==before


def test_fact_pending_uses_v2_schema_and_manual_never_becomes_machine_consensus(tmp_path):
    case,run,authority,record,admission,_=setup_case(tmp_path,fault='fact_disagreement')
    row=admission['observations'][0]
    assert row['fact_status']=='PENDING_REVIEW'
    assert len(row['review_items'])==1
    item=row['review_items'][0]
    assert item['kind']=='fact' and item['binding']==authority.bindings[record['record_key']]
    PublicationStore(case/'machine_results_offline',authority).pending(admission['pending_review'])
    before=tree_pins(case)
    queued=queue_items(case,fixture=True)
    assert tree_pins(case)==before
    assert queued[0]['policy_id']==POLICY_V2['id']
    assert queued[0]['required_criteria']==POLICY_V2['required_fact_checks']
    assert 'applicability' in queued[0]['review_schema']['properties']
    review=row['fact_review']['reviews'][0]
    target=tmp_path/'manual.json';atomic(target,{'queue_item_id':queued[0]['queue_item_id'],'review':review})
    result=submit(case,target,'SYNTHETIC_OPERATOR',fixture=True)
    current=operator_authority(case,fixture=True)
    assert current.verify(result['authorization'],kind='fact',binding=item['binding'])
    assert not current.has_machine_consensus(result['authorization'])
    assert result['human_gold'] is False


def test_new_process_authority_preserves_published_fact_without_registration(tmp_path):
    case,run,authority,record,admission,_=setup_case(tmp_path)
    root=case/'machine_results_offline'
    first=PublicationStore(root,authority).publish_facts([record])
    assert first['layer_counts']['reviewed_experimental_facts']==1
    restored=MachineAuthority(authority.root,fixture=True,policy_id=authority.policy_id,
        identity_resources=authority.identity_resources,policy_binding=authority.policy_binding)
    assert restored.bindings=={}
    snapshot=PublicationStore(root,restored).publish([])
    assert snapshot['experimental_facts']==first['experimental_facts']
    assert snapshot['fact_history_count']==1
    assert restored.bindings=={}
    assert snapshot['experimental_facts'][0]['causal_eligible'] is False


def test_v2_retained_fact_review_reuses_original_authorization(tmp_path):
    case,run,authority,record,admission,_=setup_case(tmp_path)
    first=copy.deepcopy(record['experimental_fact_authorization'])
    transport=ReviewTransportV2()
    invoke=model_call(tmp_path/'resume-raw',transport)
    restored=MachineAuthority(authority.root,fixture=True,policy_id=authority.policy_id,
        identity_resources=authority.identity_resources,policy_binding=authority.policy_binding)
    with restored.active():
        resumed=prepare_records([record],invoke,tmp_path/'resume-admission')
    assert resumed['observations'][0]['fact_status']=='ADMITTED_EXPERIMENTAL_FACT'
    assert resumed['observations'][0]['fact_review']['reused_authenticated_review']
    assert record['experimental_fact_authorization']==first
    assert all(payload['kind']!='fact' for payload in transport.sends)


def test_applicability_operator_schema_and_both_source_not_applicable_guard(tmp_path):
    case,run,authority,record,admission,_=setup_case(tmp_path)
    evidence=[{'review_evidence_id':ep+':quote','endpoint':ep,'anchor_id':'quote','text':'No intervention','source_sha256':'a'*64} for ep in ('a','b')]
    candidate={'applicability_plan':{'factors':[{'factor_id':'dose'}]}}
    item={'kind':'applicability','binding':{'plan_identity':'SYNTHETIC_PLAN'}, 'evidence':evidence,'factor_ids':[],'candidate':candidate}
    PublicationStore(case/'machine_results_offline',authority).pending([{'pair_id':'pair','review_items':[item]}])
    queued=queue_items(case,fixture=True)[0]
    assert queued['required_criteria']==POLICY_V2['required_applicability_checks']
    refs=[e['review_evidence_id'] for e in evidence]
    review={'criteria':[{'name':name,'status':'PASS','rationale':'Synthetic explicit evidence','evidence_refs':refs} for name in queued['required_criteria']],
        'factors':[],'overall':'PASS','link_proposals':[],
        'applicability':[{'factor_id':'dose','applicability':'not_applicable','evidence_refs':['a:quote']}]}
    target=tmp_path/'manual.json';atomic(target,{'queue_item_id':queued['queue_item_id'],'review':review})
    with pytest.raises(ValueError,match='not_applicable_requires_both_sources'):
        submit(case,target,'SYNTHETIC_OPERATOR',fixture=True)
    review['applicability'][0]['evidence_refs']=refs
    atomic(target,{'queue_item_id':queued['queue_item_id'],'review':review})
    result=submit(case,target,'SYNTHETIC_OPERATOR',fixture=True)
    current=operator_authority(case,fixture=True)
    assert current.verify(result['authorization'],kind='applicability',binding=item['binding'])
    assert not current.has_machine_consensus(result['authorization'])


def test_policy_config_or_pending_drift_cannot_issue_or_read_as_v1(tmp_path):
    case,run,authority,record,admission,path=setup_case(tmp_path,fault='fact_disagreement')
    publisher=PublicationStore(case/'machine_results_offline',authority)
    publisher.pending([{'observation_id':record['record_key'],'review_items':[{'kind':'fact',
        'binding':authority.bindings[record['record_key']],'factor_ids':[],'evidence':evidence_for(record,'observation')}]}])
    pending=case/'machine_results_offline/pending_review.json'
    doc=json.loads(pending.read_text());doc['policy_sha256']='0'*64;atomic(pending,doc)
    before=tree_pins(case)
    with pytest.raises(ValueError,match='pending_policy_binding_mismatch'):queue_items(case,fixture=True)
    assert tree_pins(case)==before
    config=json.loads(path.read_text());config['scientific_policy']['sha256']='0'*64;atomic(path,config)
    with pytest.raises(ValueError,match='binding_required'):read_results(case,fixture=True)
    assert tree_pins(case)==before


def test_cli_a_results_uses_read_only_v2_projection(tmp_path,capsys):
    from code_engine.cli.research import main
    case,run,authority,record,admission,_=setup_case(tmp_path)
    PublicationStore(case/'machine_results_offline',authority).publish_facts([record])
    before=tree_pins(case)
    assert main(['a-results','--root',str(case.parent),'--case-id',case.name,'--offline'])==0
    result=json.loads(capsys.readouterr().out)
    assert result['mode']=='READ_ONLY' and result['layer_counts']['reviewed_experimental_facts']==1
    assert tree_pins(case)==before
