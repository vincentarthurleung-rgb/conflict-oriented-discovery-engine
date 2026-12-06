"""System A native admission and qualification-driven, source-bound L4 execution."""
from pathlib import Path
from .publication_identity import publication_key
import json
from pydantic import BaseModel, ConfigDict

from .storage import digest
from .machine_policy import POLICY_ID, POLICY_SHA256
from .machine_authority import current_authority, native_binding
from .machine_review import dual_review,context_review_material,scientific_candidate
from code_engine.orchestration.pilot_extraction_assets import write_asset


def _policy_id():
    store=current_authority()
    return store.policy_id if store is not None else POLICY_ID


def _policy_hash():
    store=current_authority()
    return store.policy_sha256 if store is not None else POLICY_SHA256


def _global_integrity_failure(error):
    """A damaged archive or authority cannot be isolated as one bad record."""
    return str(error).startswith((
        'machine_review_source_hash_drift', 'machine_review_observation_collision',
        'machine_source_frontier_binding_mismatch', 'machine_review_receipt_hash_drift',
        'immutable_machine_authorization_drift', 'immutable_raw_review_response_drift',
        'machine_review_raw_object_mismatch', 'machine_review_request_binding_mismatch',
        'machine_review_response_binding_mismatch', 'context_candidate_hash_drift',
        'scientific_policy_binding_drift', 'scientific_identity_resource_hash_drift',
        'retained_fact_review_not_authenticated_or_stale',
        'scope_context_',
    ))


def evidence_for(record, endpoint):
    from code_engine.orchestration.pilot_assessment_generation import native_evidence
    from code_engine.fulltext.structural_table_source import source_table_layout_context
    _,spans=native_evidence(record)
    evidence=[]
    for span in spans:
        item={"review_evidence_id":endpoint+":"+span.get('evidence_segment_id',span['evidence_span_id']),"endpoint":endpoint,
              "anchor_id":span['evidence_span_id'],"text":span['text'],"source_sha256":record['source']['binding']['source_sha256'],
              **{key:span[key] for key in ('evidence_segment_id','source_xpath','char_start','char_end') if key in span}}
        layout=span.get('structural_source_lineage',{}).get('table_context',span.get('table_context'))
        if layout is not None:
            item['table_context']=source_table_layout_context(layout)
        evidence.append(item)
    if evidence and record.get('source_scope_context_contract')=='noncitable_source_scope_context_v1':
        from .source_scope_context import source_scope_context
        evidence[0]['source_scope_context']=source_scope_context(record,spans)
    return evidence


def validate_component_sources(envelope,evidence):
    """A raw component value cannot acquire authority from unrelated citations."""
    texts={}
    for item in evidence:texts.setdefault(item['anchor_id'],[]).append(item['text'])
    # qualitative_result is a semantic description, not a verbatim raw field;
    # its support is evaluated by the source-bounded result/causal rubric.
    groups={'factors':('raw_text',),'measurements':('measured_entity_raw','property_or_endpoint_raw','method_raw')}
    for group,fields in groups.items():
        for component in envelope['ExperimentalCore'][group]:
            refs=component['evidence_anchor_ids']
            for field in fields:
                value=component.get(field)
                if value is not None and (not value or not any(value in text for ref in (refs or texts.keys()) for text in texts.get(ref,[]))):
                    raise ValueError('core_component_not_literal_source_bound:'+group+'.'+field)


