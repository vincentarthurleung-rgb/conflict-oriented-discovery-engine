"""Real CLI + case_factory + OA controller + pilot scientific modules + Atlas.
Only external metadata/HTTP/provider transports are mocked. No paid/network IO.
"""
import copy, json, socket
from pathlib import Path
import pytest
from code_engine.cli.research import main
from code_engine.research.storage import RunStore, DownloadLedger, atomic, digest, file_hash
from code_engine.research.budget import ResearchBudget
from code_engine.orchestration.pilot_budget import BudgetStop
from code_engine.system_b.annotation_schemas.registry import canonical_json

@pytest.fixture(autouse=True)
def deny_network(monkeypatch):
    def deny(*a, **kw): raise AssertionError("REAL_NETWORK_OR_PAID_MODEL_FORBIDDEN")
    for name in ("connect", "connect_ex"): monkeypatch.setattr(socket.socket, name, deny)
    for name in ("create_connection", "getaddrinfo"): monkeypatch.setattr(socket, name, deny)

def config(tmp_path, cid="CASE", cap="20"):
    model = {"provider": "DeepSeek", "model": "deepseek-flash",
        "input_usd_per_million": "0.30", "output_usd_per_million": "1.20",
        "verification_basis": "EXPLICIT OFFLINE BILLING FIXTURE, NOT LIVE PRICING",
        "max_input_tokens": 500000, "max_output_tokens": 32768}
    c = {"kind": "offline_billing_fixture", "case_id": cid, "total_cap_usd": cap, "case_cap_usd": cap,
         "max_attempts": 1, "max_dispatches": 1000, "max_request_usd": "2",
         "models": {s: copy.deepcopy(model) for s in ("planner", "builder_v4", "quality_v2", "experimental_v3_core")}}
    p = tmp_path / "budget.json"; atomic(p, c)
    return p, c

def controls(**kw):
    result = dict(max_downloads=499, max_deep_papers=20, max_pairs=30, model_budget_usd="20",
                offline=True, dry_run=False, api=False, network=False, no_api=False, no_network=False,
                execution_config=None, offline_recording=None)
    result.update(kw)
    return result

class ExternalTransport:
    fixture = True
    offline = True
    def __init__(self):
        from tests.test_prospective_acquisition_integration_offline import SyntheticTransport
        base = Path("runs/20261012_search_plan_v24_dev_alpha3_22f_first_controlled_live_pilot")
        self.meta = json.loads((base / "frozen_source.json").read_text())
        index = json.loads((base / "journal/evidence_index.json").read_text())
        oa = next(a for a in index["attempts"] if a["request_id"].endswith(":OA"))
        gate = json.loads(Path(oa["gates"]["artifact_path"]).read_text())
        raw_oa = Path(gate["raw_artifact"]["artifact_path"]).read_bytes()
        jats_path = json.loads((base / "journal/handoff.json").read_text())["sources"][0]["raw_artifact"]["artifact_path"]
        self.http = SyntheticTransport([raw_oa, Path(jats_path).read_bytes()])
        self.sends = []; self.metadata_calls = 0
    def open(self, *a, **kw): return self.http.open(*a, **kw)
    def search_page(self, query, *, cursor, page_size):
        return {"records": [{"pmid": self.meta["pmid"]}, {"pmid": self.meta["pmid"]}],
                "total": 2, "next_cursor": None}
    def metadata(self, record):
        self.metadata_calls += 1
        return {**self.meta, "title": "Androgen receptor controls skeletal muscle regeneration (authentic frozen-source engineering replay)", "publication_types": self.meta.get("publication_types", ["Journal Article"]), "correction_relationships": self.meta.get("correction_relationships", [])}
    def send(self, provider, body):
        self.sends.append(body)
        text = body["messages"][-1]["content"]
        if "Source token: " in text:
            token = text.split("\n", 1)[0].split(": ", 1)[1]; self.token = token
            raw_body = text.split("\nBody: ", 1)[1].split("\nOutput schema:", 1)[0]
            import re
            candidates = [s for s in re.split(r"(?<=[.!?])\s+", raw_body) if 40 < len(s) < 350 and raw_body.count(s) == 1]
            quote = next(s for s in candidates if not re.search(r"PMC\d+|10\.\d{4,9}/|\b\d{6,9}\b", raw_body[max(0,raw_body.index(s)-400):raw_body.index(s)+len(s)+400]))
            self.candidate = {"actor_or_intervention": "source intervention", "action": "source-reported exposure",
              "relation_direction": "INCREASES", "response_or_endpoint": "source-reported endpoint",
              "biological_unit": "source system (ENGINEERING FIXTURE)", "species": None, "intrinsic_conditioning": None,
              "intrinsic_therapy_context": None, "intrinsic_disease_or_genotype_context": None,
              "neutral_proposition": "EXPLICIT ENGINEERING RESPONSE FIXTURE NOT A SCIENTIFIC FINDING.",
              "construction_evidence_span": {"exact_text": quote}}
            value = {"source_record_token": token, "candidates": [self.candidate]}
        elif "judgments" in text and text.startswith("["):
            from scripts import search_plan_v24_alpha318b_post_builder_prechecks as prechecks
            packets = json.JSONDecoder().raw_decode(text)[0]
            qm = json.loads(Path("runs/20261012_code_pilot_bound_quality_v2_request_freeze_offline/quality_request_manifest.json").read_text())
            fields = qm["expected_response_schema"]["properties"]["judgments"]["items"]["properties"]["criteria"]["required"]
            value = {"schema_version": "PropositionQualityAdjudicationV2", "source_group_id": prechecks.quality.source_group_id(self.token),
              "judgments": [{"schema_version": "PropositionQualityAdjudicationV2", "candidate_id": p["candidate_id"],
              "criteria": {f: "PASS" for f in fields}, "evidence_support_reference": p["evidence"]["exact_evidence_span"][:200]} for p in packets]}
        elif len(body["messages"]) == 1 and body["messages"][0]["role"] == "system":
            from code_engine.schemas.fulltext_observation_draft import DRAFT_SCHEMA_VERSION
            value = {"schema_version": DRAFT_SCHEMA_VERSION, "experimental_observations": []}
        else:
            # Controlled external planner response. Schema verification, guards,
            # case_factory and frozen-plan hashing remain real.
            value = {"research_intent": {"research_goal": "Compare experimental effects", "primary_entities": ["androgen receptor"],
                      "secondary_entities": ["muscle regeneration"], "outcome_entities": ["muscle regeneration"],
                      "context_terms": ["skeletal muscle"], "confidence": .95},
                     "seed_triples": [{"triple_id": "planning_only", "subject": "androgen receptor", "relation": "affects",
                       "object": "muscle regeneration", "confidence": .95, "human_review_required": False}],
                     "search_concepts": ["androgen receptor", "muscle regeneration", "skeletal muscle"],
                     "recommended_search_queries": ["androgen receptor AND skeletal muscle AND regeneration"]}
        return {"model": body["model"], "usage": {"prompt_tokens": 100, "completion_tokens": 50},
                "choices": [{"finish_reason": "stop", "message": {"content": canonical_json(value)}}]}

