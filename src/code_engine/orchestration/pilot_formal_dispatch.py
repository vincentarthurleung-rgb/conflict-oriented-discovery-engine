"""Qualification-driven dispatch to existing scientific services.

Production admission is recomputed, never accepted from B3/B4 or model flags.
The current native admission contract has no trusted review verifier: preserve
that boundary and report it, rather than claiming a formal result.
"""
from __future__ import annotations

import json
from pathlib import Path

from code_engine.discovery.ai_review_shadow import content_hash, file_hash
from code_engine.context_attribution.observation_context.validation import validate_observation_context
from code_engine.normalization.core_eligibility import core_graph_eligibility
from code_engine.fulltext.experimental_projection_handoff import prepare_experimental_handoff
from code_engine.context_attribution.observation_semantics.projection import project_observation_semantic_views
from code_engine.context_attribution.claim_alignment.v2 import align_semantic_views, validate_claim_alignment_v2
from code_engine.context_attribution.claim_alignment.granularity import assess_granularity_bridge
from code_engine.context_attribution.conflict_candidate.contradiction_v2 import build_contradiction_signal_v2, validate_contradiction_signal_v2
from code_engine.context_attribution.conflict_candidate.qualification.service import build_scientific_pair, qualify_candidate, build_authority_sidecar
from code_engine.context_attribution.context_difference.entry_gate.service import authorize_entry
from code_engine.context_attribution.context_difference.entry_gate.models import ContextEndpointAuthority
from code_engine.extraction_assets.scientific_entity_integrity import ScientificEntityIntegrityGateV1, ScientificEntityIntegrityStateV1

VERSION = 'research_qualified_scientific_dispatch_v1'


def diagnostic(reason, blockers, *, artifacts=None):
    return {'diagnosis':reason, 'stage_status':'executed' if reason=='ELIGIBLE_AND_EXECUTED' else
            'failed' if reason=='EXECUTION_FAILED' else 'skipped' if reason=='NOT_EVALUABLE' else 'blocked',
            'blockers':blockers, 'artifacts':artifacts or {}, 'formal_conflict_authorized':False}


def _integrity(oid, consumer, gate):
    states = [ScientificEntityIntegrityStateV1(object_id=oid,object_type='native_projection',
        entity_integrity_status='entity_integrity_validated_normalization',affected_field=field,
        scientific_role=role,source_refs=[gate[field]]) for field,role in (
        ('subject_effective_canonical_id','subject'),('object_effective_canonical_id','object'))]
    return [ScientificEntityIntegrityGateV1().evaluate(object_id=oid,object_type='native_projection',
        consumer=consumer,entity_states=states)]


def _l3(a,b, ga,gb):
    """No canonicalization here: consume only endpoints accepted by admission."""
    views=[]
    for r,g in ((a,ga),(b,gb)):
        formal=json.loads(Path(r['core']).read_text())['ExperimentalObservationV3'];oid=formal['observation_id']
        views.append(project_observation_semantic_views(observation_id=oid,
            normalized_claim_identity=content_hash({'core':r['prepared']['experimental_core']['revision']['identity'],'gate':g}),
            subject=g['subject_effective_canonical_id'], relation_family=('regulation' if r.get('machine_review_authorization') and g['relation_family'] in ('positive_regulation','negative_regulation') else g['relation_family']),
            endpoint=g['object_effective_canonical_id'],direction={1:'positive',-1:'negative'}.get(g['sign']),
            measurement_level=g.get('measurement_dimension'),compartments=[],observation_context=None))
    va,vb=views;oa,ob=va.observation_id,vb.observation_id
    def decisions(consumer): return _integrity(oa,consumer,ga)+_integrity(ob,consumer,gb)
    bridges=[assess_granularity_bridge(dimension_id=x.dimension_id,qualifier_a=x.model_dump(),qualifier_b=y.model_dump())
             for x,y in zip(va.granularity_qualification_view.qualifier_dimensions,vb.granularity_qualification_view.qualifier_dimensions)]
    alignment=align_semantic_views(observation_a_id=oa,observation_b_id=ob,
        core_a=va.proposition_core_view,core_b=vb.proposition_core_view,bridges=bridges,
        legacy_identity='not_a_legacy_record',role_taxonomy_identity='proposition_core_view_v2',entity_integrity_decisions=decisions('claim_alignment'))
    errors=validate_claim_alignment_v2(alignment)
    if errors: raise ValueError(errors)
    signal=build_contradiction_signal_v2(alignment=alignment,result_a=va.contradiction_result_view,
        result_b=vb.contradiction_result_view,historical_candidate=False,entity_integrity_decisions=decisions('contradiction_signal'))
    errors=validate_contradiction_signal_v2(signal,alignment)
    if errors: raise ValueError(errors)
    pair=build_scientific_pair(claim_a=va.proposition_core_view.normalized_claim_identity,claim_b=vb.proposition_core_view.normalized_claim_identity,
        core_a=va.proposition_core_view.proposition_core_identity,core_b=vb.proposition_core_view.proposition_core_identity,
        signal_type=signal.signal_type,contract_identity=VERSION,entity_integrity_decisions=decisions('bridge_candidate'))
    cid=content_hash([oa,ob,pair.scientific_candidate_pair_identity])
    candidate={'candidate_id':cid,'conflict_candidate_identity':content_hash({'pair':pair.model_dump(),'signal':signal.model_dump()}),
        'observation_a_id':oa,'observation_b_id':ob,'claim_a_identity':pair.endpoint_claim_identity_a,'claim_b_identity':pair.endpoint_claim_identity_b}
    qualification=qualify_candidate(candidate=candidate,alignment=alignment.model_dump(),signal=signal.model_dump(),pair=pair,
        contract_identity='conflict_candidate_qualification_v1',generation_policy_identity=VERSION,entity_integrity_decisions=decisions('candidate_qualification'))
    return views,qualification,{'alignment':alignment.model_dump(),'signal':signal.model_dump(),'qualification':qualification.model_dump()}


