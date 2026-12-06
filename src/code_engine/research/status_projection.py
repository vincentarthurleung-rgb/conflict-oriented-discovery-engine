"""Read-only operational observations, separate from scientific permission.

Projection never constructs a budget, queue, publisher or authority through their
writing constructors. Old seals and journals are evidence, not repair targets.
"""
from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
import fcntl
import json
import os
import sqlite3
import uuid

from .storage import atomic, digest, file_hash

VERSION = "research_status_projection_v1"
UNKNOWN = frozenset(("DISPATCHED", "UNVERIFIABLE_SPEND"))
TERMINAL = frozenset(("COMPLETED", "PARTIAL_WITH_BLOCKERS", "BLOCKED", "FAILED", "CANCELLED", "NOT_EXECUTED"))


def _now():
    return datetime.now(timezone.utc).isoformat()


def _json(path):
    return json.loads(Path(path).read_text())


def _inside(path, root):
    path = Path(path).resolve()
    if not path.is_relative_to(root):
        raise ValueError("status_artifact_outside_case")
    return path


@contextmanager
def _ro(path):
    db = sqlite3.connect(Path(path).resolve().as_uri() + "?mode=ro", uri=True, timeout=1)
    db.row_factory = sqlite3.Row
    try:
        db.execute("PRAGMA query_only=ON")
        yield db
    finally:
        db.close()


def _process_identity(pid):
    """Linux process start time plus boot identity prevents PID reuse."""
    text = Path(f"/proc/{pid}/stat").read_text()
    # comm may contain spaces and parentheses; fields after its final ')'.
    fields = text[text.rindex(")") + 2:].split()
    if fields[0] in ("Z", "X", "x"):
        raise ValueError("execution_owner_process_not_live")
    return {"pid": int(pid), "start_ticks": fields[19],
            "boot_id": Path("/proc/sys/kernel/random/boot_id").read_text().strip()}


def _lock_observation(case):
    path = case / ".execution.lock"
    if not path.exists():
        return "absent"
    try:
        # Do not use the application lock helper: it creates paths and files.
        with path.open("rb") as stream:
            try:
                fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                return "held"
            fcntl.flock(stream, fcntl.LOCK_UN)
        return "free"
    except OSError:
        return "unverified"


@contextmanager
def execution_owner(case_root, run_path):
    """Register lifecycle ONLY inside the caller's existing exclusive case lock.

    No scientific permission is created. A status reader requires matching case
    and run records, process-start identity and a held lock to report activity.
    """
    case = Path(case_root).resolve(); run = _inside(run_path, case / "runs")
    request = _json(run / "request.json")
    if _lock_observation(case) != "held":
        raise ValueError("execution_owner_requires_existing_case_lock")
    owner = {"schema_version": "research_execution_owner_v1", "token": uuid.uuid4().hex,
             "case_id": request["case_id"], "run_id": request["run_id"],
             "request_sha256": digest(request), "process": _process_identity(os.getpid()),
             "started_at": _now(), "state": "ACTIVE"}
    local = run / "execution_owner.json"; current = case / ".execution_owner.json"
    atomic(local, owner); atomic(current, owner)
    try:
        yield owner
    finally:
        finished = {**owner, "state": "INACTIVE", "finished_at": _now()}
        atomic(local, finished)
        # A stale context must not close a later execution owner's record.
        try:
            if _json(current).get("token") == owner["token"]:
                atomic(current, finished)
        except (OSError, ValueError, TypeError):
            pass


def _activity(case, run, request, sealed):
    lock_state = _lock_observation(case)
    result = {"state": "unverified", "lock": lock_state, "owner_verified": False}
    if sealed:
        return {**result, "state": "inactive", "reason": "SEALED_RUN"}
    if lock_state in ("free", "absent"):
        return {**result, "state": "inactive", "reason": "NO_EXECUTION_LOCK_HELD"}
    try:
        owner = _json(run / "execution_owner.json")
        current = _json(case / ".execution_owner.json")
        valid = (owner == current and owner.get("state") == "ACTIVE"
                 and owner.get("schema_version") == "research_execution_owner_v1"
                 and owner.get("case_id") == request["case_id"] and owner.get("run_id") == request["run_id"]
                 and owner.get("request_sha256") == digest(request)
                 and owner.get("process") == _process_identity(owner["process"]["pid"]))
        if valid and lock_state == "held":
            return {**result, "state": "active", "owner_verified": True,
                    "owner_token": owner["token"], "reason": "LOCK_AND_BOUND_OWNER_VERIFIED"}
        if current.get("run_id") != request["run_id"]:
            return {**result, "state": "inactive", "reason": "LOCK_OWNED_BY_OTHER_RUN"}
    except (OSError, ValueError, TypeError, KeyError, IndexError):
        pass
    return {**result, "reason": "LOCK_OWNER_UNVERIFIED"}