def test_real_cli_scientific_adapters_and_source_gates(tmp_path, monkeypatch, capsys):
    import code_engine.research.runner as engine
    transport = ExternalTransport()
    monkeypatch.setattr(engine, "get_transport", lambda *a, **kw: transport)
    cfg, _ = config(tmp_path)
    root = tmp_path / "research"
    code = main(["run", "--root", str(root), "--case-id", "CASE",
        "--query", "androgen receptor affects skeletal muscle regeneration", "--offline",
        "--offline-recording", str(tmp_path / "external-replay.json"), "--execution-config", str(cfg),
        "--model-budget-usd", "20", "--max-downloads", "2", "--max-deep-papers", "1"])
    store = RunStore(root, "CASE"); run = store.resolve()
    report = json.loads((run / "report.json").read_text())
    assert (run / "plan/CASE/search_plan.frozen.json").is_file()
    assert report["stages"]["planning"]["status"] == "COMPLETED", report
    assert report["downloads"]["success_count"] == 1, report["stages"]
    assert transport.http.calls == 2
    assert transport.metadata_calls == 1
    sci = json.loads((run / "scientific_package.json").read_text())
    stages = {s["stage"]: s for s in sci["run_manifest"]["stages"]}
    assert stages["builder_v4"]["status"] == "executed", sci["reason"]
    assert stages["quality_v2"]["status"] == "executed", sci["reason"]
    assert stages["experimental_v3_core"]["status"] == "executed", sci["reason"]
    assert report["stages"]["eligible_L4"]["status"] == "NOT_EXECUTED"
    assert not report["scientific_authorization"] and report["execution_mode"] == "OFFLINE_TRANSPORT_REPLAY"
    assert sci["evidence_mode"] == "development_research_run"
    trace = json.loads(next(a["utf8"] for a in sci["artifacts"] if a["role"] == "semantic_intake_trace.json"))
    assert trace["state"] == "FROZEN_SCHEMA_VALIDATED_REUSE"
    assert trace["search_plan_status"] == "FROZEN_VALIDATED_REUSE"
    assert sci["run_manifest"]["question_domain_routing"]["semantic_mode"] == "llm_semantic"
    assert report["costs"]["fixture_accounting_not_actual_API_spend"]
    before = file_hash(run / "scientific_package.json"); sent = len(transport.sends)
    assert main(["resume", "--root", str(root), "--case-id", "CASE"]) == 3
    assert file_hash(run / "scientific_package.json") == before
    assert transport.http.calls == 2
    # Exact planner/provider response caches avoid re-dispatch, or explicitly
    # block if byte identity changes. They never silently reset the budget.
    assert len(transport.sends) == sent
    assert main(["status", "--root", str(root), "--case-id", "CASE"]) == 0
    # Deliver the actual CLI-produced report through the real isolated Atlas
    # path, rather than injecting a precomputed scientific package.
    monkeypatch.setenv("RESEARCH_INTEGRATION_PASSWORD", "Owner integration secret 123456!")
    db=tmp_path/"atlas"/"atlas.db"
    assert main(["init-review","--database-path",str(db),"--owner-username","owner",
                 "--password-env","RESEARCH_INTEGRATION_PASSWORD"])==0
    assert main(["review","--root",str(root),"--case-id","CASE","--deliver",
                 "--database-url","sqlite:///"+str(db),"--owner-username","owner"])==0
    delivery=json.loads((store.resolve()/"review_delivery.json").read_text())
    from code_engine.system_b.explorer.explorer_server import create_app
    app=create_app(db.parent/"display",require_auth=True,database_url="sqlite:///"+str(db),
        secret_key="EXPLICIT_INTEGRATION_SESSION_SECRET",testing=True,require_database=True)
    client=app.test_client();client.get("/login")
    with client.session_transaction() as session:token=session["csrf_token"]
    assert client.post("/login",data={"csrf_token":token,"username":"owner",
        "password":"Owner integration secret 123456!"}).status_code==302
    shown=client.get("/api/research-runs/"+delivery["item_id"])
    assert shown.status_code==200
    assert shown.get_json()["report"]["stages"]["eligible_L4"]["status"]=="NOT_EXECUTED"
    assert shown.get_json()["report"]["question"]=="androgen receptor affects skeletal muscle regeneration"
    app.extensions["atlas_db_engine"].dispose()


