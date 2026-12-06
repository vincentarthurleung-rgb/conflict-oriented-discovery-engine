"""Offline projection tests; synthetic identities do not issue science receipts."""
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import socket

import pytest

from code_engine.fulltext.experimental_projection_handoff import prepare_experimental_handoff
from code_engine.research.machine_projection import project_reviewed_native
from code_engine.research.scientific_identity import validate_identity_resources
from code_engine.research.storage import atomic, file_hash


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    def denied(*args, **kwargs):
        raise AssertionError('NO_NETWORK_OR_MODEL_CALLS')
    monkeypatch.setattr(socket.socket, 'connect', denied)
    monkeypatch.setattr(socket, 'getaddrinfo', denied)


def resource_pin(tmp_path, *, omit=()):
    # Intentionally synthetic registry IDs: engineering fixtures, never live pins.
    entries = []
    for kind, raw, identity, etype, dimension in (
        ('entity', 'Quercetin', 'TEST:drug', 'chemical', None),
        ('endpoint', 'cell viability', 'TEST:viability', 'biological_process', 'viability'),
        ('endpoint', 'proliferation', 'TEST:proliferation', 'biological_process', 'proliferation'),
        ('model_system', 'HepG2', 'TEST:cell', 'cell_line', None),
        ('assay', 'MTT', 'TEST:assay', 'assay', None),
    ):
        if raw in omit:
            continue
        entries.append(dict(kind=kind, raw_mentions=[raw], canonical_id=identity, canonical_name=raw,
            entity_type=etype, measurement_dimension=dimension,
            authority={'registry': 'SYNTHETIC_TEST', 'record_id': identity,
                       'source_uri': 'fixture://synthetic', 'source_sha256': 'c' * 64}))
    path = tmp_path / 'identities.json'
    atomic(path, dict(schema_version='scientific_identity_resource_v1', resource_id='SYNTHETIC', version='1', entries=entries))
    return {'path': str(path), 'sha256': file_hash(path)}


def drug_row(tmp_path):
    # Existing record is a schema template only; new text and decisions are all
    # synthetic. No saved historical artifact is modified.
    envelope = json.loads(Path('runs/20261014_code_first_source_grounded_figure1c_experimental_record_offline/record.json').read_text())
    formal, core = envelope['ExperimentalObservationV3'], envelope['ExperimentalCore']
    text = 'Quercetin decreased cell viability in HepG2 versus vehicle, measured by MTT at 24 h.'
    anchor = 'SYNTHETIC_DRUG_ANCHOR'
    span = deepcopy(formal['provenance']['evidence_spans'][0])
    span.update(evidence_span_id=anchor, anchor_id=anchor, text=text, text_hash=hashlib.sha256(text.encode()).hexdigest(), char_start=0, char_end=len(text))
    formal['provenance']['evidence_spans'] = [span]
    formal['evidence_span_ids'] = [anchor]
    formal['statement_role'] = 'current_study_experiment'
    formal['experiment'].update(design_type='in_vitro', design_normalization_status='resolved',
        model_system_raw='HepG2', control_arm_raw='vehicle', comparison_arm_raw='Quercetin')
    intervention = formal['interventions'][0]
    intervention.update(role='primary', intervention_type='drug_treatment', intervention_type_raw='drug treatment',
        agent_mention='Quercetin', target_mention=None, normalization_status='resolved', evidence_span_ids=[anchor])
    formal['interventions'] = [intervention]
    formal['measurement'].update(measurement_dimension='viability', measurement_dimension_raw='cell viability',
        outcome_mention='cell viability', measured_entity_mention='cell viability', endpoint_raw='cell viability',
        assay_or_readout_raw='MTT', evidence_span_ids=[anchor], normalization_status='resolved')
    formal['candidate_relation'].update(subject_mention='Quercetin', object_mention='cell viability',
        relation_raw='observed_decrease_after', lexical_direction='negative', normalization_status='resolved')
    formal['observation'].update(observed_result='decreased cell viability', negation=False, evidence_span_ids=[anchor])
    for group in ('factors', 'measurements', 'results', 'linkages'):
        for item in core[group]:
            item['evidence_anchor_ids'] = [anchor]
    core['factors'][0].update(role='treatment', raw_text='Quercetin')
    core['factors'][1].update(role='control', raw_text='vehicle')
    core['measurements'][0].update(measured_entity_raw='cell viability', property_or_endpoint_raw='cell viability', method_raw='MTT')
    core['results'][0].update(direction='negative', negation=False, qualitative_result='decreased cell viability', significance_status='significant')
    return prepare_experimental_handoff({'ExperimentalObservationV3': formal, 'ExperimentalCore': core}, tmp_path / 'core.json')


