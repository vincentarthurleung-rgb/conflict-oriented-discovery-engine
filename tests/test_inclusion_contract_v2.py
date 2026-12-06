"""Versioned B3 contract: structural failure never means scientific UNKNOWN."""
from copy import deepcopy
import json

import pytest
from pydantic import ValidationError

from code_engine.orchestration import pilot_assessment_generation as generation
from code_engine.orchestration.pilot_comparison import FACETS


def candidate():
    return {
        'dimension_assessments': [
            {'dimension': 'intervention', 'question_value': 'quercetin',
             'assessment': 'UNKNOWN', 'source_value': None, 'evidence_refs': []},
            {'dimension': 'biological_system', 'question_value': 'HepG2',
             'assessment': 'UNKNOWN', 'source_value': None, 'evidence_refs': []},
        ],
        'evidence_spans': [{'evidence_span_id': 's1', 'text': 'quercetin reduced HepG2 cell viability.'}],
        'scientific_authorization': False,
    }


def proposal():
    return {
        'dimension_assessments': deepcopy(candidate()['dimension_assessments']),
        'source_fields': {key: {'value': None, 'evidence_refs': [], 'uncertainty': 'Not available in bound evidence'}
                          for key in FACETS},
        'reason': 'Insufficient experimental evidence for applicability',
        'uncertainty': ['Missing evidence is not scientific exclusion'],
    }


def payload(monkeypatch):
    monkeypatch.setattr(generation, 'native_evidence', lambda record: ({'id': 'observation'}, candidate()['evidence_spans']))
    return generation.inclusion_model_payload(
        {'question': 'quercetin HepG2?', 'scientific_scope': {
            'intervention': 'quercetin', 'biological_system': 'HepG2'}},
        {}, candidate(), contract_version='v2')


def body(value):
    return {'model': 'not-sent', 'max_tokens': 100,
            'messages': [{'role': 'system', 'content': value['prompt']},
                         {'role': 'user', 'content': json.dumps(value['input'])}],
            'response_format': {'type': 'json_object'}}


def test_v2_schema_names_every_required_facet_and_frozen_dimension(monkeypatch):
    value = payload(monkeypatch)
    schema = value['input']['output_schema']
    fields = schema['$defs']['InclusionFacetsV2']
    assert set(fields['required']) == set(FACETS)
    assert set(fields['properties']) == set(FACETS)
    assert fields['additionalProperties'] is False
    dimensions = schema['properties']['dimension_assessments']
    assert dimensions['minItems'] == dimensions['maxItems'] == 2
    assert len(dimensions['allOf']) == 2
    assert generation.validate_inclusion_model_request(value, request_body=body(value))


@pytest.mark.parametrize('change', ['schema', 'prompt', 'criteria', 'dimensions', 'response_format'])
def test_actual_paid_request_drift_rejected_before_transport(monkeypatch, change):
    value = payload(monkeypatch)
    actual = body(value)
    user = json.loads(actual['messages'][1]['content'])
    if change == 'schema':
        user.pop('output_schema')
    elif change == 'prompt':
        actual['messages'][0]['content'] = 'Return a candidate'
    elif change == 'criteria':
        user['criteria']['biological_system'] = 'another cell'
    elif change == 'dimensions':
        user['inclusion_contract']['frozen_dimensions'] = []
    elif change == 'response_format':
        actual.pop('response_format')
    actual['messages'][1]['content'] = json.dumps(user)
    with pytest.raises(ValueError, match='B3_v2_actual_request'):
        generation.validate_inclusion_model_request(value, request_body=actual)


@pytest.mark.parametrize('change', ['missing_all_facets', 'missing_one_facet', 'extra_facet', 'extra_root', 'extra_dimension_field'])
def test_missing_and_extra_response_fields_are_technical_failures(change):
    output = proposal()
    if change == 'missing_all_facets': output['source_fields'] = {}
    elif change == 'missing_one_facet': output['source_fields'].pop('time')
    elif change == 'extra_facet': output['source_fields']['invented'] = output['source_fields']['time']
    elif change == 'extra_root': output['approved'] = True
    elif change == 'extra_dimension_field': output['dimension_assessments'][0]['approved'] = True
    with pytest.raises(ValidationError):
        generation.accept_inclusion_proposal(candidate(), output, contract_version='v2')


@pytest.mark.parametrize('change', ['missing', 'duplicate', 'changed_question', 'extra'])
def test_dimension_coverage_is_exact(change):
    output = proposal()
    if change == 'missing': output['dimension_assessments'].pop()
    elif change == 'duplicate': output['dimension_assessments'][1] = deepcopy(output['dimension_assessments'][0])
    elif change == 'changed_question': output['dimension_assessments'][0]['question_value'] = 'rutin'
    elif change == 'extra':
        output['dimension_assessments'].append({
            'dimension': 'timepoint', 'question_value': '24 h', 'assessment': 'UNKNOWN',
            'source_value': None, 'evidence_refs': []})
    with pytest.raises(ValueError, match='B3_model_frozen_dimension_coverage_mismatch'):
        generation.accept_inclusion_proposal(candidate(), output, contract_version='v2')


def test_valid_unknown_stays_unknown_and_cannot_grant_authority():
    result = generation.accept_inclusion_proposal(candidate(), proposal(), contract_version='v2')
    assert all(row['assessment'] == 'UNKNOWN' for row in result['dimension_assessments'])
    assert result['scientific_authorization'] is False
    assert result['producer'].startswith(generation.INCLUSION_CONTRACT_V2)


@pytest.mark.parametrize('change', ['unknown_field_refs', 'unknown_dimension_refs', 'unknown_source_not_literal', 'bad_ref', 'unsupported_pass'])
def test_unknown_does_not_hide_forged_evidence_or_unsupported_support(change):
    output = proposal()
    dimension = output['dimension_assessments'][0]
    if change == 'unknown_field_refs': output['source_fields']['factor']['evidence_refs'] = ['s1']
    elif change == 'unknown_dimension_refs': dimension['evidence_refs'] = ['s1']
    elif change == 'unknown_source_not_literal': dimension.update(source_value='rutin', evidence_refs=['s1'])
    elif change == 'bad_ref': dimension.update(source_value='quercetin', evidence_refs=['invented'])
    elif change == 'unsupported_pass': dimension['assessment'] = 'SUPPORTED'
    with pytest.raises(ValueError):
        generation.accept_inclusion_proposal(candidate(), output, contract_version='v2')


def test_unknown_can_retain_literal_source_value_without_becoming_supported():
    output = proposal()
    output['dimension_assessments'][0].update(source_value='quercetin', evidence_refs=['s1'])
    result = generation.accept_inclusion_proposal(candidate(), output, contract_version='v2')
    assert result['dimension_assessments'][0]['assessment'] == 'UNKNOWN'


def test_v1_default_preserves_frozen_schema_and_dimension_coverage(monkeypatch):
    monkeypatch.setattr(generation, 'native_evidence', lambda record: ({}, []))
    value = generation.inclusion_model_payload({'question': 'question', 'scope': {}}, {}, candidate())
    assert value['prompt_version'] == generation.VERSION + ':B3'
    assert 'inclusion_contract' not in value['input']
    assert value['input']['output_schema'] == generation.InclusionProposal.model_json_schema()
    output = proposal()
    output['dimension_assessments'] = []
    assert generation.accept_inclusion_proposal(candidate(), output)['dimension_assessments'] == []
    assert generation.accept_inclusion_proposal(candidate(), output)['producer'] == generation.VERSION + ':budgeted_model_candidate'
