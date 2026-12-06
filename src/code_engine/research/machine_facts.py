"""Source-scoped reviewed experimental facts, independent of causal authority."""
from __future__ import annotations

from copy import deepcopy
import hashlib
import json
from pathlib import Path

from .storage import digest, file_hash


def _literal_components(core, texts):
    reasons = []
    for group, fields in (('factors', ('raw_text',)), ('measurements',
        ('measured_entity_raw', 'property_or_endpoint_raw', 'method_raw', 'unit_raw')),
        ('results', ()), ('linkages', ())):
        for component in core[group]:
            if group == 'factors' and not component.get('raw_text'):
                reasons.append('fact_factor_raw_identity_missing')
            refs = component['evidence_anchor_ids']
            if not refs or not set(refs) <= texts.keys():
                reasons.append('fact_component_evidence_missing:' + group)
                continue
            for field in fields:
                raw = component.get(field)
                if raw is not None and (not isinstance(raw, str) or not raw or not any(
                        raw in text for ref in refs for text in
                        (texts[ref] if isinstance(texts[ref], list) else [texts[ref]]))):
                    reasons.append('fact_component_not_literal_source_bound:' + group + '.' + field)
    return reasons


def _type_and_linkage(formal, core):
    from code_engine.extraction_assets.experimental_core.type_policy import ACTIVE_ROLES, GROUP_ROLES
    reasons = []
    observation_type = core['revision']['observation_type']
    if observation_type not in ('interventional_experiment', 'observational_comparison', 'descriptive_measurement'):
        return ['fact_observation_type_not_experimental']
    factors = {row['factor_id']: row for row in core['factors']}
    measurements = {row['measurement_id']: row for row in core['measurements']}
    active = {key for key, factor in factors.items() if factor['role'] in ACTIVE_ROLES}
    groups = {key for key, factor in factors.items() if factor['role'] in GROUP_ROLES}
    native_active = [intervention for intervention in formal['interventions']
        if intervention['intervention_type'] not in ('observational_no_intervention', 'unknown')]
    if observation_type == 'descriptive_measurement' and (active or native_active):
        reasons.append('descriptive_fact_type_conflicts_with_active_intervention')
    if observation_type == 'interventional_experiment' and not active:
        reasons.append('fact_active_factor_missing')
    if observation_type == 'observational_comparison' and len(groups) < 2:
        reasons.append('fact_comparison_groups_missing')
    links = {(link['relation_type'], link['source_ref'], link['target_ref']) for link in core['linkages']}
    for measurement in measurements.values():
        if not (measurement.get('measured_entity_raw') or measurement.get('property_or_endpoint_raw')):
            reasons.append('fact_measurement_raw_identity_missing')
    result_measurements = set()
    for result in core['results']:
        rid, mid = result['observed_result_id'], result.get('measurement_ref')
        result_measurements.add(mid)
        if mid not in measurements or ('measurement_produces_result', mid, rid) not in links:
            reasons.append('fact_explicit_measurement_result_link_missing')
        if not (result.get('qualitative_result') or result.get('quantitative_value_raw') is not None):
            reasons.append('fact_observed_result_value_missing')
        comparisons = set(result['comparison_factor_refs'])
        baseline = result.get('baseline_ref')
        directional = result.get('direction') in ('positive', 'negative', 'increased', 'decreased', 'increase', 'decrease')
        directional = directional or result.get('sign') in ('1', '+1', '-1', 'positive', 'negative')
        comparative = (observation_type != 'descriptive_measurement' or directional
            or bool(comparisons or baseline or formal['observation'].get('comparison_raw')))
        if comparative and not comparisons and baseline is None:
            reasons.append('fact_comparative_result_comparator_missing')
        for comparator in comparisons:
            if comparator not in factors or ('result_compared_against_factor', rid, comparator) not in links:
                reasons.append('fact_explicit_result_comparator_link_missing')
        if baseline is not None and (baseline not in factors or ('result_uses_baseline', rid, baseline) not in links):
            reasons.append('fact_explicit_result_baseline_link_missing')
        if observation_type == 'interventional_experiment' and not any(
                ('factor_applies_to_measurement', fid, mid) in links for fid in active):
            reasons.append('fact_explicit_intervention_measurement_link_missing')
    for fid in active:
        if not any(('factor_applies_to_measurement', fid, mid) in links for mid in result_measurements):
            reasons.append('fact_active_factor_not_linked_to_result_measurement')
    return list(dict.fromkeys(reasons))