def inspect_execution_config(config_path, *, case_id, cli_cap, offline):
    """Validate budget authorization/proofs without opening or creating a ledger."""
    from code_engine.orchestration.pilot_budget import ModelBudget, money_nusd
    errors = []; config = {}; fingerprint = None
    try:
        config = _json(config_path)
        fingerprint = ModelBudget.pricing_fingerprint(config)
        if config.get("case_id") != case_id:
            raise ValueError("budget_case_mismatch")
        if money_nusd(config["case_cap_usd"]) > money_nusd(cli_cap):
            raise ValueError("configured_budget_exceeds_requested_case_cap")
        if min(money_nusd(config["total_cap_usd"]), money_nusd(config["case_cap_usd"])) <= 0:
            raise ValueError("positive_budget_required")
        if money_nusd(config["max_request_usd"]) <= 0:
            raise ValueError("positive_request_cap_required")
        if type(config["max_dispatches"]) is not int or config["max_dispatches"] < 1:
            raise ValueError("max_dispatches_required")
        if type(config["max_attempts"]) is not int or not 1 <= config["max_attempts"] <= 2:
            raise ValueError("invalid_retry_limit")
        if offline:
            if config.get("kind") != "offline_billing_fixture":
                raise ValueError("offline_mode_requires_fixture_config")
        else:
            if config.get("kind") != "owner_authorized_model_budget":
                raise ValueError("fixture_cannot_authorize_live_API")
            auth = Path(config["authorization_path"])
            if file_hash(auth) != config["authorization_sha256"]:
                raise ValueError("authorization_hash_mismatch")
            approval = _json(auth)
            if (approval.get("case_id") != case_id or approval.get("approved") is not True
                    or approval.get("scope") != "single_case_research_model_spend"
                    or approval.get("approved_budget_config_sha256") != fingerprint):
                raise ValueError("owner_authorization_not_bound")
        if not config.get("models"):
            raise ValueError("missing_model_configuration")
        for model in config["models"].values():
            if not all(model.get(k) for k in ("provider", "model", "verification_basis")):
                raise ValueError("unverified_model_or_pricing")
            for field in ("max_input_tokens", "max_output_tokens"):
                if type(model[field]) is not int or model[field] <= 0:
                    raise ValueError("invalid_token_limits")
            for field, proof_field in (("input_usd_per_million", "input_ceiling_usd_per_million"),
                                       ("output_usd_per_million", "output_ceiling_usd_per_million")):
                value = Decimal(str(model[field]))
                if not value.is_finite() or value < 0 or (not offline and value == 0):
                    raise ValueError("unverified_price")
                if not offline:
                    proof = Path(model["pricing_proof_path"])
                    if file_hash(proof) != model["pricing_proof_sha256"]:
                        raise ValueError("pricing_proof_hash_mismatch")
                    if Decimal(str(_json(proof)["models"][model["model"]][proof_field])) != value:
                        raise ValueError("unverified_pricing_configuration")
    except Exception as error:
        errors.append("EXECUTION_CONFIG_INVALID:" + type(error).__name__ + ":" + str(error))
    return {"status": "VALID" if not errors else "INVALID", "blockers": errors,
            "config_sha256": fingerprint, "config": config, "model_sends": 0, "network_probes": 0}


