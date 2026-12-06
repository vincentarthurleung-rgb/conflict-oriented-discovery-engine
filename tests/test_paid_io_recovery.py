"""Independent offline acceptance of paid dispatch recovery and retry limits."""
import json
from decimal import Decimal

import pytest

from code_engine.orchestration.pilot_attempt_evidence import AttemptEvidence
from code_engine.orchestration.pilot_budget import BudgetStop, cost_nusd
from code_engine.orchestration.pilot_model_cache import SourceModelCache
from code_engine.research.budget import PlannerClient, ResearchBudget
from code_engine.research.paid_io import next_action, recover_cache, send_transport, trace_attempt
from code_engine.research.reconciliation import ledger_rows
from code_engine.research.storage import atomic, canonical, digest, file_hash
from tests.test_unified_research_cli import config


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    import socket
    def denied(*args, **kwargs):
        raise AssertionError("NO_REAL_NETWORK_OR_MODEL_SENDS")
    monkeypatch.setattr(socket.socket, "connect", denied)
    monkeypatch.setattr(socket, "getaddrinfo", denied)


def make_budget(tmp_path):
    case = tmp_path / "CASE"
    case.mkdir()
    _, conf = config(case)
    conf["max_attempts"] = 2
    for model in conf["models"].values():
        model["max_input_tokens"] = 131072
    return case, ResearchBudget(case / "costs.sqlite", conf, offline=True, case_id="CASE")


def request(budget, *, content="Return JSON", stage="quality_v2"):
    model = budget.models[stage]
    body = {"model": model["model"], "messages": [{"role": "user", "content": content}],
            "response_format": {"type": "json_object"}, "max_tokens": model["max_output_tokens"]}
    identity = {"schema_version": "exact_provider_request_v1", "provider": "deepseek",
                "endpoint": "https://api.deepseek.com/v1/chat/completions", "body_sha256": digest(body), "fixture": True}
    logical = stage + ":PMC123_window_fixed:" + digest(identity)
    return body, identity, logical, "raw_v1_" + digest(identity)


def response(output=2):
    return {"model": "deepseek-flash", "usage": {"prompt_tokens": 10, "completion_tokens": output},
            "choices": [{"message": {"content": '{"result":"ok"}'}}]}


def usage(budget, raw, stage="quality_v2"):
    model = budget.models[stage]
    i, o = raw["usage"]["prompt_tokens"], raw["usage"]["completion_tokens"]
    return {"provider": model["provider"], "model": raw["model"], "input_tokens": i, "output_tokens": o,
            "cost_usd": str(Decimal(cost_nusd(i, o, model)) / 10**9)}


def settled_crash(case, budget, *, signed=False, original=True, captured=True, signed_raw=None, content="Return JSON"):
    body, identity, logical, key = request(budget, content=content)
    rid = budget.reserve("CASE", logical, 1, "quality_v2", 131072, 32768)
    budget.dispatch(rid)
    cache = SourceModelCache(case / "shared_model_cache")
    cache.intent(key, "CASE", rid)
    raw = response()
    if signed:
        trace = AttemptEvidence(case / "attempt_evidence", case_id="CASE", request_id=rid,
                                logical_id=logical, stage="quality_v2", attempt=1,
                                request_identity=identity, request_body=body)
        trace.prepared()
        trace.received_http(200, {"x-request-id": "provider-crash"}, canonical(signed_raw or raw).encode(),
                            original_provider_bytes=original)
    archive = case / "archive" / "raw.json"
    atomic(archive, raw)
    value = {"origin_case_id": "CASE", "request_id": rid, "raw_request_identity": identity,
             "request_body": body, "raw_provider_response": raw, "usage": usage(budget, raw),
             "extraction_raw_pin": {"path": str(archive), "sha256": file_hash(archive), "original_provider_bytes": True}}
    if captured:
        cache.capture_raw(key, value)
    budget.settle(rid, value["usage"])
    return cache, key, identity, rid, value