def artifact(tmp_path, i):
    p = tmp_path / ("article_" + str(i) + ".json")
    atomic(p, {"sections": [{"text": "Synthetic transport body, not scientific evidence"}]})
    return {"status": "available", "article_path": str(p), "source_sha256": file_hash(p)}

def test_case_wide_499_aliases_resume_and_lower_limit(tmp_path):
    ledger = DownloadLedger(tmp_path / "downloads.db", 499)
    for i in range(499):
        key, cached = ledger.reserve({"pmid": str(i+1), "pmcid": "PMC"+str(i+1), "doi": "10.9999/"+str(i)})
        assert cached is None; ledger.settle(key, artifact(tmp_path, i))
    resumed = DownloadLedger(tmp_path / "downloads.db", 499)
    _, cached = resumed.reserve({"doi": "https://doi.org/10.9999/0"})
    assert cached["status"] == "available"
    with pytest.raises(ValueError, match="cap_reached"): resumed.reserve({"pmid": "9000"})
    assert resumed.snapshot()["success_count"] == 499
    small = DownloadLedger(tmp_path / "small.db", 1)
    key, _ = small.reserve({"pmid":"1"})
    small.settle(key, {"status":"unavailable","reason":"OA denied"})
    key, _ = small.reserve({"pmid":"2"}); small.settle(key, artifact(tmp_path, "other"))
    with pytest.raises(ValueError): small.reserve({"pmid":"3"})

def test_unknown_download_never_retried(tmp_path):
    ledger = DownloadLedger(tmp_path / "d.db", 2)
    key, _ = ledger.reserve({"pmid":"42"}); ledger.unknown(key)
    with pytest.raises(ValueError, match="unknown"): DownloadLedger(ledger.path, 2).reserve({"pmid":"42"})
    assert ledger.snapshot()["pending_or_unknown"] == 1