def context_endpoint(record, qualification, role):
    """Read an existing context artifact; no B4-to-authority conversion.

    Exact source, observation and normalized-claim revisions must all agree.
    Missing or invalid artifacts remain explicit recovery requirements.
    """
    pin=record.get('observation_context_pin'); context=None; errors=[]
    if pin:
        try:
            if file_hash(Path(pin['path']))!=pin['sha256']: raise ValueError('context_artifact_hash_drift')
            context, errors=validate_observation_context(json.loads(Path(pin['path']).read_text()))
            if context.observation_id!=getattr(qualification,'observation_'+role+'_id') or context.normalized_claim_identity!=getattr(qualification,'endpoint_claim_identity_'+role):
                errors.append('context_endpoint_revision_mismatch')
            if context.provenance.get('fulltext_source_hash')!=record['source']['binding']['source_sha256']:
                errors.append('context_source_revision_mismatch')
            from code_engine.orchestration.pilot_assessment_generation import native_evidence
            _,spans=native_evidence(record); anchors={s['evidence_span_id']:s for s in spans}
            anchors.update({s['anchor_id']:s for s in spans if s.get('anchor_id')})
            for fact in context.facts:
                if fact.status=='unknown': continue
                if fact.status!='explicit' or not fact.evidence_anchor_ids or not set(fact.evidence_anchor_ids)<=anchors.keys():
                    errors.append('context_fact_authority_not_recoverable'); continue
                if not fact.raw_value or not any(fact.raw_value in anchors[a]['text'] for a in fact.evidence_anchor_ids):
                    errors.append('context_fact_not_source_bound')
        except (ValueError,KeyError,TypeError,OSError) as error: errors.append(type(error).__name__+':'+str(error))
    else: errors.append('authoritative_observation_context_unavailable')
    valid=context is not None and not errors
    return ContextEndpointAuthority(endpoint_role=role,observation_id=getattr(qualification,'observation_'+role+'_id'),
        endpoint_claim_identity=getattr(qualification,'endpoint_claim_identity_'+role),context_present=context is not None,
        context_schema_valid=context is not None,context_validator_valid=valid,context_identity_valid=valid,
        context_provenance_complete=valid,endpoint_binding_valid=valid,context_authority_valid=valid,
        observation_context_identity=context.observation_context_identity if context else None,
        observation_context_status=context.validation_status if context else 'unavailable',
        observation_context_validator_identity=context.validator_version if context else None,
        observation_context_source_identity=record['source']['binding']['source_sha256'] if valid else None,
        source_artifact_path=pin['path'] if pin else 'UNAVAILABLE', source_artifact_sha256=pin['sha256'] if pin else 'UNAVAILABLE',
        validation_audit_valid=valid,error_codes=errors)


