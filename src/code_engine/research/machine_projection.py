"""Bounded native projection after authenticated review, using existing rules."""
from copy import deepcopy
from pathlib import Path
from .storage import digest


def project_reviewed_native(row):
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