@pytest.mark.parametrize("signed", [False, True])
def test_settled_pending_crash_recovers_once_without_new_fee_or_request(tmp_path, signed):
    case, budget = make_budget(tmp_path)
    cache, key, identity, rid, value = settled_crash(case, budget, signed=signed)
    before = ledger_rows(budget)
    assert (cache.root / (key + ".pending")).exists()
    assert not (cache.root / (key + ".json")).exists()
    recover_cache(cache, key, budget, identity)
    recovered = cache.load(key)
    assert recovered["request_id"] == rid and recovered["settlement"] == "verified"
    assert recovered["raw_provider_response"] == value["raw_provider_response"]
    assert not (cache.root / (key + ".pending")).exists()
    recover_cache(cache, key, budget, identity)
    assert ledger_rows(budget) == before


def test_signed_transport_recovers_when_capture_file_was_never_written(tmp_path):
    case, budget = make_budget(tmp_path)
    cache, key, identity, rid, value = settled_crash(case, budget, signed=True, captured=False)
    recover_cache(cache, key, budget, identity)
    assert cache.load(key)["raw_provider_response"] == value["raw_provider_response"]
    assert len(ledger_rows(budget)) == 1


@pytest.mark.parametrize("kind", ["identity", "request_id", "request_body", "usage", "original_pin", "no_original_bytes"])
def test_legacy_captured_wrong_binding_remains_pending_and_is_not_reused(tmp_path, kind):
    case, budget = make_budget(tmp_path)
    cache, key, identity, rid, value = settled_crash(case, budget)
    before = ledger_rows(budget)
    if kind == "identity":
        identity = {**identity, "endpoint": "https://wrong.invalid"}
    elif kind == "request_id":
        value["request_id"] = "forged-request"
    elif kind == "request_body":
        value["request_body"]["messages"][0]["content"] = "a different paid request"
    elif kind == "usage":
        value["usage"]["output_tokens"] += 1
    elif kind == "original_pin":
        value["extraction_raw_pin"]["sha256"] = "0" * 64
    else:
        value["extraction_raw_pin"]["original_provider_bytes"] = False
    cache.capture_raw(key, value)
    with pytest.raises(BudgetStop):
        recover_cache(cache, key, budget, identity)
    assert (cache.root / (key + ".pending")).exists()
    assert not (cache.root / (key + ".json")).exists()
    assert ledger_rows(budget) == before


def test_new_signed_evidence_disagreement_cannot_fall_back_to_legacy_capture(tmp_path):
    case, budget = make_budget(tmp_path)
    cache, key, identity, rid, _ = settled_crash(case, budget, signed=True, signed_raw=response(output=3))
    # The legacy captured response and ledger agree with each other, but the
    # authenticated original response has different usage. Fail closed.
    before = ledger_rows(budget)
    with pytest.raises(BudgetStop, match="settled_usage_drift"):
        recover_cache(cache, key, budget, identity)
    assert (cache.root / (key + ".pending")).exists()
    assert ledger_rows(budget) == before


def test_reconstructed_fixture_response_and_completed_flag_are_not_supplier_bill(tmp_path):
    case, budget = make_budget(tmp_path)
    cache, key, identity, rid, _ = settled_crash(case, budget, signed=True, original=False)
    body, _, logical, _ = request(budget)
    trace = AttemptEvidence(case / "attempt_evidence", case_id="CASE", request_id=rid,
                            logical_id=logical, stage="quality_v2", attempt=1,
                            request_identity=identity, request_body=body)
    trace.completed({"verified": True, "actual_supplier_bill": True})
    # A legitimate fixture signature plus a synthetic completed event cannot
    # turn reconstructed bytes into an actual provider invoice or original.
    with pytest.raises(BudgetStop, match="original_transport_evidence_required"):
        recover_cache(cache, key, budget, identity)
    assert (cache.root / (key + ".pending")).exists()
    assert not (cache.root / (key + ".json")).exists()