def dispatch_eligible(request, comparison, records):
    lookup={json.loads(Path(r['core']).read_text())['ExperimentalObservationV3']['observation_id']:r for r in records}
    rows=[]
    for pair in (comparison or {}).get('pairs',[]):
        row={'pair_id':pair['pair_id'],'proposition_keys':pair['proposition_keys']}
        a,b=[lookup.get(k) for k in pair['proposition_keys']]
        blockers=[]
        props={p['key']:p for p in (comparison or {}).get('propositions',[])}
        oriented=[props.get(k,{}).get('result',{}).get('comparator_orientation') for k in pair['proposition_keys']]
        if any(o!='tested_vs_reference' for o in oriented): blockers.append('comparator_orientation_missing_or_unresolved')
        if a is None or b is None: blockers.append('retained_native_observation_missing')
        elif pair['independent_publications'] is not True: blockers.append('independent_publications_not_established')
        elif any(p.get('inclusion',{}).get('assessment_state')!='ASSESSED' for p in (a,b)): blockers.append('B3_source_assessment_missing')
        elif any(p.get('inclusion',{}).get('decision')!='INCLUDED' for p in (a,b)): blockers.append('B3_scientific_applicability_unresolved')
        axis={x['dimension']:x['decision'] for x in pair.get('axes',[])}
        if set(axis)!={'biological_entity','intervention','contrast','endpoint','assay','system','conditions','source_support'}:
            blockers.append('eight_axis_assessment_missing')
        elif any(axis[k] not in ('MATCH','COMPATIBLE') for k in ('biological_entity','intervention','contrast','endpoint','assay','source_support')):
            blockers.append('proposition_measurement_or_comparator_unqualified')
        if blockers:
            row['L2_5']=diagnostic('BLOCKED_MISSING_EVIDENCE' if any('missing' in b for b in blockers) else 'BLOCKED_SCIENTIFIC_QUALIFICATION',blockers)
            row['L3']=diagnostic(row['L2_5']['diagnosis'],blockers);row['L4']=diagnostic(row['L2_5']['diagnosis'],blockers)
            rows.append(row);continue
        try:
            gates=[]; audits=[]
            for record in (a,b):
                # Recompute structural checks and formal admission, not cached readiness booleans.
                prepared=prepare_experimental_handoff(json.loads(Path(record['core']).read_text()),Path(record['core']))
                prepared['machine_review_authorization']=record.get('machine_review_authorization')
                gate=core_graph_eligibility(prepared);gates.append(gate)
                audits.append({'core_gate':gate,'core_audit':prepared.get('experimental_core_handoff_audit')})
            blockers=[reason for g in gates for reason in g['reasons']]
            if not all(g['eligible'] and g['conflict_eligible'] for g in gates):
                if not blockers: blockers=['conflict_eligibility_not_granted']
                auth=any('authorization' in b or 'review_unverified' in b for b in blockers)
                outcome=diagnostic('BLOCKED_AUTHORIZATION' if auth else 'BLOCKED_SCIENTIFIC_QUALIFICATION',blockers,artifacts={'admission_audits':audits})
                row.update(L2_5=outcome,L3=diagnostic(outcome['diagnosis'],blockers),L4=diagnostic(outcome['diagnosis'],blockers))
            else:
                views,q,artifacts=_l3(a,b,*gates)
                row['L2_5']=diagnostic('ELIGIBLE_AND_EXECUTED',[],artifacts={'alignment':artifacts['alignment']})
                row['L3']=diagnostic('ELIGIBLE_AND_EXECUTED' if q.qualified_for_l4 else 'BLOCKED_SCIENTIFIC_QUALIFICATION',q.qualification_error_codes,artifacts=artifacts)
                if q.qualified_for_l4:
                    from code_engine.orchestration.pilot_context_assets import materialize_authorized_context
                    for record,view in zip((a,b),views):
                        if record.get('context_asset_pin') and not record.get('observation_context_pin'):
                            context_result=materialize_authorized_context(record,view,Path(record['core']).parent/'authorized_context')
                            artifacts.setdefault('context_materialization',[]).append(context_result)
                # Existing entry service evaluates actual qualification against
                # context authority. B4 text never supplies context authority.
                entry=authorize_entry(qualification=q,authority=build_authority_sidecar(q),
                    endpoint_a=context_endpoint(a,q,'a'),endpoint_b=context_endpoint(b,q,'b'),policy_identity='context_difference_entry_authorization_v1')
                row['L4']=diagnostic(('BLOCKED_AUTHORIZATION' if entry.entry_status=='ready' else 'BLOCKED_MISSING_EVIDENCE') if q.qualified_for_l4 else 'BLOCKED_SCIENTIFIC_QUALIFICATION',
                    [entry.primary_block_reason] if entry.primary_block_reason else ['independent_L4b_comparability_and_explanation_review_required'],artifacts={'entry_authorization':entry.model_dump()})
        except (ValueError,KeyError,TypeError,OSError) as error:
            row.update({k:diagnostic('EXECUTION_FAILED',[type(error).__name__+':'+str(error)]) for k in ('L2_5','L3','L4')})
        rows.append(row)
    def aggregate(stage):
        if not rows: return diagnostic('NOT_EVALUABLE',['no_source_validated_cross_publication_pair'])
        items=[r[stage] for r in rows]
        # An executed subset never hides a blocked subset.
        priority=('EXECUTION_FAILED','BLOCKED_AUTHORIZATION','BLOCKED_MISSING_EVIDENCE','BLOCKED_SCIENTIFIC_QUALIFICATION','NOT_EVALUABLE','ELIGIBLE_AND_EXECUTED')
        state=next(k for k in priority if any(i['diagnosis']==k for i in items))
        return {**diagnostic(state,list(dict.fromkeys(b for i in items for b in i['blockers']))),
                'executed_pair_count':sum(i['diagnosis']=='ELIGIBLE_AND_EXECUTED' for i in items),'pair_count':len(items)}
    return {'schema_version':VERSION,'pairs':rows,'stages':{k:aggregate(k) for k in ('L2_5','L3','L4')},
        'scientific_authorization':False,'human_gold':False,'production_formal_verifier':'NOT_CONFIGURED',
        'available_final_adjudicator_scope':'staging_only','formal_conflict_authorized':False}