def test_budget_caps_dispatch_unknown_and_scope(tmp_path):
    _, cfg = config(tmp_path)
    b = ResearchBudget(tmp_path / "budget.db", cfg, offline=True, case_id="CASE")
    rid = b.reserve("CASE", "a", 1, "planner", 100, 10); b.dispatch(rid)
    assert b.snapshot()["unknown_nusd"] > 0
    with pytest.raises(BudgetStop, match="IN_FLIGHT"): b.reserve("CASE", "b", 1, "planner", 100, 10)
    from code_engine.orchestration.pilot_budget import cost_nusd
    b.settle(rid, {"provider":"DeepSeek","model":"deepseek-flash","input_tokens":100,"output_tokens":10,
                  "cost_usd": str(cost_nusd(100,10,cfg["models"]["planner"])/1e9)})
    with pytest.raises(BudgetStop, match="token"): b.reserve("CASE", "bad", 1, "planner", 999999, 1)
    cfg2 = copy.deepcopy(cfg);cfg2["case_cap_usd"]="0.000000001"
    tiny = ResearchBudget(tmp_path/"tiny.db", cfg2, offline=True, case_id="CASE")
    with pytest.raises(BudgetStop, match="financial_cap"): tiny.reserve("CASE", "a", 1, "planner", 100, 10)
    cfg3 = copy.deepcopy(cfg);cfg3["max_dispatches"]=1
    capped = ResearchBudget(tmp_path/"count.db", cfg3, offline=True, case_id="CASE")
    capped.reserve("CASE", "a", 1, "planner", 1, 1)
    with pytest.raises(BudgetStop, match="max_dispatches"): capped.reserve("CASE", "b", 1, "planner", 1, 1)

def test_cli_auth_cancel_versions_and_tamper(tmp_path, capsys):
    root = tmp_path/"research"
    args=["run","--root",str(root),"--case-id","CASE","--query","quercetin affects HepG2 cell viability","--api","--network"]
    assert main(args)==2
    store=RunStore(root,"CASE");old=store.resolve()
    assert json.loads((old/"state.json").read_text())["status"]=="AUTHORIZATION_REQUIRED"
    old_hash=file_hash(old/"report.json")
    assert main(["cancel","--root",str(root),"--case-id","CASE"])==0
    assert (old/"cancel.request.json").exists()
    assert main(["resume","--root",str(root),"--case-id","CASE"])==2
    assert store.resolve()!=old and file_hash(old/"report.json")==old_hash
    # Case-level query/download budget cannot be reset using a new run.
    with pytest.raises(ValueError): store.create("different question",controls())
    with pytest.raises(ValueError): store.create("quercetin affects HepG2 cell viability",controls(max_downloads=500))

def test_atlas_owner_development_review_http_history_csrf_and_gold(tmp_path, monkeypatch, capsys):
    from code_engine.cli.research import init_review
    import argparse
    password="Correct Horse Development Battery 123!"
    monkeypatch.setenv("RESEARCH_TEST_PASSWORD",password)
    monkeypatch.delenv("ATLAS_DATABASE_URL",raising=False)
    db=tmp_path/"isolated"/"atlas.db"
    result=init_review(argparse.Namespace(database_path=db,owner_username="owner",display_name="Owner",password_env="RESEARCH_TEST_PASSWORD"))
    from code_engine.system_b.persistence.database import create_atlas_engine,session_factory,session_scope
    from code_engine.system_b.persistence.services.research_review_service import deliver,RUBRIC
    from code_engine.system_b.explorer.explorer_server import create_app
    from code_engine.system_b.persistence.models import GoldRecord,AnnotationEvent,Annotation
    from code_engine.system_b.persistence.services.gold_service import gold_readiness
    from sqlalchemy import select,func
    engine=create_atlas_engine(result["database_url"]);factory=session_factory(engine)
    report={"scope":"DEVELOPMENT_RESEARCH_RUN","scientific_authorization":False,"case_id":"CASE","run_id":"OFFLINE",
            "question":"Offline engineering fixture","artifacts":[{"path":"source.json","sha256":__import__("hashlib").sha256(b"test").hexdigest(),"utf8":"test"}]}
    with session_scope(factory) as session:
        row=deliver(session,report,"owner")
        assert row==deliver(session,report,"owner") or row["item_id"]==deliver(session,report,"owner")["item_id"]
    app=create_app(result["display_root"],require_auth=True,database_url=result["database_url"],
                   secret_key="EXPLICIT_LOCAL_TEST_SESSION_SECRET",testing=True,require_database=True)
    client=app.test_client();url="/api/research-runs/"+row["item_id"]
    assert client.get(url).status_code==403
    client.get("/login")
    with client.session_transaction() as session:token=session["csrf_token"]
    assert client.post("/login",data={"csrf_token":token,"username":"owner","password":password}).status_code==302
    token=client.get("/api/session").get_json()["csrf_token"]
    assert client.get(row["review_path"]).status_code==200
    assert client.get(url).get_json()["scope"]=="DEVELOPMENT_RESEARCH_RUN"
    payload={"expected_revision":0,"final_label":"PARTIAL","scores":{k:"NOT_ASSESSABLE" for k in RUBRIC},
             "notes":"Offline assessment only","source_refs":[__import__("hashlib").sha256(b"test").hexdigest()]}
    assert client.post(url,json=payload).status_code==403
    headers={"X-CSRF-Token":token}
    saved=client.post(url,json=payload,headers=headers)
    assert saved.status_code==200,saved.get_data(as_text=True)
    assert saved.get_json()["revision"]==1
    assert client.post(url,json=payload,headers=headers).status_code==409
    payload["expected_revision"]=1;payload["final_label"]="CORRECT"
    assert client.post(url,json=payload,headers=headers).status_code==200
    assert len(client.get(url).get_json()["history"])==2
    payload["expected_revision"]=2;payload["human_gold"]=True
    assert client.post(url,json=payload,headers=headers).status_code==400
    with session_scope(factory) as session:
        assert session.scalar(select(func.count()).select_from(GoldRecord))==0
        annotation=session.scalar(select(Annotation))
        assert not gold_readiness(session,project_id=annotation.project_id)["ready"]
        assert session.scalar(select(func.count()).select_from(AnnotationEvent))==2
    engine.dispose()