def _prepare_records_v1(records, model_call, directory):
    store=current_authority()
    if store is None: raise ValueError('system_a_review_authority_not_active')
    rows=[]
    for record in records:
        oid=json.loads(Path(record['core']).read_text())['ExperimentalObservationV3']['observation_id']
        row={'observation_id':oid,'human_gold':False}
        try:
            existing=record.get('machine_review_authorization')
            if existing:
                from .record_store import restore_review
                restored=restore_review(record,store)
                if restored is not None:
                    rows.append(restored);continue
            binding=store.register(record)
            evidence=evidence_for(record,'observation')
            row['review_items']=[{'kind':'core','binding':binding,'evidence':evidence,'factor_ids':[]}]
            envelope=json.loads(Path(record['core']).read_text())
            row['review_items'][0]['candidate']=scientific_candidate({k:envelope[k] for k in ('ExperimentalObservationV3','ExperimentalCore')})
            validate_component_sources(envelope,evidence)
            # No source extractor reasoning, annotations, confidence or B records.
            candidate={k:envelope[k] for k in ('ExperimentalObservationV3','ExperimentalCore')}
            core=dual_review('core',binding,candidate,evidence,model_call,store,record['record_key'])
            row['core_review']=core
            if core['status']=='APPROVED':
                row['review_items']=[]
                from .machine_links import materialize_reviewed_links
                materialized=materialize_reviewed_links(record,core,evidence,store,Path(directory)/'reviewed_core')
                if materialized:
                    parent=core['authorization']
                    record.update({k:materialized[k] for k in ('core','packet','prepared')})
                    binding=store.register(record,reviewed_parent=parent)
                    core['authorization']=store.from_review('core',binding,parent)
                    core['parent_review_authorization']=parent
                    from code_engine.orchestration.pilot_context_assets import materialize_native_context
                    record.pop('context_asset_pin',None)
                    materialize_native_context(record,Path(record['core']).parent)
                    envelope=json.loads(Path(record['core']).read_text())
                record['machine_review_authorization']=core['authorization']
                record['prepared']['machine_review_authorization']=core['authorization']
                from .machine_projection import project_reviewed_native
                record['prepared']=project_reviewed_native(record['prepared'])
                from code_engine.normalization.core_eligibility import core_graph_eligibility
                row['core_gate']=core_graph_eligibility(record['prepared'])
                if record.get('context_asset_pin'):
                    pin=record['context_asset_pin'];context=json.loads(Path(pin['path']).read_text())
                    from .storage import file_hash
                    if file_hash(pin['path'])!=pin['sha256']: raise ValueError('context_candidate_hash_drift')
                    context_candidate=context_review_material(context)
                    context_binding={'native':native_binding(envelope),'context_content_sha256':digest(context_candidate)}
                    row['review_items'].append({'kind':'context','binding':context_binding,'evidence':evidence,'factor_ids':[],'candidate':context_candidate})
                    reviewed=dual_review('context',context_binding,context_candidate,evidence,model_call,store,record['record_key'])
                    row['context_review']=reviewed
                    if reviewed['status']=='APPROVED':record['context_review_authorization']=reviewed['authorization']
                    if reviewed['status']=='APPROVED':row['review_items']=[]
            if core['status']!='APPROVED' or row.get('context_review',{}).get('status')!='APPROVED':row['status']='PENDING_REVIEW'
            elif not (row.get('core_gate',{}).get('eligible') and row.get('core_gate',{}).get('conflict_eligible')):
                row['status']='BLOCKED_EXISTING_CORE_GATES'
            else:row['status']='AUTHORIZED_MACHINE_CORE_AND_CONTEXT_REVIEWED'
        except (ValueError,KeyError,TypeError,OSError) as error:
            row.update(status='PENDING_REVIEW',reason=str(error))
        rows.append(row)
    result={'schema_version':'system_a_machine_admission_v1','policy_sha256':_policy_hash(),
            'observations':rows,'pending_review':[r for r in rows if r['status'] in ('PENDING_REVIEW','BLOCKED_EXISTING_CORE_GATES')],
            'system_b_decision_inputs':False,'human_gold':False}
    write_asset(Path(directory)/'machine_admission.json',result)
    return result


def prepare_records(records, model_call, directory, *, progress_context=None):
    store = current_authority()
    if store is not None and store.policy['version']==2:
        return _prepare_records_v2(records, model_call, directory, progress_context=progress_context)
    return _prepare_records_v1(records, model_call, directory)