def test_already_cached_verified_flag_without_settled_ledger_is_rejected(tmp_path):
    case, budget = make_budget(tmp_path)
    body, identity, _, key = request(budget)
    cache = SourceModelCache(case / "shared_model_cache")
    cache.store(key, {"origin_case_id": "CASE", "request_id": "0" * 64,
                      "raw_request_identity": identity, "request_body": body,
                      "raw_provider_response": response(), "usage": usage(budget, response()),
                      "settlement": "verified"})
    with pytest.raises(BudgetStop):
        recover_cache(cache, key, budget, identity)


def test_rejected_attempts_consume_remaining_allowance_across_renderer_hashes(tmp_path):
    case, budget = make_budget(tmp_path)
    _, _, logical, _ = request(budget)
    first = budget.reserve("CASE", logical, 1, "quality_v2", 131072, 32768)
    budget.dispatch(first)
    rejection = {"provider": "DeepSeek", "model": "deepseek-flash", "http_status": 429, "reason": "provider bound 429"}
    budget.record_rejected_attempt(first, rejection)
    before = budget.snapshot("CASE")["accounted_nusd"]
    _, _, changed, _ = request(budget, content="New renderer, same window, JSON")
    assert next_action(budget, changed)["attempt"] == 2
    with pytest.raises(BudgetStop, match="retry_sequence"):
        budget.reserve("CASE", changed, 1, "quality_v2", 131072, 32768)
    second = budget.reserve("CASE", changed, 2, "quality_v2", 131072, 32768)
    budget.dispatch(second)
    budget.record_rejected_attempt(second, rejection)
    assert budget.snapshot("CASE")["accounted_nusd"] == 2 * before
    _, _, third, _ = request(budget, content="Third version JSON")
    with pytest.raises(BudgetStop, match="exhausted"):
        next_action(budget, third)
    assert len(ledger_rows(budget)) == 2


def test_reserved_before_dispatch_is_reused_only_for_exact_request(tmp_path):
    _, budget = make_budget(tmp_path)
    _, _, logical, _ = request(budget)
    rid = budget.reserve("CASE", logical, 1, "quality_v2", 131072, 32768)
    assert next_action(budget, logical) == {"action": "reuse_reserved", "request_id": rid,
                                           "attempt": 1, "attempts_used": 1}
    _, _, other, _ = request(budget, content="changed JSON renderer")
    with pytest.raises(BudgetStop, match="reserved_request_identity_drift"):
        next_action(budget, other)
    assert ledger_rows(budget)[0]["state"] == "RESERVED"


def test_presend_pending_reservation_continues_same_request_without_clearing_unknown_marker(tmp_path):
    case, budget = make_budget(tmp_path)
    body, identity, logical, key = request(budget)
    rid = budget.reserve("CASE", logical, 1, "quality_v2", 131072, 32768)
    cache = SourceModelCache(case / "shared_model_cache")
    cache.intent(key, "CASE", rid)  # Crash before budget.dispatch, no send yet.
    pending = cache.root / (key + ".pending")
    original_pending = pending.read_bytes()
    known_reserved_rid = recover_cache(cache, key, budget, identity, logical_id=logical)
    assert known_reserved_rid == rid
    assert cache.load(key, reserved_request_id=known_reserved_rid) is None
    assert pending.read_bytes() == original_pending  # Recovery did not unlink it.
    action = next_action(budget, logical)
    assert action["request_id"] == rid and action["action"] == "reuse_reserved"
    expected_rid, trace = trace_attempt(budget, "CASE", logical, action["attempt"], "quality_v2", identity, body)
    assert expected_rid == rid
    budget.dispatch(rid)
    transport = PlannerFixture()
    raw = send_transport(transport, "DeepSeek", body, trace)
    value = {"origin_case_id": "CASE", "request_id": rid, "raw_request_identity": identity,
             "request_body": body, "raw_provider_response": raw, "usage": usage(budget, raw)}
    cache.capture_raw(key, value)
    budget.settle(rid, value["usage"])
    cache.store(key, {**value, "settlement": "verified"})
    assert transport.sends == 1 and len(ledger_rows(budget)) == 1
    assert ledger_rows(budget)[0]["attempt"] == 1 and ledger_rows(budget)[0]["state"] == "SETTLED"
    assert not pending.exists()


