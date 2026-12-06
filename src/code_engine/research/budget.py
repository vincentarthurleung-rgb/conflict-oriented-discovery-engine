"""Single-case spending authorization and accounting, reusing ModelBudget."""
from pathlib import Path
from decimal import Decimal
import json
from code_engine.orchestration.pilot_budget import ModelBudget, BudgetStop, money_nusd
from .storage import canonical, digest, file_hash, atomic, lock
from code_engine.orchestration.pilot_attempt_evidence import sanitized_exception

class ResearchBudget(ModelBudget):
    authorization_scope = "single_case_research_model_spend"

    def __init__(self, path, config, *, offline, case_id):
        if config.get("case_id") != case_id: raise BudgetStop("budget_case_mismatch")
        if type(config.get("max_dispatches")) is not int or config["max_dispatches"] < 1:
            raise BudgetStop("max_dispatches_required")
        if money_nusd(config.get("max_request_usd", "-1")) <= 0: raise BudgetStop("max_request_cost_required")
        self.case_id = case_id
        super().__init__(path, config, offline=offline)
        from .reconciliation import IsolationRegistry
        self.isolation = IsolationRegistry(Path(path).parent, self)

    def reserve(self, case_id, logical_id, attempt, model_key, input_tokens, output_tokens):
        from code_engine.orchestration.pilot_budget import cost_nusd
        if case_id != self.case_id: raise BudgetStop("budget_case_mismatch")
        with lock(str(self.path) + ".dispatch.lock"):
            snap = super().snapshot(case_id)
            self.isolation.assert_logical_allowed(logical_id)
            if self.isolation.blocking_unknown_nusd():
                raise BudgetStop("IN_FLIGHT_UNKNOWN_RECONCILIATION_REQUIRED")
            if len(snap["requests"]) >= self.config["max_dispatches"]: raise BudgetStop("max_dispatches_reached")
            if cost_nusd(input_tokens, output_tokens, self.models[model_key]) > money_nusd(self.config["max_request_usd"]):
                raise BudgetStop("single_request_cost_limit")
            return super().reserve(case_id, logical_id, attempt, model_key, input_tokens, output_tokens)

    def add_authorized_tranche(self, approval):
        raise BudgetStop("pilot_funding_tranches_cannot_fund_single_case_research")

    def dispatch(self, request_id):
        from .reconciliation import ledger_rows
        with lock(str(self.path)+'.dispatch.lock'):
            row=next((r for r in ledger_rows(self) if r['request_id']==request_id),None)
            if row is None:raise BudgetStop('dispatch_request_not_in_case')
            self.isolation.assert_logical_allowed(row['logical_id'])
            if self.isolation.blocking_unknown_nusd():raise BudgetStop('IN_FLIGHT_UNKNOWN_RECONCILIATION_REQUIRED')
            return super().dispatch(request_id)

    def _prior_attempt_count(self, db, case_id, logical_id):
        from .reconciliation import stable_logical_id
        stable = stable_logical_id(logical_id)
        return sum(stable_logical_id(row[0]) == stable for row in db.execute(
            'SELECT logical_id FROM requests WHERE case_id=?', (case_id,)))

    def snapshot(self, case_id=None):
        s = super().snapshot(case_id)
        s.update(settled_nusd=sum(r["charged"] or 0 for r in s["requests"]),
                 reserved_nusd=sum(r["reserved"] for r in s["requests"] if r["state"] in ("RESERVED","REJECTED")),
                 known_rejection_reserved_nusd=sum(r["reserved"] for r in s["requests"] if r["state"] == "REJECTED"),
                 unknown_nusd=sum(r["reserved"] for r in s["requests"] if r["state"] in ("DISPATCHED", "UNVERIFIABLE_SPEND")),
                 authorization_scope=self.authorization_scope, max_dispatches=self.config["max_dispatches"])
        s['blocking_unknown_nusd']=self.isolation.blocking_unknown_nusd()
        s['isolated_unknown_nusd']=s['unknown_nusd']-s['blocking_unknown_nusd']
        return s

