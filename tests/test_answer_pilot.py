"""The first five gate is persistent and cannot become a paper selection cap."""
import json
from types import SimpleNamespace

import pytest

from code_engine.research.answer_pilot import PilotGate, select_pilot
from code_engine.research.work_queue import WorkQueue
from code_engine.research.storage import atomic, file_hash


def queue_fixture(tmp_path,count=9):
    queue=WorkQueue(tmp_path/'queue.sqlite')
    for i in range(count):
        source={'identity':{'pmcid':f'PMC{i+1000}'},'binding':{'source_sha256':str(i)*64}}
        key=queue.put('paper',source)
        queue.prioritize('paper',key,{'priority':i,'queue_action':'retain'})
    return queue


def settle(queue,tmp_path,ids,*,contract=False,source_errors=0):
    for row in queue.claim('paper',100,identities=ids):
        package={'terminal_state':'EXHAUSTIVE_RECORD_BATCH_COMPLETED','reason':'synthetic controller fixture',
            'run_manifest':{'exhaustive_scientific_inclusion':([
                {'scope_level':'observation','assessment_state':'INVALID_ASSESSMENT'}] if contract else []),
                'machine_admission_summary':{'observations':[
                    {'observation_id':str(i),'reason':'core_component_not_literal_source_bound:factors.raw_text'} for i in range(source_errors)]}}}
        path=tmp_path/(row['identity']+'.json');atomic(path,package)
        queue.settle('paper',row['identity'],'DONE',{'package':{'path':str(path),'sha256':file_hash(path)}})


def test_first_five_follow_priority_and_leave_all_other_work_pending(tmp_path):
    queue=queue_fixture(tmp_path,25)
    gate=PilotGate(tmp_path/'pilot',queue)
    assert [r['source_identity']['pmcid'] for r in gate.selection['selection']]==[f'PMC{i+1000}' for i in range(5)]
    assert gate.evaluate(valid_fact_count=0)['status']=='COLLECTING'
    settle(queue,tmp_path,gate.identities)
    assert gate.evaluate(valid_fact_count=1)['status']=='PASSED'
    assert queue.snapshot()['paper']=={'DONE':5,'PENDING':20}
    assert len(queue.claim('paper',20))==20


def test_resume_uses_same_five_not_five_more_and_saved_pass_is_not_trusted(tmp_path):
    queue=queue_fixture(tmp_path)
    gate=PilotGate(tmp_path/'pilot',queue);ids=gate.identities
    queue.claim('paper',1,identities=ids);queue.recover()
    assert PilotGate(tmp_path/'pilot',queue).identities==ids
    atomic(tmp_path/'pilot/evaluation.json',{'status':'PASSED','current_verified_fact_count':999})
    assert gate.evaluate(valid_fact_count=0)['status']=='COLLECTING'
    settle(queue,tmp_path,ids)
    assert gate.evaluate(valid_fact_count=0)['status']=='BLOCKED'
    assert queue.snapshot()['paper']['PENDING']==4


@pytest.mark.parametrize('fault',['contract','binding','package_pin','selection_pin'])
def test_systemic_failures_block_expansion(tmp_path,fault):
    queue=queue_fixture(tmp_path);gate=PilotGate(tmp_path/'pilot',queue)
    settle(queue,tmp_path,gate.identities,contract=fault=='contract',source_errors=2 if fault=='binding' else 0)
    if fault=='package_pin':
        path=tmp_path/(gate.identities[0]+'.json');path.write_text('{}')
        with pytest.raises(ValueError,match='package_pin_drift'):gate.evaluate(valid_fact_count=1)
    elif fault=='selection_pin':
        path=tmp_path/'pilot/selection.json';value=json.loads(path.read_text());value['selection']=[];atomic(path,value)
        with pytest.raises(ValueError,match='selection_hash_drift'):PilotGate(tmp_path/'pilot',queue)
    else:assert gate.evaluate(valid_fact_count=1)['status']=='BLOCKED'
    assert queue.snapshot()['paper']['PENDING']==4


def test_quarantined_and_unparseable_sources_are_not_replaced_by_successful_papers(tmp_path):
    queue=queue_fixture(tmp_path)
    selected=select_pilot(queue,allowed_source=lambda s:'quarantined' if s['identity']['pmcid']=='PMC1000' else None)
    assert len(selected['selection'])==5
    assert selected['excluded_from_pilot_not_from_queue'][0]['reason']=='quarantined'
    assert queue.snapshot()['paper']=={'PENDING':9}


def test_readonly_pilot_selection_does_not_construct_or_mutate_queue(tmp_path):
    queue=queue_fixture(tmp_path)
    before=file_hash(queue.path)
    select_pilot(SimpleNamespace(path=queue.path))
    assert file_hash(queue.path)==before


def test_scientifically_missing_links_do_not_become_global_technical_failure(tmp_path):
    queue=queue_fixture(tmp_path);gate=PilotGate(tmp_path/'pilot',queue)
    for row in queue.claim('paper',5,identities=gate.identities):
        package={'terminal_state':'EXHAUSTIVE_RECORD_BATCH_COMPLETED','reason':'insufficient scientific evidence',
            'run_manifest':{'machine_admission_summary':{'observations':[
                {'observation_id':str(i),'fact_gate':{'reasons':['fact_explicit_measurement_result_link_missing']}}
                for i in range(2)]}}}
        path=tmp_path/(row['identity']+'.json');atomic(path,package)
        queue.settle('paper',row['identity'],'DONE',{'package':{'path':str(path),'sha256':file_hash(path)}})
    result=gate.evaluate(valid_fact_count=1)
    assert result['status']=='PASSED' and not result['source_binding_failures']
