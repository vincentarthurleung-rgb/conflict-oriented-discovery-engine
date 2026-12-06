"""Opt-in, source-bound lexical projections; never experimental authority.

The frozen native vocabulary remains unchanged. We can represent an explicit
observed higher/lower comparison, and separately represent its declared groups
in Core, without classifying the unknown intervention or inferring causality.
"""
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import re

from code_engine.research.storage import digest, file_hash
from code_engine.schemas.fulltext_observation import ExperimentalObservationV3

VERSION = 'source-field-semantics-v1'


def project_source_fields(formal, source_blocks):
    original = ExperimentalObservationV3.model_validate(formal).model_dump(mode='json')
    projected = deepcopy(original)
    spans = {s['evidence_span_id']: s for s in original['provenance']['evidence_spans']}
    for span in spans.values():
        text = span['text']
        if hashlib.sha256(text.encode()).hexdigest() != span['text_hash']:
            raise ValueError('source_field_semantics_quote_hash_drift')
        block = source_blocks.get(span['block_id'])
        if block is None or block[span['char_start']:span['char_end']] != text:
            raise ValueError('source_field_semantics_quote_coordinates_drift')
    relation = original['candidate_relation']
    experiment = original['experiment']
    tested, reference = experiment.get('comparison_arm_raw'), experiment.get('control_arm_raw')
    raw_direction = relation.get('lexical_direction_raw')
    witnesses = []
    group_roles = {}
    changes = []
    # This tiny grammar deliberately declines paraphrases, negation, multiple
    # comparisons, joined table cells, reversed orientation and mixed effects.
    safe = (original['statement_role'] == 'current_study_experiment'
        and original['combination_mode'] == 'unknown'
        and not original['observation']['negation']
        and relation['lexical_direction'] == 'unclear'
        and raw_direction in ('higher', 'lower')
        and isinstance(tested, str) and bool(tested)
        and isinstance(reference, str) and bool(reference) and tested != reference
        and relation.get('subject_mention') == tested
        and isinstance(relation.get('object_mention'), str) and bool(relation['object_mention']))
    if safe:
        pattern = re.compile(r'^(?:Results: )?' + re.escape(tested)
            + r' (?:showed|had|exhibited) (?:significantly )?' + raw_direction
            + r' (?P<endpoint>[^.;:\n\t]{1,256}) than ' + re.escape(reference) + r'(?=[,.;:]|$)')
        for eid in original['observation']['evidence_span_ids']:
            span = spans.get(eid)
            if span is None or span['source_role'] != 'current':
                continue
            text = span['text']
            if re.search(r'\b(?:no|not|neither|without|zero|mixed|similar|equal|equivalent)\b', text, re.I):
                continue
            match = pattern.match(text)
            if match is None or relation['object_mention'] not in match['endpoint']:
                continue
            # A second opposed direction in the endpoint clause is unresolved.
            if re.search(r'\b(?:higher|lower)\b', match['endpoint'], re.I):
                continue
            witnesses.append({'evidence_span_id': eid, 'block_id': span['block_id'],
                'char_start': span['char_start'], 'char_end': span['char_end'],
                'text_hash': span['text_hash'], 'tested_arm': tested, 'reference_arm': reference,
                'raw_direction': raw_direction, 'relation': 'explicit_literal_higher_lower_than'})
    if witnesses:
        direction = {'higher': 'positive', 'lower': 'negative'}[raw_direction]
        projected['candidate_relation'].update(lexical_direction=direction,
            normalization_status='resolved', normalization_rule_id=VERSION + ':explicit_oriented_comparison',
            review_reasons=[r for r in relation['review_reasons'] if r != 'unmapped_lexical_direction'])
        changes.append({'field_path': '/candidate_relation/lexical_direction',
            'parent_value': relation['lexical_direction'], 'projected_value': direction,
            'raw_value': raw_direction, 'evidence_span_ids': [w['evidence_span_id'] for w in witnesses]})
        for index, intervention in enumerate(original['interventions']):
            if intervention['intervention_type'] != 'unknown' or intervention['normalization_status'] == 'resolved':
                continue
            agent = intervention.get('agent_mention')
            if agent not in (tested, reference):
                continue
            refs = []
            for eid in intervention['evidence_span_ids']:
                span = spans.get(eid)
                if span is not None and any(all(span[k] == witness[k] for k in
                        ('block_id', 'char_start', 'char_end', 'text_hash')) for witness in witnesses):
                    refs.append(eid)
            if refs:
                group_roles[index] = {'role': 'experimental_group' if agent == tested else 'control',
                    'evidence_span_ids': refs, 'agent_mention': agent,
                    'native_intervention_role_unchanged': intervention['role'],
                    'native_intervention_type_unchanged': intervention['intervention_type']}
    projected = ExperimentalObservationV3.model_validate(projected).model_dump(mode='json')
    audit = {'schema_version': VERSION, 'parent_formal_sha256': digest(original),
        'projected_formal_sha256': digest(projected), 'changes': changes,
        'source_witnesses': witnesses, 'core_group_roles': {str(k): v for k, v in group_roles.items()},
        'native_interventions_unchanged': projected['interventions'] == original['interventions'],
        'combination_unchanged': projected['combination_mode'] == original['combination_mode'],
        'causal_direction_inferred': False, 'new_experimental_relations': False,
        'scientific_authorization': False, 'human_gold': False}
    return projected, group_roles, audit


