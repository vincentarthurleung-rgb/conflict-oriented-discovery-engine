"""Explicit source semantics create new candidates, never scientific authority."""
from copy import deepcopy
import hashlib
import json

import pytest

from code_engine.extraction_assets.experimental_core.assembly import assemble_v3, MACHINE_VERSION, SEMANTIC_MACHINE_VERSION
from code_engine.extraction_assets.experimental_core.source_field_semantics import VERSION, project_source_fields, verify_source_field_projection
from code_engine.research.machine_component_recovery import recover_source_components
from code_engine.research.machine_facts import preflight_experimental_fact
from code_engine.research.record_store import export_records
from code_engine.research.retained_revalidation import load_revalidation
from code_engine.research.storage import atomic, file_hash
from tests.test_system_a_machine_pipeline import synthetic_record


def record_for(root, *, direction='higher', text=None):
    record = synthetic_record(root, 0, 'decreased')
    envelope = json.loads(record['core'].read_text())
    formal = envelope['ExperimentalObservationV3']
    text = text or f'Extract-U showed significantly {direction} total phenolic content than Extract-V.'
    article = json.loads(open(record['source']['article_path']).read())
    article['sections'][0]['text'] = text
    atomic(record['source']['article_path'], article)
    record['source']['binding']['source_sha256'] = file_hash(record['source']['article_path'])
    span = formal['provenance']['evidence_spans'][0]
    span.update(text=text, char_start=0, char_end=len(text), text_hash=hashlib.sha256(text.encode()).hexdigest())
    formal['provenance']['fulltext_source_hash'] = record['source']['binding']['source_sha256']
    formal['experiment'].update(experiment_label_raw='extract comparison', comparison_arm_raw='Extract-U',
        control_arm_raw='Extract-V', experimental_design_raw=text, model_system_raw=None,
        experimental_unit_raw=None, species_raw=None, tissue_raw=None, disease_model_raw=None, genotype_raw=None)
    intervention = deepcopy(formal['interventions'][0])
    intervention.update(agent_mention='Extract-U', intervention_type='unknown', intervention_type_raw=None,
        target_mention=None, role='primary', normalization_status='reviewable_unknown',
        review_reasons=['unmapped_intervention_type'], dose_raw=None, duration_raw=None, route_raw=None, method_raw=None)
    second = deepcopy(intervention)
    second.update(intervention_id='OTHER_NATIVE_INTERVENTION', agent_mention='Extract-V', role='unknown',
        review_reasons=['unmapped_intervention_type', 'unmapped_intervention_role'])
    formal['interventions'] = [intervention, second]
    formal['measurement'].update(measured_entity_mention='total phenolic content', endpoint_raw='total phenolic content',
        outcome_mention='total phenolic content', assay_or_readout_raw=None, measurement_dimension='unknown',
        measurement_dimension_raw='abundance', normalization_status='reviewable_unknown')
    formal['observation'].update(observed_result=text, comparison_raw='Extract-U versus Extract-V', negation=False)
    formal['candidate_relation'].update(subject_mention='Extract-U', object_mention='total phenolic content',
        relation_raw=direction, lexical_direction_raw=direction, lexical_direction='unclear',
        normalization_status='reviewable_unknown', review_reasons=['unmapped_lexical_direction'])
    formal.update(combination_mode='unknown', combination_mode_raw='unknown')
    blocks = {span['block_id']: text}
    old = assemble_v3(formal, source_artifact=record['core'], source_blocks=blocks, separate_raw_values=True)
    atomic(record['core'], old['envelope'])
    packet = json.loads(record['packet'].read_text())
    packet['evidence_spans'] = [{**span, 'section_index': 0}]
    packet['Core_revision_id'] = old['envelope']['ExperimentalCore']['revision']['identity']
    atomic(record['packet'], packet)
    return record, formal, blocks


