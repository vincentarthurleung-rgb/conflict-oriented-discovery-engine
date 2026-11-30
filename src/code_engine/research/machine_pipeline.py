"""System A native admission and qualification-driven, source-bound L4 execution."""
from pathlib import Path
import json
from pydantic import BaseModel, ConfigDict

from .storage import digest
from .machine_policy import POLICY_ID, POLICY_SHA256
from .machine_authority import current_authority, native_binding
from .machine_review import dual_review
from code_engine.orchestration.pilot_extraction_assets import write_asset


def evidence_for(record, endpoint):
    from code_engine.orchestration.pilot_assessment_generation import native_evidence
    _,spans=native_evidence(record)
    return [{"review_evidence_id":endpoint+":"+s['evidence_span_id'],"endpoint":endpoint,
             "anchor_id":s['evidence_span_id'],"text":s['text'],"source_sha256":record['source']['binding']['source_sha256']}
            for s in spans]


def prepare_records(records, model_call, directory):
    store=current_authority()
    if store is None: raise ValueError('system_a_review_authority_not_active')
    rows=[]
    for record in records:
        oid=json.loads(Path(record['core']).read_text())['ExperimentalObservationV3']['observation_id']
        row={'observation_id':oid,'human_gold':False}
        try:
            binding=store.register(record)
            evidence=evidence_for(record,'observation')
            envelope=json.loads(Path(record['core']).read_text())
            # No source extractor reasoning, annotations, confidence or B records.
            candidate={k:envelope[k] for k in ('ExperimentalObservationV3','ExperimentalCore')}
            core=dual_review('core',binding,candidate,evidence,model_call,store,record['record_key'])
            row['core_review']=core
            if core['status']=='APPROVED':
                record['machine_review_authorization']=core['authorization']
                record['prepared']['machine_review_authorization']=core['authorization']
                if record.get('context_asset_pin'):
                    pin=record['context_asset_pin'];context=json.loads(Path(pin['path']).read_text())
                    from .storage import file_hash
                    if file_hash(pin['path'])!=pin['sha256']: raise ValueError('context_candidate_hash_drift')
                    context_binding={'native':native_binding(envelope),'context_sha256':pin['sha256']}
                    context_candidate={'fields':context['field_evidence'],'coverage':context['coverage']}
                    reviewed=dual_review('context',context_binding,context_candidate,evidence,model_call,store,record['record_key'])
                    row['context_review']=reviewed
                    if reviewed['status']=='APPROVED':record['context_review_authorization']=reviewed['authorization']
            if core['status']!='APPROVED' or row.get('context_review',{}).get('status')!='APPROVED':row['status']='PENDING_REVIEW'
            else:row['status']='REVIEW_APPROVED_PENDING_EXISTING_CORE_GATES'
        except (ValueError,KeyError,TypeError,OSError) as error:
            row.update(status='PENDING_REVIEW',reason=str(error))
        rows.append(row)
    result={'schema_version':'system_a_machine_admission_v1','policy_sha256':POLICY_SHA256,
            'observations':rows,'pending_review':[r for r in rows if r['status']=='PENDING_REVIEW'],
            'system_b_decision_inputs':False,'human_gold':False}
    write_asset(Path(directory)/'machine_admission.json',result)
    return result


class DifferenceBinding(BaseModel):
    """Native V2 qualification binding, without inventing a legacy migration."""
    model_config=ConfigDict(extra='forbid')
    context_difference_identity:str
    qualification_identity:str
    claim_alignment_identity:str
    contradiction_signal_identity:str
    candidate_identity:str
    migration_binding_identity:str
    validation_status:str