def _budget(case, request):
    controls = request.get("controls", {}); offline = bool(controls.get("offline"))
    path = case / ("costs-offline.sqlite" if offline else "costs.sqlite")
    result = {"path": str(path), "status": "NOT_CREATED", "requests": [], "unknown_nusd": 0,
              "isolated_unknown_nusd": 0, "blocking_unknown_nusd": 0,
              "fixture_accounting_not_actual_API_spend": offline, "blockers": []}
    if not path.is_file():
        return result
    try:
        with _ro(path) as db:
            metadata = dict(db.execute("SELECT key,value FROM metadata"))
            rows = [dict(row) for row in db.execute("SELECT * FROM requests WHERE case_id=? ORDER BY request_id", (request["case_id"],))]
        unknown = sum(row["reserved"] for row in rows if row["state"] in UNKNOWN)
        result.update(status="OBSERVED", requests=rows, config_sha256=metadata.get("config_hash"),
                      settled_nusd=sum(row["charged"] or 0 for row in rows),
                      reserved_nusd=sum(row["reserved"] for row in rows if row["state"] in ("RESERVED", "REJECTED")),
                      accounted_nusd=sum(row["charged"] if row["charged"] is not None else row["reserved"] for row in rows),
                      unknown_nusd=unknown, blocking_unknown_nusd=unknown,
                      blocked_reason=metadata.get("blocked", ""),
                      dispatches=sum(row["state"] != "RESERVED" for row in rows))
        config = _json(controls["execution_config"])
        from code_engine.orchestration.pilot_budget import ModelBudget
        fingerprint = ModelBudget.pricing_fingerprint(config)
        if fingerprint != metadata.get("config_hash"):
            raise ValueError("status_budget_configuration_drift")
        from .reconciliation import IsolationRegistry
        facade = SimpleNamespace(path=path, case_id=request["case_id"], fingerprint=fingerprint)
        isolated = IsolationRegistry(case, facade).validated()
        isolated_ids = {record["request"]["request_id"] for record in isolated}
        isolated_nusd = sum(row["reserved"] for row in rows if row["state"] in UNKNOWN and row["request_id"] in isolated_ids)
        result.update(isolated_unknown_nusd=isolated_nusd, blocking_unknown_nusd=unknown-isolated_nusd,
                      quarantined_sources=[record["source_identity"] for record in isolated])
    except Exception as error:
        result.update(status="UNVERIFIED")
        result["blockers"].append(type(error).__name__ + ":" + str(error))
    return result


def _queue(case, run, activity):
    progress = run / "exhaustive_progress.json"
    if not progress.is_file():
        return {"status": "NOT_CREATED", "counts": {}}
    try:
        work = _inside(_json(progress)["work_directory"], case / "exhaustive")
        path = work / "queue.sqlite"
        if not path.is_file():
            raise ValueError("status_queue_missing")
        with _ro(path) as db:
            counts = {}
            for row in db.execute("SELECT kind,state,count(*) AS n FROM work GROUP BY kind,state"):
                counts.setdefault(row["kind"], {})[row["state"]] = row["n"]
        from .reporting import partial_work_inventory
        return {"status": "OBSERVED", "path": str(path), "counts": counts,
                "incomplete": any(n for states in counts.values() for state, n in states.items()
                                  if state not in ("DONE", "EXCLUDED")),
                "leases_are_activity_evidence": False,
                "lease_observation": {
                    "recorded_leases": {kind:states.get("LEASED",0) for kind,states in counts.items()},
                    "worker_activity": activity["state"],
                    "status": "STALE_OR_ABANDONED" if activity["state"]=="inactive" and any(
                        states.get("LEASED",0) for states in counts.values()) else "ASSIGNMENTS_ONLY_NOT_WORKER_PROOF",
                    "active_workers_inferred_from_leases": False},
                "partial_progress": partial_work_inventory(
                    case,work,case_id=case.name)}
    except (OSError, ValueError, KeyError, TypeError, sqlite3.Error) as error:
        return {"status": "UNVERIFIED", "counts": {}, "error": type(error).__name__ + ":" + str(error)}


