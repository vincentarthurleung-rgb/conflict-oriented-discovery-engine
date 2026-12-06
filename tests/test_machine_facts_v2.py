"""Fact admission uses genuine controlled dual review with fake transport only."""
from copy import deepcopy
import hashlib
import json
import socket

import pytest

from code_engine.research.machine_authority import MachineAuthority
from code_engine.research.machine_facts import build_fact_payload, validate_experimental_fact
from code_engine.research.machine_pipeline import evidence_for
from code_engine.research.machine_review import dual_review
from code_engine.research.storage import atomic, file_hash
from tests.test_system_a_machine_pipeline import synthetic_record, ReviewTransport, model_call


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    def denied(*args, **kwargs):
        raise AssertionError('NO_NETWORK_OR_MODEL_CALLS')
    monkeypatch.setattr(socket.socket, 'connect', denied)
    monkeypatch.setattr(socket, 'getaddrinfo', denied)


def authorize(tmp_path, record, *, fault=None, policy='machine-dual-review-v2'):
    store = MachineAuthority(tmp_path / 'authority', fixture=True, policy_id=policy)
    with store.active():
        binding = store.register(record)
        candidate = json.loads(record['core'].read_text())
        review = dual_review('fact' if store.policy['version'] == 2 else 'core', binding, candidate,
            evidence_for(record, 'observation'), model_call(tmp_path / 'raw', ReviewTransport(fault)), store, record['record_key'])
    if review.get('authorization'):
        record['experimental_fact_authorization'] = review['authorization']
    return store, review


def edit(record, update):
    envelope = json.loads(record['core'].read_text())
    update(envelope['ExperimentalObservationV3'], envelope['ExperimentalCore'])
    atomic(record['core'], envelope)


def test_unmapped_identity_and_missing_dose_time_do_not_block_reviewed_fact(tmp_path):
    record = synthetic_record(tmp_path / 'record', 0, 'decreased')
    def unknowns(formal, core):
        formal['interventions'][0].update(dose_raw=None, duration_raw=None)
    edit(record, unknowns)
    store, review = authorize(tmp_path, record)
    gate = validate_experimental_fact(record, store, review)
    assert gate['eligible'], gate
    payload = build_fact_payload(record, store)
    assert payload['limitations'] == ['dose_unknown_limits_stratified_analysis', 'time_unknown_limits_stratified_analysis']
    assert not payload['causal_eligible'] and not payload['conflict_eligible'] and not payload['publication_eligible']
    assert not payload['cross_publication_reuse_authorized']
    assert payload['ExperimentalObservationV3']['candidate_relation']['subject_mention'] == 'AKT1'
    assert payload['source_bindings'] == [store.bindings[gate['observation_id']]]
    assert build_fact_payload(record, store) == payload
    record.update(system_b_score=0, Gold=True, dev_notes='forged arbitrary B annotation')
    assert build_fact_payload(record, store) == payload


@pytest.mark.parametrize('failure,expected', [
    ('measurement_link', 'fact_explicit_measurement_result_link_missing'),
    ('factor_link', 'fact_explicit_intervention_measurement_link_missing'),
    ('comparator_link', 'fact_explicit_result_comparator_link_missing'),
    ('comparator', 'fact_comparative_result_comparator_missing'),
    ('raw_component', 'fact_component_not_literal_source_bound:measurements.method_raw'),
    ('nonexperimental', 'fact_observation_type_not_experimental'),
    ('background', 'fact_not_current_study_experiment'),
])
def test_review_pass_cannot_replace_required_facts_or_typed_links(tmp_path, failure, expected):
    record = synthetic_record(tmp_path / 'record', 0, 'decreased')
    def mutate(formal, core):
        if failure.endswith('_link'):
            relation = {'measurement_link': 'measurement_produces_result', 'factor_link': 'factor_applies_to_measurement',
                        'comparator_link': 'result_compared_against_factor'}[failure]
            core['linkages'] = [link for link in core['linkages'] if link['relation_type'] != relation]
            core['revision']['linkage_record_ids'] = [link['linkage_id'] for link in core['linkages']]
        elif failure == 'comparator':
            core['results'][0].update(comparison_factor_refs=[], baseline_ref=None)
            core['linkages'] = [link for link in core['linkages'] if link['relation_type'] not in ('result_compared_against_factor', 'result_uses_baseline')]
            core['revision']['linkage_record_ids'] = [link['linkage_id'] for link in core['linkages']]
        elif failure == 'raw_component':
            core['measurements'][0]['method_raw'] = 'UNSUPPORTED METHOD'
        elif failure == 'nonexperimental':
            core['revision']['observation_type'] = 'non_experimental_claim'
        elif failure == 'background':
            formal['statement_role'] = 'background'
    edit(record, mutate)
    store, review = authorize(tmp_path, record)
    gate = validate_experimental_fact(record, store, review)
    assert not gate['eligible']
    assert expected in gate['reasons'], gate
    with pytest.raises(ValueError, match='experimental_fact_not_admitted'):
        build_fact_payload(record, store)