def test_production_database_import_rejected(tmp_path):
    from code_engine.system_b.persistence.database import create_atlas_engine,session_scope,session_factory
    from code_engine.system_b.persistence.models import Base
    from code_engine.system_b.persistence.services.research_review_service import deliver
    engine=create_atlas_engine("sqlite:///"+str(tmp_path/"unmarked.db"));Base.metadata.create_all(engine)
    with session_scope(session_factory(engine)) as session:
        with pytest.raises(PermissionError, match="isolated"): deliver(session,{},"owner")
    engine.dispose()

def test_download_reservations_are_concurrent_and_case_wide(tmp_path):
    from concurrent.futures import ThreadPoolExecutor
    ledger = DownloadLedger(tmp_path / "parallel.db", 2)
    def acquire(i):
        try:
            key, _ = ledger.reserve({"pmid": str(i+1)})
            ledger.settle(key, artifact(tmp_path, i))
            return True
        except ValueError as e:
            assert "cap_reached" in str(e)
            return False
    with ThreadPoolExecutor(max_workers=8) as pool:
        results=list(pool.map(acquire,range(20)))
    assert sum(results)==2
    assert DownloadLedger(ledger.path,2).snapshot()["success_count"]==2

def test_unknown_planner_request_is_not_redispatched_on_cli_resume(tmp_path,monkeypatch,capsys):
    import code_engine.research.runner as engine
    class Unknown:
        fixture=True
        calls=0
        def send(self,*a):
            self.calls+=1
            raise TimeoutError("EXPLICIT_UNKNOWN_SEND_FIXTURE")
    transport=Unknown()
    monkeypatch.setattr(engine,"get_transport",lambda *a,**kw:transport)
    cfg,_=config(tmp_path)
    root=tmp_path/"runs"
    assert main(["run", "--coverage-mode", "bounded","--root",str(root),"--case-id","CASE","--query","quercetin affects HepG2 cell viability",
        "--offline","--offline-recording",str(tmp_path/"recording"),"--execution-config",str(cfg),"--model-budget-usd","20"])==2
    path=RunStore(root,"CASE").resolve()
    report=json.loads((path/"report.json").read_text())
    assert report["costs"]["unknown_nusd"]>0 and transport.calls==1
    assert main(["resume","--root",str(root),"--case-id","CASE"])==2
    assert transport.calls==1

def test_no_api_veto_recording_and_report_tamper(tmp_path,monkeypatch,capsys):
    import code_engine.research.runner as engine
    def forbidden(*a,**kw):raise AssertionError("NO_API_MUST_PRECEDE_TRANSPORT")
    monkeypatch.setattr(engine,"get_transport",forbidden)
    root=tmp_path/"runs"
    assert main(["run","--root",str(root),"--case-id","CASE","--query","quercetin affects HepG2 cell viability",
                 "--offline","--offline-recording",str(tmp_path/"recording"),"--no-api"])==2
    run=RunStore(root,"CASE").resolve()
    report=json.loads((run/"report.json").read_text())
    assert report["stages"]["execution"]["status"]=="BLOCKED"
    (run/"report.json").write_text("{}")
    assert main(["report","--root",str(root),"--case-id","CASE"])==2

def test_pilot_approval_is_not_single_case_authorization(tmp_path):
    _,cfg=config(tmp_path)
    cfg["kind"]="owner_authorized_model_budget"
    cfg["authorization_path"]=str(tmp_path/"pilot_approval.json")
    from code_engine.orchestration.pilot_budget import ModelBudget
    approval={"scope":"pilot_model_spend","approved_budget_config_sha256":ModelBudget.pricing_fingerprint(cfg)}
    atomic(Path(cfg["authorization_path"]),approval);cfg["authorization_sha256"]=file_hash(cfg["authorization_path"])
    with pytest.raises(BudgetStop,match="not_bound"):
        ResearchBudget(tmp_path/"new.db",cfg,offline=False,case_id="CASE")
    # Offline and live modes cannot be exchanged by merely changing CLI flags.
    with pytest.raises(BudgetStop,match="fixture_config"):
        ResearchBudget(tmp_path/"wrong.db",cfg,offline=True,case_id="CASE")