def _difference(a,b,q,artifacts):
    from code_engine.context_attribution.observation_context.models import ObservationContext
    from code_engine.context_attribution.conflict_candidate.models import ConflictCandidate
    from code_engine.context_attribution.conflict_candidate.identities import conflict_candidate_identity
    from code_engine.context_attribution.conflict_candidate.validation import validate_conflict_candidate
    from code_engine.context_attribution.context_difference.identities import context_difference_identity
    from code_engine.context_attribution.context_difference.validation import validate_context_difference
    ca,cb=[ObservationContext.model_validate_json(Path(r['observation_context_pin']['path']).read_text()) for r in (a,b)]
    candidate=dict(candidate_id=q.candidate_id,canonical_edge_identity=digest([q.proposition_core_identity_a,q.proposition_core_identity_b]),
        observation_a_id=q.observation_a_id,observation_b_id=q.observation_b_id,
        claim_a_identity=q.endpoint_claim_identity_a,claim_b_identity=q.endpoint_claim_identity_b,
        disagreement_signal=artifacts['signal'],candidate_reason=['validated_native_v2_qualification'],
        candidate_generation_version=POLICY_ID,context_a_status='validated',context_b_status='validated',context_readiness='context_ready',
        provenance={'qualification_identity':q.qualification_identity},validation_status='validated')
    candidate['conflict_candidate_identity']=conflict_candidate_identity(candidate)
    candidate,errors=validate_conflict_candidate(ConflictCandidate(**candidate))
    if errors:raise ValueError(errors)
    af={x.factor_id:x for x in ca.facts};bf={x.factor_id:x for x in cb.facts};factors=[]
    for fid in sorted(af.keys()|bf.keys()):
        fa,fb=af.get(fid),bf.get(fid)
        va=fa.raw_value if fa and fa.status=='explicit' else None
        vb=fb.raw_value if fb and fb.status=='explicit' else None
        status=('same' if va==vb else 'different') if va is not None and vb is not None else 'missing_both' if va is None and vb is None else 'missing_a' if va is None else 'missing_b'
        factors.append({'factor_id':fid,'status':status,'claim_a_value':va,'claim_b_value':vb,
            'claim_a_anchor_ids':fa.evidence_anchor_ids if va is not None else [],'claim_b_anchor_ids':fb.evidence_anchor_ids if vb is not None else [],
            'comparison_rationale':'Literal raw context comparison only; no severity or explanation inferred.',
            'provenance':{'comparison':'literal_only','scientific_effect_derived':False}})
    payload=dict(candidate_id=q.candidate_id,conflict_candidate_identity=candidate.conflict_candidate_identity,
        observation_a_id=q.observation_a_id,observation_b_id=q.observation_b_id,
        claim_a_identity=q.endpoint_claim_identity_a,claim_b_identity=q.endpoint_claim_identity_b,
        observation_context_a_identity=ca.observation_context_identity,observation_context_b_identity=cb.observation_context_identity,
        factor_registry_identity=digest(sorted(af.keys()|bf.keys())),prompt_identity=None,factor_differences=factors,
        provenance={'source_contexts_read_only':True},validator_version='context_difference_validator_v1',validation_status='validated')
    payload['context_difference_identity']=context_difference_identity(payload)
    difference,errors=validate_context_difference(payload,candidate=candidate,context_a=ca,context_b=cb,known_factor_ids=set(af)|set(bf))
    if errors:raise ValueError(errors)
    binding=dict(context_difference_identity=difference.context_difference_identity,qualification_identity=q.qualification_identity,
        claim_alignment_identity=q.claim_alignment_v2_identity,contradiction_signal_identity=q.contradiction_signal_v2_identity,
        candidate_identity=candidate.conflict_candidate_identity)
    return difference,DifferenceBinding(**binding,migration_binding_identity=digest(binding),validation_status='validated')


def attribution_outcome(reviews, factor_ids):
    factors=[x for review in reviews for x in review['factors']]
    if not factor_ids or any(x['status']!='assessed' for x in factors):return 'INSUFFICIENT_INFORMATION'
    if any(x['severity'] in ('major','blocking') for x in factors):return 'NOT_SUFFICIENTLY_COMPARABLE'
    if any(x['explanation']=='sufficiently_explanatory' for x in factors):return 'CONTEXT_EXPLAINED_DIVERGENCE'
    if any(x['explanation']=='potentially_explanatory' for x in factors):return 'CONDITIONALLY_COMPARABLE_DISAGREEMENT'
    if any(x['severity'] not in ('none','minor') or x['explanation']!='not_explanatory' for x in factors):return 'INSUFFICIENT_INFORMATION'
    return 'FORMAL_CONFLICT_CONFIRMED'


