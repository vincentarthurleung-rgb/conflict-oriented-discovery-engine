"""Owner-facing, single-case development research CLI. No implicit paid authorization."""
from __future__ import annotations
import argparse, json, os, shutil, sys
from pathlib import Path
from code_engine.research.storage import RunStore, atomic, digest, file_hash, lock
from code_engine.research.runner import ResearchRunner

CASE01 = "CASE01_QUERCETIN_HEPG2_VIABILITY"
QUERY01 = "研究槲皮素对 HepG2 细胞活力的影响。自主检索相关论文，提取实验条件、处理剂量、时间、测量方法、对照及结果，比较跨论文科学证据，分析潜在条件差异，生成带有来源约束的研究报告，交付 System B 供我审核。"

def build_parser():
    p = argparse.ArgumentParser(description="Single-case Research Run; development scope, no automatic paid authorization or scientific admission.")
    sub = p.add_subparsers(dest="command", required=True)
    for name in ("plan", "run"):
        s = sub.add_parser(name, help="Create a versioned run and " + ("freeze a plan" if name == "plan" else "execute guarded existing stages"))
        s.add_argument("--query", required=True); s.add_argument("--case-id", required=True)
        s.add_argument("--root", type=Path, default=Path("research_runs"))
        s.add_argument("--coverage-mode", choices=("exhaustive", "bounded"), help="Default exhaustive; explicit legacy capacity flags select bounded compatibility")
        s.add_argument("--batch-size", type=int, default=20, help="Resource batch size; never a selection quota")
        s.add_argument("--max-downloads", type=int, help="Bounded mode only: historical case cap 1..499")
        s.add_argument("--max-deep-papers", type=int, help="Bounded mode only: per-run paper capacity")
        s.add_argument("--max-pairs", type=int, help="Bounded mode only: comparison capacity")
        s.add_argument("--model-budget-usd", default="0", help="Requested cap, NOT permission to spend")
        s.add_argument("--source-cache-root", type=Path, help="Reuse verified physical sources after autonomous identity selection")
        s.add_argument("--reference-inventory", type=Path, help="Read-only coverage comparison; never seeds retrieval")
        s.add_argument("--execution-config", type=Path, help="Case-bound model/pricing/authorization configuration")
        s.add_argument('--execution-profile',choices=('development','machine-reviewed-v1','machine-reviewed-v2'))
        s.add_argument('--research-goal',choices=('question-answer-first-v1','full-scientific-chain'),
            help='V2 defaults to evidence-answer delivery before full L4; the complete paper queue is retained')
        s.add_argument('--validation-mode', choices=('first-five-v1','two-cohort-v1'),
            help='Explicit V2 development five plus next five before expansion; historical defaults unchanged')
        s.add_argument('--validation-reference-run', help='Sealed development run whose original five must match; never seeds retrieval')
        s.add_argument('--extraction-scope-contract', choices=('literal-experiment-scope-v1','literal-experiment-scope-v2'),
            help='Versioned source-scope instructions; historical resumes keep their frozen renderer')
        s.add_argument('--retained-revalidation', type=Path,
            help='Pinned existing records for source revalidation after autonomous acquisition; no extraction resend')
        s.add_argument('--review-field-contract', choices=('candidate-field-audit-v1','candidate-field-audit-v2'),
            help='Explicit versioned field-by-field machine review; preserves historical review contracts')
        s.add_argument("--scientific-policy-binding",type=Path,help="Immutable case-bound scientific policy upgrade; no new spend permission")
        s.add_argument("--offline", action="store_true"); s.add_argument("--dry-run", action="store_true")
        s.add_argument("--api", action="store_true"); s.add_argument("--network", action="store_true")
        s.add_argument("--no-api", action="store_true"); s.add_argument("--no-network", action="store_true")
        s.add_argument("--offline-recording", type=Path, help="Replay external HTTP/model bytes only; requires --offline")
    for name in ("status", "logs", "resume", "cancel", "report", "review", "readiness"):
        s = sub.add_parser(name)
        s.add_argument("--root", type=Path, default=Path("research_runs")); s.add_argument("--case-id", required=True)
        s.add_argument("--run-id", help="Defaults to most recent run")
        if name == "logs": s.add_argument("--tail", type=int, default=50)
        if name == "report": s.add_argument("--output", type=Path)
        if name == "review":
            s.add_argument("--deliver", action="store_true", help="Import/assign only into an explicitly marked isolated Atlas DB; no activation")
            s.add_argument("--database-url"); s.add_argument("--owner-username")
            s.add_argument("--base-url", default="http://127.0.0.1:8765")
    for name in ('isolate-request','reconcile-request','recover-acquisition'):
        s=sub.add_parser(name,help='Controlled System A recovery; no scientific authority')
        s.add_argument('--root',type=Path,default=Path('research_runs'));s.add_argument('--case-id',required=True)
        s.add_argument('--run-id');s.add_argument('--request-id',required=name!='recover-acquisition')
        if name=='isolate-request':
            s.add_argument('--source-package',type=Path,required=True)
            s.add_argument('--owner-authorization-ref',required=True)
        if name=='reconcile-request':s.add_argument('--apply',action='store_true',help='Default read-only; apply only verified original transport evidence')
        if name=='recover-acquisition':
            s.add_argument('--phase',choices=('metadata','sources','all'),default='all')
            s.add_argument('--apply',action='store_true');s.add_argument('--network',action='store_true')
    s=sub.add_parser('bind-scientific-policy',help='Bind explicit layered scientific policy; preserves original budget and pending requests')
    s.add_argument('--root',type=Path,default=Path('research_runs'));s.add_argument('--case-id',required=True)
    s.add_argument('--execution-config',type=Path,required=True)
    s.add_argument('--owner-authorization-ref',required=True)
    s.add_argument('--identity-resources',type=Path)
    s=sub.add_parser('prepare-question-answer',help='Unpaid preparation; preserves the sealed run, queue and pending sends')
    s.add_argument('--root',type=Path,default=Path('research_runs'));s.add_argument('--case-id',required=True)
    s.add_argument('--run-id');s.add_argument('--output',type=Path,required=True);s.add_argument('--identity-resources',type=Path)
    s = sub.add_parser("init-review", help="Create a NEW isolated Atlas database, migrate only that DB, create Owner")
    s.add_argument("--database-path", type=Path, required=True); s.add_argument("--owner-username", required=True)
    s.add_argument("--display-name", default="Research Owner"); s.add_argument("--password-env")
    s = sub.add_parser("configure", help="Prepare a case-bound execution config from an explicit pricing proof; grants no spend permission")
    s.add_argument("--case-id", required=True); s.add_argument("--output", type=Path, required=True)
    s.add_argument("--pricing-proof", type=Path, required=True)
    s.add_argument("--model", choices=("deepseek-flash",), default="deepseek-flash")
    s.add_argument('--scientific-policy',choices=('machine-dual-review-v1','machine-dual-review-v2'))
    s.add_argument("--identity-resources",type=Path,help="Explicit immutable exact identity/endpoint resource")
    s.add_argument("--model-budget-usd", required=True); s.add_argument("--max-request-usd", required=True)
    s.add_argument("--max-dispatches", type=int, required=True)
    s.add_argument("--max-input-tokens", type=int, default=131072); s.add_argument("--max-output-tokens", type=int, default=32768)
    s.add_argument("--max-attempts", type=int, choices=(1,2), default=1)
    s.add_argument("--enable-source-linkage", action="store_true",
        help="Include separately budgeted existing source-grounded linkage proposals; requires eligible V3 lineage, grants no formal admission")
    s.add_argument("--enable-source-applicability-model", action="store_true",
        help="Explicitly include separately budgeted B3 observation applicability candidates; grants no scientific authority")
    s.add_argument("--enable-scientific-comparison-model", action="store_true",
        help="Explicitly include separately budgeted eight-axis B4 candidate assessments; not formal qualification")
    s.add_argument("--enable-joint-extraction-v2-candidate", action="store_true",
        help="Add a separately budgeted Observation + Context V2 candidate pass; default V3 and production activation remain unchanged")
    s = sub.add_parser("authorize", help="Explicitly approve a supplied single-case model/pricing config, separately from run flags")
    s.add_argument("--execution-config", type=Path, required=True)
    s.add_argument("--confirm-model-spend", action="store_true", required=True)
    for name in ('a-review-queue','a-submit-review','a-results'):
        s=sub.add_parser(name,help='System A controlled review/results; never reads System B decisions')
        s.add_argument('--root',type=Path,default=Path('research_runs'));s.add_argument('--case-id',required=True)
        s.add_argument('--offline',action='store_true')
        if name=='a-submit-review':
            s.add_argument('--review-file',type=Path,required=True);s.add_argument('--reviewer-id',required=True)
    s=sub.add_parser('accept-machine',help='Bounded real model acceptance on two pinned, previously acquired source windows')
    s.add_argument('--root',type=Path,default=Path('research_runs'));s.add_argument('--case-id',required=True)
    s.add_argument('--execution-config',type=Path,required=True);s.add_argument('--source-manifest',type=Path,required=True)
    s.add_argument('--api',action='store_true',required=True);s.add_argument('--network',action='store_true',required=True)
    return p

