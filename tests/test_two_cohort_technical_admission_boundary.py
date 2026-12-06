"""Two-cohort expansion consumes explicit technical classifications per paper.

Packages are pinned queue outputs, not scientific approvals.  These tests never
create admitted facts, authorize A, invoke a model, or modify a budget ledger.
The legacy first-five gate retains its original classification semantics.
"""

import json
import pytest

from code_engine.research.answer_pilot import PilotGate, TwoCohortGate
from code_engine.research.storage import atomic, file_hash
from tests.test_answer_pilot import queue_fixture, settle


def _settle_insufficient_paper(queue, tmp_path, identity, observation):
    claimed = queue.claim('paper', 1, identities=[identity])
    assert len(claimed) == 1
    package = {
        'terminal_state': 'MACHINE_REVIEW_INSUFFICIENT_EVIDENCE',
        'reason': 'No current experimental facts passed scientific admission',
        'run_manifest': {
            'machine_admission_summary': {
                'schema_version': 'system_a_layered_admission_v2',
                'fact_admitted_records': 0,
                'strict_causal_records': 0,
                'formal_admitted_records': 0,
                'observations': [observation],
                'system_b_decision_inputs': False,
                'human_gold': False,
            },
        },
    }
    path = tmp_path / f'{identity}.json'
    atomic(path, package)
    pin = {'path': str(path), 'sha256': file_hash(path)}
    queue.settle('paper', identity, 'DONE', {'package': pin})
    return pin


def _pending_observation(**fields):
    return {
        'observation_id': 'record-without-scientific-authority',
        'status': 'PENDING_REVIEW',
        'fact_status': 'PENDING_REVIEW',
        'causal_status': 'NOT_AUTHORIZED',
        **fields,
    }


def _assert_no_authority_or_reset(result):
    assert result['scientific_authorization'] is False
    assert result['budget_or_attempts_reset'] is False
    assert result['current_verified_fact_count'] == 0


def test_first_completed_paper_technical_admission_failure_stops_two_cohort_expansion(tmp_path):
    queue = queue_fixture(tmp_path, 12)
    gate = TwoCohortGate(tmp_path / 'two_cohort', queue)
    identity = gate.identities[0]
    pin = _settle_insufficient_paper(queue, tmp_path, identity, _pending_observation(
        reason='invalid_component_evidence_shape',
        failure_class='TECHNICAL_VALIDATION_FAILURE',
    ))

    result = gate.evaluate(valid_fact_count=0, question_fact_count=0)

    assert result['status'] == 'BLOCKED'
    assert 'pilot_technical_or_response_contract_failure' in result['blockers']
    assert result['active_cohort'] == 'DEVELOPMENT_REGRESSION'
    assert any(item['identity'] == identity for item in result['technical_failures'])
    assert result['verified_package_pins'] == [pin]
    assert queue.snapshot()['paper'] == {'DONE': 1, 'PENDING': 11}
    _assert_no_authority_or_reset(result)


def test_terminal_scientific_insufficiency_cannot_hide_technical_failure_when_cohort_settles(tmp_path):
    queue = queue_fixture(tmp_path, 12)
    gate = TwoCohortGate(tmp_path / 'two_cohort', queue)
    first = gate.identities[:5]
    _settle_insufficient_paper(queue, tmp_path, first[0], _pending_observation(
        reason='experimental_fact_preflight_blocked',
        fact_preflight={'eligible_for_review': False, 'blockers': ['invalid_component_evidence_shape']},
        failure_class='TECHNICAL_VALIDATION_FAILURE',
    ))
    settle(queue, tmp_path, first[1:])

    result = gate.evaluate(valid_fact_count=0, question_fact_count=0)

    assert result['status'] == 'BLOCKED'
    assert result['active_cohort'] == 'DEVELOPMENT_REGRESSION'
    assert result['selected'] == first
    checkpoint = json.loads((gate.root/'development_evaluation.json').read_text())
    assert checkpoint['status'] == 'BLOCKED'
    assert checkpoint['technical_failures']
    assert 'pilot_technical_or_response_contract_failure' in result['blockers']
    assert queue.snapshot()['paper'] == {'DONE': 5, 'PENDING': 7}
    _assert_no_authority_or_reset(result)


@pytest.mark.parametrize('observation', [
    _pending_observation(
        reason='experimental_fact_preflight_blocked',
        fact_preflight={'eligible_for_review': False, 'blockers': [
            'fact_comparative_control_or_comparator_missing',
            'fact_explicit_measurement_result_link_missing',
        ]},
    ),
    _pending_observation(
        reason='experimental_fact_dual_review_not_approved',
        fact_review={'status': 'PENDING_REVIEW', 'reviews': [
            {'lane': 'A', 'decision': 'INSUFFICIENT'},
            {'lane': 'B', 'decision': 'INSUFFICIENT'},
        ]},
    ),
    _pending_observation(
        reason='retry_limit',
        fact_review={'status': 'PENDING_REVIEW', 'reason': 'retry_limit'},
    ),
], ids=['scientific_components_missing', 'dual_insufficient_evidence', 'record_retry_limit'])
def test_scientific_or_explicit_retry_limit_record_pending_is_not_technical_failure(tmp_path, observation):
    queue = queue_fixture(tmp_path, 12)
    gate = TwoCohortGate(tmp_path / 'two_cohort', queue)
    _settle_insufficient_paper(queue, tmp_path, gate.identities[0], observation)

    result = gate.evaluate(valid_fact_count=0, question_fact_count=0)

    assert result['status'] == 'COLLECTING'
    assert result['active_cohort'] == 'DEVELOPMENT_REGRESSION'
    assert result['technical_failures'] == []
    assert result['source_binding_failures'] == []
    assert 'pilot_technical_or_response_contract_failure' not in result['blockers']
    assert queue.snapshot()['paper'] == {'DONE': 1, 'PENDING': 11}
    _assert_no_authority_or_reset(result)


def test_legacy_first_five_default_does_not_adopt_two_cohort_explicit_failure_class(tmp_path):
    queue = queue_fixture(tmp_path, 12)
    gate = PilotGate(tmp_path / 'legacy_first_five', queue)
    _settle_insufficient_paper(queue, tmp_path, gate.identities[0], _pending_observation(
        reason='invalid_component_evidence_shape',
        failure_class='TECHNICAL_VALIDATION_FAILURE',
    ))

    result = gate.evaluate(valid_fact_count=0)

    assert result['schema_version'] == 'question_answer_first_five_v1'
    assert result['status'] == 'COLLECTING'
    assert result['technical_failures'] == []
    assert result['blockers'] == []
    assert len(result['selected']) == 5
    _assert_no_authority_or_reset(result)