def _attributions(difference,binding,review):
    from code_engine.context_attribution.conflict_adjudication.comparability.models import FactorComparabilityAssessment
    from code_engine.context_attribution.conflict_adjudication.comparability.identities import factor_comparability_identity
    from code_engine.context_attribution.conflict_adjudication.comparability.validation import validate_factor_comparability
    from code_engine.context_attribution.conflict_adjudication.divergence_explanation.models import FactorDivergenceExplanation
    from code_engine.context_attribution.conflict_adjudication.divergence_explanation.identities import factor_divergence_explanation_identity
    from code_engine.context_attribution.conflict_adjudication.divergence_explanation.validation import validate_divergence_explanation
    from code_engine.context_attribution.conflict_adjudication.bundle import build_factor_attribution_bundle
    from types import SimpleNamespace
    comps=[];exps=[]
    # Effects are accepted only under the explicit dual-review policy, separately
    # from deterministic ContextDifference status and from the staging contract.
    for item in review['reviews'][0]['factors']:
        assessed=item['status']=='assessed'
        common=dict(pair_id=difference.candidate_id,context_difference_identity=difference.context_difference_identity,
            context_difference_binding_identity=binding.migration_binding_identity,factor_id=item['factor_id'],
            adjudication_identity=review['authorization']['identity'],rationale=item['rationale'],
            provenance={'authority_validated':True,'policy_sha256':POLICY_SHA256,'review_authorization':review['authorization']},
            validation_status='validated' if assessed else 'unvalidated')
        c=dict(**common,factor_registry_identity=difference.factor_registry_identity,
            assessment_status='validated' if assessed else 'insufficient_information',effect_assessment_status='assessed' if assessed else None,
            comparability_severity=item['severity'] if assessed else None,comparability_policy_identity=POLICY_SHA256,
            validator_version='factor_comparability_validator_v1')
        c['factor_comparability_identity']=factor_comparability_identity(c)
        c,errors=validate_factor_comparability(FactorComparabilityAssessment(**c),difference=difference,difference_binding=binding)
        if errors:raise ValueError(errors)
        e=dict(**common,contradiction_signal_identity=binding.contradiction_signal_identity,
            assessment_status='assessed' if assessed else 'insufficient_information',explanatory_effect=item['explanation'] if assessed else None,
            explanation_policy_identity=POLICY_SHA256,validator_version='factor_divergence_explanation_validator_v1')
        e['factor_divergence_explanation_identity']=factor_divergence_explanation_identity(e)
        e,errors=validate_divergence_explanation(FactorDivergenceExplanation(**e),difference=difference,difference_binding=binding,
            signal=SimpleNamespace(validation_status='validated',contradiction_signal_identity=binding.contradiction_signal_identity))
        if errors:raise ValueError(errors)
        comps.append(c);exps.append(e)
    bundle=build_factor_attribution_bundle(pair_id=difference.candidate_id,context_difference_identity=difference.context_difference_identity,
        comparability=comps,explanations=exps)
    return {'comparability':[x.model_dump(mode='json') for x in comps],
        'explanations':[x.model_dump(mode='json') for x in exps],'bundle':bundle.model_dump(mode='json')}


