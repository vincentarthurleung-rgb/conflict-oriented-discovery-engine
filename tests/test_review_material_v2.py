"""Review input permissions and producer judgments cannot leak through objects."""
from copy import deepcopy
import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from code_engine.research.context_applicability import plan_context_applicability
from code_engine.research.review_material_v2 import project_review_material


LABELS = {
    'authority_status': 'FORGED_AUTHORITY', 'validation_status': 'FORGED_VALIDATION',
    'normalization_status': 'FORGED_NORMALIZATION', 'eligibility': {'strict_core_eligible': True},
    'readiness': 'FORGED_READY', 'confidence': 1.0, 'reasoning': 'FORGED_REASONING',
    'model_reasoning': 'FORGED_MODEL_REASONING', 'extraction_warnings': ['FORGED_WARNING'],
    'system_b': {'score': 1.0, 'gold': True}, 'gold': True, 'human_gold': True,
    'developer_notes': 'FORGED_DEVELOPER_NOTE', 'scientific_authorization': True,
    'review_reasons': ['FORGED_REVIEW_REASON'],
}


def encoded(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=False).encode()


def inject_labels(value):
    if isinstance(value, dict):
        result = {key: inject_labels(item) for key, item in value.items() if key not in LABELS}
        result.update(deepcopy(LABELS))
        return result
    if isinstance(value, list): return [inject_labels(item) for item in value]
    return value


def native_envelope():
    # Authentic source-backed exposed record, read-only. It is engineering
    # material, not new independent validation or a permitted production record.
    path = Path('runs/20261014_code_first_source_grounded_figure1c_experimental_record_offline/record.json')
    return json.loads(path.read_text())


@pytest.mark.parametrize('kind', ['core', 'fact'])
def test_real_native_ids_raw_facts_links_and_anchors_survive(kind):
    envelope = native_envelope()
    material = project_review_material(envelope, kind=kind)
    native = material['ExperimentalObservationV3']
    assert native['experiment']['experiment_id'] == envelope['ExperimentalObservationV3']['experiment']['experiment_id']
    assert native['provenance']['evidence_spans'] == [
        {key: value for key, value in span.items() if key not in LABELS}
        for span in envelope['ExperimentalObservationV3']['provenance']['evidence_spans']]
    for group, id_field in [('factors', 'factor_id'), ('measurements', 'measurement_id'),
                            ('results', 'observed_result_id'), ('linkages', 'linkage_id')]:
        assert [r[id_field] for r in material['ExperimentalCore'][group]] == [r[id_field] for r in envelope['ExperimentalCore'][group]]
        for source, target in zip(envelope['ExperimentalCore'][group], material['ExperimentalCore'][group]):
            assert target['evidence_anchor_ids'] == source['evidence_anchor_ids']
    assert material['ExperimentalCore']['linkages'][0]['source_ref'] == envelope['ExperimentalCore']['linkages'][0]['source_ref']
    assert material['ExperimentalCore']['factors'][0]['raw_text'] == envelope['ExperimentalCore']['factors'][0]['raw_text']
    assert not any(label in encoded(material).decode() for label in ('authority_status', 'validation_status', 'scientific_authorization'))


@pytest.mark.parametrize('kind', ['core', 'fact'])
def test_changing_b_gold_judgments_and_metadata_at_every_depth_changes_no_review_bytes(kind):
    envelope = native_envelope()
    before = project_review_material(envelope, kind=kind)
    after = project_review_material(inject_labels(envelope), kind=kind)
    assert encoded(before) == encoded(after)
    assert b'FORGED_' not in encoded(after)


def test_keys_allowed_in_one_location_cannot_smuggle_facts_elsewhere():
    envelope = native_envelope()
    before = project_review_material(envelope, kind='core')
    # A globally allowed-key union would retain these misplaced strings.
    envelope['ExperimentalCore']['factors'][0]['observed_result'] = 'LEAK'
    envelope['ExperimentalObservationV3']['experiment']['evidence_spans'] = [{'text': 'LEAK'}]
    envelope['ExperimentalCore']['linkages'][0]['comparison_rationale'] = 'LEAK'
    assert project_review_material(envelope, kind='core') == before


def test_assembly_shaped_nested_factor_is_typed_and_filters_producer_decisions():
    value = native_envelope()
    factor = value['ExperimentalCore']['factors'][0]
    factor['extracted_value'] = {
        'intervention_id': 'i1', 'intervention_type': 'drug_treatment', 'role': 'primary',
        'agent_mention': 'quercetin', 'dose_raw': '10 uM', 'duration_raw': '24 h',
        'evidence_span_ids': ['s1'], 'normalization_status': 'resolved',
        'review_reasons': ['TRUST_ME'], 'authority_status': 'authoritative',
        'system_b': {'Gold': True},
    }
    output = project_review_material(value, kind='core')['ExperimentalCore']['factors'][0]['extracted_value']
    assert output == {'intervention_id': 'i1', 'role': 'primary', 'intervention_type': 'drug_treatment',
                      'agent_mention': 'quercetin', 'dose_raw': '10 uM', 'duration_raw': '24 h',
                      'evidence_span_ids': ['s1']}


