"""Exhaustive unified execution: durable paper batches and global pair batches.

Every paid request uses the original case-wide ResearchBudget and raw cache.
No stage accepts a queue status as scientific authority.
"""
from contextlib import contextmanager, nullcontext
from itertools import combinations, islice
from pathlib import Path
from .publication_identity import publication_key
import json
import time

from .storage import atomic, digest, file_hash, RunStore
from .work_queue import WorkQueue
from .record_store import load_records, export_records
from code_engine.orchestration.pilot_backend import ExistingStagesBackend
from code_engine.orchestration.pilot_case import PilotCaseExecutor, CaseIntegrity, ModelFailure
from code_engine.orchestration.pilot_attempt_evidence import sanitized_exception
from code_engine.orchestration.pilot_model_cache import SourceModelCache
from code_engine.orchestration.pilot_comparison import publication_identity_distinct
from code_engine.orchestration.pilot_budget import BudgetStop
from code_engine.acquisition.pilot_corpus import ResourcePause


class BatchCatalog:
    def __init__(self, catalog, sources):
        self.catalog = catalog; self.sources = sources
        self.continue_work = catalog.continue_work
        self.fingerprint = digest({'parent':catalog.fingerprint,'sources':sources})

    def select_sources(self, request): return iter(self.sources)
    def coverage(self, cid):
        # Global acquisition coverage is reported by the coordinator. A batch
        # accounts only for its assigned sources; it is never a corpus claim.
        return {'partial':False,'papers':[],'scope':'ASSIGNED_BATCH_ONLY','scientific_completion':False}
    def window_source(self, source): return self.catalog.window_source(source)
    def construction_bundle(self, source): return self.catalog.construction_bundle(source)


def _pin_package(package, path):
    atomic(path,package)
    return {'path':str(path.resolve()),'sha256':file_hash(path)}


def _read_result(row):
    result=json.loads(row['result'])
    pin=result['package']
    if file_hash(pin['path'])!=pin['sha256']:raise ValueError('exhaustive_batch_package_hash_drift')
    return json.loads(Path(pin['path']).read_text())


def _check_paid_safety(budget, cid):
    snap=budget.snapshot(cid)
    if snap.get('blocking_unknown_nusd',snap['unknown_nusd']) or snap['blocked_reason']:
        raise BudgetStop('UNKNOWN_SPEND_REQUIRES_RECONCILIATION')


def _check_package_stop(package, budget, cid, continue_work):
    _check_paid_safety(budget,cid)
    if package['terminal_state']=='INTEGRITY_FAILED':
        raise CaseIntegrity('exhaustive_package_integrity_failed:'+package['reason'])
    if not continue_work():raise ResourcePause('cancel_requested')
    if package['terminal_state'] in ('BUDGET_STOP','PARTIAL_RESOURCE_STOP') and not package['run_manifest'].get('retained_record_manifest'):
        raise BudgetStop(package['reason'])
    if package['terminal_state']=='BUDGET_STOP':raise BudgetStop(package['reason'])


@contextmanager
def _execution_lease_scope(queue, run, progress):
    """The caller owns the case lock; no worker remains after this scope.

    Unknown/shared failures propagate. Graceful stops release unstarted leases;
    abrupt process death is handled by WorkQueue.recover on the next execution.
    """
    reason='execution_scope_exit'
    try:
        yield
    except BaseException as error:
        reason='execution_failed:'+type(error).__name__
        atomic(run/'exhaustive_failure.json',{
            'schema_version':'exhaustive_execution_failure_v1',
            'scope':'GLOBAL_STOP','queue_before_release':queue.snapshot(),
            'error':sanitized_exception(error),'scientific_authorization':False})
        raise
    finally:
        queue.release_leases(reason=reason)
        progress()


