"""System A v2 engineering acceptance: real gates; provider transport only replaced."""
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import socket

import pytest

from code_engine.fulltext.experimental_projection_handoff import prepare_experimental_handoff
from code_engine.normalization.core_eligibility import core_graph_eligibility
from code_engine.orchestration.pilot_context_assets import materialize_native_context
from code_engine.research.machine_authority import MachineAuthority
from code_engine.research.machine_facts import validate_experimental_fact
from code_engine.research.machine_pipeline import prepare_records, dispatch_machine
from code_engine.research.machine_publication import PublicationStore
from code_engine.research.storage import atomic, digest, file_hash
from tests.test_system_a_machine_pipeline import synthetic_record, ReviewTransport, model_call, comparison


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    def denied(*args, **kwargs):
        raise AssertionError('NO_NETWORK_OR_PAID_MODEL_CALLS')
    for method in ('connect', 'connect_ex'):
        monkeypatch.setattr(socket.socket, method, denied)
    monkeypatch.setattr(socket, 'getaddrinfo', denied)


def identity_pin(root, *, omit=()):
    """Synthetic registry identities are engineering inputs, not live authority."""
    rows = []
    for kind, raw, identity, entity_type, dimension in (
        ('entity', 'AKT1', 'TEST:AKT1', 'gene', None),
        ('entity', 'TP53', 'TEST:TP53', 'gene', None),
        ('endpoint', 'TP53', 'TEST:TP53', 'gene', 'abundance_expression'),
        ('entity', 'Quercetin', 'TEST:quercetin', 'chemical', None),
        ('endpoint', 'cell viability', 'TEST:viability', 'biological_process', 'viability'),
        ('model_system', 'cultured cells', 'TEST:cultured_cells', 'cell_model', None),
        ('assay', 'immunoblotting', 'TEST:immunoblotting', 'assay', None),
        ('assay', 'MTT', 'TEST:MTT', 'assay', None),
    ):
        if raw in omit:
            continue
        rows.append({'kind': kind, 'raw_mentions': [raw], 'canonical_id': identity,
            'canonical_name': raw, 'entity_type': entity_type, 'measurement_dimension': dimension,
            'authority': {'registry': 'SYNTHETIC_ENGINEERING_FIXTURE', 'record_id': identity,
                          'source_uri': 'fixture://explicit_test_identity', 'source_sha256': 'a' * 64}})
    path = root / 'synthetic_identity_resource.json'
    atomic(path, {'schema_version': 'scientific_identity_resource_v1',
                  'resource_id': 'SYNTHETIC_LAYERED_TEST', 'version': '1', 'entries': rows})
    return {'path': str(path.resolve()), 'sha256': file_hash(path)}


def refresh(record, envelope, *, text=None):
    """Change only this newly created synthetic record, never saved source data."""
    if text is not None:
        path = Path(record['source']['article_path'])
        article = json.loads(path.read_text())
        article['sections'][0]['text'] = text
        atomic(path, article)
        record['source']['binding']['source_sha256'] = file_hash(path)
        envelope['ExperimentalObservationV3']['provenance']['fulltext_source_hash'] = file_hash(path)
        span = envelope['ExperimentalObservationV3']['provenance']['evidence_spans'][0]
        span.update(text=text, text_hash=hashlib.sha256(text.encode()).hexdigest(), char_start=0, char_end=len(text))
        packet = json.loads(Path(record['packet']).read_text())
        packet['evidence_spans'] = [{**span, 'section_index': 0}]
        atomic(Path(record['packet']), packet)
    atomic(Path(record['core']), envelope)
    record['prepared'] = prepare_experimental_handoff(envelope, Path(record['core']))
    materialize_native_context(record, Path(record['core']).parent / 'synthetic_context_revisions' / digest(envelope))
    return record