def init_review(args):
    from code_engine.system_b.persistence.database import create_atlas_engine, session_factory, session_scope
    from code_engine.system_b.persistence.models import SystemSetting
    from code_engine.system_b.persistence.services.auth_service import create_owner
    from code_engine.system_b.persistence.services.research_review_service import SCOPE
    from code_engine.cli.atlas_db_init import main as init
    from code_engine.cli.atlas_user_admin import _password
    path = args.database_path.resolve()
    if path.exists(): raise ValueError("new_isolated_database_required")
    if path == Path("data/code_atlas.db").resolve(): raise ValueError("production_database_forbidden")
    secret = _password(args.password_env)
    path.parent.mkdir(parents=True, exist_ok=True)
    url = "sqlite:///" + str(path)
    previous = os.environ.get("ATLAS_DATABASE_URL")
    try: init(["--database-url", url])
    finally:
        if previous is None: os.environ.pop("ATLAS_DATABASE_URL", None)
        else: os.environ["ATLAS_DATABASE_URL"] = previous
    engine = create_atlas_engine(url)
    with session_scope(session_factory(engine)) as session:
        session.add(SystemSetting(key="research_review_scope", value=SCOPE))
        create_owner(session, username=args.owner_username, display_name=args.display_name, password=secret)
    engine.dispose()
    from code_engine.system_b.explorer.explorer_api import REQUIRED
    display = path.parent / "display"
    display.mkdir(exist_ok=True)
    for name in REQUIRED:
        target = display / name
        if target.exists(): raise ValueError("new_development_display_required")
        target.write_text("")
    atomic(display / "development_scope.json", {"scope": SCOPE, "scientific_projection": False})
    atomic(path.parent / "DEVELOPMENT_RESEARCH_RUN.marker.json", {"database_path": str(path), "scope": SCOPE})
    return {"display_root": str(display), "database_url": url, "scope": SCOPE, "production_migrations": False}