def test_review_cli_rejects_production_path_before_engine_open(tmp_path,capsys):
    root=tmp_path/"runs"
    assert main(["plan","--root",str(root),"--case-id","CASE","--query","quercetin affects HepG2 cell viability","--offline"])==0
    production=tmp_path/"production.db";production.write_bytes(b"DO_NOT_OPEN_OR_MODIFY")
    before=file_hash(production);mode=production.parent.stat().st_mode
    assert main(["review","--root",str(root),"--case-id","CASE","--deliver",
        "--database-url","sqlite:///"+str(production),"--owner-username","owner"])==2
    assert file_hash(production)==before and production.parent.stat().st_mode==mode

@pytest.mark.parametrize("linkage", [False, True])
def test_configuration_does_not_automatically_grant_spend(tmp_path,capsys,linkage):
    proof=tmp_path/"EXPLICIT_TEST_PRICING_NOT_LIVE.json"
    atomic(proof,{"models":{"deepseek-flash":{"input_ceiling_usd_per_million":"0.30","output_ceiling_usd_per_million":"1.20"}}})
    output=tmp_path/"execution.json"
    assert main(["configure","--case-id","CASE","--output",str(output),"--pricing-proof",str(proof),
        "--model-budget-usd","2","--max-request-usd","1","--max-dispatches","20"] +
        (["--enable-source-linkage"] if linkage else []))==0
    cfg=json.loads(output.read_text())
    assert ("source_grounded_linkage" in cfg["models"]) is linkage
    assert cfg["authorization_sha256"]=="NOT_APPROVED"
    assert not Path(cfg["authorization_path"]).exists()
    from code_engine.research.budget import load_budget
    with pytest.raises(BudgetStop,match="AUTHORIZATION_REQUIRED"):
        load_budget(output,tmp_path/"budget.db",case_id="CASE",cli_cap="2",offline=False)

@pytest.mark.parametrize("access",["non_oa","irrelevant"])
def test_source_eligibility_blocks_before_download_and_science(tmp_path,monkeypatch,access,capsys):
    import code_engine.research.runner as engine
    transport=ExternalTransport()
    if access=="non_oa":
        transport.http.replies=[json.dumps({"esearchresult":{"count":"0","retstart":"0","retmax":"1","idlist":[]}}).encode()]
    else:
        metadata=transport.metadata
        transport.metadata=lambda r:{**metadata(r),"title":"Unrelated mineral geology","abstract":""}
    monkeypatch.setattr(engine,"get_transport",lambda *a,**kw:transport)
    cfg,_=config(tmp_path);root=tmp_path/"runs"
    assert main(["run", "--coverage-mode", "bounded","--root",str(root),"--case-id","CASE",
        "--query","androgen receptor affects skeletal muscle regeneration",
        "--offline","--offline-recording",str(tmp_path/"recording"),"--execution-config",str(cfg),
        "--model-budget-usd","20"])==3
    run=RunStore(root,"CASE").resolve()
    report=json.loads((run/"report.json").read_text())
    assert report["downloads"]["success_count"]==0
    assert report["stages"]["builder_v4"]["status"]=="NOT_EXECUTED"
    assert transport.http.calls==(1 if access=="non_oa" else 0)
    assert transport.sends
    assert all(r["logical_id"].startswith("planner:") for r in report["costs"]["requests"]) # case_factory makes two planning requests, no scientific model sends

def test_shared_executor_cannot_reuse_pilot_budget_for_research(tmp_path):
    from code_engine.orchestration.pilot_budget import ModelBudget
    from code_engine.orchestration.pilot_case import PilotCaseExecutor
    from code_engine.research.adapters import DevelopmentSources
    from tests.pilot_offline_support import FrozenSourcesBackend, fixture_budget
    # The original pilot budget is valid for its own fixture contract, but is
    # never a single-case ResearchBudget and cannot fund the new mode.
    budget = ModelBudget(tmp_path / "pilot.sqlite", fixture_budget(), offline=True)
    backend = FrozenSourcesBackend()
    package = PilotCaseExecutor(tmp_path / "science", DevelopmentSources(), budget, backend).run({
        "case_id": "CASE",
        "question": "Budget scope isolation engineering check",
        "scope": {"review_scope": "DEVELOPMENT_RESEARCH_RUN"},
        "evidence_mode": "development_research_run",
        "model_stages": {s: "fixture" for s in ("builder_v4", "quality_v2", "experimental_v3_core")},
    })
    assert package["terminal_state"] == "INTEGRITY_FAILED"
    assert "single_case_research_budget_required_no_pilot_budget_reuse" in package["reason"]
    assert not budget.snapshot()["requests"]
    assert all(s["status"] != "executed" for s in package["run_manifest"]["stages"]
               if s["stage"] not in ("dataset_export", "atlas_export"))