@pytest.mark.parametrize("mismatch", ["identity", "logical"])
def test_presend_reservation_cannot_be_reused_for_different_identity_or_lineage(tmp_path, mismatch):
    case, budget = make_budget(tmp_path)
    _, identity, logical, key = request(budget)
    rid = budget.reserve("CASE", logical, 1, "quality_v2", 131072, 32768)
    cache = SourceModelCache(case / "shared_model_cache")
    cache.intent(key, "CASE", rid)
    if mismatch == "identity":
        identity = {**identity, "body_sha256": "f" * 64}
    else:
        logical = logical.replace("PMC123", "PMC456")
    with pytest.raises(BudgetStop):
        recover_cache(cache, key, budget, identity, logical_id=logical)
    assert (cache.root / (key + ".pending")).exists()
    assert ledger_rows(budget)[0]["state"] == "RESERVED"


def test_dispatched_pending_remains_unknown_and_cannot_use_presend_recovery(tmp_path):
    case, budget = make_budget(tmp_path)
    _, identity, logical, key = request(budget)
    rid = budget.reserve("CASE", logical, 1, "quality_v2", 131072, 32768)
    cache = SourceModelCache(case / "shared_model_cache")
    cache.intent(key, "CASE", rid)
    budget.dispatch(rid)
    before = ledger_rows(budget)
    known_reserved_rid = recover_cache(cache, key, budget, identity, logical_id=logical)
    assert known_reserved_rid is None
    with pytest.raises(BudgetStop, match="unreconciled_prior_dispatch"):
        cache.load(key, reserved_request_id=known_reserved_rid)
    with pytest.raises(BudgetStop, match="unknown_lineage_send"):
        next_action(budget, logical)
    assert ledger_rows(budget) == before


def test_new_unknown_send_also_blocks_dispatching_an_existing_unrelated_reservation(tmp_path):
    _, budget = make_budget(tmp_path)
    _, _, logical, _ = request(budget)
    first = budget.reserve("CASE", logical, 1, "quality_v2", 131072, 32768)
    unrelated = "quality_v2:PMC456_window_other:" + "f" * 64
    reserved = budget.reserve("CASE", unrelated, 1, "quality_v2", 131072, 32768)
    budget.dispatch(first)  # Its receipt is now unknown; no explicit isolation.
    with pytest.raises(BudgetStop):
        budget.dispatch(reserved)
    assert next(row for row in ledger_rows(budget) if row["request_id"] == reserved)["state"] == "RESERVED"


class PlannerFixture:
    fixture = True
    def __init__(self):
        self.sends = 0
    def send(self, provider, body):
        self.sends += 1
        return response()


def test_prepared_write_failure_precedes_real_client_reservation_and_send(tmp_path, monkeypatch):
    case, budget = make_budget(tmp_path)
    transport = PlannerFixture()
    client = PlannerClient(budget, transport, case / "planner_cache", lambda: True)
    def disk_full(self):
        raise OSError("simulated durable prepared write failure")
    monkeypatch.setattr(AttemptEvidence, "prepared", disk_full)
    with pytest.raises(OSError, match="prepared write failure"):
        client.extract_json("Return JSON")
    assert transport.sends == 0 and ledger_rows(budget) == []


