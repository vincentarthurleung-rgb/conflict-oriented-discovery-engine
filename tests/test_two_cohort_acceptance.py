"""Two sequential cohorts are validation gates, not a publication quota."""
import json

from code_engine.research.answer_pilot import TwoCohortGate
from code_engine.research.storage import atomic, file_hash
from tests.test_answer_pilot import queue_fixture, settle


def test_two_cohorts_keep_original_order_and_require_question_evidence(tmp_path):
    queue=queue_fixture(tmp_path,25)
    gate=TwoCohortGate(tmp_path/'pilot',queue)
    assert [r['source_identity']['pmcid'] for r in gate.selection['selection']]==[f'PMC{i+1000}' for i in range(10)]
    assert gate.active_identities==gate.identities[:5]
    settle(queue,tmp_path,gate.identities[:5])
    value=gate.evaluate(valid_fact_count=0,question_fact_count=0)
    assert value['status']=='COLLECTING' and value['active_cohort']=='GENERALIZATION'
    assert gate.active_identities==gate.identities[5:]
    settle(queue,tmp_path,gate.identities[5:])
    value=gate.evaluate(valid_fact_count=3,question_fact_count=0)
    assert value['status']=='BLOCKED' and 'no_current_question_supported_fact' in value['blockers']
    assert gate.evaluate(valid_fact_count=3,question_fact_count=1)['status']=='PASSED'
    assert queue.snapshot()['paper']=={'DONE':10,'PENDING':15}
    assert TwoCohortGate(tmp_path/'pilot',queue).identities==gate.identities


def test_first_technical_failure_stops_without_consuming_rest_of_cohort(tmp_path):
    queue=queue_fixture(tmp_path,12)
    gate=TwoCohortGate(tmp_path/'pilot',queue)
    row=queue.claim('paper',5,identities=gate.active_identities)[0]
    package={'terminal_state':'PARTIAL_RESOURCE_STOP','reason':'window incomplete',
             'run_manifest':{'fulltext_coverage':{'PMC1000':{'window_states':{
                 'win':{'quality_v2':{'status':'failed_validation','reason':'nested schema_version missing'}}}}}}}
    path=tmp_path/'failed.json';atomic(path,package)
    queue.settle('paper',row['identity'],'FAILED',{'package':{'path':str(path),'sha256':file_hash(path)}})
    value=gate.evaluate(valid_fact_count=0,question_fact_count=0)
    assert value['status']=='BLOCKED'
    assert value['technical_failures'][0]['reason']=='nested schema_version missing'
    queue.release_leases(reason='two_cohort_validation_stopped')
    assert queue.snapshot()['paper']=={'FAILED':1,'PENDING':11}
    assert not any(row['state']=='LEASED' for row in queue.rows('paper'))


def test_saved_pass_and_wrong_pins_do_not_release_second_cohort(tmp_path):
    import pytest
    queue=queue_fixture(tmp_path,10);gate=TwoCohortGate(tmp_path/'pilot',queue)
    atomic(tmp_path/'pilot/evaluation.json',{'status':'PASSED'})
    assert gate.evaluate(valid_fact_count=999,question_fact_count=999)['status']=='COLLECTING'
    settle(queue,tmp_path,gate.identities[:1])
    row=next(row for row in queue.rows('paper') if row['state']=='DONE')
    path=json.loads(row['result'])['package']['path']
    with open(path,'a') as stream: stream.write(' ')
    with pytest.raises(ValueError,match='pin_drift'):
        gate.evaluate(valid_fact_count=999,question_fact_count=999)


def test_explicit_source_constraint_is_not_a_fake_technical_pass(tmp_path):
    queue=queue_fixture(tmp_path,10);gate=TwoCohortGate(tmp_path/'pilot',queue)
    settle(queue,tmp_path,gate.identities)
    assert gate.evaluate(valid_fact_count=0,question_fact_count=0)['status']=='BLOCKED'