def drug_record(root, index=0, direction='decreased'):
    record = synthetic_record(root, index, direction)
    envelope = json.loads(Path(record['core']).read_text())
    formal, core = envelope['ExperimentalObservationV3'], envelope['ExperimentalCore']
    text = (f'Quercetin {direction} cell viability versus vehicle in human skin cultured cells. '
            'Quercetin treatment of healthy wild-type cells was measured by MTT at 24 h with 10 nM in culture medium.')
    formal['experiment'].update(experiment_label_raw='Quercetin treatment', experimental_design_raw=text,
        genotype_raw='wild-type', comparison_arm_raw='Quercetin treatment')
    formal['interventions'][0].update(intervention_type='drug_treatment', intervention_type_raw='treatment',
        target_mention=None, agent_mention='Quercetin', method_raw='treatment')
    formal['measurement'].update(measurement_dimension='viability', measurement_dimension_raw='cell viability',
        measured_entity_mention='cell viability', outcome_mention='cell viability', endpoint_raw='cell viability',
        assay_or_readout_raw='MTT')
    formal['candidate_relation'].update(subject_mention='Quercetin', object_mention='cell viability')
    formal['observation'].update(observed_result=f'{direction} cell viability')
    core['factors'][0].update(role='treatment', raw_text='Quercetin treatment', extracted_value='Quercetin treatment')
    core['measurements'][0].update(measured_entity_raw='cell viability', measured_entity_extracted='cell viability',
        property_or_endpoint_raw='cell viability', property_or_endpoint_extracted='cell viability',
        method_raw='MTT', measurement_semantic_level='viability')
    core['results'][0].update(qualitative_result=f'{direction} cell viability')
    return refresh(record, envelope, text=text)


class ReviewTransportV2(ReviewTransport):
    """Strict external fake; every permission is still checked by real A code."""
    def send(self, provider, body, *, raw_response_sink=None):
        payload = json.loads(body['messages'][-1]['content'])
        self.sends.append(payload)
        refs = [item['review_evidence_id'] for item in payload['source_evidence']]
        value = {
            'criteria': [{'name': name, 'status': 'PASS',
                          'rationale': 'Explicit SYNTHETIC source-backed engineering fixture', 'evidence_refs': refs}
                         for name in payload['required_criteria']],
            'factors': [{'factor_id': fid, 'status': 'assessed',
                         'severity': 'minor' if index == 0 else 'none', 'explanation': 'not_explanatory',
                         'caveat': 'Synthetic bounded minor qualification' if index == 0 else None,
                         'rationale': 'Both synthetic sources explicitly assessed', 'evidence_refs': refs}
                        for index, fid in enumerate(payload['required_factor_ids'])],
            'overall': 'PASS', 'link_proposals': [], 'applicability': [],
        }
        if payload['kind'] == 'applicability':
            for factor in payload['candidate']['applicability_plan']['factors']:
                value['applicability'].append({'factor_id': factor['factor_id'],
                    'applicability': factor['applicability'], 'evidence_refs': refs})
        if self.fault == 'fact_disagreement' and payload['kind'] == 'fact' and payload['review_lane'] == 'B':
            value['overall'] = 'INSUFFICIENT'
        if self.fault == 'applicability_unknown' and payload['kind'] == 'applicability':
            next(item for item in value['applicability']
                 if item['factor_id'] == 'control')['applicability'] = 'unknown'
        if self.fault in ('major', 'potentially_explanatory') and payload['kind'] == 'pair':
            value['factors'][0]['severity' if self.fault == 'major' else 'explanation'] = self.fault
        raw = {'model': body['model'], 'usage': {'prompt_tokens': 100, 'completion_tokens': 50},
            'choices': [{'finish_reason': 'stop', 'message': {'content': json.dumps(value)}}]}
        if raw_response_sink:
            raw_response_sink(json.dumps(raw).encode())
        return raw


def execute(root, *, records=None, fault=None, identities=True):
    records = records or [synthetic_record(root / 'a', 0, 'decreased'),
                          synthetic_record(root / 'b', 1, 'increased')]
    pin = identity_pin(root) if identities else None
    authority = MachineAuthority(root / 'authority', fixture=True,
        policy_id='machine-dual-review-v2', identity_resources=pin)
    transport = ReviewTransportV2(fault)
    invoke = model_call(root / 'raw', transport)
    with authority.active():
        admission = prepare_records(records, invoke, root / 'admission')
        gates = [core_graph_eligibility(record['prepared']) for record in records]
        pairs = comparison(records)
        if len(records) < 2:
            pairs['pairs'] = []
        dispatch = dispatch_machine({}, pairs, records, invoke, root / 'decisions')
    return records, authority, transport, invoke, admission, gates, dispatch