def dispatch_machine(request,comparison,records,model_call,directory):
    from code_engine.orchestration.pilot_formal_dispatch import dispatch_eligible,diagnostic,context_endpoint
    from code_engine.context_attribution.conflict_candidate.qualification.models import ConflictCandidateQualificationV1
    from code_engine.context_attribution.context_difference.entry_gate.service import authorize_entry
    from code_engine.context_attribution.conflict_candidate.qualification.service import build_authority_sidecar
    result=dispatch_eligible(request,comparison,records)
    store=current_authority();decisions=[]
    lookup={json.loads(Path(r['core']).read_text())['ExperimentalObservationV3']['observation_id']:r for r in records}
    for row in result['pairs']:
        decision={'schema_version':'machine_conflict_decision_v1','pair_id':row['pair_id'],'policy_sha256':POLICY_SHA256,
            'formal_conflict_confirmed':False,'status':'PENDING_REVIEW','human_gold':False,'namespace':store.namespace}
        try:
            if row['L3']['diagnosis']!='ELIGIBLE_AND_EXECUTED':
                decision['blockers']=row['L3']['blockers'];decisions.append(decision);continue
            artifacts=row['L3']['artifacts'];q=ConflictCandidateQualificationV1.model_validate(artifacts['qualification'])
            a,b=[lookup[k] for k in row['proposition_keys']]
            from code_engine.normalization.core_eligibility import core_graph_eligibility
            gate=core_graph_eligibility(a['prepared'])
            decision['publication_key']=digest([sorted(str(r['source']['identity']['pmcid']) for r in (a,b)),
                gate['subject_effective_canonical_id'],gate['relation_family'],gate['object_effective_canonical_id']])
            entry=authorize_entry(qualification=q,authority=build_authority_sidecar(q),endpoint_a=context_endpoint(a,q,'a'),
                endpoint_b=context_endpoint(b,q,'b'),policy_identity=POLICY_SHA256)
            if entry.entry_status!='ready':
                decision['blockers']=[entry.primary_block_reason];decisions.append(decision);continue
            difference,binding=_difference(a,b,q,artifacts)
            evidence=evidence_for(a,'a')+evidence_for(b,'b')
            candidate={'qualification':q.model_dump(mode='json'),'context_difference':difference.model_dump(mode='json'),
                'observations':[json.loads(Path(r['core']).read_text())['ExperimentalObservationV3'] for r in (a,b)]}
            pair_binding={'qualification_identity':q.qualification_identity,'difference_sha256':digest(difference.model_dump(mode='json')),
                'source_bindings':[store.bindings[k] for k in row['proposition_keys']]}
            # Local artifact paths are provenance only, not model/cache identity.
            model_binding={'qualification_identity':q.qualification_identity,'difference_sha256':pair_binding['difference_sha256'],
                'sources':[{k:v for k,v in s.items() if k!='pins'} for s in pair_binding['source_bindings']]}
            factor_ids=[f.factor_id for f in difference.factor_differences]
            review=dual_review('pair',model_binding,candidate,evidence,model_call,store,digest(row['pair_id'])[:20],factor_ids=factor_ids)
            decision.update(pair_review=review,qualification=q.model_dump(mode='json'),entry=entry.model_dump(mode='json'),
                context_difference=difference.model_dump(mode='json'),difference_binding=binding.model_dump(mode='json'),
                source_bindings=pair_binding['source_bindings'])
            if review['status']=='APPROVED':
                decision.update(attributions=_attributions(difference,binding,review),status=attribution_outcome(review['reviews'],factor_ids))
                decision['formal_conflict_confirmed']=decision['status']=='FORMAL_CONFLICT_CONFIRMED'
                decision['caveats']=sorted({f['caveat'] for v in review['reviews'] for f in v['factors'] if f['severity']=='minor' and f['caveat']})
                row['L4']=diagnostic('ELIGIBLE_AND_EXECUTED',[],artifacts={'decision_status':decision['status'],'review':review['authorization']})
            else:
                decision['status']='PENDING_REVIEW';row['L4']=diagnostic('BLOCKED_AUTHORIZATION',['dual_pair_review_not_approved'])
            decision['hypotheses']=[{'hypothesis_id':'hypothesis:'+digest([row['pair_id'],POLICY_SHA256]),
                'status':'UNVALIDATED_HYPOTHESIS','basis':'machine_reviewed_formal_conflict',
                'pair_id':row['pair_id'],'validation_requirements':['independent_experimental_validation'],
                'caveats':decision.get('caveats',[])}] if decision['formal_conflict_confirmed'] else []
            # The final deterministic result is separately authenticated. Callers
            # cannot change a classification while reusing a pair-review receipt.
            auth_payload=json.loads(Path(review['authorization']['path']).read_text())
            decision['authorization']=store.issue('decision',{'decision_sha256':digest(decision)},auth_payload['lanes'],'approved')
        except (ValueError,KeyError,TypeError,OSError) as error:
            decision.update(status='PENDING_REVIEW',formal_conflict_confirmed=False,reason=str(error))
            row['L4']=diagnostic('BLOCKED_MISSING_EVIDENCE',[str(error)])
        decisions.append(decision)
    items=[r['L4'] for r in result['pairs']]
    if items:
        priorities=('EXECUTION_FAILED','BLOCKED_AUTHORIZATION','BLOCKED_MISSING_EVIDENCE','BLOCKED_SCIENTIFIC_QUALIFICATION','NOT_EVALUABLE','ELIGIBLE_AND_EXECUTED')
        state=next(s for s in priorities if any(i['diagnosis']==s for i in items))
        result['stages']['L4']={**diagnostic(state,list(dict.fromkeys(b for i in items for b in i['blockers']))),
            'pair_count':len(items),'executed_pair_count':sum(i['diagnosis']=='ELIGIBLE_AND_EXECUTED' for i in items)}
    result.update(schema_version='system_a_machine_dispatch_v1',decisions=decisions,
        production_formal_verifier=POLICY_ID,available_final_adjudicator_scope='system_a_dual_machine_policy',
        formal_conflict_authorized=any(d['formal_conflict_confirmed'] for d in decisions),
        scientific_authorization=any(d['formal_conflict_confirmed'] for d in decisions),human_gold=False)
    write_asset(Path(directory)/'machine_decisions.json',result)
    return result
