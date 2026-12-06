"""Single-case adapter over the existing acquisition and pilot scientific engines.

No ten-case approval or historical SEEN certificate is fabricated. Development
research can reuse publications; provenance and scientific admission still use
the original source/Builder/Quality/V3/Core contracts.
"""
from pathlib import Path
import json, re
from code_engine.acquisition.pilot_corpus import PilotCorpus, ResourcePause
from code_engine.acquisition.pilot_source_adapter import CorpusStageCatalog, ProspectiveSourceAcquirer
from code_engine.acquisition.pilot_ncbi import PartitionedNCBIClient
from code_engine.orchestration.pilot_backend import ExistingStagesBackend
from code_engine.orchestration.pilot_case import PilotCaseExecutor
from .storage import exhaustive, DownloadLedger, RunStore, file_hash, digest, atomic, canonical


def _recover_source_views(sources, case_root, repository_root):
    """Version local views; unsupported layouts stay visible as pending work."""
    from .blind_source_projection import project_own_identity_source
    from code_engine.fulltext.structural_table_source import TableProjectionReviewRequired
    selected = []
    for source in sources:
        try:
            view=project_own_identity_source(source, case_root/'source_views',
                repository_root=repository_root, structural_tables=True)
            # XML labels can concatenate with a DOI, defeating a word-boundary
            # identifier regex. Never guess a masking boundary or send that
            # ambiguous view: retain the publication for source review.
            identifiers=[str(view['identity'][k]).casefold() for k in ('doi','pmcid')
                         if view['identity'].get(k)]
            if identifiers:
                if file_hash(view['article_path'])!=view['binding']['source_sha256']:
                    raise ValueError('selected_source_projection_hash_drift')
                article=json.loads(Path(view['article_path']).read_text())
                if any(identifier in str(section.get(field,'')).casefold()
                       for identifier in identifiers for section in article['sections']
                       for field in ('text','section_title')):
                    raise TableProjectionReviewRequired('source_identifier_boundary_review_required')
            selected.append(view)
        except TableProjectionReviewRequired as error:
            selected.append({**source, 'source_projection_review': {
                'schema_version':'structural_source_projection_review_v1',
                'reason':str(error), 'source_sha256':source['binding']['source_sha256'],
                'scientific_authorization':False}})
    return selected


class DevelopmentSources:
    root = "DEVELOPMENT_RESEARCH_RUN_NOT_A_HISTORICAL_EXCLUSION_CERTIFICATE"
    def check_source_identity(self, identity, **kwargs):
        from code_engine.corpus.identity import normalize_doi
        out = dict(identity)
        if out.get("pmid") and not re.fullmatch(r"\d{1,10}", str(out["pmid"])): raise ValueError("invalid_pmid")
        if out.get("pmcid") and not re.fullmatch(r"PMC\d+", str(out["pmcid"]), re.I): raise ValueError("invalid_pmcid")
        if out.get("pmcid"): out["pmcid"] = out["pmcid"].upper()
        if out.get("doi"): out["doi"] = normalize_doi(out["doi"])
        if not any(out.values()): raise ValueError("source_identity_missing")
        return out
    def register_exposure(self, identity, *args): return self.check_source_identity(identity)
    def check_source(self, identity, *, binding, **kwargs):
        self.check_source_identity(identity)
        if file_hash(binding["article_path"]) != binding["source_sha256"]: raise ValueError("source_hash_drift")

class CappedAcquirer:
    def __init__(self, ledger, acquirer, continue_work):
        self.ledger = ledger; self.acquirer = acquirer; self.continue_work = continue_work
    def __call__(self, metadata):
        if not self.continue_work(): raise ResourcePause("cancel_requested")
        key, cached = self.ledger.reserve(metadata)
        if cached is not None: return cached
        try:
            result = self.acquirer(metadata)
            self.ledger.settle(key, result)
            return result
        except BaseException:
            self.ledger.unknown(key)
            raise