def test_fact_without_global_identity_dose_or_time_is_retained_without_causal_permission(tmp_path):
    record = drug_record(tmp_path / 'paper')
    envelope = json.loads(Path(record['core']).read_text())
    envelope['ExperimentalObservationV3']['interventions'][0].update(dose_raw=None, duration_raw=None)
    refresh(record, envelope)
    records, authority, transport, invoke, admission, gates, dispatch = execute(
        tmp_path, records=[record], identities=False)
    row = admission['observations'][0]
    assert row['fact_status'] == 'ADMITTED_EXPERIMENTAL_FACT', admission
    assert row['causal_status'] == 'NOT_AUTHORIZED', admission
    assert row['identity_resolution_tasks'], admission
    assert not gates[0]['eligible'] and not gates[0]['conflict_eligible'], gates
    assert not dispatch['formal_conflict_authorized'], dispatch
    publisher = PublicationStore(tmp_path / 'results', authority)
    snapshot = publisher.publish_facts(records)
    assert len(snapshot['experimental_facts']) == 1
    fact = snapshot['experimental_facts'][0]
    assert fact['source_fields']['dose']['value'] is None
    assert fact['source_fields']['time']['value'] is None
    assert set(fact['limitations']) >= {'dose_unknown_limits_stratified_analysis', 'time_unknown_limits_stratified_analysis'}
    assert not fact['cross_publication_reuse_authorized']
    assert not fact['causal_eligible'] and not fact['conflict_eligible']
    assert not snapshot['formal_conflicts'] and not snapshot['hypotheses']
    again = publisher.publish_facts(records)
    assert len(again['experimental_facts']) == 1
    assert again['fact_history_count'] == snapshot['fact_history_count'] == 1


def test_v2_real_core_context_full_l4_and_idempotent_publication(tmp_path):
    records = [synthetic_record(tmp_path / 'a', 0, 'decreased'),
               synthetic_record(tmp_path / 'b', 1, 'increased')]
    for record in records:
        envelope = json.loads(Path(record['core']).read_text())
        envelope['ExperimentalObservationV3']['experiment']['tissue_raw'] = None
        refresh(record, envelope)
    records, authority, transport, invoke, admission, gates, dispatch = execute(tmp_path, records=records)
    assert admission['fact_admitted_records'] == 2, admission
    assert admission['strict_causal_records'] == 2, admission
    assert all(gate['eligible'] and gate['conflict_eligible'] for gate in gates), gates
    assert all(record.get('observation_context_pin') for record in records), dispatch
    decision = dispatch['decisions'][0]
    assert decision['status'] == 'FORMAL_CONFLICT_CONFIRMED', dispatch
    assert decision['context_applicability']['ready_for_effect_review']
    reviewed_factor_ids = {item['factor_id'] for item in decision['pair_review']['reviews'][0]['factors']}
    assert reviewed_factor_ids == set(decision['context_applicability']['effect_factor_ids'])
    assert set(decision['context_applicability']['required_active_factor_ids']) <= reviewed_factor_ids
    optional_unknown = {factor['factor_id'] for factor in decision['context_applicability']['factors']
        if factor['requirement'] == 'optional' and factor['reviewed_applicability'] == 'unknown'}
    assert optional_unknown and not optional_unknown.intersection(reviewed_factor_ids)
    assert len(reviewed_factor_ids) < len(decision['context_difference']['factor_differences'])
    assert decision['caveats'] == ['Synthetic bounded minor qualification']
    assert {item['kind'] for item in transport.sends} == {'fact', 'core', 'context', 'applicability', 'pair'}
    for kind in ('fact', 'core', 'context', 'applicability', 'pair'):
        assert {item['review_lane'] for item in transport.sends if item['kind'] == kind} == {'A', 'B'}
    publisher = PublicationStore(tmp_path / 'results', authority)
    publisher.publish_facts(records)
    snapshot = publisher.publish(dispatch['decisions'])
    assert len(snapshot['experimental_facts']) == 2
    assert len(snapshot['formal_conflicts']) == len(snapshot['hypotheses']) == 1
    assert snapshot['hypotheses'][0]['status'] == 'UNVALIDATED_HYPOTHESIS'
    assert not snapshot['production_publication'] and not snapshot['human_gold']
    assert publisher.publish(dispatch['decisions'])['history_count'] == 1