@pytest.mark.parametrize('raw, expected', [('higher', 'positive'), ('lower', 'negative')])
def test_explicit_projection_updates_native_and_core_without_resolving_intervention(tmp_path, raw, expected):
    record, formal, blocks = record_for(tmp_path / 'record', direction=raw)
    before = deepcopy(formal)
    result = assemble_v3(formal, source_artifact=record['core'], source_blocks=blocks,
        separate_raw_values=True, source_field_semantics=VERSION)
    envelope = result['envelope']
    native, core = envelope['ExperimentalObservationV3'], envelope['ExperimentalCore']
    assert formal == before
    assert native['candidate_relation']['lexical_direction'] == core['results'][0]['direction'] == expected
    assert native['candidate_relation']['lexical_direction_raw'] == raw
    assert native['interventions'] == formal['interventions']
    assert all(i['intervention_type'] == 'unknown' for i in native['interventions'])
    assert [f['role'] for f in core['factors'][:2]] == ['experimental_group', 'control']
    assert not core['results'][0]['comparison_factor_refs']
    assert {link['relation_type'] for link in core['linkages']} == {'measurement_produces_result'}
    assert core['revision']['provenance']['producer'] == SEMANTIC_MACHINE_VERSION
    assert not envelope['scientific_authorization'] and not result['strict_core_eligible']
    assert envelope['source_field_semantics']['projection']['native_interventions_unchanged']
    old = assemble_v3(formal, source_artifact=record['core'], source_blocks=blocks, separate_raw_values=True)['envelope']
    assert old['ExperimentalCore']['revision']['provenance']['producer'] == MACHINE_VERSION
    assert old['ExperimentalCore']['results'][0]['direction'] == 'unclear'


@pytest.mark.parametrize('fault', ['negation', 'no_comparator', 'wrong_arm', 'mixed', 'combination',
    'zero', 'unknown', 'loose_word', 'unsupported_source', 'opposed_endpoint', 'not_significant'])
def test_unresolved_or_wrong_comparisons_are_not_projected(tmp_path, fault):
    text = ('Extract-V showed significantly higher total phenolic content than Extract-U.' if fault == 'wrong_arm'
        else 'Extract-U had no significantly higher total phenolic content than Extract-V.' if fault == 'unsupported_source'
        else 'Extract-U showed higher total phenolic content and lower activity than Extract-V.' if fault == 'opposed_endpoint'
        else 'Extract-U showed not significantly higher total phenolic content than Extract-V.' if fault == 'not_significant'
        else None)
    record, formal, blocks = record_for(tmp_path / 'record', text=text)
    if fault == 'negation': formal['observation']['negation'] = True
    elif fault == 'no_comparator': formal['experiment']['control_arm_raw'] = None
    elif fault == 'mixed': formal['candidate_relation']['lexical_direction'] = 'mixed'
    elif fault == 'combination': formal['combination_mode'] = 'concurrent'
    elif fault == 'zero': formal['candidate_relation'].update(lexical_direction='neutral', lexical_direction_raw='zero')
    elif fault == 'unknown': formal['candidate_relation']['lexical_direction_raw'] = None
    elif fault == 'loose_word': formal['candidate_relation']['lexical_direction_raw'] = 'significantly higher'
    projected, roles, audit = project_source_fields(formal, blocks)
    assert projected == formal
    assert roles == {} and audit['changes'] == []


def test_projection_requires_exact_original_source_coordinates(tmp_path):
    _, formal, blocks = record_for(tmp_path / 'record')
    blocks[next(iter(blocks))] = 'FORGED SOURCE'
    with pytest.raises(ValueError, match='coordinates_drift'):
        project_source_fields(formal, blocks)


def test_new_recovery_pins_parent_versions_and_replays_derived_native_lineage(tmp_path):
    record, formal, blocks = record_for(tmp_path / 'record')
    record['v3_lineage'] = {'source_blocks': blocks}
    permissions = ('experimental_fact_authorization', 'machine_review_authorization', 'context_review_authorization')
    for name in permissions:
        record[name] = {'fake': 'old_authorization'}
        record['prepared'][name] = {'fake': 'old_authorization'}
    parent = record['core'].read_bytes()
    recovered = recover_source_components(record, tmp_path / 'new', source_field_semantics=VERSION)
    assert record['core'].read_bytes() == parent and recovered['core'] != record['core']
    assert all(name not in recovered and name not in recovered['prepared'] for name in permissions)
    assert recovered['recovery']['formal_unchanged'] is False
    new = {**record, **recovered}
    assert verify_source_field_projection(new, [formal])
    envelope = json.loads(recovered['core'].read_text())
    assert json.loads(recovered['packet'].read_text())['Core_revision_id'] == envelope['ExperimentalCore']['revision']['identity']
    assert preflight_experimental_fact(new)['eligible_for_review']
    assert recover_source_components(new, tmp_path / 'again', source_field_semantics=VERSION) is None
    # A default old recovery must never downgrade a newer semantic candidate.
    assert recover_source_components(new, tmp_path / 'old_default') is None
    assert not recovered['prepared'].get('scientific_authorization', False)
    with pytest.raises(ValueError, match='parent_not_original_v3'):
        verify_source_field_projection(new, [])
    envelope['ExperimentalObservationV3']['candidate_relation']['lexical_direction'] = 'negative'
    atomic(recovered['core'], envelope)
    with pytest.raises(ValueError, match='derived_projection_mismatch'):
        verify_source_field_projection(new, [formal])