def test_real_planner_client_reuses_presend_reservation_without_new_fee(tmp_path):
    case, budget = make_budget(tmp_path)
    transport = PlannerFixture()
    client = PlannerClient(budget, transport, case / "planner_cache", lambda: True)
    model = budget.models["planner"]
    body = {"model": model["model"], "messages": [{"role": "user", "content": "Return JSON"}],
            "response_format": {"type": "json_object"}, "max_tokens": model["max_output_tokens"]}
    logical = "planner:" + digest({"provider": model["provider"], "body": body})
    rid = budget.reserve("CASE", logical, 1, "planner", 131072, 32768)
    assert client.extract_json("Return JSON") == {"result": "ok"}
    assert transport.sends == 1
    rows = ledger_rows(budget)
    assert len(rows) == 1 and rows[0]["request_id"] == rid and rows[0]["state"] == "SETTLED"
    assert client.extract_json("Return JSON") == {"result": "ok"}
    assert transport.sends == 1


def evidence_files(case):
    root=case/'attempt_evidence'
    return {str(p.relative_to(root)):p.read_bytes() for p in root.rglob('*') if p.is_file()}


@pytest.mark.parametrize('captured',[True,False])
def test_redacted_source_token_request_recovers_from_authenticated_exact_body(tmp_path,captured):
    from code_engine.orchestration.pilot_attempt_evidence import read_verified
    case,budget=make_budget(tmp_path)
    cache,key,identity,rid,value=settled_crash(case,budget,signed=True,captured=captured,
        content='Source token: SRC-OPAQUE-123\nReturn JSON for the source.')
    evidence=read_verified(case/'attempt_evidence',rid,expected_identity=identity)
    assert evidence['verified_transport_original'] is True
    assert evidence['request_material_original'] is False
    traces_before=evidence_files(case);ledger_before=ledger_rows(budget)
    kwargs={} if captured else {'request_body':value['request_body']}
    recover_cache(cache,key,budget,identity,**kwargs)
    restored=cache.load(key)
    assert restored['request_body']==value['request_body']
    assert restored['raw_provider_response']==value['raw_provider_response']
    recover_cache(cache,key,budget,identity,request_body=value['request_body'])
    assert ledger_rows(budget)==ledger_before
    assert evidence_files(case)==traces_before


def test_redacted_trace_without_exact_request_material_stays_pending(tmp_path):
    case,budget=make_budget(tmp_path)
    cache,key,identity,rid,value=settled_crash(case,budget,signed=True,captured=False,
        content='Source token: SRC-OPAQUE-123\nReturn JSON.')
    before=ledger_rows(budget)
    with pytest.raises(BudgetStop):recover_cache(cache,key,budget,identity)
    assert (cache.root/(key+'.pending')).exists()
    assert not (cache.root/(key+'.json')).exists()
    assert ledger_rows(budget)==before


@pytest.mark.parametrize('mismatch',['body','identity','captured_body','captured_request_id'])
def test_redacted_recovery_rejects_forged_candidate_material(tmp_path,mismatch):
    import copy
    case,budget=make_budget(tmp_path)
    cache,key,identity,rid,value=settled_crash(case,budget,signed=True,captured=True,
        content='Source token: SRC-OPAQUE-123\nReturn JSON.')
    body=copy.deepcopy(value['request_body'])
    if mismatch=='body':body['messages'][0]['content']='Source token: FORGED\nReturn JSON.'
    elif mismatch=='identity':identity={**identity,'endpoint':'https://forged.invalid'}
    elif mismatch=='captured_body':
        value['request_body']['messages'][0]['content']='Source token: FORGED\nReturn JSON.'
        cache.capture_raw(key,value)
    else:
        value['request_id']='forged';cache.capture_raw(key,value)
    traces_before=evidence_files(case);before=ledger_rows(budget)
    with pytest.raises((BudgetStop,ValueError)):
        recover_cache(cache,key,budget,identity,request_body=body)
    assert ledger_rows(budget)==before
    assert evidence_files(case)==traces_before
    assert (cache.root/(key+'.pending')).exists()
    assert not (cache.root/(key+'.json')).exists()