def _publication(case, offline, controls=None):
    root = case / ("machine_results_offline" if offline else "machine_results")
    snapshot = root / "atlas_snapshot.json"
    result = {"status": "NOT_PUBLISHED", "active_formal_conflicts": 0,
              "snapshot_path": str(snapshot), "system_b_decision_inputs": False}
    if not snapshot.is_file():
        return result
    try:
        from .machine_authority import MachineAuthority, runtime_inputs
        from .machine_publication import PublicationStore
        from .machine_policy import policy_for
        data = _json(snapshot)
        selected=policy_for((controls or {}).get('execution_profile','machine-reviewed-v1'))
        if (data.get('policy_sha256')!=digest(selected) or
                selected['version']==1 and data.get('runtime_sha256')!=digest(runtime_inputs())):
            return {**result,'status':'HISTORICAL_RUNTIME_OR_POLICY',
                'recorded_formal_conflicts':len(data.get('formal_conflicts',[])),
                'recorded_experimental_facts':len(data.get('experimental_facts',[]))}
        options={'identity_resources':None,'policy_binding':None}
        if controls and controls.get('execution_config'):
            from .scientific_binding import resolve_policy
            options=resolve_policy(case,_json(controls['execution_config']),controls)
        authority_root = case / (".machine_authority_offline" if offline else ".machine_authority")
        # Reuse existing verification methods without their mutating constructors.
        authority = object.__new__(MachineAuthority)
        authority.root = authority_root; authority.fixture = offline
        authority.policy=selected;authority.policy_id=selected['id'];authority.policy_sha256=digest(selected)
        authority.identity_resources=options['identity_resources'];authority.policy_binding=options['policy_binding'];authority.bindings={}
        authority.review_field_contract=options.get('review_field_contract')
        authority.namespace = "offline_machine_review_test" if offline else "system_a_machine_review"
        if selected['version']==2:authority.namespace+='_v2'
        runtime=authority._runtime_inputs()
        if data.get("runtime_sha256") != digest(runtime) or data.get("policy_sha256") != authority.policy_sha256:
            return {**result, "status": "HISTORICAL_RUNTIME_OR_POLICY", "recorded_formal_conflicts": len(data.get("formal_conflicts", [])),
                    'recorded_experimental_facts':len(data.get('experimental_facts',[]))}
        authority.runtime_files = runtime; authority.runtime_sha256 = digest(runtime)
        authority._key = (authority_root / ".issuer_key").read_bytes()
        if data.get("namespace") != authority.namespace:
            raise ValueError("publication_namespace_mismatch")
        publisher = object.__new__(PublicationStore); publisher.authority = authority
        with _ro(root / "results.sqlite") as db:
            current = {row["identity"]: json.loads(row["payload"]) for row in db.execute("SELECT identity,payload FROM results WHERE active=1")}
        valid = [decision for decision in current.values() if publisher.valid(decision)]
        facts=[]
        if selected['version']==2:
            with _ro(root/'results.sqlite') as db:
                facts=[json.loads(row['payload']) for row in db.execute('SELECT payload FROM experimental_facts WHERE active=1')]
            facts=[fact for fact in facts if publisher.valid_fact(fact)]
        return {**result, 'active_experimental_facts':len(facts), "status": "CURRENT_VERIFIED", "active_decisions": len(valid),
                "invalidated_or_unverified_decisions": len(current)-len(valid),
                "active_formal_conflicts": sum(bool(d.get("formal_conflict_confirmed")) for d in valid),
                "fixture_namespace": offline}
    except (OSError, ValueError, KeyError, TypeError, sqlite3.Error) as error:
        return {**result, "status": "UNVERIFIED", "error": type(error).__name__ + ":" + str(error)}


