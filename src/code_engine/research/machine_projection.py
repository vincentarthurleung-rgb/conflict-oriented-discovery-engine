"""Bounded native projection after authenticated review, using existing rules."""
from copy import deepcopy
from pathlib import Path
import re
from .storage import digest


def project_reviewed_native(row, *, policy_version='v1', identity_resources=None):
    if policy_version in ('v2', 'machine-dual-review-v2', 'machine-reviewed-v2'):
        return _project_v2(row, identity_resources=identity_resources)
    if policy_version not in ('v1', 'machine-dual-review-v1', 'machine-reviewed-v1'):
        raise ValueError('unknown_native_projection_policy')
    from code_engine.normalization.resolver import ResolverCascade
    from code_engine.normalization.intervention_semantics import interpret_evidence_semantics, relation_from_semantic_sign, STRICT_CAUSAL_CORE
    formal=row.get('formal_v3_native_payload') or row.get('ExperimentalObservationV3') or row['fulltext_l1_v2_observation']
    value={k:deepcopy(row[k]) for k in ('schema_version','adapter_mode','formal_v3_native_payload',
        'ExperimentalObservationV3','fulltext_l1_v2_observation','ExperimentalCore','experimental_core',
        'experimental_core_handoff_audit','machine_review_authorization') if k in row}
    value['observation_id']=formal['observation_id']
    # Ignore all caller-provided semantic/normalization assertions. Decisions
    # below are derived again from the signed native payload and local registry.
    for key in ('evidence_semantics','scientific_semantics_decision','core_projection_relation',
                'subject_endpoint','object_endpoint','direct_relation_sign','relation_family','formal_relation'):
        value.pop(key,None)
    for role in ('subject','object'):
        for suffix in ('canonical_id','canonical_name','entity_type','normalization_status'):
            value.pop(role+'_'+suffix,None)
    value['subject_raw']=formal['candidate_relation'].get('subject_mention')
    value['object_raw']=formal['candidate_relation'].get('object_mention')
    value['relation_raw']=formal['candidate_relation'].get('relation_raw')
    value['direction']=formal['candidate_relation']['lexical_direction']
    value['context']={'species':formal['experiment'].get('species_raw')}
    primary=[x for x in formal['interventions'] if x['role']=='primary']
    refs=set(formal['observation']['evidence_span_ids'])
    if len(primary)==1:refs.update(primary[0]['evidence_span_ids'])
    spans=[s for s in formal['provenance']['evidence_spans'] if s['evidence_span_id'] in refs]
    value['evidence_sentence']=' '.join(s['text'] for s in spans)
    from code_engine.normalization.hub import EntityResolutionHub
    from code_engine.normalization.cache import EntityCache
    from code_engine.normalization.providers.local_cache import LocalCacheProvider
    from code_engine.normalization.providers.null import NullProvider
    hub=EntityResolutionHub([LocalCacheProvider(EntityCache(Path(__file__).resolve().parents[3]/'data/index/entity_cache')),NullProvider()])
    resolver=ResolverCascade(hub=hub,execute=False,network_enabled=False,api_enabled=False,entity_network_lookup=False,
        entity_llm_proposer=False,entity_llm_cleaner=False,external_clients={})
    audit={}
    for role in ('subject','object'):
        raw=value[role+'_raw']
        if not raw or not any(raw in s['text'] for s in spans):continue
        decision=resolver.resolve_entity(raw,{'species':formal['experiment'].get('species_raw'),'mention_role':role})
        audit[role]=decision.model_dump(mode='json')
        if decision.normalization_status=='resolved' and decision.allow_high_confidence_graph_use:
            value.update({role+'_canonical_id':decision.canonical_id,role+'_canonical_name':decision.canonical_name,
                role+'_entity_type':decision.entity_type,role+'_normalization_status':'resolved'})
    sem=interpret_evidence_semantics(value)
    valid_design=(formal['statement_role']=='current_study_experiment' and len(primary)==1 and len(formal['interventions'])==1
        and not formal['observation']['negation']
        and primary[0]['normalization_status']=='resolved' and formal['experiment']['design_normalization_status']=='resolved'
        and formal['experiment']['design_type'] in ('in_vitro','in_vivo')
        and formal['measurement']['normalization_status']=='resolved' and formal['measurement']['measurement_dimension']!='unknown'
        and sem.intervention_type==primary[0]['intervention_type'] and sem.retained_layer==STRICT_CAUSAL_CORE)
    if valid_design:
        value['core_projection_relation']=relation_from_semantic_sign(sem.derived_causal_sign)
        value['core_projection_status']='eligible'
    else:
        sem.evidence_design_eligible=False
        sem.conflict_eligible=False
        sem.semantic_hard_exclusions.append('reviewed_native_projection_requirements_unresolved')
    value['evidence_semantics']=sem.to_dict()
    value['derived_causal_sign']=sem.derived_causal_sign
    value['machine_projection_audit']={'version':'source_bound_native_projection_v1','normalization':audit,
        'source_span_ids':sorted(refs),'formal_sha256':digest(formal),'valid_design':valid_design}
    return value