@pytest.mark.parametrize('original',[True,False])
def test_exact_candidate_body_cannot_recover_unsettled_or_unoriginal_response(tmp_path,original):
    from code_engine.research.reconciliation import recover_settled_response, inspect_request
    case,budget=make_budget(tmp_path)
    body,identity,logical,key=request(budget,content='Source token: SRC-OPAQUE-123\nReturn JSON.')
    rid=budget.reserve('CASE',logical,1,'quality_v2',131072,32768)
    budget.dispatch(rid)
    trace=AttemptEvidence(case/'attempt_evidence',case_id='CASE',request_id=rid,logical_id=logical,
                          stage='quality_v2',attempt=1,request_identity=identity,request_body=body)
    trace.prepared();trace.received_http(200,{},canonical(response()).encode(),original_provider_bytes=original)
    before=ledger_rows(budget)
    with pytest.raises(BudgetStop):
        recover_settled_response(budget,rid,evidence_root=case/'attempt_evidence',
                                 expected_identity=identity,request_body=body)
    assert not inspect_request(budget,rid,evidence_root=case/'attempt_evidence',expected_identity=identity)['can_settle']
    assert ledger_rows(budget)==before


def test_secret_redaction_and_original_trace_are_preserved_during_reconstruction(tmp_path,monkeypatch):
    from code_engine.orchestration.pilot_attempt_evidence import read_verified
    secret='sk-actual-sensitive-test-key-123456'
    monkeypatch.setenv('OPENAI_API_KEY',secret)
    case,budget=make_budget(tmp_path)
    cache,key,identity,rid,value=settled_crash(case,budget,signed=True,captured=False,
        content='Source token: SRC-OPAQUE-123\nSensitive '+secret+'\nReturn JSON.')
    before=evidence_files(case)
    assert all(secret.encode() not in raw for raw in before.values())
    recover_cache(cache,key,budget,identity,request_body=value['request_body'])
    assert evidence_files(case)==before
    evidence=read_verified(case/'attempt_evidence',rid,expected_identity=identity)
    assert evidence['request_material_original'] is False
    assert all(secret.encode() not in raw for raw in evidence_files(case).values())


def test_redacted_body_reconstruction_cannot_upgrade_reconstructed_response(tmp_path):
    case,budget=make_budget(tmp_path)
    cache,key,identity,rid,value=settled_crash(case,budget,signed=True,captured=False,original=False,
        content='Source token: SRC-OPAQUE-123\nReturn JSON.')
    before=ledger_rows(budget)
    with pytest.raises(BudgetStop,match='original_transport_evidence_required'):
        recover_cache(cache,key,budget,identity,request_body=value['request_body'])
    assert ledger_rows(budget)==before
    assert (cache.root/(key+'.pending')).exists()
    assert not (cache.root/(key+'.json')).exists()


@pytest.mark.parametrize('state',['RESERVED','CACHED'])
def test_current_prepared_body_must_match_identity_before_any_cache_or_reservation_reuse(tmp_path,state):
    case,budget=make_budget(tmp_path)
    if state=='CACHED':
        cache,key,identity,_,_=settled_crash(case,budget,signed=True)
        recover_cache(cache,key,budget,identity)
    else:
        _,identity,logical,key=request(budget)
        rid=budget.reserve('CASE',logical,1,'quality_v2',131072,32768)
        cache=SourceModelCache(case/'shared_model_cache');cache.intent(key,'CASE',rid)
    before=ledger_rows(budget)
    cache_before={p.name:p.read_bytes() for p in cache.root.glob('*') if p.is_file()}
    with pytest.raises(BudgetStop,match='current_request_body_identity_mismatch'):
        recover_cache(cache,key,budget,identity,request_body={'model':'forged'})
    assert ledger_rows(budget)==before
    assert {p.name:p.read_bytes() for p in cache.root.glob('*') if p.is_file()}==cache_before