def verify_source_field_projection(record, original_formals):
    """Replay a derived native against its pinned parent and original V3 lineage.

    This proves a bounded transform, not that a model or scientist approved it.
    The caller must still run native source coordinates, gates and current review.
    """
    envelope = json.loads(Path(record['core']).read_text())
    metadata = envelope.get('source_field_semantics')
    if not metadata or metadata.get('schema_version') != VERSION:
        raise ValueError('source_field_semantics_derived_lineage_missing')
    for key in ('parent_core_pin', 'parent_formal_pin'):
        ref = metadata[key]
        if file_hash(ref['path']) != ref['sha256']:
            raise ValueError('source_field_semantics_parent_pin_drift')
    parent = json.loads(Path(metadata['parent_core_pin']['path']).read_text())
    original = parent['ExperimentalObservationV3']
    if (json.loads(Path(metadata['parent_formal_pin']['path']).read_text()) != original
            or original not in original_formals):
        raise ValueError('source_field_semantics_parent_not_original_v3')
    lineage = record.get('v3_lineage') or record.get('v3_lineage_material') or {}
    blocks = deepcopy(lineage.get('source_blocks') or {})
    article = json.loads(Path(record['source']['article_path']).read_text())
    packet = json.loads(Path(record['packet']).read_text())
    mapped = {s['evidence_span_id']: s for s in packet['evidence_spans']}
    for span in original['provenance']['evidence_spans']:
        if span['block_id'] not in blocks:
            mapped_span = mapped[span['evidence_span_id']]
            if mapped_span.get('parent_block_span') or mapped_span.get('source_xml_pin'):
                raise ValueError('source_field_semantics_frozen_blocks_required')
            blocks[span['block_id']] = article['sections'][mapped_span['section_index']]['text']
    from .assembly import assemble_v3, SEMANTIC_MACHINE_VERSION
    rebuilt = assemble_v3(original, source_artifact=metadata['parent_core_pin']['path'],
        source_blocks=blocks, separate_raw_values=True, source_field_semantics=VERSION)['envelope']
    expected_core = rebuilt['ExperimentalCore']
    expected_core['revision']['supersedes_revision_id'] = parent['ExperimentalCore']['revision']['identity']
    if (envelope['ExperimentalObservationV3'] != rebuilt['ExperimentalObservationV3']
            or envelope['ExperimentalCore'] != expected_core
            or metadata['projection'] != rebuilt['source_field_semantics']['projection']
            or envelope['ExperimentalCore']['revision']['provenance']['producer'] != SEMANTIC_MACHINE_VERSION):
        raise ValueError('source_field_semantics_derived_projection_mismatch')
    return True