def _source_texts(formal):
    texts = {}
    for span in formal['provenance']['evidence_spans']:
        texts[span['evidence_span_id']] = span['text']
        if span.get('anchor_id'):
            texts[span['anchor_id']] = span['text']
    return texts


def _supported(component, texts, fields=()):
    refs = component.get('evidence_anchor_ids', component.get('evidence_span_ids', []))
    if not refs or not set(refs) <= texts.keys():
        return False
    return all(component.get(field) and any(component[field] in texts[r] for r in refs) for field in fields)


def _drug_component_chain(formal, core, primary, texts):
    """Require typed explicit component links; never recover by proximity."""
    if not core:
        return False, ['reviewed_experimental_core_missing'], []
    from code_engine.fulltext.experimental_projection_handoff import _validate_core
    _validate_core(core, formal)
    reasons = []
    agent = primary.get('agent_mention')
    active = [f for f in core['factors'] if f['role'] in
              ('intervention', 'treatment', 'exposure', 'genetic_manipulation')]
    controls = [f for f in core['factors'] if f['role'] in ('control', 'comparator', 'baseline')]
    # A mixture, co-treatment or second active factor cannot be attributed to
    # this one agent by omitting it from the causal projection.
    if len(active) != 1 or not agent or not active[0].get('raw_text') or agent not in active[0]['raw_text']:
        return False, ['drug_active_factor_not_uniquely_bound'], []
    factor = active[0]
    control_raw = formal['experiment'].get('control_arm_raw')
    controls = [f for f in controls if f.get('raw_text') == control_raw and _supported(f, texts, ('raw_text',))]
    if len(controls) != 1 or not _supported(factor, texts, ('raw_text',)):
        return False, ['drug_control_or_intervention_evidence_unresolved'], []
    control = controls[0]
    measurements = [m for m in core['measurements'] if
        formal['candidate_relation'].get('object_mention') in
        (m.get('property_or_endpoint_raw'), m.get('measured_entity_raw'))
        and m.get('method_raw') == formal['measurement'].get('assay_or_readout_raw')
        and _supported(m, texts, ('property_or_endpoint_raw', 'method_raw'))]
    if len(measurements) != 1:
        return False, ['drug_measurement_not_uniquely_bound'], []
    measurement = measurements[0]
    results = [r for r in core['results'] if r.get('measurement_ref') == measurement['measurement_id']
        and control['factor_id'] in set(r.get('comparison_factor_refs', [])) | {r.get('baseline_ref')}
        and _supported(r, texts)]
    if len(results) != 1:
        return False, ['drug_result_comparator_not_uniquely_bound'], []
    result = results[0]
    if result.get('negation'):
        reasons.append('negated_component_result_not_signed_causal_edge')
    direction = formal['candidate_relation']['lexical_direction']
    if result.get('direction') != direction:
        reasons.append('native_component_direction_mismatch')
    required = [('factor_applies_to_measurement', factor['factor_id'], measurement['measurement_id']),
                ('measurement_produces_result', measurement['measurement_id'], result['observed_result_id'])]
    available = {(link['relation_type'], link['source_ref'], link['target_ref']): link
                 for link in core['linkages'] if _supported(link, texts)}
    comparator = [(kind, result['observed_result_id'], control['factor_id']) for kind in
                  ('result_compared_against_factor', 'result_uses_baseline')]
    if not all(item in available for item in required) or not any(item in available for item in comparator):
        reasons.append('drug_explicit_component_chain_missing')
    ids = [available[item]['linkage_id'] for item in required + comparator if item in available]
    return not reasons, reasons, ids


