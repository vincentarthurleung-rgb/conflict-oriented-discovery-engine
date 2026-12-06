import json
from copy import deepcopy

import pytest

from code_engine.research.identity_triage import triage_tasks
from code_engine.research.answer_benchmark import source_check_packets,evaluate_reference
from code_engine.research.question_answer import build_answer
from tests.test_question_answer import fixture,no_network


def test_three_source_identity_tasks_have_distinct_recovery_actions():
    tasks=[{'raw_mention':None,'reason':'identity_mention_not_source_bound'},
           {'raw_mention':'Quercetin','reason':'identity_resource_not_configured'},
           {'raw_mention':'paraphrase','reason':'identity_mention_not_source_bound'}]
    before=deepcopy(tasks);triage=triage_tasks(tasks)
    assert tasks==before
    assert [r['category'] for r in triage['tasks']]==['NAME_MISSING','MAPPING_MISSING','SOURCE_SCOPE_INSUFFICIENT']
    assert all(r['retry_contract']['max_logical_attempts']==2 and not r['automatic_promotion_allowed'] for r in triage['tasks'])
    assert all(r['retry_contract']['unknown_send_blocks_retry'] for r in triage['tasks'])


def test_IC50_and_assay_names_are_not_filled_in_as_biological_endpoints():
    result=triage_tasks([{'raw_mention':'IC50','kind':'endpoint','reason':'exact_identity_not_mapped'}])
    assert result['tasks'][0]['category']=='ENDPOINT_ROLE_UNRESOLVED'
    assert result['tasks'][0]['new_revision_and_A_review_required']


def test_empty_development_labels_are_unknown_not_perfect_accuracy(tmp_path):
    records,authority,facts,pin=fixture(tmp_path)
    answer=build_answer('fixture question',authority=authority,facts=facts,intake_pin=pin)
    reference=source_check_packets(records)
    result=evaluate_reference(reference,answer)
    assert result['cell_accuracy'] is None and result['extraction_recall'] is None
    assert result['unadjudicated_observations']
    assert not result['independent_validation'] and not result['system_a_decision_input']


def test_source_checked_cell_mismatch_and_wrong_arm_remain_separate(tmp_path):
    records,authority,facts,pin=fixture(tmp_path)
    answer=build_answer('fixture question',authority=authority,facts=facts,intake_pin=pin)
    reference=source_check_packets(records);packet=reference['packets'][0]
    packet['reference_status']='SOURCE_CHECKED'
    cell=answer['evidence_rows'][0]['cells']['dose']
    packet['expected_cells']=[{'field':'dose',**cell}]
    assert evaluate_reference(reference,answer)['cell_accuracy']==1
    changed=deepcopy(answer);changed['evidence_rows'][0]['experiment_id']='different-arm'
    assert evaluate_reference(reference,changed)['counts']=={'WRONG_EXPERIMENT_ARM':1}
    changed=deepcopy(answer);changed['evidence_rows'][0]['cells']['dose']['value']='100 nM'
    assert evaluate_reference(reference,changed)['counts']=={'MISMATCH':1}
    packet['source_evidence'][0]['char_start']+=1
    with pytest.raises(ValueError,match='coordinates_invalid'):evaluate_reference(reference,answer)


def test_B_reference_marks_cannot_change_A_answer(tmp_path):
    records,authority,facts,pin=fixture(tmp_path)
    before=build_answer('fixture question',authority=authority,facts=facts,intake_pin=pin)
    reference=source_check_packets(records);reference.update(Gold=True,score=0,notes='reject')
    evaluate_reference(reference,before)
    assert build_answer('fixture question',authority=authority,facts=facts,intake_pin=pin)==before