class ResearchCatalog(CorpusStageCatalog):
    def __init__(self, *args, max_deep_papers, **kwargs):
        super().__init__(*args, **kwargs); self.max_deep_papers = max_deep_papers
        self.fingerprint = digest({"catalog": self.fingerprint, "max_deep_papers": max_deep_papers})
    def select_sources(self, request):
        import itertools
        # Acquisition is complete up to the independent download budget before
        # taking the deep-processing subset. Neither gate is removed.
        ctx=getattr(self,'recovery_context',None)
        if ctx and not ctx['offline']:
            frozen=self.cases[request['case_id']]
            if request['question']!=frozen['question'] or request['scope']!=frozen['scope']:raise ValueError('frozen_scientific_scope_drift')
            self.corpus.discover(frozen,continue_work=self.continue_work)
            from .acquisition_recovery import recover_metadata
            from .acquisition_coordinator import recover_sources
            recover_metadata(self.corpus,request['case_id'],ctx['case_root']/'acquisition_recovery'/'metadata',continue_work=self.continue_work)
            recover_sources(self.corpus,ctx['ledger'],request['case_id'],ctx['case_root'],ctx['acquirer'],continue_work=self.continue_work)
            self.corpus.download(request['case_id'],continue_work=self.continue_work)
            # Existing AVAILABLE handoffs also need the complete-view identity
            # audit. Derive a versioned local view; never rewrite the corpus or
            # original source journal to repair a later-window identity leak.
            return _recover_source_views(self.corpus.selected(request['case_id']),
                ctx['case_root'], Path(__file__).resolve().parents[3])
        return list(itertools.islice(super().select_sources(request), self.max_deep_papers))

def make_catalog(case_root, run, request, frozen, controls, *, offline, metadata_client=None, source_transport=None):
    registry = DevelopmentSources()
    client = metadata_client or PartitionedNCBIClient((case_root / "exhaustive_search" if exhaustive(controls) else run / "search_partitions"), execute_authorized=not offline)
    if offline and not getattr(client, "fixture", False): raise ValueError("offline_metadata_transport_required")
    if offline and not getattr(source_transport, "offline", False): raise ValueError("offline_source_transport_required")
    acquirer = ProspectiveSourceAcquirer(case_root / "sources", repository=Path(__file__).resolve().parents[3],
                                        execute_authorized=not offline, transport=source_transport,allow_local_projection=exhaustive(controls))
    if exhaustive(controls):
        original_acquirer=acquirer
        cached_root=Path(controls["source_cache_root"]) if controls.get("source_cache_root") else None
        if cached_root:
            marker=cached_root/'cache_namespace.json'
            expected='OFFLINE_TRANSPORT_REPLAY' if offline else 'AUTHORIZED_LIVE'
            if not marker.is_file() or json.loads(marker.read_text()).get('mode')!=expected:
                raise ValueError('verified_source_cache_namespace_missing_or_offline_live_mismatch')
        def exhaustive_acquire(meta):
            if not meta.get("pmcid") or not meta.get("doi"):
                if offline:return {'status':'unavailable','reason':'PUBLIC_OA_OFFLINE_NO_RECORDED_PROVIDER_TRANSPORT','scientific_authorization':False}
                from .acquisition_coordinator import acquire_expanded
                return acquire_expanded(meta,case_root,original_acquirer)
            source_acquirer=original_acquirer
            if cached_root and (cached_root/str(meta["pmid"])/"journal/request_manifest.json").is_file():
                # The original controller revalidates identity, correction,
                # license, source bytes and immutable handoff before reuse.
                source_acquirer=ProspectiveSourceAcquirer(cached_root, repository=Path(__file__).resolve().parents[3],
                    execute_authorized=not offline, transport=source_transport,allow_local_projection=True)
            result=source_acquirer(meta)
            if result.get('status')=='unavailable' and result.get('evidence_index'):
                index=json.loads(Path(result['evidence_index']).read_text())
                attempts=index.get('attempts',[])
                if attempts and not attempts[-1].get('gates'):
                    return {**result,'status':'failed','reason':'Source transport/technical failure; not an established absence of accessible full text'}
            return result
        acquirer=exhaustive_acquire
    ledger = DownloadLedger(case_root / "downloads.sqlite", controls["max_downloads"])
    cont = lambda: not (run / "cancel.request.json").exists()
    capped = CappedAcquirer(ledger, acquirer, cont)
    with ledger.tx() as d:
        mode = "OFFLINE_TRANSPORT_REPLAY" if offline else "AUTHORIZED_LIVE"
        old = d.execute("SELECT value FROM meta WHERE key='source_mode'").fetchone()
        if old and old[0] != mode: raise ValueError("offline_live_source_inventory_isolation_required")
        d.execute("INSERT OR IGNORE INTO meta VALUES('source_mode',?)", (mode,))
    def relevance(frozen_case, meta):
        text = " ".join(str(meta.get(k) or "") for k in ("title", "abstract", "abstract_text")).casefold()
        terms = frozen_case.get("retrieval_terms", {})
        primary, secondary = terms.get("primary", []), terms.get("secondary", [])
        def matches(term):
            term = term.get("name", "") if isinstance(term, dict) else str(term)
            return bool(term.strip()) and term.casefold() in text
        if not text.strip() or not primary:
            return {"eligible": None, "reason": "metadata_or_frozen_primary_terms_missing; no relevance invented"}
        if not any(matches(t) for t in primary):
            return {"eligible": None if exhaustive(controls) else False, "reason": "no_frozen_primary_term_in_official_metadata; not scientific exclusion"}
        if secondary and not any(matches(t) for t in secondary):
            return {"eligible": None, "reason": "endpoint_or_context_not_established_from_metadata; retained unresolved"}
        return {"eligible": True, "reason": "Frozen primary and endpoint/context metadata match; comparability NOT inferred"}
    def early_relevance(frozen_case, meta):
        return {**relevance(frozen_case,meta), 'assessment_level':'EARLY_METADATA_RELEVANCE',
                'observation_scientific_applicability':'NOT_EVALUATED', 'scientific_authorization':False}
    corpus_path=case_root/'exhaustive_corpus.sqlite' if exhaustive(controls) else run/'corpus.sqlite'
    if exhaustive(controls) and frozen.get('coverage_plan_contract') in ('primary-scope-v1','primary-scope-v2'):
        # Replanning versions the candidate set while retaining the same Case
        # spend ledger, verified physical sources and historical corpus.
        corpus_path=case_root/'exhaustive_corpora'/digest(frozen)/'corpus.sqlite'
    corpus = PilotCorpus(corpus_path, seen=registry, client=client, relevance=early_relevance,
                         acquire=capped, min_interval=0 if offline else .34, include_uncertain=exhaustive(controls))
    catalog = ResearchCatalog(corpus, {request["case_id"]: frozen}, execute_authorized=not offline,
                              continue_work=cont, max_deep_papers=controls["max_deep_papers"])
    if exhaustive(controls):
        recovery_acquirer=ProspectiveSourceAcquirer(cached_root,repository=Path(__file__).resolve().parents[3],execute_authorized=not offline,transport=source_transport,allow_local_projection=True) if cached_root else original_acquirer
        catalog.recovery_context={'ledger':ledger,'case_root':case_root,'acquirer':recovery_acquirer,'offline':offline}
        if not offline:
            from .blind_source_projection import TABLE_IDENTITY_VERSION
            catalog.fingerprint=digest({'catalog':catalog.fingerprint,'source_projection_contract':TABLE_IDENTITY_VERSION})
    return catalog, registry, ledger