def _effect_classification(formal, core):
    direction = formal['candidate_relation']['lexical_direction']
    results = (core or {}).get('results', [])
    nonsignificant = any(re.search(r'\b(?:not (?:statistically )?significant|non significant|nonsignificant|no (?:statistically )?significant)\b',
        str(result.get('significance_status', '')).casefold().replace('_', ' ').replace('-', ' ')) for result in results)
    nonsignificant = nonsignificant or bool(re.search(r'\b(?:not (?:statistically )?significant(?:ly)?|non-significant|no (?:statistically )?significant)\b',
        formal['observation'].get('statistical_support_raw') or '', re.I))
    reported_zero = (direction == 'neutral' and any(type(result.get('effect_size')) in (int, float)
        and result['effect_size'] == 0 for result in results))
    classification = ('non_significant' if nonsignificant else 'reported_zero_effect' if reported_zero else
        'neutral' if direction == 'neutral' else 'directional' if direction in ('positive', 'negative') else 'unknown')
    return classification, nonsignificant, results


def _project_v2(row, *, identity_resources):
    from code_engine.normalization.intervention_semantics import (
        EvidenceSemantics, STRICT_CAUSAL_CORE, INTERVENTION_OBSERVATION,
        interpret_evidence_semantics, relation_from_semantic_sign, _sentence_intervention)
    from code_engine.schemas.fulltext_observation import ExperimentalObservationV3
    from .scientific_identity import load_identity_resource, resolve_scientific_identity

    formal = (row.get('formal_v3_native_payload') or row.get('ExperimentalObservationV3')
              or row['fulltext_l1_v2_observation'])
    ExperimentalObservationV3.model_validate(formal)
    resource, pin = load_identity_resource(identity_resources)
    value = {key: deepcopy(row[key]) for key in ('schema_version', 'adapter_mode', 'formal_v3_native_payload',
        'ExperimentalObservationV3', 'fulltext_l1_v2_observation', 'ExperimentalCore', 'experimental_core',
        'experimental_core_handoff_audit', 'machine_review_authorization') if key in row}
    # No inherited semantic assertions, endpoint aliases, or mutable cache data.
    value.update(observation_id=formal['observation_id'],
        subject_raw=formal['candidate_relation'].get('subject_mention'),
        object_raw=formal['candidate_relation'].get('object_mention'),
        relation_raw=formal['candidate_relation'].get('relation_raw'),
        direction=formal['candidate_relation']['lexical_direction'],
        context={'species': formal['experiment'].get('species_raw')})
    texts = _source_texts(formal)
    refs = set(formal['evidence_span_ids']) | set(formal['measurement']['evidence_span_ids']) | set(formal['observation']['evidence_span_ids'])
    for intervention in formal['interventions']:
        refs.update(intervention['evidence_span_ids'])
    if not refs <= texts.keys():
        raise ValueError('native_projection_unknown_evidence_span')
    value['evidence_sentence'] = ' '.join(span['text'] for span in formal['provenance']['evidence_spans'] if span['evidence_span_id'] in refs)
    binding = {'observation_id': formal['observation_id'],
        'source_document_id': formal['provenance']['source_document_id'],
        'source_sha256': formal['provenance']['fulltext_source_hash'],
        'experiment_id': formal['experiment']['experiment_id'], 'formal_sha256': digest(formal)}
    audit = {}; tasks = []

    def resolve(role, raw, kind, dimension=None, *, source_refs=None):
        support_refs = refs if source_refs is None else set(source_refs)
        if not support_refs <= texts.keys():
            raise ValueError('native_projection_unknown_scoped_evidence_span')
        decision, task = resolve_scientific_identity(resource, raw, kind=kind,
            source_binding=binding, role=role, measurement_dimension=dimension)
        if not raw or not any(raw in texts[ref] for ref in support_refs):
            decision = {'status': 'unresolved', 'raw_mention': raw, 'reason': 'identity_mention_not_source_bound'}
            if task is None:
                _, task = resolve_scientific_identity(None, raw, kind=kind, source_binding=binding,
                    role=role, measurement_dimension=dimension)
            task.update(reason='identity_mention_not_source_bound')
            task['identity'] = digest({k: v for k, v in task.items() if k != 'identity'})
        audit[role] = decision
        if task:
            tasks.append(task)
        return decision

    dimension = formal['measurement']['measurement_dimension']
    subject = resolve('subject', value['subject_raw'], 'entity')
    # Endpoint definitions are explicit. An assay entry with an identical alias
    # can never resolve an endpoint or supply a dimension.
    obj = resolve('object', value['object_raw'], 'endpoint', dimension)
    if obj['status'] != 'resolved' and dimension in ('abundance_expression', 'phosphorylation', 'activation_activity', 'localization'):
        entity, task = resolve_scientific_identity(resource, value['object_raw'], kind='entity', source_binding=binding, role='object')
        if entity['status'] == 'resolved' and any(value['object_raw'] in texts[ref] for ref in refs):
            tasks = [t for t in tasks if t['role'] != 'object']
            audit['object'] = obj = entity
    for role, decision in (('subject', subject), ('object', obj)):
        if decision['status'] == 'resolved':
            value.update({role + '_canonical_id': decision['canonical_id'], role + '_canonical_name': decision['canonical_name'],
                role + '_entity_type': decision['entity_type'], role + '_normalization_status': 'resolved'})
    value['object_endpoint'] = {'measurement_dimension': dimension}
    system_raw = formal['experiment'].get('model_system_raw')
    if system_raw:
        resolve('model_system', system_raw, 'model_system')
    assay_raw = formal['measurement'].get('assay_or_readout_raw')
    if assay_raw:
        resolve('assay', assay_raw, 'assay')

    primary = [item for item in formal['interventions'] if item['role'] == 'primary']
    reasons = []; link_ids = []; valid_design = False
    drug = len(primary) == 1 and primary[0]['intervention_type'] == 'drug_treatment'
    component_core = row.get('experimental_core') or row.get('ExperimentalCore')
    effect_class, nonsignificant, results = _effect_classification(formal, component_core)
    value['observed_effect_class'] = effect_class
    value['reported_effect_sizes'] = [deepcopy(result.get('effect_size')) for result in results]
    value['equivalence_authorized'] = False
    if drug:
        intervention = primary[0]
        agent = resolve('intervention_agent', intervention.get('agent_mention'), 'entity')
        same_agent = (subject['status'] == agent['status'] == 'resolved'
            and subject['canonical_id'] == agent['canonical_id']
            and agent['entity_type'] in ('chemical', 'drug', 'small_molecule', 'compound'))
        chain, chain_reasons, link_ids = _drug_component_chain(formal, component_core, intervention, texts)
        reasons.extend(chain_reasons)
        if not same_agent:
            reasons.append('drug_subject_identity_not_unique_single_agent')
        if len(formal['interventions']) != 1:
            reasons.append('combination_effect_not_single_agent_attributable')
        sem = EvidenceSemantics(evidence_design='direct_intervention', lexical_relation=value['relation_raw'] or '',
            lexical_direction=value['direction'], intervention_target=intervention.get('agent_mention'),
            intervention_type='drug_treatment', intervention_sign=1, comparison_arm=formal['experiment'].get('control_arm_raw'),
            inference_type='reviewed_drug_intervention', species_context=formal['experiment'].get('species_raw'),
            measured_entity=value['object_raw'], measurement_dimension=dimension,
            retained_layer=INTERVENTION_OBSERVATION)
        sign = {'positive': 1, 'negative': -1}.get(value['direction'])
        if nonsignificant:
            reasons.append('non_significant_result_not_signed_causal_edge')
        elif not sign:
            reasons.append('neutral_or_unknown_direction_not_signed_causal_edge')
        sem.observed_outcome_sign = sign or 0
        basic = (formal['statement_role'] == 'current_study_experiment'
            and formal['experiment']['design_type'] in ('in_vitro', 'in_vivo')
            and formal['experiment']['design_normalization_status'] == 'resolved'
            and intervention['normalization_status'] == 'resolved'
            and _supported(intervention, texts, ('agent_mention',))
            and formal['measurement']['normalization_status'] == 'resolved' and dimension != 'unknown'
            and formal['candidate_relation']['normalization_status'] == 'resolved'
            and not formal['observation']['negation'])
        if not basic:
            reasons.append('reviewed_native_projection_requirements_unresolved')
        if subject['status'] != 'resolved' or obj['status'] != 'resolved':
            reasons.append('causal_endpoint_identity_unresolved')
        valid_design = chain and same_agent and basic and sign is not None and not reasons
        if valid_design:
            # Drug effect follows the observed direction; it is never inverted
            # as if drug treatment were a knockout of the drug itself.
            sem.derived_causal_sign = sign
            sem.causal_direction_provenance = 'reviewed_drug_treatment_vs_explicit_control'
            sem.causal_direction_eligible = sem.direction_provenance_consistent = True
            sem.evidence_design_eligible = sem.relation_semantics_eligible = True
            sem.conflict_eligible = sem.hypothesis_eligible = True
            sem.retained_layer = STRICT_CAUSAL_CORE
            sem.retention_reason = 'explicit_reviewed_drug_component_chain'
        else:
            sem.retention_reason = 'reviewed_drug_component_chain_requires_resolution'
    else:
        # Legacy text matching remains frozen for V1. For V2, the intervention
        # interpretation sees only that primary intervention's declared source
        # anchors, never unrelated experiments in the assembled observation.
        primary_refs = primary[0]['evidence_span_ids'] if len(primary) == 1 else []
        scoped_text = ' '.join(texts[ref] for ref in sorted(set(primary_refs)) if ref in texts)
        sem = interpret_evidence_semantics({**value, 'evidence_sentence': scoped_text})
        target = resolve('intervention_target', primary[0].get('target_mention') if len(primary) == 1 else None,
            'entity', source_refs=primary_refs)
        parsed_target, parsed_type = _sentence_intervention(scoped_text)
        source_target = resolve('source_intervention_target', parsed_target, 'entity', source_refs=primary_refs)
        exact_target = (subject['status'] == target['status'] == source_target['status'] == 'resolved'
            and subject['canonical_id'] == target['canonical_id'] == source_target['canonical_id']
            and parsed_type == sem.intervention_type)
        if not exact_target:
            reasons.append('native_source_intervention_target_identity_mismatch')
        valid_design = (formal['statement_role'] == 'current_study_experiment' and len(primary) == 1
            and len(formal['interventions']) == 1 and not formal['observation']['negation']
            and primary[0]['normalization_status'] == 'resolved'
            and formal['experiment']['design_normalization_status'] == 'resolved'
            and formal['experiment']['design_type'] in ('in_vitro', 'in_vivo')
            and formal['measurement']['normalization_status'] == 'resolved' and dimension != 'unknown'
            and sem.intervention_type == primary[0]['intervention_type'] and sem.retained_layer == STRICT_CAUSAL_CORE
            and exact_target)
        if not valid_design:
            reasons.append('reviewed_native_projection_requirements_unresolved')
        if nonsignificant:
            reasons.append('non_significant_result_not_signed_causal_edge')
        if value['direction'] not in ('positive', 'negative'):
            reasons.append('neutral_or_unknown_direction_not_signed_causal_edge')
        if any(result.get('negation') for result in results):
            reasons.append('negated_component_result_not_signed_causal_edge')
        if reasons:
            valid_design = False
            sem.derived_causal_sign = None
            sem.causal_direction_eligible = sem.relation_semantics_eligible = False
    if valid_design:
        value['core_projection_relation'] = relation_from_semantic_sign(sem.derived_causal_sign)
        value['core_projection_status'] = 'eligible'
    else:
        sem.evidence_design_eligible = sem.conflict_eligible = sem.hypothesis_eligible = False
        sem.semantic_hard_exclusions.extend(reasons)
    sem.semantic_hard_exclusions = list(dict.fromkeys(sem.semantic_hard_exclusions))
    value['evidence_semantics'] = sem.to_dict()
    value['derived_causal_sign'] = sem.derived_causal_sign
    value['identity_resolution_tasks'] = tasks
    value['source_scoped_identity'] = binding
    value['machine_projection_audit'] = {'version': 'source_bound_native_projection_v2',
        'normalization': audit, 'identity_resource_pin': pin, 'source_span_ids': sorted(refs),
        'formal_sha256': digest(formal), 'valid_design': valid_design, 'component_link_ids': link_ids,
        'scientific_authority_granted': False}
    return value
