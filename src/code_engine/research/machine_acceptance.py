"""Small live acceptance on explicitly pinned, previously acquired source windows."""
from pathlib import Path
import json
from .storage import atomic,digest,file_hash,RunStore
from .budget import load_budget
from .machine_policy import validate_policy
from .machine_authority import MachineAuthority
from .machine_client import MachineClient
from .machine_pipeline import prepare_records,dispatch_machine
from .machine_publication import PublicationStore
from code_engine.orchestration.pilot_backend import ExistingStagesBackend,PilotProviderTransport


def run_acceptance(root,case_id,config,manifest,*,transport=None):
    manifest=Path(manifest);frozen=json.loads(manifest.read_text())
    if frozen.get('scope')!='BOUNDED_SYSTEM_A_DEVELOPMENT_ACCEPTANCE' or len(frozen['sources'])!=2:
        raise ValueError('bounded_two_source_acceptance_manifest_required')
    store=RunStore(root,case_id)
    run=store.create(frozen['question'],{'execution_profile':'machine-reviewed-v1','source_manifest_sha256':file_hash(manifest),
        'max_downloads':2,'max_deep_papers':2,'max_pairs':1,'model_budget_usd':'20','offline':False,
        'execution_config':str(Path(config).resolve()),'api':True,'network':True,'no_api':False,'no_network':False})
    RunStore.event(run,'bounded_acceptance','RUNNING',reason='Pinned-source bounded development acceptance; not whole-publication validation')
    budget=load_budget(config,store.case/'costs.sqlite',case_id=case_id,cli_cap='20',offline=False)
    validate_policy(budget.config)
    if budget.config['max_dispatches']>40 or budget.config['max_attempts']>2 or float(budget.config['max_request_usd'])>2:
        raise ValueError('bounded_acceptance_limits_exceeded')
    backend=ExistingStagesBackend(repository=Path(__file__).resolve().parents[3],catalog=object(),
        transport=transport or PilotProviderTransport(execute_authorized=True),pricing=budget.models,machine_reviewed=True)
    authority=MachineAuthority(store.case/'.machine_authority',fixture=False)
    publisher=PublicationStore(store.case/'machine_results',authority)
    client=MachineClient(run/'calls',backend,budget,cache_root=store.case/'shared_model_cache',continue_work=lambda:not (run/'cancel.request.json').exists())
    records=[];outputs=[];result={'scope':frozen['scope'],'source_manifest_sha256':file_hash(manifest),
        'fresh_or_independent_evaluation':False,'full_publication_coverage':False,'human_gold':False}
    try:
        from code_engine.fulltext.source_windows import grouped_plan_windows
        from code_engine.fulltext.experimental_projection_handoff import prepare_experimental_handoff
        from code_engine.orchestration.pilot_context_assets import materialize_native_context
        from code_engine.orchestration.pilot_assessment_generation import generate_inclusion,generate_comparison
        from code_engine.orchestration.pilot_inclusion import InclusionLedger
        from code_engine.orchestration.pilot_comparison import run_comparison
        # Validate BOTH source windows and actual compiled requests before the
        # first reservation; planner estimates alone do not certify routing.
        for source in frozen['sources']:
            path=Path(source['article_path'])
            if file_hash(path)!=source['source_sha256']:raise ValueError('acceptance_source_hash_drift')
            authority.observe_source({'identity':source['identity'],'article_path':str(path),'binding':{'source_sha256':source['source_sha256']}})
            article=json.loads(path.read_text());plan=grouped_plan_windows(article,source['source_sha256'])
            window=next((w for w in plan['windows'] if w['window_id']==source['window_id']),None)
            if window is None:raise ValueError('acceptance_window_binding_missing')
            payload={'article':article,'source_sha256':source['source_sha256'],'source_artifact':str(path),'window':window,'quality_claims':[]}
            m=budget.models['experimental_v3_core']
            backend.prepare_model_request('experimental_v3_core',payload,provider=m['provider'],model=m['model'],max_output_tokens=m['max_output_tokens'])
        for index,source in enumerate(frozen['sources']):
            article_path=Path(source['article_path'])
            if file_hash(article_path)!=source['source_sha256']:raise ValueError('acceptance_source_hash_drift')
            article=json.loads(article_path.read_text())
            if any(str(article[k])!=str(source['identity'][k]) for k in ('pmid','pmcid')):raise ValueError('acceptance_publication_mismatch')
            plan=grouped_plan_windows(article,source['source_sha256'])
            windows=[w for w in plan['windows'] if w['window_id']==source['window_id']]
            if len(windows)!=1:raise ValueError('acceptance_window_binding_missing')
            payload={'article':article,'source_sha256':source['source_sha256'],'source_artifact':str(article_path),
                'window':windows[0],'quality_claims':[]}
            output=client('experimental_v3_core',source['identity']['pmcid'],payload)
            outputs.append({'pmcid':source['identity']['pmcid'],'window_id':source['window_id'],
                'retained_observations':len(output.get('records',[])),'incomplete':output.get('incomplete')})
            atomic(run/(source['identity']['pmcid']+'_v3_output.json'),output)
            for n,out in enumerate(output.get('records',[])[:1]):
                directory=run/'native'/source['identity']['pmcid']/str(n)
                directory.mkdir(parents=True)
                for name,key in (('core.json','core_utf8'),('packet.json','packet_utf8'),('prompt.txt','review_prompt_utf8')):
                    (directory/name).write_text(out[key])
                record={'record_key':source['identity']['pmcid']+'_'+str(n),'core':directory/'core.json',
                    'packet':directory/'packet.json','prompt':directory/'prompt.txt',
                    'source':{'identity':source['identity'],'article_path':str(article_path),'binding':{'source_sha256':source['source_sha256']}},
                    'v3_lineage_material':out.get('v3_lineage_material'),'extraction_asset_capture':out.get('extraction_asset_capture')}
                record['prepared']=prepare_experimental_handoff(json.loads(record['core'].read_text()),record['core'])
                materialize_native_context(record,directory);records.append(record)
            if index==0 and 'joint_extraction_v2_candidate' in budget.models:
                try:joint=client('joint_extraction_v2_candidate',source['identity']['pmcid'],payload)
                except (ValueError,KeyError,TypeError) as error:joint={'status':'FAILED_VALIDATION','reason':str(error)}
                atomic(run/'joint_v2_candidate.json',joint)
                result['v2_candidate_status']=joint.get('status','SOURCE_BOUND_CANDIDATE')
        with authority.active():admission=prepare_records(records,client,run)
        request={'case_id':case_id,'question':frozen['question'],'scientific_scope':frozen.get('scientific_scope',{}),
            'assessment_generation':'native_source_assessment_generation_v1','max_pairs':1}
        ledger=InclusionLedger(request)
        for r in records:
            candidate=generate_inclusion(request,r);ledger.assessments.append(candidate)
            formal=json.loads(r['core'].read_text())['ExperimentalObservationV3']
            r['inclusion']=ledger.decide(r['source'],scope_level='observation',scope_identity=formal['observation_id'],observation=formal)
        candidate=generate_comparison(request,ledger.export(),records)
        atomic(run/'comparison_candidates.json',candidate)
        request['scientific_comparison_assessments']={'path':str(run/'comparison_candidates.json'),'sha256':file_hash(run/'comparison_candidates.json')}
        compared=run_comparison(request,ledger.export(),records,bindings={'source_manifest_sha256':file_hash(manifest)})
        with authority.active():
            dispatched=dispatch_machine(request,compared,records,client,run)
            publication=publisher.publish(dispatched['decisions'])
            publisher.pending([*admission['pending_review'],*[d for d in dispatched['decisions'] if d['status']=='PENDING_REVIEW']])
        result.update(status='BOUNDED_ACCEPTANCE_EXECUTED',sources=outputs,retained_native_count=len(records),
            selection='first_retained_observation_per_pinned_window_in_provider_order_no_outcome_filter',
            stages=dispatched['stages'],publication=publication,scientific_admission=admission)
    except Exception as error:
        result.update(status='BLOCKED',reason=type(error).__name__+':'+str(error),sources=outputs)
    result['costs']=budget.snapshot(case_id);result['run_directory']=str(run)
    atomic(run/'acceptance_report.json',result)
    RunStore.event(run,'bounded_acceptance','COMPLETED' if result['status']=='BOUNDED_ACCEPTANCE_EXECUTED' else 'BLOCKED',
        reason=result.get('reason') or result['status'],outputs=[run/'acceptance_report.json'])
    return result