def test_descriptive_measurement_needs_no_intervention_or_control(tmp_path):
    record = synthetic_record(tmp_path / 'record', 0, 'decreased')
    text = 'TP53 abundance was detected by immunoblotting in human cultured cells.'
    article = json.loads(open(record['source']['article_path']).read())
    article['sections'][0]['text'] = text
    atomic(record['source']['article_path'], article)
    source_sha = file_hash(record['source']['article_path'])
    record['source']['binding']['source_sha256'] = source_sha
    def descriptive(formal, core):
        formal['provenance']['fulltext_source_hash'] = source_sha
        formal['interventions'] = []
        formal['experiment'].update(control_arm_raw=None, comparison_arm_raw=None)
        formal['observation'].update(comparison_raw=None, observed_result='TP53 abundance was detected')
        formal['candidate_relation'].update(lexical_direction='unclear', relation_raw=None)
        for span in formal['provenance']['evidence_spans']:
            span.update(text=text, text_hash=hashlib.sha256(text.encode()).hexdigest(), char_start=0, char_end=len(text))
        core['revision']['observation_type'] = 'descriptive_measurement'
        core['factors'] = []
        core['revision']['experimental_factor_ids'] = []
        core['linkages'] = [link for link in core['linkages'] if link['relation_type'] in ('measurement_produces_result', 'observation_belongs_to_experiment_scope')]
        core['revision']['linkage_record_ids'] = [link['linkage_id'] for link in core['linkages']]
        core['results'][0].update(direction=None, sign=None, comparison_factor_refs=[], baseline_ref=None, qualitative_result='TP53 abundance was detected')
    edit(record, descriptive)
    formal = json.loads(record['core'].read_text())['ExperimentalObservationV3']
    packet = json.loads(record['packet'].read_text())
    packet['evidence_spans'] = [{**formal['provenance']['evidence_spans'][0], 'section_index': 0}]
    atomic(record['packet'], packet)
    store, review = authorize(tmp_path, record)
    gate = validate_experimental_fact(record, store, review)
    assert gate['eligible'], gate
    assert not build_fact_payload(record, store)['causal_eligible']


def test_two_distinct_groups_same_role_use_v2_group_cardinality(tmp_path):
    record = synthetic_record(tmp_path / 'record', 0, 'decreased')
    def comparison(formal, core):
        formal['interventions'] = []
        core['revision']['observation_type'] = 'observational_comparison'
        for factor in core['factors']:
            factor['role'] = 'experimental_group'
    edit(record, comparison)
    store, review = authorize(tmp_path, record)
    gate = validate_experimental_fact(record, store, review)
    assert gate['eligible'], gate
    assert gate['type_policy'] == 'v2_exact_distinct_group_factors'


def test_forged_old_disagreed_or_drifted_review_cannot_admit_fact(tmp_path):
    record = synthetic_record(tmp_path / 'record', 0, 'decreased')
    store, review = authorize(tmp_path / 'valid', record)
    bad = deepcopy(review)
    bad['authorization']['sha256'] = '0' * 64
    record.pop('experimental_fact_authorization')
    assert not validate_experimental_fact(record, store, bad)['eligible']
    record['experimental_fact_authorization'] = review['authorization']
    record['core'].write_text('{}')
    assert not validate_experimental_fact(record, store, review)['eligible']
    old_record = synthetic_record(tmp_path / 'old_record', 1, 'decreased')
    old_store, old_review = authorize(tmp_path / 'old', old_record, policy='machine-dual-review-v1')
    assert not validate_experimental_fact(old_record, old_store, old_review)['eligible']
    disagreed_record = synthetic_record(tmp_path / 'disagreed_record', 2, 'decreased')
    disagreed_store, disagreed = authorize(tmp_path / 'disagreed', disagreed_record, fault='disagree')
    assert not validate_experimental_fact(disagreed_record, disagreed_store, disagreed)['eligible']


def test_core_review_and_operator_receipt_do_not_impersonate_dual_fact_review(tmp_path):
    record = synthetic_record(tmp_path / 'record', 0, 'decreased')
    store, review = authorize(tmp_path, record)
    binding = store.bindings[record['record_key']]
    core_pin = store.from_review('fact', binding, review['authorization'])
    # A valid receipt with a distinct kind cannot be substituted for fact auth.
    payload = json.loads(open(core_pin['path']).read())
    nonfact = store.issue('core', binding, payload['lanes'], 'approved')
    record['experimental_fact_authorization'] = nonfact
    assert not validate_experimental_fact(record, store, {'status': 'APPROVED', 'authorization': nonfact})['eligible']
    manual = store.submit_manual('fact', binding, {'overall': 'PASS'}, reviewer='SYNTHETIC_TEST_OPERATOR')
    record['experimental_fact_authorization'] = manual
    gate = validate_experimental_fact(record, store, {'status': 'APPROVED', 'authorization': manual})
    assert not gate['eligible']
    assert 'fact_requires_two_isolated_machine_review_lanes' in gate['reasons']