def test_reviewed_drug_uses_observed_direction_without_knockout_inversion(tmp_path):
    record = drug_record(tmp_path / 'paper')
    records, authority, transport, invoke, admission, gates, dispatch = execute(tmp_path, records=[record])
    assert admission['fact_admitted_records'] == admission['strict_causal_records'] == 1, admission
    assert gates[0]['sign'] == -1 and gates[0]['eligible'], gates
    assert records[0]['prepared']['derived_causal_sign'] == -1
    assert not dispatch['formal_conflict_authorized']


def test_forged_fact_credential_cannot_be_core_or_published(tmp_path):
    records, authority, transport, invoke, admission, gates, dispatch = execute(tmp_path)
    for target_kind in ('core', 'decision'):
        with pytest.raises(ValueError, match='experimental_fact_cannot_grant_causal_or_publication_authority'):
            authority.from_review(target_kind, authority.bindings[records[0]['record_key']],
                                  records[0]['experimental_fact_authorization'])
    row = deepcopy(records[0]['prepared'])
    row['machine_review_authorization'] = records[0]['experimental_fact_authorization']
    row.update(strict_core_eligible=True, conflict_eligible=True, scientific_authorization=True)
    with authority.active():
        assert not core_graph_eligibility(row)['eligible']
    records[0]['experimental_fact_authorization'] = {
        **records[0]['experimental_fact_authorization'], 'sha256': '0' * 64}
    gate = validate_experimental_fact(records[0], authority, {
        'status': 'APPROVED', 'authorization': records[0]['experimental_fact_authorization']})
    assert not gate['eligible'], gate
    with pytest.raises(ValueError):
        PublicationStore(tmp_path / 'forged_results', authority).publish_facts([records[0]])


def test_system_b_annotations_and_root_flags_do_not_change_real_a_gates_or_publication(tmp_path):
    records, authority, transport, invoke, admission, gates, dispatch = execute(tmp_path)
    publisher = PublicationStore(tmp_path / 'results', authority)
    before = publisher.publish(dispatch['decisions'])
    with authority.active():
        prior = [core_graph_eligibility(record['prepared']) for record in records]
        for record in records:
            record['system_b_annotations'] = {'score': 0, 'Gold': True, 'developer_note': 'reject'}
            record['prepared'].update(system_b_annotations={'score': 0, 'human_gold': True},
                confidence=1.0, readiness='FORGED', strict_core_eligible=True, formal_conflict_confirmed=True)
        after = [core_graph_eligibility(record['prepared']) for record in records]
    assert prior == after
    assert publisher.publish(dispatch['decisions'])['formal_conflicts'] == before['formal_conflicts']
    assert publisher.publish(dispatch['decisions'])['history_count'] == before['history_count']


@pytest.mark.parametrize('fault,expected', [('fact_disagreement', 'PENDING_REVIEW'),
    ('applicability_unknown', 'PENDING_REVIEW'), ('major', 'NOT_SUFFICIENTLY_COMPARABLE'),
    ('potentially_explanatory', 'CONDITIONALLY_COMPARABLE_DISAGREEMENT')])
def test_v2_negative_paths_cannot_publish_conflict(tmp_path, fault, expected):
    records, authority, transport, invoke, admission, gates, dispatch = execute(tmp_path, fault=fault)
    if fault == 'fact_disagreement':
        assert admission['fact_admitted_records'] == admission['strict_causal_records'] == 0
    assert dispatch['decisions'][0]['status'] == expected, dispatch
    assert not dispatch['formal_conflict_authorized']
    snapshot = PublicationStore(tmp_path / 'results', authority).publish(dispatch['decisions'])
    assert not snapshot['formal_conflicts'] and not snapshot['hypotheses']