def _perform_paper(perform, source, dest, *, queue, identity, budget, cid):
    """Only a typed, known-spend model failure is a paper-local exception.

    Contract, identity, I/O, integrity and arbitrary exceptions are deliberately
    not caught. Failure evidence is separate from valid scientific packages.
    """
    review=source.get('source_projection_review')
    if review is not None:
        _check_paid_safety(budget,cid)
        if (review.get('schema_version')!='structural_source_projection_review_v1'
                or review.get('source_sha256')!=source['binding']['source_sha256']
                or not review.get('reason') or review.get('scientific_authorization') is not False):
            raise CaseIntegrity('source_projection_review_binding_invalid')
        queue.settle('paper',identity,'PENDING_REVIEW',
            {'source_projection_review':review},reason=review['reason'])
        return None
    try:
        return perform([source],dest,{'exhaustive_phase':'records'})
    except ModelFailure as error:
        _check_paid_safety(budget,cid)
        failure=dest/'execution_failure.json'
        atomic(failure,{'schema_version':'exhaustive_paper_failure_v1',
            'scope':'PAPER_LOCAL','work_identity':identity,'source_identity':source['identity'],
            'error':sanitized_exception(error),'scientific_authorization':False})
        queue.settle('paper',identity,'FAILED',reason='MODEL_FAILED; evidence='+str(failure.resolve()))
        return None


def pair_payloads(entries):
    """No batch boundary or first-N slice; readout semantics stay source-bound.

    This is a candidate enumerator. Only the original B4 and formal L4 gates
    establish proposition alignment, independent sources and comparability.
    """
    groups={}
    for entry in entries:
        key=entry.get('qualification_key')
        if key is None:continue
        groups.setdefault(tuple(key),[]).append(entry)
    for a,b in (pair for group in groups.values() for pair in combinations(group,2)):
        if publication_identity_distinct(a['source_identity'],b['source_identity']) is True:
            yield {'left':a,'right':b}