@pytest.mark.parametrize("fault", ["none", "semantic_bytes", "plan_bytes", "binding", "question", "derived_bytes", "derived_whitespace"])
def test_frozen_scientific_intake_no_reparse_and_drift(tmp_path, fault):
    from code_engine.research.runner import ResearchRunner
    from code_engine.research.adapters import frozen_scientific_inputs
    from code_engine.research.budget import PlannerClient
    from code_engine.orchestration.pilot_inclusion import frozen_intake
    _, cfg = config(tmp_path)
    budget = ResearchBudget(tmp_path / "budget.sqlite", cfg, offline=True, case_id="CASE")
    transport = ExternalTransport()
    runner = ResearchRunner(tmp_path / "research", "CASE")
    run = runner.store.create("androgen receptor affects skeletal muscle regeneration", controls())
    result = runner.plan(run, client=PlannerClient(budget, transport, tmp_path / "cache", lambda: True))
    assert result["full_run_recommended"] is True
    request = runner.request(run)
    original = file_hash(run / "plan/CASE/semantic_intake.json")
    pins = frozen_scientific_inputs(run, request)
    parsed, trace = frozen_intake({"case_id": "CASE", "question": request["query"], **pins})
    assert trace["state"] == "FROZEN_SCHEMA_VALIDATED_REUSE"
    assert parsed["semantic_mode"] == "llm_semantic"
    assert parsed["api_calls_made"] > 0  # Historical fixture calls; conversion sends none.
    assert parsed["research_intent"]["primary_entities"] == ["androgen receptor"]
    assert trace["current_model_API_calls"] == 0
    assert file_hash(run / "plan/CASE/semantic_intake.json") == original
    sends = len(transport.sends)
    if fault == "none":
        assert frozen_scientific_inputs(run, request) == pins
    else:
        if fault in ("semantic_bytes", "plan_bytes"):
            name = "semantic_intake.json" if fault == "semantic_bytes" else "search_plan.frozen.json"
            with (run / "plan/CASE" / name).open("a") as stream:
                stream.write(" ")
        elif fault == "binding":
            atomic(run / "plan_bindings.json", {})
        elif fault == "question":
            request = {**request, "query": "unrelated research question"}
        elif fault == "derived_whitespace":
            with (run / "scientific_intake.json").open("a") as stream:
                stream.write(" ")
        else:
            atomic(run / "scientific_intake.json", {})
        with pytest.raises(ValueError, match="drift|mismatch"):
            frozen_scientific_inputs(run, request)
    assert len(transport.sends) == sends


class NonemptyExternalTransport(ExternalTransport):
    """Synthetic provider bytes selecting actual result anchors, no science fixture bypass."""
    def send(self, provider, body):
        import re
        text = body["messages"][-1]["content"]
        if "source_grounded_linkage_candidate_prompt_v1" in text and "SOURCE_BOUND_INPUT:\n" in text:
            self.sends.append(body)
            packet = json.JSONDecoder().raw_decode(text.split("SOURCE_BOUND_INPUT:\n", 1)[1])[0]
            value = {"schema_version": "source_grounded_linkage_proposals_v1",
                "observation_identity": packet["observation_identity"],
                "core_revision_identity": packet["core_revision_identity"],
                "proposals": [], "unresolved_information": ["SOFTWARE_FIXTURE_NO_LINKS_PROPOSED"]}
            return {"model": body["model"], "usage": {"prompt_tokens": 100, "completion_tokens": 50},
                    "choices": [{"finish_reason": "stop", "message": {"content": canonical_json(value)}}]}
        anchors = re.findall(r"^\[([^\]]+)\] \[SOURCE_ROLE=(?:CURRENT_RESULTS|RESULTS)[^\]]*\] (.+)$", text, re.M)
        if not (len(body["messages"]) == 1 and body["messages"][0]["role"] == "system" and anchors):
            return super().send(provider, body)
        self.sends.append(body)
        anchor, quote = anchors[0]
        from code_engine.schemas.fulltext_observation_draft import DRAFT_SCHEMA_VERSION
        evidence = {"evidence_anchor_ids": [anchor], "span_type": "observation"}
        value = {"schema_version": DRAFT_SCHEMA_VERSION, "experimental_observations": [{
            "experiment": {"experiment_label_raw": "ENGINEERING_FIXTURE_unresolved_experiment",
                "evidence_family_label_raw": "ENGINEERING_FIXTURE", "design_type_raw": "unknown"},
            "interventions": [{"role_raw": "primary", "intervention_type_raw": "unknown",
                "condition_raw": "ENGINEERING_FIXTURE_UNRESOLVED", "evidence": {**evidence, "span_type": "intervention"}}],
            "combination_mode_raw": "unknown",
            "measurement": {"measurement_dimension_raw": "unknown", "evidence": {**evidence, "span_type": "measurement"}},
            "observation": {"observed_result": quote, "evidence": evidence},
            "candidate_relation": {}, "statement_role": "current_study_experiment",
            "evidence_references": [evidence],
            "extraction_warnings_raw": ["SOFTWARE_RESPONSE_FIXTURE_NOT_SCIENTIFIC_VALIDATION"]}]}
        return {"model": body["model"], "usage": {"prompt_tokens": 100, "completion_tokens": 50},
                "choices": [{"finish_reason": "stop", "message": {"content": canonical_json(value)}}]}