def frozen_scientific_inputs(run, request):
    """Bind the actual planner output; never silently downgrade modern routing."""
    from code_engine.orchestration.pilot_inclusion import frozen_intake
    run = Path(run)
    if not RunStore.checkpoint(run, "planning"):
        raise ValueError("scientific_execution_requires_completed_planning_checkpoint")
    package = run / "plan" / request["case_id"]
    bindings = json.loads((run / "plan_bindings.json").read_text())
    pins = {}
    for key, name in (("frozen_semantic_intake", "semantic_intake.json"),
                      ("frozen_search_plan", "search_plan.frozen.json")):
        path = package / name
        actual = file_hash(path)
        if bindings.get(name) != actual:
            raise ValueError("frozen_scientific_input_hash_drift:" + name)
        pins[key] = {"path": str(path), "sha256": actual}
    # case_factory exports SemanticIntakeResult, whereas the scientific executor
    # consumes ResearchIntakeResult. Reuse its existing compatibility conversion,
    # preserving the original semantic bytes and historical mode/call counts.
    from code_engine.query.intake import research_intake_from_semantic
    semantic_pin = pins["frozen_semantic_intake"]
    semantic = json.loads(Path(semantic_pin["path"]).read_text())
    adapted = research_intake_from_semantic(semantic).model_dump(mode="json")
    if adapted["research_intent"]["raw_user_input"] != request["query"]:
        raise ValueError("frozen_intake_question_mismatch")
    target = run / "scientific_intake.json"
    binding = {"schema_version": "research_frozen_intake_adapter_v1",
               "source": semantic_pin, "output_canonical_sha256": digest(adapted),
               "conversion": "code_engine.query.intake.research_intake_from_semantic",
               "current_model_API_calls": 0, "scientific_authorization": False}
    for path, value in ((target, adapted), (run / "scientific_intake_binding.json", binding)):
        if path.exists():
            if path.read_bytes() != (canonical(value) + "\n").encode():
                raise ValueError("frozen_scientific_adapter_output_drift")
        else:
            atomic(path, value)
    pins["frozen_semantic_intake"] = {"path": str(target), "sha256": file_hash(target)}
    _, trace = frozen_intake({"case_id": request["case_id"], "question": request["query"], **pins})
    if trace["state"] != "FROZEN_SCHEMA_VALIDATED_REUSE" or trace["search_plan_status"] != "FROZEN_VALIDATED_REUSE":
        raise ValueError("frozen_scientific_input_invalid:" + json.dumps(trace, sort_keys=True))
    return pins

