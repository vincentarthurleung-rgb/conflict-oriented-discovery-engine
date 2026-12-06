"""Unified control plane with existing case_factory, acquisition and scientific adapters."""
from pathlib import Path
import json, shutil
from .storage import RunStore, atomic, digest, file_hash, lock
from .budget import load_budget, PlannerClient
from code_engine.orchestration.pilot_budget import BudgetStop

AUTHORITY = {"scope": "DEVELOPMENT_RESEARCH_RUN", "assessment_kind": "DEVELOPMENT_ASSESSMENT",
             "scientific_authorization": False, "human_gold": False, "trusted_grounding": False}

def dependencies():
    import importlib.metadata
    result = {}
    for n in ("SQLAlchemy", "alembic", "Flask", "pydantic"):
        try: result[n] = importlib.metadata.version(n)
        except importlib.metadata.PackageNotFoundError: result[n] = None
    return result

def get_transport(recording, *, offline, authorized=False):
    if recording:
        if not offline: raise ValueError("recording_requires_offline")
        from .transports import RecordedTransport
        return RecordedTransport(recording)
    if offline: return None
    from code_engine.orchestration.pilot_backend import PilotProviderTransport
    return PilotProviderTransport(execute_authorized=authorized)

class ResearchRunner:
    def __init__(self, root, case_id):
        self.store = RunStore(root, case_id)

    def request(self, path):
        self.store.resolve(path.name)
        return json.loads((path / "request.json").read_text())

    def plan(self, path, *, client=None):
        if RunStore.checkpoint(path, "planning"): return json.loads((path / "plan_result.json").read_text())
        from code_engine.case_factory import generate_case_package
        req = self.request(path)
        # case_factory owns the scientific plan and all of its existing gates.
        try:
            result = generate_case_package(case_id=req["case_id"], query=req["query"],
                repository_root=Path(__file__).resolve().parents[3], output_root=path / "plan",
                api=client is not None, network=False, llm_client=client,
                preserve_primary_scope=req['controls'].get('coverage_mode')=='exhaustive')
            atomic(path / "plan_result.json", result)
            output = path / "plan" / req["case_id"]
            atomic(path / "plan_bindings.json", {p.name: file_hash(p) for p in output.iterdir() if p.is_file()})
            ok = result.get("full_run_recommended") is True
            RunStore.event(path, "planning", "COMPLETED" if ok else "BLOCKED",
                reason=result["status"], inputs={"query_sha256": digest(req["query"])},
                outputs=[path / "plan_result.json", path / "plan_bindings.json", *[p for p in output.iterdir() if p.is_file()]])
            return result
        except Exception as e:
            RunStore.event(path, "planning", "BLOCKED", reason=type(e).__name__ + ":" + str(e))
            return {"status": "BLOCKED", "error": str(e), "full_run_recommended": False}

    def readiness(self, path):
        req = self.request(path); c = req["controls"]
        blockers = []
        if any(v is None for v in dependencies().values()): blockers.append("RUNTIME_DEPENDENCY_MISSING")
        if not c.get("execution_config"): blockers.append("AUTHORIZATION_REQUIRED")
        if not c.get("api") or c.get("no_api"): blockers.append("MODEL_EXECUTION_DISABLED")
        if not c.get("network") or c.get("no_network"): blockers.append("NETWORK_DISABLED")
        if c.get("offline"): blockers.append("OFFLINE_ONLY")
        if c.get("execution_config"):
            try:
                from .status_projection import inspect_execution_config
                checked=inspect_execution_config(c['execution_config'],case_id=req['case_id'],cli_cap=c['model_budget_usd'],offline=c['offline'])
                blockers.extend(checked['blockers'])
            except Exception as error:
                blockers.append("EXECUTION_CONFIG_INVALID:" + type(error).__name__ + ":" + str(error))
        # No socket probe and no credential values, just process configuration.
        import os
        if not os.environ.get("DEEPSEEK_API_KEY"): blockers.append("DEEPSEEK_CREDENTIAL_MISSING")
        if not RunStore.checkpoint(path, "planning"): blockers.append("FROZEN_PLAN_NOT_READY")
        for rel in ("runs/20261012_code_pilot_bound_builder_v4_request_freeze_offline/builder_request_manifest.json",
                    "runs/20261012_code_pilot_bound_quality_v2_request_freeze_offline/quality_request_manifest.json"):
            if not (Path(__file__).resolve().parents[3] / rel).is_file(): blockers.append("FROZEN_MODEL_CONTRACT_MISSING")
        try:
            from code_engine.acquisition.prospective_transport import client_identity
            client_identity()
        except Exception:
            blockers.append("FROZEN_ACQUISITION_TRANSPORT_RUNTIME_MISMATCH")
        # Read actual stage diagnostics when available. Readiness itself never
        # evaluates a pair or creates a scientific authorization.
        machine=c.get('execution_profile') in ('machine-reviewed-v1','machine-reviewed-v2')
        scientific = {"status":"NOT_EVALUATED", "native_review_verifier":c.get("execution_profile", "").replace("machine-reviewed", "machine-dual-review") if machine else "NOT_CONFIGURED"}
        package_path=path/'scientific_package.json'
        if package_path.is_file():
            package=json.loads(package_path.read_text())
            scientific["stages"]=package.get('run_manifest',{}).get('formal_dispatch_summary',{})
            if scientific["stages"]: scientific["status"]="DIAGNOSTICS_AVAILABLE"
        from .status_projection import project_status
        projection=project_status(self.store.case,path)
        capability_status='READY_FOR_AUTHORIZED_ATTEMPT' if not blockers else 'BLOCKED'
        blockers=list(dict.fromkeys([*blockers,*projection['readiness']['blockers']]))
        active_results=projection['scientific']['publication'].get('active_formal_conflicts',0) if machine and not c['offline'] else 0
        return {"status": 'EXECUTION_ACTIVE' if projection['activity']['state']=='active' else "READY_FOR_AUTHORIZED_ATTEMPT" if not blockers else "BLOCKED",
                'capability_status':capability_status,'resume_status':projection['readiness']['resume'],
                "blockers": blockers, "dependencies": dependencies(), "network_probes": 0, "model_sends": 0,
                'runtime':projection,
                "formal_L3_L4": scientific,
                "production_activation": active_results>0,'recorded_active_formal_conflicts':active_results}

    def execute(self, path, *, planning_only=False):
        req = self.request(path); controls = req["controls"]
        from .status_projection import execution_owner
        from contextlib import ExitStack
        with lock(self.store.case / ".execution.lock", blocking=False), ExitStack() as lifecycle:
            if (path / "sealed.json").exists(): return self.report(path)
            lifecycle.enter_context(execution_owner(self.store.case,path))
            if (path / "cancel.request.json").exists():
                RunStore.event(path, "control", "CANCELLED", reason="safe_boundary_stop")
                return self.seal(path)
            recording = controls.get("offline_recording")
            if controls.get("dry_run"):
                self.plan(path)
                RunStore.event(path, "execution", "NOT_EXECUTED", reason="dry_run_no_research")
                return self.seal(path)
            if controls.get("no_api") or controls.get("no_network") or (controls.get("offline") and not recording):
                self.plan(path)
                RunStore.event(path, "execution", "BLOCKED", reason="external_execution_disabled_no_recording")
                return self.seal(path)
            if not controls.get("offline") and (not controls.get("api") or not controls.get("network")):
                RunStore.event(path, "authorization", "AUTHORIZATION_REQUIRED", reason="explicit_api_and_network_flags_required")
                return self.seal(path)
            try:
                budget = load_budget(controls.get("execution_config"),
                    self.store.case / ("costs-offline.sqlite" if controls["offline"] else "costs.sqlite"),
                    case_id=req["case_id"], cli_cap=controls["model_budget_usd"], offline=controls["offline"])
            except (BudgetStop, OSError, ValueError, KeyError) as error:
                RunStore.event(path, "authorization", "AUTHORIZATION_REQUIRED", reason=str(error))
                return self.seal(path)
            try:
                from .scientific_binding import validate_task_binding
                validate_task_binding(self.store.case,budget.config,controls,req['query'])
            except (OSError,ValueError,KeyError,TypeError) as error:
                RunStore.event(path,'authorization','BLOCKED',reason=str(error))
                return self.seal(path,budget=budget)
            from .execution_accounting import pin_start
            pin_start(path,budget.snapshot(req['case_id'])['requests'])
            try:
                from code_engine.acquisition.prospective_transport import client_identity
                client_identity()
            except Exception as error:
                RunStore.event(path, "runtime", "BLOCKED", reason="FROZEN_ACQUISITION_TRANSPORT_RUNTIME_MISMATCH:" + str(error))
                return self.seal(path, budget=budget)
            cont = lambda: not (path / "cancel.request.json").exists()
            try:
                transport = get_transport(recording, offline=controls["offline"], authorized=True)
                if controls.get('execution_profile') in ('machine-reviewed-v1','machine-reviewed-v2'):
                    from .machine_policy import validate_policy
                    validate_policy(budget.config)
                    from .scientific_binding import resolve_policy
                    resolve_policy(self.store.case,budget.config,controls)
                if controls.get('coverage_mode')=='exhaustive' and not controls['offline']:
                    from .provider_preflight import check
                    check(budget.config,path)
                    RunStore.event(path,'provider_preflight','COMPLETED',reason='Unpaid current model, credential and price checks before any paid reservation',outputs=[path/'provider_preflight.json'])
                result = self.plan(path, client=PlannerClient(budget, transport, self.store.case / "planner_requests", cont))
                # A swallowed planner error/unknown send cannot turn into acquisition.
                snapshot = budget.snapshot(req["case_id"])
                if snapshot.get('blocking_unknown_nusd',snapshot["unknown_nusd"]) or snapshot["blocked_reason"]: raise BudgetStop("UNKNOWN_SPEND_REQUIRES_RECONCILIATION")
                if planning_only or not result.get("full_run_recommended"):
                    return self.seal(path, budget=budget)
                if not cont():
                    RunStore.event(path, "control", "CANCELLED", reason="cancelled_after_planning")
                    return self.seal(path, budget=budget)
                from code_engine.search.search_plan_replay import load_frozen_search_plan
                package_root = path / "plan" / req["case_id"]
                plan, _ = load_frozen_search_plan(package_root / "search_plan.frozen.json", fail_if_drift=True)
                queries = [q.model_dump(mode="json") for q in plan.pubmed_queries if q.allowed_for_l1_acquisition and q.passed_query_guard]
                if not queries: raise ValueError("no_eligible_frozen_search_queries")
                semantic = json.loads((package_root / "semantic_intake.json").read_text())
                semantic_intent = semantic.get("research_intent", {})
                frozen = {"retrieval_terms": {"primary": semantic_intent.get("primary_entities", []),
                    "secondary": semantic_intent.get("outcome_entities", []) + semantic_intent.get("context_terms", [])},
                    "case_id": req["case_id"], "question": req["query"],
                    "scope": {"review_scope": "DEVELOPMENT_RESEARCH_RUN"}, "paper_count_limit": None,
                    "queries": queries, "inclusion_criteria": ["Frozen direction-neutral query candidate; source-bound applicability remains required"],
                    "exclusion_criteria": ["Existing correction, OA/license, source identity and body integrity gates"]}
                if controls.get("coverage_mode")=="exhaustive":
                    frozen["metadata_contract"]="pubmed_primary_identifiers_v2"
                    frozen['coverage_plan_contract']=result.get('coverage_plan_contract')
                atomic(path / "acquisition_plan.json", frozen)
                from .adapters import make_catalog, execute_modern, frozen_scientific_inputs
                frozen_inputs = frozen_scientific_inputs(path, req)
                RunStore.event(path, "scientific_intake_binding", "COMPLETED",
                    reason="Verified frozen semantic schema conversion; no new model request or scientific admission",
                    inputs={"source_semantic_sha256": file_hash(package_root / "semantic_intake.json")},
                    outputs=[path / "scientific_intake.json", path / "scientific_intake_binding.json"])
                catalog, registry, ledger = make_catalog(self.store.case, path, req, frozen, controls,
                    offline=controls["offline"], metadata_client=transport if controls["offline"] else None,
                    source_transport=transport if controls["offline"] else None)
                RunStore.event(path, "modern_pipeline", "RUNNING", inputs={"plan_sha256": digest(frozen)})
                package = execute_modern(path, req, budget, catalog, registry, transport, frozen_inputs=frozen_inputs)
                RunStore.event(path,'modern_pipeline','COMPLETED' if package['terminal_state']=='EXHAUSTIVE_PROCESSING_COMPLETED' else 'PARTIAL_WITH_BLOCKERS',reason=package['terminal_state'])
                atomic(path / "scientific_package.json", package)
                for stage in package["run_manifest"]["stages"]:
                    RunStore.event(path, stage["stage"],
                        {"executed": "COMPLETED", "failed": "FAILED", "blocked": "BLOCKED", "skipped": "NOT_EXECUTED"}[stage["status"]],
                        reason=stage["reason"], inputs={"scientific_stage_sha256": stage["stage_sha256"]})
                formal = package['run_manifest'].get('formal_dispatch_summary', {})
                for level in ('L2_5', 'L3', 'L4'):
                    outcome = formal.get(level)
                    if outcome is None:
                        outcome = {'diagnosis':'NOT_EVALUABLE', 'blockers':['UPSTREAM_TERMINAL_NO_FORMAL_INPUTS'], 'stage_status':'skipped'}
                    status = {'executed':'COMPLETED','failed':'FAILED','blocked':'BLOCKED','skipped':'NOT_EXECUTED'}[outcome['stage_status']]
                    RunStore.event(path, 'eligible_'+level, status, reason=outcome['diagnosis'], inputs=outcome)
                all_executed = bool(formal) and all(formal.get(k,{}).get('diagnosis')=='ELIGIBLE_AND_EXECUTED' for k in ('L2_5','L3','L4'))
                if controls.get('execution_profile') in ('machine-reviewed-v1','machine-reviewed-v2'):
                    all_executed=package['terminal_state'] in ('MACHINE_FORMAL_CONFLICT_PUBLISHED','MACHINE_REVIEWED_NO_FORMAL_CONFLICT')
                if controls.get('coverage_mode')=='exhaustive':
                    all_executed=package['terminal_state']=='EXHAUSTIVE_PROCESSING_COMPLETED'
                RunStore.event(path, "execution", "CANCELLED" if not cont() else "COMPLETED" if all_executed else "PARTIAL_WITH_BLOCKERS",
                               reason=package["terminal_state"] + ":" + package["reason"], outputs=[path / "scientific_package.json"])
                return self.seal(path, budget=budget, downloads=ledger.snapshot())
            except Exception as error:
                import traceback
                atomic(path / "failure.json", {"error": str(error), "traceback": traceback.format_exc()})
                state=json.loads((path/'state.json').read_text())
                if state.get('stages',{}).get('modern_pipeline',{}).get('status')=='RUNNING':
                    RunStore.event(path,'modern_pipeline','BLOCKED',reason=type(error).__name__+':'+str(error))
                RunStore.event(path, "execution", "CANCELLED" if not cont() else "BLOCKED", reason=type(error).__name__ + ":" + str(error))
                return self.seal(path, budget=budget)

    def report(self, path):
        req=self.request(path)
        if req['controls'].get('source_manifest_sha256'):
            artifact=path/'acceptance_report.json'
            stage=json.loads((path/'state.json').read_text())['stages'].get('bounded_acceptance',{})
            if stage.get('outputs',{}).get('acceptance_report.json')!=file_hash(artifact):
                raise ValueError('bounded_acceptance_report_hash_drift')
            return json.loads(artifact.read_text())
        if (path / "report.json").is_file():
            if (path / "sealed.json").is_file():
                seal = json.loads((path / "sealed.json").read_text())
                if file_hash(path / "report.json") != seal["report_sha256"] or file_hash(path / "state.json") != seal["state_sha256"]:
                    raise ValueError("sealed_report_or_state_hash_drift")
                recorded=json.loads((path/'report.json').read_text())
                for pin in recorded.get('question_answer_artifacts',[]):
                    artifact=Path(pin['path']).resolve()
                    if artifact.parent!=path.resolve() or artifact.name not in ('question_evidence_answer.json','question_evidence_answer.md') or file_hash(artifact)!=pin['sha256']:
                        raise ValueError('sealed_question_answer_artifact_drift')
            return json.loads((path / "report.json").read_text())
        return self.build_report(path)

    def build_report(self, path, budget=None, downloads=None):
        req = self.request(path); state = json.loads((path / "state.json").read_text())
        artifacts = []
        is_exhaustive=req["controls"].get("coverage_mode")=="exhaustive"
        for p in sorted(path.rglob("*")):
            if p.is_file() and p.suffix in (".json", ".jsonl", ".txt", ".md") and p.name not in ("report.json", "report.md", "sealed.json", "execution_owner.json"):
                artifacts.append({"path": str(p.relative_to(path)), "sha256": file_hash(p),
                                  **({"utf8": p.read_bytes().decode("utf-8")} if not is_exhaustive or p.stat().st_size<=262144 else {"size_bytes":p.stat().st_size,"content_external":True})})
        from .reporting import evidence_inventory
        inventory = evidence_inventory([a for a in artifacts if "utf8" in a])
        machine=req['controls'].get('execution_profile') in ('machine-reviewed-v1','machine-reviewed-v2')
        package=json.loads((path/'scientific_package.json').read_text()) if (path/'scientific_package.json').exists() else {}
        publication=package.get('run_manifest',{}).get('machine_publication_summary')
        answer=None
        if req['controls'].get('execution_profile')=='machine-reviewed-v2':
            from .question_answer import answer_for_run
            answer=answer_for_run(self.store.case,path,req,package)
        machine_authority={'scope':'MACHINE_REVIEWED_RESEARCH_RUN','assessment_kind':'SYSTEM_A_DUAL_MACHINE_REVIEW',
            'scientific_authorization':bool(publication and not publication['fixture_namespace'] and publication['formal_conflicts']),
            'human_gold':False,'trusted_grounding':False,'system_b_decision_inputs':False} if machine else AUTHORITY
        readiness=self.readiness(path)
        from .execution_accounting import for_run
        accounting=for_run(path,budget.snapshot(req['case_id'])['requests']) if budget else None
        return {**machine_authority, "schema_version": "machine_research_report_v1" if machine else "development_research_report_v1",
                "case_id": req["case_id"], "run_id": req["run_id"], "question": req["query"],
                "status": state["status"], "stages": state["stages"], "controls": req["controls"],
                "execution_mode": "OFFLINE_TRANSPORT_REPLAY" if req["controls"].get("offline_recording") else
                                  "OFFLINE_NOT_EXECUTED" if req["controls"]["offline"] else "GUARDED_LIVE_ATTEMPT",
                "downloads": downloads, "costs": budget.snapshot(req["case_id"]) if budget else None,
                'execution_accounting':accounting,
                "evidence_inventory": inventory, "artifacts": artifacts,
                'machine_publication':publication,
                **({'question_evidence_answer':answer} if answer is not None else {}),
                **({'admission_layers':{'experimental_facts':len((publication or package.get('run_manifest',{}).get('experimental_fact_publication_summary') or {}).get('experimental_facts',[])),
                    'strict_causal_records':package.get('run_manifest',{}).get('machine_admission_summary',{}).get('strict_causal_records',package.get('run_manifest',{}).get('counts',{}).get('strict_causal_records',0)),
                    'formal_conflicts':len((publication or {}).get('formal_conflicts',[]))},'schema_version':'machine_research_report_v2'} if req['controls'].get('execution_profile')=='machine-reviewed-v2' else {}),
                'exhaustive':package.get("run_manifest") if is_exhaustive else None,
                'partial_progress':readiness['runtime']['queue'].get('partial_progress') if is_exhaustive else None,
                "conclusion": (answer['summary_zh'] if answer is not None else 'System A machine-review policy outcomes; inspect decisions, evidence and caveats. Human Gold is not granted.' if machine else "No formal scientific conclusion is authorized. Inspect evidence and recorded blockers."),
                "readiness": readiness, "atlas_activation": False}

    def seal(self, path, budget=None, downloads=None):
        report = self.build_report(path, budget, downloads)
        if report.get('question_evidence_answer') is not None:
            from .question_answer import render_answer
            atomic(path/'question_evidence_answer.json',report['question_evidence_answer'])
            (path/'question_evidence_answer.md').write_text(render_answer(report['question_evidence_answer']),encoding='utf-8')
            report['question_answer_artifacts']=[{'path':str(path/name),'sha256':file_hash(path/name)}
                for name in ('question_evidence_answer.json','question_evidence_answer.md')]
        atomic(path / "report.json", report)
        (path / "report.md").write_text("# C.O.D.E. Development Research Run\n\n" + req_text(report), encoding="utf-8")
        atomic(path / "sealed.json", {"report_sha256": file_hash(path / "report.json"),
                                    "state_sha256": file_hash(path / "state.json"),
                                    "scientific_authorization": report['scientific_authorization']})
        return report

    def resume(self, old):
        req = self.request(old)
        if req['controls'].get('source_manifest_sha256'):
            raise ValueError('bounded_acceptance_resume_requires_accept-machine_with_the_same_pinned_manifest; no_general_research_redispatch')
        # Keep the original sealed run immutable; continuation is a new version.
        new = self.store.create(req["query"], req["controls"])
        reuse_plan=RunStore.checkpoint(old, "planning")
        if reuse_plan and req['controls'].get('coverage_mode')=='exhaustive':
            previous=json.loads((old/'plan_result.json').read_text())
            reuse_plan=previous.get('coverage_plan_contract')=='primary-scope-v2'
        if reuse_plan:
            shutil.copytree(old / "plan", new / "plan")
            for n in ("plan_result.json", "plan_bindings.json"):
                shutil.copyfile(old / n, new / n)
            RunStore.event(new, "planning", "COMPLETED", reason="verified_parent_checkpoint",
                inputs={"parent_run": old.name}, outputs=[new / "plan_result.json", new / "plan_bindings.json",
                *[p for p in (new / "plan" / req["case_id"]).iterdir() if p.is_file()]])
        atomic(new / "continuation.json", {"parent_run": old.name})
        return new, self.execute(new)

def req_text(report):
    from .reporting import render_evidence
    from .question_answer import render_answer
    return ("- Case: " + report["case_id"] + "\n- Run: " + report["run_id"] +
            "\n- Status: " + report["status"] + "\n- Scope: " + report.get('scope','DEVELOPMENT_RESEARCH_RUN') + "\n\n" +
            report["question"] + "\n\n" + report["conclusion"] + "\n\n" +
            "\n".join("- " + k + ": " + v["status"] + " — " + v["reason"] for k, v in report["stages"].items()) + "\n" +
            render_evidence(report["evidence_inventory"]) +
            ("\n"+render_answer(report['question_evidence_answer']) if report.get('question_evidence_answer') else '') +
            ("\n## Partial progress diagnostics\n\n" +
             json.dumps(report['partial_progress'],ensure_ascii=False,indent=2) + "\n"
             if report.get('partial_progress') else ""))