def test_drug_uses_observed_sign_and_explicit_components(tmp_path):
    row = drug_row(tmp_path)
    row.update(subject_canonical_id='FORGED:subject', evidence_semantics={'conflict_eligible': True})
    result = project_reviewed_native(row, policy_version='v2', identity_resources=resource_pin(tmp_path))
    assert result['core_projection_relation'] == 'decreases'
    assert result['derived_causal_sign'] == -1  # no knockout inversion
    assert result['subject_canonical_id'] == 'TEST:drug'
    assert result['object_canonical_id'] == 'TEST:viability'
    assert result['machine_projection_audit']['valid_design']
    assert result['machine_projection_audit']['component_link_ids']
    assert not result['machine_projection_audit']['scientific_authority_granted']
    assert result['identity_resolution_tasks'] == []
    assert result['evidence_semantics']['causal_direction_provenance'] == 'reviewed_drug_treatment_vs_explicit_control'


def test_missing_mapping_preserves_raw_facts_and_scoped_tasks(tmp_path):
    result = project_reviewed_native(drug_row(tmp_path), policy_version='v2')
    assert result['subject_raw'] == 'Quercetin'
    assert 'subject_canonical_id' not in result
    assert not result['machine_projection_audit']['valid_design']
    assert not result['evidence_semantics']['conflict_eligible']
    tasks = result['identity_resolution_tasks']
    assert {'subject', 'object', 'model_system', 'assay', 'intervention_agent'} <= {t['role'] for t in tasks}
    assert all(t['source_binding']['source_sha256'] and not t['cross_publication_reuse_authorized'] for t in tasks)


@pytest.mark.parametrize('mutation,reason', [
    ('missing_link', 'drug_explicit_component_chain_missing'),
    ('wrong_object', 'drug_measurement_not_uniquely_bound'),
    ('wrong_control', 'drug_control_or_intervention_evidence_unresolved'),
    ('component_direction', 'native_component_direction_mismatch'),
    ('nonsignificant', 'non_significant_result_not_signed_causal_edge'),
    ('neutral', 'neutral_or_unknown_direction_not_signed_causal_edge'),
    ('unknown', 'neutral_or_unknown_direction_not_signed_causal_edge'),
    ('negation', 'reviewed_native_projection_requirements_unresolved'),
    ('combination', 'combination_effect_not_single_agent_attributable'),
])
def test_incomplete_drug_semantics_cannot_form_signed_causal_edge(tmp_path, mutation, reason):
    row = drug_row(tmp_path)
    formal, core = row['formal_v3_native_payload'], row['experimental_core']
    if mutation == 'missing_link':
        removed = core['linkages'].pop(0)
        core['revision']['linkage_record_ids'].remove(removed['linkage_id'])
    elif mutation == 'wrong_object':
        formal['candidate_relation']['object_mention'] = 'proliferation'
    elif mutation == 'wrong_control':
        formal['experiment']['control_arm_raw'] = 'untreated'
    elif mutation == 'component_direction':
        core['results'][0]['direction'] = 'positive'
    elif mutation == 'nonsignificant':
        core['results'][0]['significance_status'] = 'not_significant'
    elif mutation in ('neutral', 'unknown'):
        direction = 'neutral' if mutation == 'neutral' else 'unclear'
        formal['candidate_relation']['lexical_direction'] = direction
        core['results'][0]['direction'] = direction
    elif mutation == 'negation':
        formal['observation']['negation'] = True
    elif mutation == 'combination':
        other = deepcopy(formal['interventions'][0])
        other.update(intervention_id='SYNTHETIC_SECOND_AGENT', role='co_treatment')
        formal['interventions'].append(other)
    result = project_reviewed_native(row, policy_version='v2', identity_resources=resource_pin(tmp_path))
    assert not result['machine_projection_audit']['valid_design']
    assert not result['evidence_semantics']['conflict_eligible']
    assert reason in result['evidence_semantics']['semantic_hard_exclusions']
    assert result.get('core_projection_relation') is None


def test_resource_drift_fails_closed_and_v1_stays_default(tmp_path):
    row = drug_row(tmp_path)
    assert project_reviewed_native(row) == project_reviewed_native(row, policy_version='v1')
    pin = resource_pin(tmp_path)
    Path(pin['path']).write_text('{}')
    with pytest.raises(ValueError, match='resource_hash_drift'):
        project_reviewed_native(row, policy_version='v2', identity_resources=pin)