class PlannerClient:
    """case_factory client: exact request/cache identities and one accounted send."""
    api_call_cost = 1

    def __init__(self, budget, transport, root, continue_work):
        self.budget = budget; self.transport = transport; self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True); self.continue_work = continue_work

    def extract_json(self, prompt, **kwargs):
        if not self.budget.offline and not getattr(self.transport,'supports_attempt_evidence_sink',False):
            raise BudgetStop('live_transport_requires_attempt_evidence_capture')
        model = self.budget.models["planner"]
        body = {"model": model["model"], "messages": [{"role": "user", "content": prompt}],
                "response_format": {"type": "json_object"}, "max_tokens": model["max_output_tokens"]}
        key = digest({"provider": model["provider"], "body": body})
        endpoint={'deepseek':'https://api.deepseek.com/v1/chat/completions','openai':'https://api.openai.com/v1/chat/completions'}[model['provider'].casefold()]
        identity={'schema_version':'exact_provider_request_v1','provider':model['provider'].casefold(),
                  'endpoint':endpoint,'body_sha256':digest(body),'fixture':self.budget.offline or bool(getattr(self.transport,'fixture',False))}
        from .paid_io import trace_attempt,send_transport,protect_result
        from .reconciliation import recover_settled_response
        with lock(self.root / (key + ".lock")):
            for attempt in range(1, self.budget.config["max_attempts"] + 1):
                trace=None
                # Preserve the original request and response byte identities. A
                # billed, malformed response may consume one authorized retry;
                # an unknown send or cache/ledger mismatch must never do so.
                stem = key if attempt == 1 else key + ".attempt-" + str(attempt)
                target = self.root / (stem + ".json")
                if target.exists():
                    record = json.loads(target.read_text())
                    if (record["body_sha256"] != digest(body)
                            or record["response_sha256"] != digest(record["response"])
                            or record["model_identity"] != model):
                        raise BudgetStop("planner_cache_identity_drift")
                    receipt = next((r for r in self.budget.snapshot(self.budget.case_id)["requests"]
                                    if r["request_id"] == record["request_id"]), None)
                    if (not receipt or receipt["state"] != "SETTLED" or receipt["attempt"] != attempt
                            or receipt["logical_id"] != "planner:" + key):
                        raise BudgetStop("planner_cache_settled_receipt_required")
                    response = record["response"]
                    from .paid_io import _validate_cached
                    from code_engine.orchestration.pilot_budget import cost_nusd
                    tokens=response.get('usage') or {}
                    usage={'provider':model['provider'],'model':model['model'],
                        'input_tokens':tokens.get('prompt_tokens'),'output_tokens':tokens.get('completion_tokens'),
                        'cost_usd':str(Decimal(receipt['charged'])/10**9)}
                    _validate_cached({'origin_case_id':self.budget.case_id,'request_id':record['request_id'],
                        'raw_request_identity':identity,'request_body':body,'raw_provider_response':response,
                        'usage':usage,'settlement':'verified'},'raw_v1_'+digest(identity),self.budget,identity,logical_id='planner:'+key)
                else:
                    if not self.continue_work(): raise BudgetStop("cancel_requested")
                    if len(canonical(body).encode()) > model["max_input_tokens"]: raise BudgetStop("planner_input_token_bound")
                    logical='planner:'+key
                    rows=[r for r in self.budget.snapshot(self.budget.case_id)['requests']
                          if r['logical_id']==logical and r['attempt']==attempt]
                    if rows and rows[0]['state']=='SETTLED':
                        restored=recover_settled_response(self.budget,rows[0]['request_id'],
                            evidence_root=Path(self.budget.path).parent/'attempt_evidence',expected_identity=identity,request_body=body)
                        response=restored['raw_provider_response'];rid=rows[0]['request_id']
                    else:
                        if rows and rows[0]['state'] not in ('RESERVED','REJECTED'):
                            raise BudgetStop('planner_unknown_dispatch_requires_reconciliation')
                        if rows and rows[0]['state']=='REJECTED':continue
                        expected_rid,trace=trace_attempt(self.budget,self.budget.case_id,logical,attempt,'planner',identity,body)
                        rid=rows[0]['request_id'] if rows else self.budget.reserve(self.budget.case_id,logical,attempt,'planner',
                            model['max_input_tokens'],model['max_output_tokens'])
                        if rid!=expected_rid:raise BudgetStop('planner_evidence_request_mismatch')
                        atomic(self.root / (stem + '.intent.json'), {'request_id':rid,'body':body,'body_sha256':digest(body)})
                        self.budget.dispatch(rid)
                        try:response=send_transport(self.transport,model['provider'],body,trace,fixture=self.budget.offline)
                        except TimeoutError as error:
                            if getattr(error,'safe_to_retry',False) and getattr(error,'http_status',None)==429:
                                self.budget.record_rejected_attempt(rid,{'provider':model['provider'],'model':model['model'],'http_status':429,'reason':sanitized_exception(error)['exception_chain'][0]['message']})
                                continue
                            raise
                        with protect_result(trace):
                            usage=response.get('usage') or {}
                            from code_engine.orchestration.pilot_budget import cost_nusd
                            i,o=usage.get('prompt_tokens'),usage.get('completion_tokens')
                            if type(i) is not int or type(o) is not int:raise BudgetStop('planner_usage_missing')
                            receipt={'provider':model['provider'],'model':response.get('model'),'input_tokens':i,'output_tokens':o,
                                     'cost_usd':str(Decimal(cost_nusd(i,o,model))/10**9)}
                            self.budget.settle(rid,receipt)
                            trace.completed('verified')
                    try:atomic(target,{'request_id':rid,'body_sha256':digest(body),'response':response,
                                   'response_sha256':digest(response),'model_identity':model})
                    except BaseException as error:
                        if trace is not None:trace.failed(error,phase='cache_write')
                        raise
                try:
                    return json.loads(response["choices"][0]["message"]["content"])
                except (json.JSONDecodeError,KeyError,TypeError,IndexError) as error:
                    if trace is not None:trace.failed(error,phase='structured_output_parse')
                    if not isinstance(error,json.JSONDecodeError) or attempt == self.budget.config['max_attempts']: raise
            raise BudgetStop("planner_retry_exhausted")

def load_budget(path, ledger, *, case_id, cli_cap, offline):
    if path is None: raise BudgetStop("AUTHORIZATION_REQUIRED: execution configuration missing")
    config = json.loads(Path(path).read_text())
    if money_nusd(config["case_cap_usd"]) > money_nusd(cli_cap):
        raise BudgetStop("configured_budget_exceeds_requested_case_cap")
    if not offline:
        ref = Path(config.get("authorization_path", ""))
        if not ref.is_file(): raise BudgetStop("AUTHORIZATION_REQUIRED: single-case approval missing")
        approval = json.loads(ref.read_text())
        if approval.get("case_id") != case_id or approval.get("approved") is not True:
            raise BudgetStop("AUTHORIZATION_REQUIRED: single-case approval not bound")
    return ResearchBudget(ledger, config, offline=offline, case_id=case_id)