def test_bad_record_isolated_without_promoting_it_or_discarding_good_sibling(tmp_path):
    records = [synthetic_record(tmp_path / 'a', 0, 'decreased'),
               synthetic_record(tmp_path / 'b', 1, 'increased')]
    envelope = json.loads(Path(records[0]['core']).read_text())
    envelope['ExperimentalCore']['measurements'][0]['method_raw'] = 'UNBOUND_ASSAY'
    refresh(records[0], envelope)
    records, authority, transport, invoke, admission, gates, dispatch = execute(tmp_path, records=records)
    assert admission['fact_admitted_records'] == 1, admission
    assert admission['observations'][0]['fact_status'] == 'PENDING_REVIEW', admission
    assert admission['observations'][0]['failure_class'] == 'TECHNICAL_VALIDATION_FAILURE'
    assert admission['observations'][1]['fact_status'] == 'ADMITTED_EXPERIMENTAL_FACT'
    assert not gates[0]['eligible'] and gates[1]['eligible']
    assert not dispatch['formal_conflict_authorized']
    rejected_id = admission['observations'][0]['observation_id']
    assert not any(item['binding'].get('observation_id') == rejected_id for item in transport.sends)


def test_source_version_change_retires_old_fact_without_changing_history(tmp_path):
    records, authority, transport, invoke, admission, gates, dispatch = execute(tmp_path)
    publisher = PublicationStore(tmp_path / 'results', authority)
    before = publisher.publish_facts(records)
    assert len(before['experimental_facts']) == before['fact_history_count'] == 2
    path = Path(records[0]['source']['article_path'])
    article = json.loads(path.read_text())
    article['sections'][0]['text'] += ' New synthetic source version.'
    atomic(path, article)
    after = publisher.publish_facts([])
    assert len(after['experimental_facts']) == 1
    assert after['fact_history_count'] == 2
    assert after['experimental_facts'][0]['source_binding']['observation_id'] != records[0]['record_key']


class FailingReviewTransportV2(ReviewTransportV2):
    """Inject failure at the external IO boundary, never at a scientific gate."""
    def __init__(self, fail_kind):
        super().__init__()
        self.fail_kind = fail_kind
        self.failure_count = 0

    def send(self, provider, body, *, raw_response_sink=None):
        payload = json.loads(body['messages'][-1]['content'])
        if payload['kind'] == self.fail_kind:
            self.sends.append(payload)
            self.failure_count += 1
            raise OSError('SYNTHETIC_PROVIDER_IO_FAILURE')
        return super().send(provider, body, raw_response_sink=raw_response_sink)


@pytest.mark.parametrize('failure', ['transport', 'request_archive', 'response_archive'])
def test_prepare_v2_io_failure_stops_globally_before_next_record(tmp_path, monkeypatch, failure):
    records = [synthetic_record(tmp_path / 'a', 0, 'decreased'),
               synthetic_record(tmp_path / 'b', 1, 'increased')]
    authority = MachineAuthority(tmp_path / 'authority', fixture=True,
        policy_id='machine-dual-review-v2', identity_resources=identity_pin(tmp_path))
    transport = FailingReviewTransportV2('fact') if failure == 'transport' else ReviewTransportV2()
    raw_root = tmp_path / 'raw'
    invoke = model_call(raw_root, transport)
    if failure != 'transport':
        original_open = Path.open
        filename = 'request.json' if failure == 'request_archive' else 'response.raw'
        def broken_archive(path, mode='r', *args, **kwargs):
            if raw_root in path.parents and path.name == filename and 'x' in mode:
                raise OSError('SYNTHETIC_REVIEW_ARCHIVE_IO_FAILURE')
            return original_open(path, mode, *args, **kwargs)
        monkeypatch.setattr(Path, 'open', broken_archive)
    with authority.active(), pytest.raises(OSError, match='SYNTHETIC_'):
        prepare_records(records, invoke, tmp_path / 'admission')
    assert records[1]['record_key'] not in authority.bindings
    assert not records[1].get('experimental_fact_authorization')
    assert not (tmp_path / 'admission' / 'machine_admission.json').exists()
    assert len(transport.sends) == (0 if failure == 'request_archive' else 1)
    assert all(item['binding']['observation_id'] == records[0]['record_key'] for item in transport.sends)