def execute_modern(run, request, budget, catalog, registry, transport, *, frozen_inputs=None):
    frozen_inputs = frozen_inputs or frozen_scientific_inputs(run, request)
    if exhaustive(request["controls"]):
        from .exhaustive import execute_exhaustive
        return execute_exhaustive(run, request, budget, catalog, registry, transport, frozen_inputs)
    pricing = {s: budget.models[s] for s in ("builder_v4", "quality_v2", "experimental_v3_core")}
    for stage in ('scientific_inclusion_model','scientific_comparison_model','joint_extraction_v2_candidate','machine_scientific_review'):
        if stage in budget.models: pricing[stage] = budget.models[stage]
    if "source_grounded_linkage" in budget.models:
        pricing["source_grounded_linkage"] = budget.models["source_grounded_linkage"]
    backend = ExistingStagesBackend(repository=Path(__file__).resolve().parents[3], catalog=catalog,
                                    transport=transport, pricing=pricing,machine_reviewed=request['controls'].get('execution_profile') in ('machine-reviewed-v1','machine-reviewed-v2'),
                                    scientific_policy='machine-dual-review-v2' if request['controls'].get('execution_profile')=='machine-reviewed-v2' else 'machine-dual-review-v1')
    modern = {"case_id": request["case_id"], "question": request["query"],
              "scope": {"review_scope": "DEVELOPMENT_RESEARCH_RUN"}, "evidence_mode": "development_research_run",
              "model_stages": {s: s for s in pricing}, "max_pairs": request["controls"]["max_pairs"]}
    # PilotCaseExecutor consumes exactly the same pinned intake schema.
    from code_engine.orchestration.pilot_model_cache import SourceModelCache
    modern.update(frozen_inputs)
    from .task_scope import build_task_scope
    scope=build_task_scope(json.loads(Path(frozen_inputs['frozen_semantic_intake']['path']).read_text()))
    modern.update({k:scope[k] for k in ('scientific_scope','unresolved_scientific_scope')})
    modern['task_scope_contract']=scope
    modern['assessment_generation'] = 'native_source_assessment_generation_v1'
    modern['preserve_extraction_assets'] = True
    if request['controls'].get('execution_profile') in ('machine-reviewed-v1','machine-reviewed-v2'):
        from .machine_policy import validate_policy
        from .machine_authority import MachineAuthority
        validate_policy(budget.config)
        modern['execution_profile']=request['controls']['execution_profile']
        from .scientific_binding import resolve_policy
        options=resolve_policy(run.parents[1],budget.config,request['controls'])
        authority=MachineAuthority(run.parents[1]/('.machine_authority_offline' if backend.fixture else '.machine_authority'),fixture=backend.fixture,**options)
        with authority.active():
            return PilotCaseExecutor(run/'science',registry,budget,backend,
                model_cache=SourceModelCache(run.parents[1]/'shared_model_cache')).run(modern)
    package = PilotCaseExecutor(run / "science", registry, budget, backend,
        model_cache=SourceModelCache(run.parents[1] / "shared_model_cache")).run(modern)
    return package