@pytest.mark.parametrize('fault', [None, 'no_projection', 'parent_hash', 'parent_formal',
    'not_member', 'source_block', 'role_mapping', 'native_direction', 'core_direction', 'packet_mapping'])
def test_retained_derived_formal_requires_full_pinned_replay(tmp_path, fault):
    record, formal, blocks = record_for(tmp_path / 'record')
    record['prompt'] = record['core'].with_name('review_prompt.txt')
    record['prompt'].write_text('SYNTHETIC ORIGINAL EXTRACTION REVIEW INPUT')
    response = tmp_path / 'original_response.json'
    validated = tmp_path / 'original_validated.json'
    atomic(response, {'choices': [{'finish_reason': 'stop', 'message': {'content': 'SYNTHETIC'}}]})
    atomic(validated, {'experimental_observations': [formal]})
    record['v3_lineage'] = {'response': {'path': str(response), 'sha256': file_hash(response)},
        'validated': {'path': str(validated), 'sha256': file_hash(validated)}, 'source_blocks': blocks,
        'hydration_context': {**record['source']['identity'],
            'fulltext_source_hash': record['source']['binding']['source_sha256']}}
    recovered = recover_source_components(record, tmp_path / 'new', source_field_semantics=VERSION)
    new = {**record, **recovered}
    envelope = json.loads(new['core'].read_text())
    metadata = envelope['source_field_semantics']
    if fault == 'no_projection': envelope.pop('source_field_semantics')
    elif fault == 'parent_hash': metadata['parent_core_pin']['sha256'] = '0' * 64
    elif fault == 'parent_formal':
        wrong = deepcopy(formal)
        wrong['candidate_relation']['lexical_direction_raw'] = 'lower'
        atomic(metadata['parent_formal_pin']['path'], wrong)
        metadata['parent_formal_pin']['sha256'] = file_hash(metadata['parent_formal_pin']['path'])
    elif fault == 'not_member':
        atomic(validated, {'experimental_observations': []})
        new['v3_lineage']['validated']['sha256'] = file_hash(validated)
    elif fault == 'source_block': new['v3_lineage']['source_blocks'][next(iter(blocks))] = 'FORGED BLOCK'
    elif fault == 'role_mapping': metadata['projection']['core_group_roles']['0']['role'] = 'control'
    elif fault == 'native_direction': envelope['ExperimentalObservationV3']['candidate_relation']['lexical_direction'] = 'negative'
    elif fault == 'core_direction': envelope['ExperimentalCore']['results'][0]['direction'] = 'negative'
    elif fault == 'packet_mapping':
        packet = json.loads(new['packet'].read_text())
        packet['evidence_spans'][0]['char_start'] = 1
        atomic(new['packet'], packet)
    if fault: atomic(new['core'], envelope)
    manifest = export_records([new], tmp_path / 'retained')
    configuration = tmp_path / 'revalidation.json'
    atomic(configuration, {'schema_version': 'retained_source_revalidation_v1', 'entries': [{
        'publication_identity': record['source']['identity']['pmcid'],
        'source_sha256': record['source']['binding']['source_sha256'],
        'retained_record_manifest': manifest}]})
    pin = {'path': str(configuration), 'sha256': file_hash(configuration)}
    if fault:
        with pytest.raises(ValueError): load_revalidation(pin)
    else:
        assert load_revalidation(pin)['entries'][0]['retained_record_manifest'] == manifest