@pytest.mark.parametrize("linkage", [False, True])
def test_nonempty_v3_retains_evidence_without_formal_admission(tmp_path, monkeypatch, linkage):
    import code_engine.research.runner as engine
    transport = NonemptyExternalTransport()
    monkeypatch.setattr(engine, "get_transport", lambda *a, **kw: transport)
    cfg, budget_config = config(tmp_path)
    if linkage:
        budget_config["models"]["source_grounded_linkage"] = copy.deepcopy(budget_config["models"]["experimental_v3_core"])
        atomic(cfg, budget_config)
    root = tmp_path / "research"
    assert main(["run", "--root", str(root), "--case-id", "CASE",
        "--query", "androgen receptor affects skeletal muscle regeneration", "--offline",
        "--offline-recording", str(tmp_path / "external-replay.json"), "--execution-config", str(cfg),
        "--model-budget-usd", "20", "--max-downloads", "1", "--max-deep-papers", "1"]) == 3
    run = RunStore(root, "CASE").resolve()
    package = json.loads((run / "scientific_package.json").read_text())
    coverage = package["run_manifest"]["scientific_inclusion_summary"]
    assert coverage["observations_hydrated_or_replayed_unique"] > 0
    assert coverage["full_L0_L6_scientific_execution"] is False
    report = json.loads((run / "report.json").read_text())
    assert report["stages"]["eligible_L3"]["reason"] == "NOT_EVALUABLE"
    assert report["stages"]["eligible_L3"]["status"] == "NOT_EXECUTED"
    assert report["stages"]["eligible_L4"]["status"] == "NOT_EXECUTED"
    assert report["scientific_authorization"] is False
    cores = list((run / "science").rglob("core.json"))
    assert cores, "Nonempty V3 must flow through the actual Core assembly and handoff adapter"
    for core in cores:
        value = json.loads(core.read_text())
        spans = value["ExperimentalObservationV3"]["provenance"]["evidence_spans"]
        assert spans and all(s["text"] and s["text_hash"] for s in spans)
    # Structural machine-reuse readiness is not scientific admission. Never
    # force the existing Core diagnostic to a desired fixture result.
    assert coverage["native_records_retained"] == len(cores)
    assert coverage["assessment_completion"] is False
    inventory = report["evidence_inventory"]
    assert inventory["retained_core_record_count"] == len(cores)
    assert inventory["scientific_authorization"] is False
    for row in inventory["observations"]:
        artifact = run / row["artifact"]["path"]
        assert file_hash(artifact) == row["artifact"]["sha256"]
        original = json.loads(artifact.read_text())["ExperimentalObservationV3"]
        assert row["result_as_recorded"] == original["observation"]
        assert row["provenance_as_recorded"] == original["provenance"]
        assert row["formal_scientific_admission"] == "NOT_GRANTED_BY_REPORT"
    assert "Evidence inventory" in (run / "report.md").read_text()
    assert inventory["observations"][0]["observation_id"] in (run / "report.md").read_text()

    linkage_calls = [r for r in report["costs"]["requests"] if "source_grounded_linkage" in r["logical_id"]]
    assert bool(linkage_calls) is linkage
    if linkage:
        outcomes = list((run / "science").rglob("*_linkage_outcome.json"))
        assert outcomes
        for artifact in outcomes:
            outcome = json.loads(artifact.read_text())
            assert outcome["status"] == "zero_accepted_candidates", outcome
            assert outcome["materialized_links"] == 0
            assert outcome["scientific_authorization"] is False