def test_assay_does_not_resolve_endpoint_and_dimension_does_not_merge(tmp_path):
    pin = resource_pin(tmp_path, omit=('cell viability',))
    result = project_reviewed_native(drug_row(tmp_path), policy_version='v2', identity_resources=pin)
    assert 'object_canonical_id' not in result
    assert result['machine_projection_audit']['normalization']['assay']['status'] == 'resolved'
    assert any(t['role'] == 'object' for t in result['identity_resolution_tasks'])
    row = drug_row(tmp_path)
    row['formal_v3_native_payload']['measurement']['measurement_dimension'] = 'proliferation'
    result = project_reviewed_native(row, policy_version='v2', identity_resources=resource_pin(tmp_path))
    assert 'object_canonical_id' not in result
    assert any(t['reason'] == 'endpoint_dimension_mismatch' for t in result['identity_resolution_tasks'])


def test_frozen_manifest_rejects_ambiguous_alias_and_local_fallback(tmp_path):
    pin = resource_pin(tmp_path)
    doc = json.loads(Path(pin['path']).read_text())
    doc['entries'].append(deepcopy(doc['entries'][0]))
    atomic(pin['path'], doc)
    pin['sha256'] = file_hash(pin['path'])
    with pytest.raises(ValueError, match='ambiguous_scientific_identity_alias'):
        validate_identity_resources(pin)
    doc['entries'].pop()
    doc['entries'][0]['canonical_id'] = 'LOCAL:unresolved'
    atomic(pin['path'], doc)
    pin['sha256'] = file_hash(pin['path'])
    with pytest.raises(ValueError, match='fallback_identity'):
        validate_identity_resources(pin)


def test_zero_effect_and_nonsignificant_and_unknown_are_separate(tmp_path):
    pin = resource_pin(tmp_path)
    rows = []
    for kind in ('reported_zero_effect', 'non_significant', 'unknown'):
        row = drug_row(tmp_path)
        formal, result = row['formal_v3_native_payload'], row['experimental_core']['results'][0]
        direction = 'unclear' if kind == 'unknown' else 'neutral'
        formal['candidate_relation']['lexical_direction'] = result['direction'] = direction
        if kind == 'reported_zero_effect':
            result['effect_size'] = 0
        elif kind == 'non_significant':
            result['significance_status'] = 'reported_not_significant'
        projected = project_reviewed_native(row, policy_version='v2', identity_resources=pin)
        assert projected['observed_effect_class'] == kind
        assert not projected['evidence_semantics']['conflict_eligible']
        assert not projected['equivalence_authorized']
        rows.append(projected)
    assert rows[0]['reported_effect_sizes'] == [0]


def test_raw_nonsignificant_statement_and_component_negation_are_not_overridden(tmp_path):
    row = drug_row(tmp_path)
    row['formal_v3_native_payload']['observation']['statistical_support_raw'] = 'no significant difference'
    result = project_reviewed_native(row, policy_version='v2', identity_resources=resource_pin(tmp_path))
    assert result['observed_effect_class'] == 'non_significant'
    assert not result['evidence_semantics']['conflict_eligible']
    row = drug_row(tmp_path)
    row['experimental_core']['results'][0]['negation'] = True
    result = project_reviewed_native(row, policy_version='v2', identity_resources=resource_pin(tmp_path))
    assert not result['evidence_semantics']['conflict_eligible']
    assert 'negated_component_result_not_signed_causal_edge' in result['evidence_semantics']['semantic_hard_exclusions']


def test_mixture_identity_never_creates_single_agent_causal_projection(tmp_path):
    pin = resource_pin(tmp_path)
    doc = json.loads(Path(pin['path']).read_text())
    doc['entries'][0]['entity_type'] = 'chemical_mixture'
    atomic(pin['path'], doc)
    pin['sha256'] = file_hash(pin['path'])
    result = project_reviewed_native(drug_row(tmp_path), policy_version='v2', identity_resources=pin)
    assert not result['evidence_semantics']['conflict_eligible']
    assert 'drug_subject_identity_not_unique_single_agent' in result['evidence_semantics']['semantic_hard_exclusions']


def test_aliases_are_exact_not_casefolded_and_cross_observation_is_rejected(tmp_path):
    pin = resource_pin(tmp_path)
    doc = json.loads(Path(pin['path']).read_text())
    doc['entries'][0]['raw_mentions'] = ['quercetin']
    atomic(pin['path'], doc)
    pin['sha256'] = file_hash(pin['path'])
    result = project_reviewed_native(drug_row(tmp_path), policy_version='v2', identity_resources=pin)
    assert 'subject_canonical_id' not in result
    row = drug_row(tmp_path)
    row['experimental_core']['measurements'][0]['observation_revision_identity'] = 'OTHER:revision'
    with pytest.raises(ValueError, match='cross_observation_reference'):
        project_reviewed_native(row, policy_version='v2', identity_resources=pin)