@pytest.mark.parametrize('failure', ['source_hash', 'context_hash'])
def test_prepare_v2_integrity_drift_is_global_not_a_record_local_pending_state(tmp_path, failure):
    records = [synthetic_record(tmp_path / 'a', 0, 'decreased'),
               synthetic_record(tmp_path / 'b', 1, 'increased')]
    if failure == 'source_hash':
        source = Path(records[0]['source']['article_path'])
        article = json.loads(source.read_text())
        article['sections'][0]['text'] += ' Unbound synthetic source change.'
        atomic(source, article)
        expected = 'machine_review_source_hash_drift'
    else:
        records[0]['context_asset_pin']['sha256'] = '0' * 64
        expected = 'context_candidate_hash_drift'
    authority = MachineAuthority(tmp_path / 'authority', fixture=True,
        policy_id='machine-dual-review-v2', identity_resources=identity_pin(tmp_path))
    transport = ReviewTransportV2()
    invoke = model_call(tmp_path / 'raw', transport)
    with authority.active(), pytest.raises(ValueError, match=expected):
        prepare_records(records, invoke, tmp_path / 'admission')
    assert records[1]['record_key'] not in authority.bindings
    assert not records[1].get('experimental_fact_authorization')
    assert not (tmp_path / 'admission' / 'machine_admission.json').exists()
    # Both immutable source and Context drift are rejected before paid review.
    assert transport.sends == []


@pytest.mark.parametrize('fail_kind,expected_new_sends', [('applicability', 1), ('pair', 3)])
def test_dispatch_v2_io_failure_stops_globally_before_next_qualified_pair(tmp_path, fail_kind, expected_new_sends):
    records = [synthetic_record(tmp_path / 'a', 0, 'decreased'),
               synthetic_record(tmp_path / 'b', 1, 'increased'),
               synthetic_record(tmp_path / 'c', 2, 'decreased')]
    authority = MachineAuthority(tmp_path / 'authority', fixture=True,
        policy_id='machine-dual-review-v2', identity_resources=identity_pin(tmp_path))
    transport = FailingReviewTransportV2(fail_kind)
    invoke = model_call(tmp_path / 'raw', transport)
    first, second = comparison(records[:2]), comparison(records[1:])
    first['pairs'][0]['pair_id'] = 'SYNTHETIC_PAIR_AB'
    second['pairs'][0]['pair_id'] = 'SYNTHETIC_PAIR_BC'
    pairs = {'propositions': first['propositions'] + second['propositions'][1:],
             'pairs': first['pairs'] + second['pairs']}
    with authority.active():
        admission = prepare_records(records, invoke, tmp_path / 'admission')
        assert admission['strict_causal_records'] == 3, admission
        prior_sends = len(transport.sends)
        with pytest.raises(OSError, match='SYNTHETIC_PROVIDER_IO_FAILURE'):
            dispatch_machine({}, pairs, records, invoke, tmp_path / 'decisions')
    assert transport.failure_count == 1
    assert len(transport.sends) - prior_sends == expected_new_sends
    assert not (tmp_path / 'decisions' / 'machine_decisions.json').exists()


def test_fact_gate_source_archive_io_failure_is_not_a_record_local_rejection(tmp_path, monkeypatch):
    records, authority, transport, invoke, admission, gates, dispatch = execute(tmp_path)
    record = records[0]
    review = admission['observations'][0]['fact_review']
    assert validate_experimental_fact(record, authority, review)['eligible']
    article = Path(record['source']['article_path']).resolve()
    original_read_text = Path.read_text
    failures = []
    def unavailable_source_archive(path, *args, **kwargs):
        # Receipt verification and all other archives remain readable. Only
        # native_evidence's original source JSON read suffers the external IO fault.
        if path.resolve() == article:
            failures.append(path)
            raise OSError('SYNTHETIC_FACT_SOURCE_ARCHIVE_UNREADABLE')
        return original_read_text(path, *args, **kwargs)
    monkeypatch.setattr(Path, 'read_text', unavailable_source_archive)
    with pytest.raises(OSError, match='SYNTHETIC_FACT_SOURCE_ARCHIVE_UNREADABLE'):
        validate_experimental_fact(record, authority, review)
    assert failures == [article]