def _prepare_records_v2(records, model_call, directory, *, progress_context=None):
    from .machine_facts import validate_experimental_fact, preflight_experimental_fact
    from .machine_links import materialize_reviewed_links
    from .machine_projection import project_reviewed_native
    from code_engine.orchestration.pilot_context_assets import materialize_native_context
    from code_engine.normalization.core_eligibility import core_graph_eligibility
    from .paid_io import LogicalAttemptLimit
    store=current_authority();rows=[]
    if progress_context is not None:
        if (getattr(store,'review_field_contract',None)!='candidate-field-audit-v2'
                or set(progress_context)!={'case_id','run_id'}):
            raise ValueError('admission_progress_requires_explicit_v2_run_binding')
    def checkpoint(record,row,phase):
        if progress_context is not None:
            from .machine_admission_progress import checkpoint_record_progress
            checkpoint_record_progress(Path(directory)/'admission_record_progress'/progress_context['run_id'],record,row,
                **progress_context,policy_sha256=store.policy_sha256,phase=phase)
    for record in records:
        envelope=json.loads(Path(record['core']).read_text())
        oid=envelope['ExperimentalObservationV3']['observation_id']
        row={'observation_id':oid,'human_gold':False,'fact_status':'PENDING_REVIEW',
             'causal_status':'NOT_AUTHORIZED','status':'PENDING_REVIEW','review_items':[]}
        interrupted=False
        checkpoint(record,row,'IN_PROGRESS')
        try:
            # Immutable source drift is global, even when local facts are incomplete.
            from .storage import file_hash
            if file_hash(record['source']['article_path']) != record['source']['binding']['source_sha256']:
                raise ValueError('machine_review_source_hash_drift')
            if record.get('context_asset_pin'):
                context_pin=record['context_asset_pin']
                if file_hash(context_pin['path']) != context_pin['sha256']:
                    raise ValueError('context_candidate_hash_drift')
            from .machine_component_recovery import recover_source_components
            recovered=recover_source_components(record,Path(directory)/'source_component_recovery',
                **({'source_field_semantics':'source-field-semantics-v1'}
                    if getattr(store,'review_field_contract',None)=='candidate-field-audit-v2' else {}))
            if recovered:
                record.update({k:recovered[k] for k in ('core','packet','prepared')})
                for permission in ('experimental_fact_authorization','machine_review_authorization',
                                   'context_review_authorization','context_asset_pin'):
                    record.pop(permission,None)
                materialize_native_context(record,Path(record['core']).parent)
                envelope=json.loads(Path(record['core']).read_text())
                row['component_recovery']=recovered['recovery']
            preflight=preflight_experimental_fact(record)
            row['fact_preflight']=preflight
            if not preflight['eligible_for_review']:
                row['reason']='experimental_fact_preflight_blocked'
                if any('not_literal_source_bound' in reason for reason in preflight['blockers']):
                    row['failure_class']='TECHNICAL_VALIDATION_FAILURE'
                rows.append(row)
                continue
            binding=store.register(record)
            evidence=evidence_for(record,'observation')
            validate_component_sources(envelope,evidence)
            candidate={k:envelope[k] for k in ('ExperimentalObservationV3','ExperimentalCore')}
            row['review_items']=[{'kind':'fact','binding':binding,'candidate':scientific_candidate(candidate,kind='fact',policy_version=store.policy_id),'evidence':evidence,'factor_ids':[]}]
            previous=record.get('experimental_fact_authorization')
            if previous:
                if not store.verify(previous,kind='fact',binding=binding) or not store.has_machine_consensus(previous):
                    raise ValueError('retained_fact_review_not_authenticated_or_stale')
                fact={'status':'APPROVED','authorization':previous,'reused_authenticated_review':True}
            else:
                fact=dual_review('fact',binding,candidate,evidence,model_call,store,record['record_key'])
            row['fact_review']=fact
            if fact['status']!='APPROVED':
                row['reason']='experimental_fact_dual_review_not_approved';rows.append(row);continue
            materialized=None if previous else materialize_reviewed_links(record,fact,evidence,store,
                Path(directory)/'reviewed_facts',review_kind='fact')
            if materialized:
                parent=fact['authorization']
                record.update({k:materialized[k] for k in ('core','packet','prepared')})
                binding=store.register(record,reviewed_parent=parent)
                fact['authorization']=store.from_review('fact',binding,parent)
                fact['parent_review_authorization']=parent
                record.pop('context_asset_pin',None)
                materialize_native_context(record,Path(record['core']).parent)
                envelope=json.loads(Path(record['core']).read_text())
            record['experimental_fact_authorization']=fact['authorization']
            row['fact_gate']=validate_experimental_fact(record,store,fact)
            if not row['fact_gate']['eligible']:
                row['reason']='experimental_fact_structural_gate_blocked';rows.append(row);continue
            row['review_items']=[]
            row['fact_status']='ADMITTED_EXPERIMENTAL_FACT'
            record['experimental_fact_status']='ADMITTED_EXPERIMENTAL_FACT'
            preview=project_reviewed_native(record['prepared'],policy_version=store.policy_id,
                identity_resources=store.identity_resources)
            row['identity_resolution_tasks']=preview.get('identity_resolution_tasks',[])
            from .identity_triage import triage_tasks
            row['identity_source_triage']=triage_tasks(row['identity_resolution_tasks'])
            if not preview.get('machine_projection_audit',{}).get('valid_design'):
                row.update(status='FACT_ADMITTED_CAUSAL_PENDING',reason='native_causal_projection_requirements_unresolved')
                row['projection_preflight']=preview.get('machine_projection_audit',{})
                rows.append(row);continue
            candidate={k:envelope[k] for k in ('ExperimentalObservationV3','ExperimentalCore')}
            row['review_items']=[{'kind':'core','binding':binding,'candidate':scientific_candidate(candidate,kind='core',policy_version=store.policy_id),'evidence':evidence,'factor_ids':[]}]
            core=dual_review('core',binding,candidate,evidence,model_call,store,record['record_key'])
            row['core_review']=core
            if core['status']!='APPROVED':
                row.update(status='FACT_ADMITTED_CAUSAL_PENDING',reason='causal_dual_review_not_approved')
                rows.append(row);continue
            row['review_items']=[]
            record['machine_review_authorization']=core['authorization']
            record['prepared']['machine_review_authorization']=core['authorization']
            record['prepared']=project_reviewed_native(record['prepared'],policy_version=store.policy_id,
                identity_resources=store.identity_resources)
            row['core_gate']=core_graph_eligibility(record['prepared'])
            if row['core_gate']['eligible'] and row['core_gate']['conflict_eligible']:
                row['causal_status']='AUTHORIZED_STRICT_CAUSAL_RELATION'
            if record.get('context_asset_pin'):
                pin=record['context_asset_pin'];context=json.loads(Path(pin['path']).read_text())
                from .storage import file_hash
                if file_hash(pin['path'])!=pin['sha256']:raise ValueError('context_candidate_hash_drift')
                material=context_review_material(context)
                cb={'native':native_binding(envelope),'context_content_sha256':digest(material)}
                row['review_items']=[{'kind':'context','binding':cb,'candidate':scientific_candidate(material,kind='context',policy_version=store.policy_id),'evidence':evidence,'factor_ids':[]}]
                reviewed=dual_review('context',cb,material,evidence,model_call,store,record['record_key'])
                row['context_review']=reviewed
                if reviewed['status']=='APPROVED':
                    record['context_review_authorization']=reviewed['authorization']
                    row['review_items']=[]
            if (row['causal_status']=='AUTHORIZED_STRICT_CAUSAL_RELATION'
                    and row.get('context_review',{}).get('status')=='APPROVED'):
                row['status']='AUTHORIZED_MACHINE_CORE_AND_CONTEXT_REVIEWED'
            else:row['status']='FACT_ADMITTED_CAUSAL_PENDING'
        except LogicalAttemptLimit as error:
            # Only this controller-owned pre-dispatch condition is local, and
            # only under the explicit new review contract. Financial limits,
            # unknown sends, cache drift and cancellation still propagate.
            from .reconciliation import stable_logical_id
            items=row['review_items']
            kind=items[0]['kind'] if len(items)==1 else None
            allowed={f"machine_scientific_review:{record['record_key']}_{kind}_{lane}" for lane in ('A','B')}
            if (getattr(store,'review_field_contract',None) not in ('candidate-field-audit-v1','candidate-field-audit-v2')
                    or kind not in ('fact','core','context')
                    or stable_logical_id(error.logical_id) not in allowed):
                interrupted=True
                raise
            row.update(status='FACT_ADMITTED_CAUSAL_PENDING' if row['fact_status']=='ADMITTED_EXPERIMENTAL_FACT'
                else 'PENDING_REVIEW', reason='review_attempt_limit_reached',
                failure_class='REVIEW_ATTEMPTS_EXHAUSTED',
                review_attempt_limit={'logical_id':error.logical_id,'attempts_used':error.attempts_used,
                    'max_attempts':error.max_attempts,'review_kind':kind,
                    'new_dispatch_authorized':False,'budget_or_attempts_reset':False})
        except (ValueError,KeyError,TypeError) as error:
            if _global_integrity_failure(error):
                interrupted=True
                raise
            row.update(status='PENDING_REVIEW',reason=str(error),failure_class='TECHNICAL_VALIDATION_FAILURE')
        except BaseException:
            interrupted=True
            raise
        finally:
            checkpoint(record,row,'INTERRUPTED' if interrupted else 'FINISHED')
        rows.append(row)
    result={'schema_version':'system_a_layered_admission_v2','policy_sha256':store.policy_sha256,
        'observations':rows,'pending_review':[r for r in rows if r['status']!='AUTHORIZED_MACHINE_CORE_AND_CONTEXT_REVIEWED'],
        'fact_admitted_records':sum(r['fact_status']=='ADMITTED_EXPERIMENTAL_FACT' for r in rows),
        'strict_causal_records':sum(r['causal_status']=='AUTHORIZED_STRICT_CAUSAL_RELATION' for r in rows),
        'formal_admitted_records':sum(r['status']=='AUTHORIZED_MACHINE_CORE_AND_CONTEXT_REVIEWED' for r in rows),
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
    from code_engine.context_attribution.context_difference.models import ContextDifference
    ca,cb=[ObservationContext.model_validate_json(Path(r['observation_context_pin']['path']).read_text()) for r in (a,b)]
    candidate=dict(candidate_id=q.candidate_id,canonical_edge_identity=digest([q.proposition_core_identity_a,q.proposition_core_identity_b]),
        observation_a_id=q.observation_a_id,observation_b_id=q.observation_b_id,
        claim_a_identity=q.endpoint_claim_identity_a,claim_b_identity=q.endpoint_claim_identity_b,
        disagreement_signal=artifacts['signal'],candidate_reason=['validated_native_v2_qualification'],
        candidate_generation_version=_policy_id(),context_a_status='validated',context_b_status='validated',context_readiness='context_ready',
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
    difference=ContextDifference.model_validate(payload)
    difference=difference.model_copy(update={'context_difference_identity':context_difference_identity(difference.model_dump(mode='json'))})
    difference,errors=validate_context_difference(difference,candidate=candidate,context_a=ca,context_b=cb,known_factor_ids=set(af)|set(bf))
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
            provenance={'authority_validated':True,'policy_sha256':_policy_hash(),'review_authorization':review['authorization']},
            validation_status='validated' if assessed else 'unvalidated')
        c=dict(**common,factor_registry_identity=difference.factor_registry_identity,
            assessment_status='validated' if assessed else 'insufficient_information',effect_assessment_status='assessed' if assessed else None,
            comparability_severity=item['severity'] if assessed else None,comparability_policy_identity=_policy_hash(),
            validator_version='factor_comparability_validator_v1')
        c['factor_comparability_identity']=factor_comparability_identity(c)
        c,errors=validate_factor_comparability(FactorComparabilityAssessment(**c),difference=difference,difference_binding=binding)
        if errors:raise ValueError(errors)
        e=dict(**common,contradiction_signal_identity=binding.contradiction_signal_identity,
            assessment_status='assessed' if assessed else 'insufficient_information',explanatory_effect=item['explanation'] if assessed else None,
            explanation_policy_identity=_policy_hash(),validator_version='factor_divergence_explanation_validator_v1')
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
        decision={'schema_version':'machine_conflict_decision_v1','pair_id':row['pair_id'],'policy_sha256':_policy_hash(),
            'formal_conflict_confirmed':False,'status':'PENDING_REVIEW','human_gold':False,'namespace':store.namespace}
        try:
            if row['L3']['diagnosis']!='ELIGIBLE_AND_EXECUTED':
                artifacts=row['L3'].get('artifacts',{})
                if row['L2_5']['diagnosis']=='ELIGIBLE_AND_EXECUTED' and artifacts.get('alignment',{}).get('alignment_status')=='aligned':
                    from code_engine.normalization.core_eligibility import core_graph_eligibility
                    a,b=[lookup[k] for k in row['proposition_keys']]
                    ga,gb=[core_graph_eligibility(r['prepared']) for r in (a,b)]
                    if all(g['eligible'] and g['conflict_eligible'] for g in (ga,gb)) and ga['sign']==gb['sign'] and ga['sign'] in (-1,1):
                        decision.update(status='NO_DIRECTIONAL_CONTRADICTION',publication_key=digest([
                            sorted(publication_key(r['source']['identity']) for r in (a,b)),ga['subject_effective_canonical_id'],
                            'regulation',ga['object_effective_canonical_id']]),qualification=artifacts['qualification'],
                            source_bindings=[store.bindings[k] for k in row['proposition_keys']],context_difference=None,
                            pair_review={'reviews':[]},hypotheses=[],caveats=[],
                            limitation='No directional opposition in this bounded pair; quantitative equivalence or absence of all conflicts is not established.')
                        decision['authorization']=store.from_review('decision',{'decision_sha256':digest(decision)},a['machine_review_authorization'])
                        row['L3']=diagnostic('ELIGIBLE_AND_EXECUTED',[],artifacts=artifacts)
                        row['L4']=diagnostic('NOT_EVALUABLE',['no_directional_contradiction_for_this_pair'])
                        decisions.append(decision);continue
                decision['blockers']=row['L3']['blockers'];decisions.append(decision);continue
            artifacts=row['L3']['artifacts'];q=ConflictCandidateQualificationV1.model_validate(artifacts['qualification'])
            a,b=[lookup[k] for k in row['proposition_keys']]
            from code_engine.normalization.core_eligibility import core_graph_eligibility
            gate=core_graph_eligibility(a['prepared'])
            decision['publication_key']=digest([sorted(str(publication_key(r['source']['identity'])) for r in (a,b)),
                gate['subject_effective_canonical_id'],'regulation' if gate['relation_family'] in ('positive_regulation','negative_regulation') else gate['relation_family'],gate['object_effective_canonical_id']])
            entry=authorize_entry(qualification=q,authority=build_authority_sidecar(q),endpoint_a=context_endpoint(a,q,'a'),
                endpoint_b=context_endpoint(b,q,'b'),policy_identity=_policy_hash())
            if entry.entry_status!='ready':
                decision['blockers']=[entry.primary_block_reason];decisions.append(decision);continue
            difference,binding=_difference(a,b,q,artifacts)
            evidence=evidence_for(a,'a')+evidence_for(b,'b')
            active_factor_ids=None
            if store.policy['version']==2:
                from .context_applicability import plan_context_applicability,reviewed_applicability
                contexts=[json.loads(Path(r['observation_context_pin']['path']).read_text()) for r in (a,b)]
                forms=[json.loads(Path(r['core']).read_text())['ExperimentalObservationV3'] for r in (a,b)]
                designs={f['experiment']['design_type'] for f in forms}
                if designs!={'in_vitro'}:raise ValueError('context_applicability_profile_requires_explicit_supported_design')
                types={i['intervention_type'] for f in forms for i in f['interventions'] if i['role']=='primary'}
                plan=plan_context_applicability(*contexts,profile='in_vitro',comparative=True,
                    intervention_type=next(iter(types)) if len(types)==1 else None)
                abinding={'qualification_identity':q.qualification_identity,'plan_identity':plan['plan_identity'],
                    'difference_sha256':digest(difference.model_dump(mode='json'))}
                decision['review_items']=[{'kind':'applicability','binding':abinding,'candidate':scientific_candidate({'applicability_plan':plan},kind='applicability',policy_version=store.policy_id),'evidence':evidence,'factor_ids':[]}]
                app=dual_review('applicability',abinding,{'applicability_plan':plan},evidence,model_call,store,
                    digest(row['pair_id'])[:20])
                decision['applicability_review']=app
                decision['context_applicability_plan']=plan
                if app['status']!='APPROVED':raise ValueError('context_applicability_dual_review_not_approved')
                reviewed=reviewed_applicability(plan,[v['applicability'] for v in app['reviews']],
                    authorization_verified=store.verify(app['authorization'],kind='applicability',binding=abinding)
                        and store.has_machine_consensus(app['authorization']))
                decision['context_applicability']=reviewed
                if reviewed['ready_for_effect_review']:decision['review_items']=[]
                if not reviewed['ready_for_effect_review']:
                    raise ValueError('required_context_factors_unresolved:'+','.join(reviewed['blockers']))
                active_factor_ids=reviewed.get('effect_factor_ids',reviewed['required_active_factor_ids'])
            elif any(f.claim_a_value is None or f.claim_b_value is None for f in difference.factor_differences):
                raise ValueError('required_factor_source_value_missing; correct bound evidence in a new revision')
            candidate={'qualification':q.model_dump(mode='json'),'context_difference':difference.model_dump(mode='json'),
                'observations':[json.loads(Path(r['core']).read_text())['ExperimentalObservationV3'] for r in (a,b)]}
            pair_binding={'qualification_identity':q.qualification_identity,'difference_sha256':digest(difference.model_dump(mode='json')),
                'source_bindings':[store.bindings[k] for k in row['proposition_keys']]}
            # Local artifact paths are provenance only, not model/cache identity.
            model_binding={'qualification_identity':q.qualification_identity,'difference_sha256':pair_binding['difference_sha256'],
                'sources':[{k:v for k,v in s.items() if k!='pins'} for s in pair_binding['source_bindings']]}
            factor_ids=active_factor_ids if active_factor_ids is not None else [f.factor_id for f in difference.factor_differences]
            review_item={'kind':'pair','binding':model_binding,'evidence':evidence,'factor_ids':factor_ids,'candidate':scientific_candidate(candidate,kind='pair',policy_version=store.policy_id)}
            decision['review_items']=[review_item]
            review=dual_review('pair',model_binding,candidate,evidence,model_call,store,digest(row['pair_id'])[:20],factor_ids=factor_ids)
            decision.update(pair_review=review,qualification=q.model_dump(mode='json'),entry=entry.model_dump(mode='json'),
                context_difference=difference.model_dump(mode='json'),difference_binding=binding.model_dump(mode='json'),
                source_bindings=pair_binding['source_bindings'])
            if review['status']=='APPROVED':
                decision['review_items']=[]
                decision.update(attributions=_attributions(difference,binding,review),status=attribution_outcome(review['reviews'],factor_ids))
                whole_pair={c['name']:c['status'] for c in review['reviews'][0]['criteria']}
                if any(whole_pair[n]!='PASS' for n in ('direct_comparability','joint_factor_interactions')):
                    decision['status']='NOT_SUFFICIENTLY_COMPARABLE'
                if decision['status']=='FORMAL_CONFLICT_CONFIRMED' and not all(store.has_machine_consensus(pin) for pin in (
                        a['machine_review_authorization'],b['machine_review_authorization'],
                        a['context_review_authorization'],b['context_review_authorization'],review['authorization'])):
                    decision.update(status='PENDING_REVIEW',review_items=[review_item],
                        blockers=['automatic_publication_requires_dual_machine_reviews_for_core_context_and_pair'])
                decision['formal_conflict_confirmed']=decision['status']=='FORMAL_CONFLICT_CONFIRMED'
                decision['caveats']=sorted({f['caveat'] for v in review['reviews'] for f in v['factors'] if f['severity']=='minor' and f['caveat']})
                row['L4']=diagnostic('BLOCKED_AUTHORIZATION' if decision['status']=='PENDING_REVIEW' else 'ELIGIBLE_AND_EXECUTED',
                    decision.get('blockers',[]),artifacts={'decision_status':decision['status'],'review':review['authorization']})
            else:
                decision['status']='PENDING_REVIEW';row['L4']=diagnostic('BLOCKED_AUTHORIZATION',['dual_pair_review_not_approved'])
            decision['hypotheses']=[]
            if decision['formal_conflict_confirmed']:
                from code_engine.hypothesis.validation_requirements import build_validation_requirements_for_hypothesis
                from code_engine.hypothesis.hyperedge_builder import build_hypothesis_hyperedge
                from code_engine.hypothesis.reasoning import build_reasoning_record
                h={'hypothesis_id':'hypothesis:'+digest([row['pair_id'],_policy_hash()]),
                    'hypothesis_type':'mechanism_conflict_hypothesis','source_mode':'system_a_machine_review',
                    'source_scope':'full_text','evidence_tier':'fulltext_evidence',
                    'subject_canonical_id':gate['subject_effective_canonical_id'],'object_canonical_id':gate['object_effective_canonical_id'],
                    'hypothesis_text':'The source-bounded directional disagreement warrants testing an unmeasured condition or alternative mechanism; neither is established here.',
                    'linked_conflict_candidate_ids':[row['pair_id']],'linked_observation_ids':row['proposition_keys'],
                    'linked_paper_ids':[publication_key(r['source']['identity']) for r in (a,b)],
                    'linked_evidence_ids':[e['review_evidence_id'] for e in evidence],
                    'tradeoffs_or_limitations':decision.get('caveats',[]),
                    'coverage_status':'unresolved_no_coverage','requires_external_validation':True}
                requirements=build_validation_requirements_for_hypothesis(h)
                h['validation_requirements']=[r['requirement_type'] for r in requirements]
                hyperedge=build_hypothesis_hyperedge(h,seed_query=request.get('question',''))
                decision['hypotheses']=[{**hyperedge.model_dump(mode='json'),'status':'UNVALIDATED_HYPOTHESIS',
                    'basis':'machine_reviewed_formal_conflict','pair_id':row['pair_id'],
                    'validation_requirement_records':requirements,'caveats':decision.get('caveats',[]),
                    'reasoning':build_reasoning_record(hyperedge).model_dump(mode='json')}]
            # The final deterministic result is separately authenticated. Callers
            # cannot change a classification while reusing a pair-review receipt.
            decision['authorization']=store.from_review('decision',{'decision_sha256':digest(decision)},review['authorization'])
        except (ValueError,KeyError,TypeError,OSError) as error:
            if store.policy['version']==2 and (isinstance(error,OSError) or _global_integrity_failure(error)):raise
            decision.update(status='PENDING_REVIEW',formal_conflict_confirmed=False,reason=str(error))
            row['L4']=diagnostic('BLOCKED_MISSING_EVIDENCE',[str(error)])
        decisions.append(decision)
    for stage in ('L3','L4'):
        items=[r[stage] for r in result['pairs']]
        if not items:continue
        priorities=('EXECUTION_FAILED','BLOCKED_AUTHORIZATION','BLOCKED_MISSING_EVIDENCE','BLOCKED_SCIENTIFIC_QUALIFICATION','NOT_EVALUABLE','ELIGIBLE_AND_EXECUTED')
        state=next(s for s in priorities if any(i['diagnosis']==s for i in items))
        result['stages'][stage]={**diagnostic(state,list(dict.fromkeys(b for i in items for b in i['blockers']))),
            'pair_count':len(items),'executed_pair_count':sum(i['diagnosis']=='ELIGIBLE_AND_EXECUTED' for i in items)}
    result.update(schema_version='system_a_machine_dispatch_v1',decisions=decisions,
        production_formal_verifier=_policy_id(),available_final_adjudicator_scope='system_a_dual_machine_policy',
        formal_conflict_authorized=any(d['formal_conflict_confirmed'] for d in decisions),
        scientific_authorization=any(d['formal_conflict_confirmed'] for d in decisions),human_gold=False)
    write_asset(Path(directory)/'machine_decisions.json',result)
    return result