def execute_exhaustive(run, request, budget, catalog, registry, transport, frozen_inputs):
    run=Path(run); case=run.parents[1]; cid=request['case_id']; controls=request['controls']
    started=time.monotonic(); cont=lambda:not (run/'cancel.request.json').exists()
    # Persist the actual autonomous plan bindings, never reference survey IDs.
    root=case/'exhaustive'; root.mkdir(exist_ok=True)
    plan_pin=root/'execution_inputs.json'
    if catalog.corpus.path.parent.parent.name=='exhaustive_corpora':
        version=digest({k:v['sha256'] for k,v in frozen_inputs.items()})
        plan_pin=root/'execution_input_versions'/version/'execution_inputs.json'
    if plan_pin.exists():
        old=json.loads(plan_pin.read_text())
        if {k:v['sha256'] for k,v in old.items()}!={k:v['sha256'] for k,v in frozen_inputs.items()}:
            raise ValueError('exhaustive_frozen_scientific_plan_drift')
        frozen_inputs=old
    else: atomic(plan_pin,frozen_inputs)
    from .machine_authority import MachineAuthority, runtime_fingerprint
    operator_root=case/('.machine_authority_offline' if controls['offline'] else '.machine_authority')/'operator_index'
    operator_versions={p.name:file_hash(p) for p in sorted(operator_root.glob('*.json'))}
    binding=digest({'operator_resolution_versions':operator_versions,'inputs':frozen_inputs,'runtime':runtime_fingerprint(),'profile':controls.get('execution_profile'),'scientific_policy_binding':controls.get('scientific_policy_binding'),
                    'budget':budget.fingerprint,'catalog':catalog.fingerprint,
                    **({'validation_mode':controls['validation_mode'],
                        'validation_reference_run':controls.get('validation_reference_run')} if controls.get('validation_mode') else {}),
                    **({'extraction_scope_contract':controls['extraction_scope_contract']} if controls.get('extraction_scope_contract') else {}),
                    **({'review_field_contract':controls['review_field_contract']} if controls.get('review_field_contract') else {}),
                    **({'retained_revalidation':controls['retained_revalidation']} if controls.get('retained_revalidation') else {})})
    work=root/binding; work.mkdir(exist_ok=True)
    queue=WorkQueue(work/'queue.sqlite'); queue.recover()
    RunStore.event(run,'exhaustive_acquisition','RUNNING',reason='Autonomous frozen queries; no reference identifiers used as retrieval input')
    sources=list(catalog.select_sources({'case_id':cid,'question':request['query'],'scope':{'review_scope':'DEVELOPMENT_RESEARCH_RUN'}}))
    from .task_scope import build_task_scope,metadata_priority
    scope=build_task_scope(json.loads(Path(frozen_inputs['frozen_semantic_intake']['path']).read_text()))
    atomic(run/'task_scope_roles.json',scope)
    metadata_by_pmid={str(json.loads(p['metadata']).get('pmid')):json.loads(p['metadata']) for p in catalog.corpus.coverage(cid)['papers']}
    for source in sources:
        key=queue.put('paper',source)
        queue.prioritize('paper',key,metadata_priority(metadata_by_pmid.get(str(source['identity'].get('pmid')),{}),scope))
    acquired=catalog.corpus.coverage(cid)
    RunStore.event(run,'exhaustive_acquisition','COMPLETED' if not acquired['partial'] else 'PARTIAL_WITH_BLOCKERS',
        reason='Search pagination and candidate acquisition dispositions',
        inputs={k:acquired[k] for k in ('search_exhausted','unique_case_papers','remaining_unprocessed')})
    def progress():
        atomic(run/'exhaustive_progress.json',{'queue':queue.snapshot(),'work_directory':str(work)})
    progress()
    pricing={s:budget.models[s] for s in budget.models if s!='planner'}
    machine=controls.get('execution_profile') in ('machine-reviewed-v1','machine-reviewed-v2')
    from .scientific_binding import resolve_policy
    options=resolve_policy(case,budget.config,controls) if machine else {}
    authority=MachineAuthority(case/('.machine_authority_offline' if controls['offline'] else '.machine_authority'),fixture=controls['offline'],**options) if machine else None
    base={'case_id':cid,'question':request['query'],'scope':{'review_scope':'DEVELOPMENT_RESEARCH_RUN'},
        'evidence_mode':'development_research_run','model_stages':{s:s for s in pricing},'max_pairs':None,
        'assessment_generation':'native_source_assessment_generation_v1','preserve_extraction_assets':True,
        **frozen_inputs,'exhaustive_queue_path':str(queue.path)}
    base.update({k:scope[k] for k in ('scientific_scope','unresolved_scientific_scope')})
    base['task_scope_contract']=scope
    if not controls['offline']:base['recovery_contract']='targeted_pipeline_recovery_v1'
    if controls.get('validation_mode')=='two-cohort-v1':base['recovery_contract']='targeted_pipeline_recovery_v2'
    if machine:base['execution_profile']=controls['execution_profile']
    def perform(specs, job_root, additions):
        additions=dict(additions)
        if controls.get('retained_revalidation') and additions.get('exhaustive_phase')=='records':
            if len(specs)!=1:raise ValueError('retained_revalidation_requires_one_acquired_source')
            from .retained_revalidation import select_retained_revalidation
            retained=select_retained_revalidation(controls['retained_revalidation'],specs[0])
            if retained is not None:additions['retained_record_manifest']=retained
        backend=ExistingStagesBackend(repository=Path(__file__).resolve().parents[3],catalog=BatchCatalog(catalog,specs),
            transport=transport,pricing=pricing,machine_reviewed=machine,
            scientific_policy=options.get('policy_id','machine-dual-review-v1'),
            consolidated_repair=controls.get('validation_mode')=='two-cohort-v1',
            extraction_scope_contract=controls.get('extraction_scope_contract','literal-experiment-scope-v1'),
            review_field_contract=controls.get('review_field_contract'))
        return PilotCaseExecutor(job_root/'science',registry,budget,backend,
            model_cache=SourceModelCache(case/'shared_model_cache'),
            admission_progress_context=({'case_id':cid,'run_id':run.name}
                if controls.get('review_field_contract')=='candidate-field-audit-v2' else None)
            ).run({**base,**additions,'resume_partial':True})
    def check_stop(package):
        _check_package_stop(package,budget,cid,cont)
    stopped=None;blocked_comparison_records=[];candidate_enumeration_complete=False
    with _execution_lease_scope(queue,run,progress), authority.active() if authority else nullcontext():
        publisher=None
        if authority:
            from .machine_publication import PublicationStore
            publisher=PublicationStore(case/('machine_results_offline' if authority.fixture else 'machine_results'),authority)
        pilot=None;pilot_result=None
        if authority and authority.policy['version']==2:
            from .answer_pilot import PilotGate, TwoCohortGate, development_reference
            def pilot_allowed(source):
                if not hasattr(budget,'isolation'):return None
                from .reconciliation import QuarantinedWork
                try:budget.isolation.assert_source_allowed(source['identity'])
                except QuarantinedWork:return 'existing_publication_quarantine'
                return None
            gate = TwoCohortGate if controls.get('validation_mode')=='two-cohort-v1' else PilotGate
            reference=development_reference(case,controls['validation_reference_run']) if controls.get('validation_reference_run') else None
            pilot=gate(work/'answer_pilot',queue,allowed_source=pilot_allowed,
                       **({'development_reference':reference} if controls.get('validation_mode')=='two-cohort-v1' else {}),
                       **({'progress_context':{'case_id':cid,'run_id':run.name,'policy_sha256':authority.policy_sha256}}
                           if controls.get('review_field_contract')=='candidate-field-audit-v2' else {}))
        def evaluate_pilot():
            snapshot=publisher.publish([])
            pubs={publication_key(row['source_identity']) for row in pilot.selection['selection']}
            count=sum(f['source_bindings'][0]['publication_identity'] in pubs for f in snapshot.get('experimental_facts',[]))
            if controls.get('validation_mode')=='two-cohort-v1':
                from .question_answer import answer_for_run
                answer=answer_for_run(case,run,request,{})
                return pilot.evaluate(valid_fact_count=count,question_fact_count=len(answer['evidence_rows']))
            return pilot.evaluate(valid_fact_count=count)
        try:
            while cont():
                selected=None
                if pilot:
                    pilot_result=evaluate_pilot()
                    if pilot_result['status']=='BLOCKED':raise ResourcePause('FIRST_FIVE_VALIDATION_BLOCKED:'+','.join(pilot_result['blockers']))
                    if (pilot_result['status']=='PASSED' and controls.get('validation_mode')=='two-cohort-v1'
                            and controls.get('research_goal','question-answer-first-v1')=='question-answer-first-v1'):
                        # Freeze the two batches for source checking before the
                        # owner-authorized full-scientific-chain continuation.
                        # A current fact count is not an accuracy benchmark.
                        raise ResourcePause('TWO_COHORT_READY_SOURCE_CHECK_REQUIRED')
                    if pilot_result['status']!='PASSED':selected=getattr(pilot,'active_identities',pilot.identities)
                batch=queue.claim('paper',controls['batch_size'],identities=selected)
                if not batch:break
                # Each paper is its own failure boundary; batch size bounds the
                # number leased, not the number ultimately processed.
                for row in batch:
                    if not cont():raise ResourcePause('cancel_requested')
                    source=json.loads(row['payload']);dest=work/'papers'/row['identity']
                    if hasattr(budget,'isolation'):
                        from .reconciliation import QuarantinedWork
                        try:budget.isolation.assert_source_allowed(source['identity'])
                        except QuarantinedWork as error:
                            queue.settle('paper',row['identity'],'PENDING_REVIEW',reason=str(error));progress();continue
                    package=_perform_paper(perform,source,dest,queue=queue,identity=row['identity'],budget=budget,cid=cid)
                    if package is None:
                        progress()
                        if pilot and controls.get('validation_mode')=='two-cohort-v1':
                            pilot_result=evaluate_pilot()
                            if pilot_result['status']=='BLOCKED':
                                raise ResourcePause('TWO_COHORT_VALIDATION_BLOCKED:'+','.join(pilot_result['blockers']))
                        continue
                    pin=_pin_package(package,dest/'package.json'); check_stop(package)
                    m=package['run_manifest'];windows=m.get('fulltext_coverage',{})
                    complete=all(w['source_processing_complete'] for w in windows.values())
                    excluded=any(r.get('scope_level')=='paper' and r.get('decision')=='EXCLUDED' for r in m.get('exhaustive_scientific_inclusion',[]))
                    success=complete and package['terminal_state'] in ('EXHAUSTIVE_RECORD_BATCH_COMPLETED','INSUFFICIENT_EVIDENCE')
                    queue.settle('paper',row['identity'],'EXCLUDED' if excluded else 'DONE' if success else 'FAILED',{'package':pin},package['reason'])
                    progress()
                    if publisher:
                        admission=m.get('machine_admission_summary',{})
                        publisher.pending(admission.get('pending_review',[]),merge=True,
                            resolved_ids=[r['observation_id'] for r in admission.get('observations',[])])
                    if pilot and controls.get('validation_mode')=='two-cohort-v1':
                        pilot_result=evaluate_pilot()
                        if pilot_result['status']=='BLOCKED':
                            raise ResourcePause('TWO_COHORT_VALIDATION_BLOCKED:'+','.join(pilot_result['blockers']))
            if not cont():raise ResourcePause('cancel_requested')
            if controls.get('research_goal','question-answer-first-v1' if authority and authority.policy['version']==2 else 'full-scientific-chain')=='question-answer-first-v1':
                raise ResourcePause('QUESTION_ANSWER_PHASE_READY_FULL_L4_REMAINS_QUEUED')
            # Indexed across all settled paper batches, including valid retained
            # observations from partially failed sources. Failures remain visible.
            entries=[];blocked_comparison_records=[]
            for row in queue.rows('paper'):
                if not row['result']:continue
                package=_read_result(row);m=package['run_manifest'];pin=m.get('retained_record_manifest')
                if not pin:continue
                records=load_records(pin)
                byid={json.loads(r['core'].read_text())['ExperimentalObservationV3']['observation_id']:r for r in records}
                for prop in m.get('comparison_seed',{}).get('propositions',[]):
                    record=byid[prop['key']]
                    formal=json.loads(record['core'].read_text())['ExperimentalObservationV3']
                    reviewed=next((r for r in m.get('machine_admission_summary',{}).get('observations',[]) if r['observation_id']==prop['key']),{})
                    gate=reviewed.get('core_gate',{})
                    if machine and reviewed.get('status')!='AUTHORIZED_MACHINE_CORE_AND_CONTEXT_REVIEWED':
                        blocked_comparison_records.append({'observation_id':prop['key'],'reason':reviewed.get('status','NO_AUTHENTICATED_CORE_CONTEXT_REVIEW')});continue
                    family=gate.get('relation_family')
                    if machine and family in ('positive_regulation','negative_regulation'):family='regulation'
                    dimension=formal['measurement']['measurement_dimension']
                    qkey=[gate.get('subject_effective_canonical_id'),family,gate.get('object_effective_canonical_id'),dimension] if machine else [prop['facets']['factor']['value'],prop['facets']['entity']['value'],dimension]
                    if any(value in (None,'unknown') for value in qkey):
                        blocked_comparison_records.append({'observation_id':prop['key'],'reason':'UNRESOLVED_PROPOSITION_OR_MEASUREMENT_DIMENSION'});continue
                    entries.append({'key':prop['key'],'record_manifest':pin,'source_identity':record['source']['identity'],
                                    'facets':prop['facets'],'qualification_key':qkey})
            pending_pairs=iter(pair_payloads(entries))
            while chunk:=list(islice(pending_pairs,1000)):
                if not cont():raise ResourcePause('cancel_requested_during_global_pair_enumeration')
                queue.put_many('pair',chunk);progress()
            candidate_enumeration_complete=True
            progress()
            while cont():
                rows=queue.claim('pair',controls['batch_size'])
                if not rows:break
                payloads=[json.loads(row['payload']) for row in rows]; retained={}
                for payload in payloads:
                    for entry in (payload['left'],payload['right']):
                        if hasattr(budget,'isolation'):budget.isolation.assert_source_allowed(entry['source_identity'])
                        if entry['key'] in retained:continue
                        matches=[r for r in load_records(entry['record_manifest']) if json.loads(r['core'].read_text())['ExperimentalObservationV3']['observation_id']==entry['key']]
                        if len(matches)!=1:raise ValueError('exhaustive_observation_identity_collision')
                        retained[entry['key']]=matches[0]
                key=digest([r['identity'] for r in rows]);dest=work/'pairs'/key;dest.mkdir(parents=True,exist_ok=True)
                pin=export_records(list(retained.values()),dest)
                specs={publication_key(r['source']['identity']):r['source'] for r in retained.values()}
                keys=[[p['left']['key'],p['right']['key']] for p in payloads]
                package=perform(list(specs.values()),dest,{'exhaustive_phase':'pairs','retained_record_manifest':pin,'comparison_pair_keys':keys})
                package_pin=_pin_package(package,dest/'package.json');check_stop(package)
                failed=package['terminal_state'] in ('INTEGRITY_FAILED','MODEL_FAILED','PARTIAL_RESOURCE_STOP')
                for row in rows:queue.settle('pair',row['identity'],'FAILED' if failed else 'DONE',{'package':package_pin},package['reason'])
                progress()
            if not cont():raise ResourcePause('cancel_requested')
        except (BudgetStop,ResourcePause) as error:
            stopped=str(error)
        publication=publisher.publish([]) if publisher else None
    coverage=catalog.corpus.coverage(cid)
    from .acquisition_coordinator import source_support_inventory
    support_inventory=source_support_inventory(coverage)
    summary=queue.snapshot(); paper=summary.get('paper',{});pairs=summary.get('pair',{})
    incomplete=any(count for states in summary.values() for state,count in states.items() if state in ('PENDING','LEASED','FAILED','PENDING_REVIEW'))
    status='EXHAUSTIVE_PAUSED' if stopped else 'EXHAUSTIVE_PARTIAL_WITH_FAILURES' if incomplete or coverage['partial'] or support_inventory['unsupported_or_unconfigured_papers'] else 'EXHAUSTIVE_PROCESSING_COMPLETED'
    totals={'fact_admitted_records':0,'strict_causal_records':0,'applicability_technical_failures':0,'scientific_applicability_unknown':0,'experimental_records':0,'formal_admitted_records':0,'pending_review_records':0,'fulltext_excluded':0,'L4_decisions':0,'decision_outcomes':{},'applicability_pending_records':0}
    timings={}
    dose_time={'records':0,'dose_literal_supported':0,'time_literal_supported':0,'dose_missing_or_unverified':0,'time_missing_or_unverified':0,'metric_semantics':'candidate_extraction_coverage_not_publication_reporting_rate','endpoints':{},'assays':{}}
    for kind in ('paper','pair'):
        seen_packages=set()
        for row in queue.rows(kind):
            if not row['result']:continue
            p=_read_result(row);m=p['run_manifest']
            if p['package_sha256'] in seen_packages:continue
            seen_packages.add(p['package_sha256'])
            for stage in m.get('stages',[]):
                timings[stage['stage']]=round(timings.get(stage['stage'],0)+stage.get('elapsed_seconds',0),6)
            if kind=='paper':
                totals['experimental_records']+=m.get('scientific_inclusion_summary',{}).get('retained_native_observations',0)
                for record in load_records(m['retained_record_manifest']):
                    from code_engine.orchestration.pilot_assessment_generation import native_evidence,recovered_facets
                    formal,spans=native_evidence(record);facets=recovered_facets(formal,spans)
                    dose_time['records']+=1
                    for facet,label in (('dose','dose'),('time','time')):
                        dose_time[label+('_literal_supported' if facets[facet]['value'] is not None else '_missing_or_unverified')]+=1
                    for facet,label in (('endpoint','endpoints'),('assay','assays')):
                        value=facets[facet]['value'] or 'NOT_AVAILABLE'
                        dose_time[label][value]=dose_time[label].get(value,0)+1
                admission=m.get('machine_admission_summary',{})
                totals['fact_admitted_records']+=admission.get('fact_admitted_records',0)
                totals['strict_causal_records']+=admission.get('strict_causal_records',0)
                totals['applicability_technical_failures']+=sum(r.get('scope_level')=='observation' and r.get('assessment_state')=='INVALID_ASSESSMENT' for r in m.get('exhaustive_scientific_inclusion',[]))
                totals['scientific_applicability_unknown']+=sum(r.get('scope_level')=='observation' and r.get('assessment_state')=='ASSESSED' and r.get('decision')=='UNCERTAIN' for r in m.get('exhaustive_scientific_inclusion',[]))
                totals['formal_admitted_records']+=sum(o['status']=='AUTHORIZED_MACHINE_CORE_AND_CONTEXT_REVIEWED' for o in admission.get('observations',[]))
                totals['pending_review_records']+=len(admission.get('pending_review',[]))
                totals['applicability_pending_records']+=sum(r.get('scope_level')=='observation' and r.get('decision')=='UNCERTAIN' for r in m.get('exhaustive_scientific_inclusion',[]))
                totals['fulltext_excluded']+=sum(r.get('scope_level')=='paper' and r.get('decision')=='EXCLUDED' for r in m.get('exhaustive_scientific_inclusion',[]))
            else:
                for artifact in p.get('artifacts',[]):
                    if artifact['role']=='formal_qualification_dispatch.json':
                        dispatched=json.loads(artifact['utf8'])
                        totals['L4_decisions']+=sum(row.get('L4',{}).get('stage_status')=='executed' for row in dispatched.get('pairs',[]))
                        for decision in dispatched.get('decisions',[]):
                            status=decision['status'];totals['decision_outcomes'][status]=totals['decision_outcomes'].get(status,0)+1
    # Count retained observations from their actual manifests, including empty
    # and excluded records, rather than assuming an old summary field exists.
    totals['experimental_records']=sum(len(load_records(_read_result(row)['run_manifest']['retained_record_manifest'])) for row in queue.rows('paper') if row['result'])
    statuses={}
    for p in coverage['papers']:statuses[p['status']]=statuses.get(p['status'],0)+1
    overlap=None
    if controls.get('reference_inventory'):
        reference=Path(controls['reference_inventory']); ids=reference/'reference_ids.json'
        ref=set(json.loads(ids.read_text()))
        own={str(json.loads(p['metadata']).get('pmid')) for p in coverage['papers']}
        overlap={'reference_ids_sha256':file_hash(ids),'reference_candidates':len(ref),'autonomous_candidates':len(own),
            'overlap':len(own&ref),'reference_not_retrieved':sorted(ref-own),'autonomous_additions':sorted(own-ref),
            'reference_is_not_relevance_gold':True,'used_as_search_seed':False}
    manifest={'stage_contract_version':('exhaustive_research_v3_scientific_layers'
        if controls.get('execution_profile')=='machine-reviewed-v2' else
        'exhaustive_research_v2_recovery' if not controls['offline'] else 'exhaustive_research_v1'),'stages':[],
        'recovery_contract':base.get('recovery_contract'),'task_scope':scope,
        'source_support_inventory':support_inventory,
        'literature_coverage':{k:v for k,v in coverage.items() if k!='papers'},'queue':summary,
        'counts':{'retrieved_candidates':coverage['retrieved_metadata_rows'],'deduplicated':coverage['unique_case_papers'],
            'duplicates':coverage['duplicate_metadata_rows'],'download_success':statuses.get('available',0),
            'access_statuses':statuses,'processing_completed':paper.get('DONE',0),
            'processing_failed':paper.get('FAILED',0),'processing_pending':paper.get('PENDING',0)+paper.get('LEASED',0)+paper.get('PENDING_REVIEW',0),'processing_quarantined_or_review':paper.get('PENDING_REVIEW',0),
            'comparison_candidates':sum(pairs.values()),'comparison_qualification_pending':len(blocked_comparison_records) if not stopped else None,'comparisons_completed':pairs.get('DONE',0),**totals,
            'published_conflicts':len(publication['formal_conflicts']) if publication else 0},
        'answer_pilot':pilot_result,'machine_publication_summary':publication,'work_directory':str(work),'dose_time_quality':dose_time,'stage_wall_seconds':timings,'reference_comparison':overlap,'comparison_qualification_pending':blocked_comparison_records,
        'elapsed_seconds_this_invocation':round(time.monotonic()-started,3),
        'scientific_acceptance':'EVALUATE_PER_RECORD_AND_PAIR; execution completion is not scientific admission',
        'model_budget':budget.snapshot(cid),'search_exhausted':coverage['search_exhausted'],
        'candidate_enumeration_complete':candidate_enumeration_complete}
    progress()
    atomic(run/'exhaustive_summary.json',manifest)
    for name,states in (('exhaustive_paper_processing',paper),('exhaustive_pair_processing',pairs)):
        remaining=sum(n for state,n in states.items() if state in ('PENDING','LEASED','FAILED','PENDING_REVIEW'))
        RunStore.event(run,name,'COMPLETED' if not remaining and not stopped else 'PARTIAL_WITH_BLOCKERS',
            reason='Execution dispositions; scientific admission and publication separately reported',inputs=states)
    return {'terminal_state':status,'reason':stopped or 'Inspect exhaustive queue, actual admission and publication counts separately',
            'run_manifest':manifest}