def _fact_integrity(core, audit):
    """V2 counts distinct group factors; historical V1 counted role labels."""
    from code_engine.extraction_assets.experimental_core.type_policy import GROUP_ROLES
    if (core['revision']['observation_type'] == 'observational_comparison'
            and audit['structural_integrity'] == 'incomplete_missing_factor'
            and audit['issues'] == ['group_comparison_missing']
            and len({row['factor_id'] for row in core['factors'] if row['role'] in GROUP_ROLES}) >= 2):
        from code_engine.extraction_assets.experimental_core.integrity import evaluate_integrity
        # After independently checking the comparison cardinality, run every
        # remaining structural check on unchanged components/references.
        integrity, _, _ = evaluate_integrity(observation_type='descriptive_measurement',
            factors=core['factors'], measurements=core['measurements'], results=core['results'],
            links=core['linkages'], reference_audit=audit['reference_audit'])
        return integrity
    return audit['structural_integrity']


def _verify_xml_evidence(record, spans):
    for span in spans:
        if not span.get('source_xml_pin'):
            continue
        from code_engine.orchestration.pilot_linkage import _xml_node
        from scripts.search_plan_v24_alpha318a1_source_contracts import node_text
        pin = span['source_xml_pin']
        article = json.loads(Path(record['source']['article_path']).read_text())
        if file_hash(pin['path']) != pin['sha256'] or article.get('original_xml_sha256') != pin['sha256']:
            raise ValueError('fact_original_xml_binding_mismatch')
        text = node_text(_xml_node(pin['path'], span['source_xpath']))
        start, end = span['char_start'], span['char_end']
        if not (0 <= start < end <= len(text) and text[start:end] == span['text']
                and hashlib.sha256(span['text'].encode()).hexdigest() == span['text_hash']):
            raise ValueError('fact_xml_evidence_coordinate_or_hash_mismatch')


def _source_fact_checks(record):
    """The same deterministic source checks before and after paid review."""
    from code_engine.orchestration.pilot_assessment_generation import native_evidence
    from code_engine.fulltext.experimental_projection_handoff import _validate_core
    formal, spans = native_evidence(record)
    _verify_xml_evidence(record, spans)
    core = json.loads(Path(record['core']).read_text())['ExperimentalCore']
    audit = _validate_core(core, formal)
    integrity = _fact_integrity(core, audit)
    reasons = []
    if formal['statement_role'] != 'current_study_experiment':
        reasons.append('fact_not_current_study_experiment')
    if integrity != 'structurally_complete':
        reasons.append('fact_structural_integrity:' + integrity)
    texts = {}
    for span in spans:
        # A table quote may map to several physical cells. Preserve alternatives
        # and test each independently; concatenation would fabricate a source
        # string and assigning only the last cell would lose genuine evidence.
        for ref in {span['evidence_span_id'], span.get('anchor_id'), span.get('evidence_segment_id')} - {None}:
            texts.setdefault(ref, []).append(span['text'])
    native_refs = set(formal['evidence_span_ids']) | set(formal['measurement']['evidence_span_ids']) | set(formal['observation']['evidence_span_ids'])
    for intervention in formal['interventions']:
        native_refs.update(intervention['evidence_span_ids'])
    if not native_refs <= texts.keys():
        reasons.append('fact_native_component_unknown_evidence_reference')
    reasons.extend(_literal_components(core, texts))
    reasons.extend(_type_and_linkage(formal, core))
    return formal, core, audit, integrity, list(dict.fromkeys(reasons))


def preflight_experimental_fact(record):
    """Reject known source/structure failures without issuing any authority.

    Missing typed relations can be proposed by two isolated reviewers, so they
    are review requirements rather than preflight blockers. A missing literal
    component, absent comparator candidate or invalid reference is not repaired
    by review and must be fixed before paying for it. Admission always repeats
    these checks and independently authenticates the actual review.
    """
    result = {'schema_version': 'experimental_fact_preflight_v1',
        'eligible_for_review': False, 'blockers': [], 'review_requirements': [],
        'scientific_authorization': False, 'fact_eligible': False,
        'causal_eligible': False, 'conflict_eligible': False, 'publication_eligible': False}
    repairable = {'fact_explicit_measurement_result_link_missing',
        'fact_explicit_result_comparator_link_missing', 'fact_explicit_result_baseline_link_missing',
        'fact_explicit_intervention_measurement_link_missing',
        'fact_active_factor_not_linked_to_result_measurement'}
    try:
        formal, core, audit, integrity, reasons = _source_fact_checks(record)
        from code_engine.extraction_assets.experimental_core.type_policy import GROUP_ROLES
        groups=[factor for factor in core['factors'] if factor['role'] in GROUP_ROLES]
        tested_arm=formal['experiment'].get('comparison_arm_raw')
        # A sole tested arm cannot be proposed as its own reference. Old
        # automatic cores called comparison_arm_raw a comparator; recognize
        # that exact field/value without granting a new role or relationship.
        distinct_groups={factor['factor_id'] for factor in groups}
        reference_candidate=any(factor['role'] in ('control','comparator','baseline')
            and factor.get('raw_text')!=tested_arm for factor in groups)
        if len(distinct_groups)>=2 or reference_candidate:
            repairable.add('fact_comparative_result_comparator_missing')
        for reason in reasons:
            result['review_requirements' if reason in repairable else 'blockers'].append(reason)
        result.update(observation_id=formal['observation_id'], structural_integrity=integrity,
            source_sha256=record['source']['binding']['source_sha256'])
    except (ValueError, KeyError, TypeError, IndexError) as error:
        result['blockers'].append(str(error))
    result['eligible_for_review'] = not result['blockers']
    return result