def main(argv=None):
    args = build_parser().parse_args(argv)
    try:
        if args.command == "init-review":
            result = init_review(args)
        elif args.command=='prepare-question-answer':
            from code_engine.research.answer_preparation import prepare
            runner=ResearchRunner(args.root,args.case_id);run=runner.store.resolve(args.run_id)
            pin=({'path':str(args.identity_resources.resolve()),'sha256':file_hash(args.identity_resources)} if args.identity_resources else None)
            result=prepare(runner.store.case,run,args.output,identity_resources=pin)
        elif args.command=='accept-machine':
            from code_engine.research.machine_acceptance import run_acceptance
            accepted=run_acceptance(args.root,args.case_id,args.execution_config,args.source_manifest)
            result={k:accepted[k] for k in ('status','run_directory','costs')}
        elif args.command in ('a-review-queue','a-submit-review','a-results'):
            from code_engine.research.storage import ident
            case=args.root.resolve()/ident(args.case_id)
            if not (case/'case.json').exists():raise ValueError('existing_system_a_case_required')
            if args.command=='a-review-queue':
                from code_engine.research.machine_operator import queue_items
                result={'items':queue_items(case,fixture=args.offline),'system_b_inputs':False}
            elif args.command=='a-submit-review':
                from code_engine.research.machine_operator import submit
                result=submit(case,args.review_file,args.reviewer_id,fixture=args.offline)
            else:
                from code_engine.research.machine_operator import read_results
                result=read_results(case,fixture=args.offline)
        elif args.command in ('isolate-request','reconcile-request','recover-acquisition'):
            runner=ResearchRunner(args.root,args.case_id);path=runner.store.resolve(args.run_id)
            request=runner.request(path);c=request['controls'];case=runner.store.case
            if args.command=='recover-acquisition' and not args.apply:
                from code_engine.research.status_projection import project_status
                result={'mode':'READ_ONLY','runtime':project_status(case,path),'network_probes':0,'model_sends':0}
            elif args.command=='reconcile-request' and not args.apply:
                from types import SimpleNamespace
                from code_engine.orchestration.pilot_budget import ModelBudget
                from code_engine.research.reconciliation import reconcile_request
                cfg=json.loads(Path(c['execution_config']).read_text())
                budget=SimpleNamespace(path=case/('costs-offline.sqlite' if c['offline'] else 'costs.sqlite'),
                    case_id=args.case_id,fingerprint=ModelBudget.pricing_fingerprint(cfg),models=cfg['models'])
                result=reconcile_request(budget,args.request_id,evidence_root=case/'attempt_evidence',apply=False)
            else:
                from code_engine.research.budget import load_budget
                budget=load_budget(c.get('execution_config'),case/('costs-offline.sqlite' if c['offline'] else 'costs.sqlite'),
                    case_id=args.case_id,cli_cap=c['model_budget_usd'],offline=c['offline'])
                with lock(case/'.execution.lock',blocking=False):
                    if args.command=='isolate-request':
                        row=next(r for r in budget.snapshot(args.case_id)['requests'] if r['request_id']==args.request_id)
                        pending=case/'shared_model_cache'/('raw_v1_'+row['logical_id'].rsplit(':',1)[-1]+'.pending')
                        result=budget.isolation.issue(args.request_id,pending_path=pending,sealed_run=path,
                            source_package=args.source_package,owner_authorization_ref=args.owner_authorization_ref)
                    elif args.command=='reconcile-request':
                        from code_engine.research.reconciliation import reconcile_request
                        result=reconcile_request(budget,args.request_id,evidence_root=case/'attempt_evidence',apply=args.apply)
                    else:
                        if not args.network or c['offline'] or not c['network']:raise ValueError('authorized_live_acquisition_network_required')
                        from code_engine.research.adapters import make_catalog
                        from code_engine.research.acquisition_recovery import recover_metadata
                        from code_engine.research.acquisition_coordinator import recover_sources
                        frozen=json.loads((path/'acquisition_plan.json').read_text())
                        catalog,_,ledger=make_catalog(case,path,request,frozen,c,offline=False)
                        context=catalog.recovery_context;result={'model_sends':0,'phase':args.phase}
                        if args.phase in ('metadata','all'):
                            result['metadata']=recover_metadata(catalog.corpus,args.case_id,case/'acquisition_recovery'/'metadata')
                        if args.phase in ('sources','all'):
                            result['sources']=recover_sources(catalog.corpus,ledger,args.case_id,case,context['acquirer'])
        elif args.command == "configure":
            from code_engine.research.storage import ident
            from code_engine.orchestration.pilot_budget import money_nusd
            ident(args.case_id)
            if args.output.exists(): raise ValueError("immutable_execution_config_already_exists")
            proof_path = args.pricing_proof.resolve()
            price = json.loads(proof_path.read_text())["models"][args.model]
            for value in (args.model_budget_usd, args.max_request_usd, price["input_ceiling_usd_per_million"], price["output_ceiling_usd_per_million"]):
                if money_nusd(value) <= 0: raise ValueError("positive_verified_financial_controls_required")
            if min(args.max_dispatches,args.max_input_tokens,args.max_output_tokens) <= 0: raise ValueError("positive_dispatch_and_token_limits_required")
            model = {"provider": "DeepSeek", "model": args.model,
                "input_usd_per_million": str(price["input_ceiling_usd_per_million"]),
                "output_usd_per_million": str(price["output_ceiling_usd_per_million"]),
                "verification_basis": "Operator-supplied immutable pricing proof; not an independent price attestation",
                "pricing_proof_path": str(proof_path), "pricing_proof_sha256": file_hash(proof_path),
                "max_input_tokens": args.max_input_tokens, "max_output_tokens": args.max_output_tokens}
            target = args.output.resolve()
            stages = ["planner", "builder_v4", "quality_v2", "experimental_v3_core"]
            if args.enable_source_linkage:
                stages.append("source_grounded_linkage")
            if args.enable_source_applicability_model: stages.append("scientific_inclusion_model")
            if args.enable_scientific_comparison_model: stages.append("scientific_comparison_model")
            if args.enable_joint_extraction_v2_candidate: stages.append("joint_extraction_v2_candidate")
            if args.scientific_policy:stages.append('machine_scientific_review')
            cfg = {"kind": "owner_authorized_model_budget", "case_id": args.case_id,
                "total_cap_usd": args.model_budget_usd, "case_cap_usd": args.model_budget_usd,
                "max_request_usd": args.max_request_usd, "max_dispatches": args.max_dispatches, "max_attempts": args.max_attempts,
                "authorization_path": str(target.with_suffix(".approval.json")), "authorization_sha256": "NOT_APPROVED",
                "models": {s: dict(model) for s in stages}}
            if args.scientific_policy:
                from code_engine.research.machine_policy import policy_for
                from code_engine.research.storage import digest
                selected=policy_for(args.scientific_policy)
                cfg['scientific_policy']={'id':selected['id'],'sha256':digest(selected)}
                if args.identity_resources:
                    from code_engine.research.scientific_identity import validate_identity_resources
                    resource={'path':str(args.identity_resources.resolve()),'sha256':file_hash(args.identity_resources)}
                    validate_identity_resources(resource)
                    cfg['scientific_identity_resources']=resource
            atomic(target,cfg)
            result = {"status": "AUTHORIZATION_REQUIRED", "execution_config": str(target), "case_id": args.case_id}
        elif args.command == 'bind-scientific-policy':
            from code_engine.research.scientific_binding import issue_binding
            from code_engine.research.storage import ident
            ident(args.case_id)
            resource=({'path':str(args.identity_resources.resolve()),'sha256':file_hash(args.identity_resources)}
                if args.identity_resources else None)
            pin=issue_binding(args.root/args.case_id,args.execution_config,
                authorization_ref=args.owner_authorization_ref,identity_resources=resource)
            result={'status':'SCIENTIFIC_POLICY_BOUND_NO_SPEND_OR_RECOVERY_PERMISSION','scientific_policy_binding':pin}
        elif args.command == "authorize":
            from code_engine.orchestration.pilot_budget import ModelBudget
            cfg = json.loads(args.execution_config.read_text())
            if cfg.get("kind") != "owner_authorized_model_budget" or not cfg.get("case_id"):
                raise ValueError("single_case_live_budget_config_required")
            target = Path(cfg["authorization_path"])
            if target.exists(): raise ValueError("immutable_approval_already_exists")
            approval = {"scope": "single_case_research_model_spend", "case_id": cfg["case_id"], "approved": True,
                        "approved_budget_config_sha256": ModelBudget.pricing_fingerprint(cfg)}
            # Hash excludes authorization refs just as ModelBudget does.
            atomic(target, approval)
            cfg["authorization_sha256"] = file_hash(target)
            atomic(args.execution_config, cfg)
            result = {"status": "APPROVAL_RECORDED", "case_id": cfg["case_id"], "approval_sha256": cfg["authorization_sha256"]}
        else:
            runner = ResearchRunner(args.root, args.case_id)
            if args.command in ("plan", "run"):
                if args.offline_recording and not args.offline: raise ValueError("offline_recording_requires_offline")
                from code_engine.orchestration.pilot_budget import money_nusd
                money_nusd(args.model_budget_usd, cap=True)
                c = {k: getattr(args, k) for k in ("coverage_mode", "batch_size", "max_downloads", "max_deep_papers", "max_pairs", "model_budget_usd", "offline", "dry_run", "api", "network", "no_api", "no_network")}
                if c["coverage_mode"] is None:
                    c["coverage_mode"] = "bounded" if any(c[k] is not None for k in ("max_downloads","max_deep_papers","max_pairs")) else "exhaustive"
                if c["coverage_mode"] == "bounded":
                    for key, default in (("max_downloads",499),("max_deep_papers",20),("max_pairs",100)):
                        if c[key] is None: c[key] = default
                c["execution_config"] = str(args.execution_config.resolve()) if args.execution_config else None
                c["source_cache_root"] = str(args.source_cache_root.resolve()) if args.source_cache_root else None
                c["reference_inventory"] = str(args.reference_inventory.resolve()) if args.reference_inventory else None
                c["offline_recording"] = str(args.offline_recording.resolve()) if args.offline_recording else None
                c['scientific_policy_binding']=({'path':str(args.scientific_policy_binding.resolve()),'sha256':file_hash(args.scientific_policy_binding)} if args.scientific_policy_binding else None)
                c['execution_profile']=args.execution_profile or ('machine-reviewed-v1' if c['coverage_mode']=='exhaustive' else 'development')
                if args.research_goal is not None or c['execution_profile']=='machine-reviewed-v2':
                    c['research_goal']=args.research_goal or 'question-answer-first-v1'
                if args.validation_mode is not None:
                    if c['execution_profile']!='machine-reviewed-v2':
                        raise ValueError('two_cohort_validation_requires_machine_reviewed_v2')
                    c['validation_mode']=args.validation_mode
                if args.validation_reference_run:
                    if c.get('validation_mode')!='two-cohort-v1':raise ValueError('validation_reference_requires_two_cohort_mode')
                    c['validation_reference_run']=args.validation_reference_run
                if args.extraction_scope_contract is not None or c.get('validation_mode')=='two-cohort-v1':
                    if c.get('validation_mode')!='two-cohort-v1':raise ValueError('scoped_extraction_requires_two_cohort_mode')
                    c['extraction_scope_contract']=args.extraction_scope_contract or 'literal-experiment-scope-v2'
                if args.retained_revalidation:
                    if c.get('validation_mode')!='two-cohort-v1':raise ValueError('retained_revalidation_requires_two_cohort_mode')
                    from code_engine.research.retained_revalidation import load_revalidation
                    c['retained_revalidation']={'path':str(args.retained_revalidation.resolve()),'sha256':file_hash(args.retained_revalidation)}
                    load_revalidation(c['retained_revalidation'])
                if args.review_field_contract is not None:
                    if c.get('validation_mode')!='two-cohort-v1':raise ValueError('field_audit_requires_two_cohort_mode')
                    c['review_field_contract']=args.review_field_contract
                path = runner.store.create(args.query, c)
                if args.command == "plan":
                    if args.api or args.offline_recording:
                        result = runner.execute(path, planning_only=True)
                    else:
                        runner.plan(path)
                        result = runner.seal(path)
                else: result = runner.execute(path)
                result = {k: result[k] for k in ("case_id", "run_id", "status", "scope", "readiness")}
                result["run_directory"] = str(path)
            else:
                path = runner.store.resolve(args.run_id)
                if args.command == "status":
                    from code_engine.research.status_projection import project_status
                    result=project_status(runner.store.case,path)
                    result['status']=result['effective_status']
                    result['cancel_requested']=(path/'cancel.request.json').exists()
                elif args.command == "logs":
                    rows = (path / "events.jsonl").read_text().splitlines() if (path / "events.jsonl").exists() else []
                    result = {"run_id": path.name, "events": [json.loads(x) for x in rows[-max(0, args.tail):]] if args.tail else []}
                elif args.command == "cancel":
                    atomic(path / "cancel.request.json", {"reason": "OWNER_REQUESTED_SAFE_STOP", "in_flight_cancellation_guaranteed": False})
                    result = {"status": "CANCEL_REQUESTED", "run_id": path.name, "unknown_requests_will_not_be_redispatched": True}
                elif args.command == "resume":
                    path, report = runner.resume(path)
                    result = {"run_id": path.name, "status": report["status"], "run_directory": str(path)}
                elif args.command == "report":
                    from code_engine.research.status_projection import project_status
                    result = {**runner.report(path),'runtime_projection':project_status(runner.store.case,path)}
                    if args.output:
                        args.output.parent.mkdir(parents=True, exist_ok=True)
                        with args.output.open("x") as f: f.write(json.dumps(result, ensure_ascii=False, indent=2))
                elif args.command == "readiness":
                    result = runner.readiness(path)
                elif args.command == "review":
                    delivery_path = path / "review_delivery.json"
                    if args.deliver:
                        if not args.database_url or not args.owner_username: raise ValueError("explicit_isolated_database_and_owner_required")
                        from code_engine.system_b.persistence.database import create_atlas_engine, session_factory, session_scope
                        from code_engine.system_b.persistence.services.research_review_service import deliver
                        from urllib.parse import unquote
                        if not args.database_url.startswith("sqlite:///"): raise ValueError("isolated_sqlite_database_required")
                        dbpath = Path(args.database_url.removeprefix("sqlite:///")).resolve()
                        marker = dbpath.parent / "DEVELOPMENT_RESEARCH_RUN.marker.json"
                        if not marker.is_file() or json.loads(marker.read_text()).get("database_path") != str(dbpath):
                            raise PermissionError("isolated_database_marker_required_before_open")
                        engine = create_atlas_engine(args.database_url)
                        with session_scope(session_factory(engine)) as session:
                            result = deliver(session, runner.report(path), args.owner_username)
                        engine.dispose()
                        atomic(delivery_path, result)
                    elif delivery_path.exists(): result = json.loads(delivery_path.read_text())
                    else: result = {"status": "NOT_DELIVERED", "reason": "Use review --deliver with a marked isolated Atlas DB"}
                    if result.get("review_path"): result["url"] = args.base_url.rstrip("/") + result["review_path"]
        print(json.dumps(result, ensure_ascii=False, indent=2))
        if args.command in ("run", "resume"):
            return 3 if result.get("status") == "PARTIAL_WITH_BLOCKERS" else 2 if result.get("status") in ("BLOCKED", "AUTHORIZATION_REQUIRED", "CANCELLED") else 0
        return 0
    except (OSError, ValueError, KeyError, RuntimeError) as error:
        print(json.dumps({"status": "BLOCKED", "error": type(error).__name__ + ":" + str(error)}, ensure_ascii=False))
        return 2

if __name__ == "__main__":
    raise SystemExit(main())