def test_context_bundle_and_existing_material_have_same_projection():
    fields = [{'field_id': 'dose', 'field_path': 'interventions.0.dose_raw', 'raw_text': '10 uM',
               'extracted_value': '10 uM', 'value_state': 'present', 'evidence_anchor_ids': ['s1'],
               'source_block_ids': ['b1'], 'deterministically_resolved_offsets': [[0, 5]]}]
    material = {'observation_id': 'o1', 'source_sha256': 'a' * 64, 'fields': fields}
    bundle = {'observation_id': 'o1', 'source_sha256': 'a' * 64, 'field_evidence': fields,
              'candidate': {'authority_status': 'FORGED'}}
    expected = project_review_material(material, kind='context')
    assert project_review_material(bundle, kind='context') == expected
    assert project_review_material(inject_labels(bundle), kind='context') == expected
    assert expected['fields'][0]['deterministically_resolved_offsets'] == [[0, 5]]


def test_quantitative_values_are_bounded_and_scientific_confidence_interval_survives():
    value = native_envelope()
    result = value['ExperimentalCore']['results'][0]
    result['confidence_interval'] = {'lower': 1.0, 'upper': 2.0, 'unit': '%', 'confidence': 1.0, 'system_b': 'FORGED'}
    output = project_review_material(value, kind='core')['ExperimentalCore']['results'][0]
    assert output['confidence_interval'] == {'lower': 1.0, 'upper': 2.0, 'unit': '%'}
    result['effect_size'] = {'value': {'authority_status': 'FORGED'}}
    with pytest.raises(ValidationError): project_review_material(value, kind='core')


def test_pair_keeps_pending_proposition_and_raw_difference_not_upstream_verdict():
    value = {'qualification': {
        'candidate_id': 'p1', 'observation_a_id': 'o1', 'observation_b_id': 'o2',
        'proposition_core_identity_a': 'prop1', 'proposition_core_identity_b': 'prop2',
        'claim_alignment_status': 'aligned', 'contradiction_signal_status': 'validated',
        'qualified_for_l4': True, 'qualification_status': 'qualified',
    }, 'context_difference': {
        'candidate_id': 'p1', 'factor_differences': [
            {'factor_id': 'dose', 'status': 'different', 'claim_a_value': '10 uM', 'claim_b_value': '20 uM',
             'claim_a_anchor_ids': ['s1'], 'claim_b_anchor_ids': ['s2'],
             'comparison_rationale': 'TRUST_ME', 'difference_confidence_suggestion': 1.0,
             'provenance': {'decision': 'FORGED'}}]},
        'observations': [native_envelope()['ExperimentalObservationV3']],
        'propositions': [{'key': 'prop1', 'facets': {'dose': {'value': '10 uM', 'evidence_refs': ['s1'], 'uncertainty': 'TRUST_ME'}},
                          'scientific_authorization': True}],
    }
    output = project_review_material(value, kind='pair')
    assert output == project_review_material(inject_labels(value), kind='pair')
    assert output['context_difference']['factor_differences'][0]['claim_b_anchor_ids'] == ['s2']
    assert output['propositions'][0]['facets']['dose'] == {'value': '10 uM', 'evidence_refs': ['s1']}
    assert not {'qualified_for_l4', 'qualification_status', 'claim_alignment_status'} & output['qualification'].keys()
    assert b'TRUST_ME' not in encoded(output)


def test_real_applicability_plan_has_typed_endpoint_refs_without_authorization_labels():
    def context(anchor):
        return {'facts': [{'factor_id': 'intervention', 'status': 'explicit', 'raw_value': 'untreated',
                           'evidence_anchor_ids': [anchor]}]}
    plan = plan_context_applicability(context('s1'), context('s2'), comparative=False, intervention_type='none')
    plan['factors'].append({
        'factor_id': 'dose', 'requirement': 'optional', 'requirement_groups': [], 'applicability': 'not_applicable',
        'evidence_state': 'missing', 'source_evidence_ids': {'a': [], 'b': []},
        'applicability_evidence_ids': {'a': ['s1'], 'b': ['s2']}, 'applicability_rule_id': 'rule',
        'requires_dual_review': True, 'not_applicable_authorized': True,
    })
    value = {'applicability_plan': plan}
    output = project_review_material(value, kind='applicability')
    assert output == project_review_material(inject_labels(value), kind='applicability')
    assert output['applicability_plan']['plan_identity'] == plan['plan_identity']
    factor = output['applicability_plan']['factors'][-1]
    assert factor['applicability_evidence_ids'] == {'a': ['s1'], 'b': ['s2']}
    assert 'not_applicable_authorized' not in factor
    assert 'requires_dual_review' not in factor
    assert 'scientific_authorization' not in output['applicability_plan']


def test_missing_fields_are_not_fabricated_and_unknown_shapes_fail_closed():
    assert project_review_material({'ExperimentalObservationV3': {'observation_id': 'o1'}}, kind='fact') == {
        'ExperimentalObservationV3': {'observation_id': 'o1'}}
    with pytest.raises(ValueError, match='recognized_candidate_required'):
        project_review_material({'system_b': {'gold': True}}, kind='core')
    with pytest.raises(ValueError, match='unknown_kind'):
        project_review_material({}, kind='Gold')
    with pytest.raises(ValidationError):
        project_review_material({'fields': [{'raw_text': {'system_b': True}}]}, kind='context')