@pytest.mark.parametrize('classification', ['neutral', 'non_significant', 'unknown'])
def test_genetic_native_neutral_or_nonsignificant_cannot_fall_back_to_relation_text(tmp_path, classification):
    from tests.test_system_a_machine_pipeline import synthetic_record
    row = synthetic_record(tmp_path / 'record', 0, 'decreased')['prepared']
    formal = row['formal_v3_native_payload']
    if classification == 'non_significant':
        row['experimental_core']['results'][0]['significance_status'] = 'reported_non_significant'
    else:
        formal['candidate_relation']['lexical_direction'] = 'neutral' if classification == 'neutral' else 'unclear'
    projected = project_reviewed_native(row, policy_version='v2', identity_resources=resource_pin(tmp_path))
    assert projected['observed_effect_class'] == classification
    assert projected['derived_causal_sign'] is None
    assert not projected['evidence_semantics']['conflict_eligible']


@pytest.mark.parametrize('raw', ['not statistically significant', 'no statistically significant difference', 'not statistically significantly decreased'])
def test_bounded_statistical_nonsignificance_phrase_blocks_signed_edge(tmp_path, raw):
    row = drug_row(tmp_path)
    row['formal_v3_native_payload']['observation']['statistical_support_raw'] = raw
    projected = project_reviewed_native(row, policy_version='v2', identity_resources=resource_pin(tmp_path))
    assert projected['observed_effect_class'] == 'non_significant'
    assert not projected['evidence_semantics']['conflict_eligible']


def genetic_resources(tmp_path):
    pin = resource_pin(tmp_path)
    doc = json.loads(Path(pin['path']).read_text())
    for raw, aliases in [('AKT1', ['AKT1', 'Akt1']), ('AKT12', ['AKT12']), ('TP53', ['TP53'])]:
        doc['entries'].append({'kind': 'entity', 'raw_mentions': aliases, 'canonical_id': 'TEST:' + raw,
            'canonical_name': raw, 'entity_type': 'gene', 'authority': {'registry': 'SYNTHETIC_TEST',
                'record_id': 'TEST:' + raw, 'source_uri': 'fixture://synthetic', 'source_sha256': 'c' * 64}})
    atomic(pin['path'], doc)
    pin['sha256'] = file_hash(pin['path'])
    return pin


def test_v2_genetic_target_uses_exact_pinned_alias_identity(tmp_path):
    from tests.test_system_a_machine_pipeline import synthetic_record
    row = synthetic_record(tmp_path / 'record', 0, 'decreased')['prepared']
    formal = row['formal_v3_native_payload']
    formal['interventions'][0]['target_mention'] = 'Akt1'
    # Both explicit aliases belong to this intervention's source anchor.
    formal['provenance']['evidence_spans'][0]['text'] += ' Akt1 is the named experimental gene.'
    projected = project_reviewed_native(row, policy_version='v2', identity_resources=genetic_resources(tmp_path))
    assert projected['machine_projection_audit']['valid_design']
    assert projected['derived_causal_sign'] == 1  # knockout keeps legacy inversion
    audit = projected['machine_projection_audit']['normalization']
    assert audit['subject']['canonical_id'] == audit['intervention_target']['canonical_id'] == audit['source_intervention_target']['canonical_id']


@pytest.mark.parametrize('failure', ['native_target', 'source_substring_target', 'other_experiment'])
def test_v2_genetic_target_cannot_use_substring_or_another_experiment(tmp_path, failure):
    from tests.test_system_a_machine_pipeline import synthetic_record
    row = synthetic_record(tmp_path / 'record', 0, 'decreased')['prepared']
    formal = row['formal_v3_native_payload']
    if failure == 'native_target':
        formal['interventions'][0]['target_mention'] = 'AKT12'
    elif failure == 'source_substring_target':
        formal['provenance']['evidence_spans'][0]['text'] = formal['provenance']['evidence_spans'][0]['text'].replace('AKT1', 'AKT12')
    elif failure == 'other_experiment':
        span = deepcopy(formal['provenance']['evidence_spans'][0])
        span.update(evidence_span_id='OTHER_EXPERIMENT', anchor_id='OTHER_EXPERIMENT', text='AKT1 was measured without intervention.')
        formal['provenance']['evidence_spans'].append(span)
        formal['interventions'][0]['evidence_span_ids'] = ['OTHER_EXPERIMENT']
    projected = project_reviewed_native(row, policy_version='v2', identity_resources=genetic_resources(tmp_path))
    assert not projected['machine_projection_audit']['valid_design']
    assert projected['derived_causal_sign'] is None
    assert not projected['evidence_semantics']['conflict_eligible']
    assert 'native_source_intervention_target_identity_mismatch' in projected['evidence_semantics']['semantic_hard_exclusions']