def validate_experimental_fact(record, store, review):
    """Recheck actual artifacts and authenticated review, never caller flags.

    A source fact may contain unresolved global identities and unknown dose or
    time.  This function grants no causal, conflict or publication permission.
    """
    reasons = []
    result = {'eligible': False, 'reasons': reasons, 'admission_layer': 'reviewed_experimental_fact',
        'causal_eligible': False, 'conflict_eligible': False, 'publication_eligible': False,
        'human_gold': False, 'system_b_decision_inputs': False}
    try:
        if store is None or store.policy.get('version') != 2:
            raise ValueError('fact_requires_version_two_system_a_authority')
        if not isinstance(review, dict) or review.get('status') != 'APPROVED':
            raise ValueError('fact_review_not_approved')
        pin = review.get('authorization')
        if not pin or record.get('experimental_fact_authorization', pin) != pin:
            raise ValueError('fact_review_authorization_mismatch')
        envelope = json.loads(Path(record['core']).read_text())
        from .machine_authority import native_binding
        native = native_binding(envelope)
        binding = store.bindings.get(native['observation_id'])
        if not binding or any(binding.get(key) != value for key, value in native.items()):
            raise ValueError('fact_review_native_binding_mismatch')
        if not store.current_binding(binding):
            raise ValueError('fact_review_stale_source_or_native_version')
        if not store.verify(pin, kind='fact', binding=binding):
            raise ValueError('fact_review_not_authenticated')
        if not store.has_machine_consensus(pin):
            raise ValueError('fact_requires_two_isolated_machine_review_lanes')
        if not any(ref['sha256'] == file_hash(record['packet']) for ref in binding['pins']):
            raise ValueError('fact_packet_not_authenticated')
        formal, core, audit, integrity, source_reasons = _source_fact_checks(record)
        reasons.extend(source_reasons)
        if record['source']['binding']['source_sha256'] != binding['source_sha256']:
            reasons.append('fact_review_source_mismatch')
        result.update(observation_id=formal['observation_id'], source_sha256=binding['source_sha256'],
            native_binding=native, observation_type=core['revision']['observation_type'],
            experimental_fact_authorization=deepcopy(pin), structural_integrity=integrity,
            type_policy='v2_exact_distinct_group_factors')
    except (ValueError, KeyError, TypeError, IndexError) as error:
        reasons.append(str(error))
    result['reasons'] = list(dict.fromkeys(reasons))
    result['eligible'] = not result['reasons']
    return result


def build_fact_payload(record, store):
    """Return immutable, source-scoped raw facts only after revalidation."""
    pin = record.get('experimental_fact_authorization')
    gate = validate_experimental_fact(record, store, {'status': 'APPROVED', 'authorization': pin})
    if not gate['eligible']:
        raise ValueError('experimental_fact_not_admitted:' + ';'.join(gate['reasons']))
    from code_engine.orchestration.pilot_assessment_generation import native_evidence, recovered_facets
    formal, spans = native_evidence(record)
    envelope = json.loads(Path(record['core']).read_text())
    facets = recovered_facets(formal, spans)
    limitations = []
    for field in ('dose', 'time'):
        if facets[field]['value'] is None:
            limitations.append(field + '_unknown_limits_stratified_analysis')
    source_binding = {'observation_id': formal['observation_id'],
        'experiment_id': formal['experiment']['experiment_id'],
        'source_document_id': formal['provenance']['source_document_id'],
        'source_sha256': record['source']['binding']['source_sha256'],
        'formal_sha256': digest(formal), 'core_sha256': digest(envelope['ExperimentalCore'])}
    payload = {'schema_version': 'reviewed_experimental_fact_v1', 'immutable': True,
        'admission_layer': 'reviewed_experimental_fact', 'policy_id': store.policy_id,
        'policy_sha256': store.policy_sha256, 'source_binding': source_binding,
        'source_bindings': [deepcopy(store.bindings[formal['observation_id']])],
        'experimental_fact_authorization': deepcopy(pin), 'ExperimentalObservationV3': deepcopy(formal),
        'ExperimentalCore': deepcopy(envelope['ExperimentalCore']), 'source_evidence': deepcopy(spans),
        'source_fields': facets, 'limitations': limitations,
        'field_authority': 'source_fields_define_literal_support_native_payload_preserved_as_reviewed_material',
        'global_identity_required_for_fact': False,
        'cross_publication_reuse_authorized': False, 'causal_eligible': False,
        'conflict_eligible': False, 'publication_eligible': False, 'human_gold': False,
        'system_b_decision_inputs': False}
    payload['identity'] = digest(payload)
    return payload