def project_status(case_root, run_path):
    case = Path(case_root).resolve(); run = _inside(run_path, case / "runs")
    request = _json(run / "request.json"); state = _json(run / "state.json")
    bound = (request.get("case_id") == case.name and request.get("run_id") == run.name
             and state.get("request_sha256") == digest(request))
    report = {}; seal_status = "UNSEALED"; errors = []
    seal = run / "sealed.json"
    if seal.is_file():
        try:
            value = _json(seal)
            if value["report_sha256"] != file_hash(run / "report.json") or value["state_sha256"] != file_hash(run / "state.json"):
                raise ValueError("sealed_report_or_state_hash_drift")
            report = _json(run / "report.json")
            if report.get("case_id") != request["case_id"] or report.get("run_id") != request["run_id"]:
                raise ValueError("sealed_report_identity_drift")
            seal_status = "VALID"
        except (OSError, ValueError, KeyError, TypeError) as error:
            seal_status = "INVALID"; errors.append(str(error))
    if not bound:
        errors.append("run_request_binding_drift")
    activity = _activity(case, run, request, seal_status == "VALID")
    recorded = state.get("status", "UNKNOWN")
    effective = recorded
    if not bound or seal_status == "INVALID":
        effective = "UNVERIFIED"
    elif activity["state"] == "active":
        # A completed acquisition substage can leave the overall recorded
        # status partial while the verified owner is processing papers.
        effective = "RUNNING"
    elif activity["state"] == "inactive" and recorded == "RUNNING":
        effective = "INTERRUPTED"
    stages = {}
    for key, row in state.get("stages", {}).items():
        stages[key] = {"recorded_status": row.get("status"), "effective_status": row.get("status"), "reason": row.get("reason", "")}
        if row.get("status") == "RUNNING" and activity["state"] != "active":
            stages[key]["effective_status"] = "STOPPED_WITH_RUN" if seal_status == "VALID" else "INTERRUPTED" if activity["state"] == "inactive" else "UNVERIFIED"
    budget = _budget(case, request); queue = _queue(case, run, activity)
    from .execution_accounting import for_run
    try:
        accounting=for_run(run,budget['requests'])
    except (OSError,ValueError,KeyError,TypeError) as error:
        accounting={'status':'UNVERIFIED','error':str(error),'financial_authority':False}
        errors.append('execution_accounting_unverified')
    resume_blockers = list(errors) + list(budget["blockers"])
    if activity["state"] == "active": resume_blockers.append("EXECUTION_ALREADY_ACTIVE")
    if activity["state"] == "unverified": resume_blockers.append("EXECUTION_OWNER_UNVERIFIED")
    if budget["blocking_unknown_nusd"]: resume_blockers.append("UNKNOWN_SPEND_REQUIRES_RECONCILIATION")
    if budget.get("blocked_reason"): resume_blockers.append("LEDGER_BLOCKED:" + budget["blocked_reason"])
    if queue["status"] == "UNVERIFIED": resume_blockers.append("QUEUE_UNVERIFIED")
    config = inspect_execution_config(request.get("controls", {}).get("execution_config"),
        case_id=request["case_id"], cli_cap=request.get("controls", {}).get("model_budget_usd", "0"),
        offline=bool(request.get("controls", {}).get("offline")))
    resume_blockers += config["blockers"]
    if config['status']=='VALID' and request.get('controls',{}).get('execution_profile') in ('machine-reviewed-v1','machine-reviewed-v2'):
        try:
            from .scientific_binding import resolve_policy, validate_task_binding
            resolve_policy(case,config['config'],request['controls'])
            validate_task_binding(case,config['config'],request['controls'],request['query'])
        except (OSError,ValueError,KeyError,TypeError) as error:
            resume_blockers.append('SCIENTIFIC_POLICY_BINDING_INVALID:'+str(error))
    if config["status"] == "VALID" and budget.get("accounted_nusd") is not None:
        cap = min(Decimal(str(config["config"][key])) for key in ("case_cap_usd", "total_cap_usd")) * 10**9
        if budget["accounted_nusd"] >= cap: resume_blockers.append("BUDGET_EXHAUSTED")
        if len(budget["requests"]) >= config["config"]["max_dispatches"]: resume_blockers.append("MAX_DISPATCHES_REACHED")
    counts = (report.get("exhaustive") or {}).get("counts", {}) if seal_status == "VALID" else {}
    return {"schema_version": VERSION, "observed_at": _now(), "case_id": request["case_id"], "run_id": request["run_id"],
            "seal_integrity": seal_status, "request_binding_valid": bound,
            "recorded_status": recorded, "effective_status": effective, "activity": activity,
            "stages": stages, "budget": budget, "queue": queue,'execution_accounting':accounting,
            "scientific": {"recorded_counts": {key: counts.get(key) for key in ("experimental_records", "formal_admitted_records", "pending_review_records", "L4_decisions", "published_conflicts")},
                           "status": "SEALED_DIAGNOSTICS" if seal_status == "VALID" else "NOT_VERIFIED",
                           "count_states": {key:("RECORDED_SEALED_DIAGNOSTIC" if counts.get(key) is not None else "UNKNOWN_NOT_ZERO")
                               for key in ("experimental_records", "formal_admitted_records", "pending_review_records", "L4_decisions", "published_conflicts")},
                           "partial_progress": queue.get("partial_progress"),
                           "publication": _publication(case, bool(request.get("controls", {}).get("offline")),request.get("controls",{})),
                           "scientific_authorization_granted_by_projection": False},
            "readiness": {"configuration": {k:v for k,v in config.items() if k != "config"},
                          "resume": "BLOCKED" if resume_blockers else "OTHER_PAPERS_ONLY" if budget["isolated_unknown_nusd"] else "READY_FOR_AUTHORIZED_ATTEMPT",
                          "blockers": resume_blockers, "quarantined_sources": budget.get("quarantined_sources", [])},
            "artifacts": {"run": str(run), "state": str(run / "state.json"), "report": str(run / "report.json"), "seal": str(seal)},
            "network_probes": 0, "model_sends": 0, "mutations": 0}
