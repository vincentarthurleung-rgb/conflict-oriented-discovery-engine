"""Single-case spending authorization and accounting, reusing ModelBudget."""
from pathlib import Path
from decimal import Decimal
import json
from code_engine.orchestration.pilot_budget import ModelBudget, BudgetStop, money_nusd
from .storage import canonical, digest, file_hash, atomic, lock

class ResearchBudget(ModelBudget):
    authorization_scope = "single_case_research_model_spend"

    def __init__(self, path, config, *, offline, case_id):
        if config.get("case_id") != case_id: raise BudgetStop("budget_case_mismatch")
        if type(config.get("max_dispatches")) is not int or config["max_dispatches"] < 1:
            raise BudgetStop("max_dispatches_required")
        if money_nusd(config.get("max_request_usd", "-1")) <= 0: raise BudgetStop("max_request_cost_required")
        self.case_id = case_id
        super().__init__(path, config, offline=offline)

    def reserve(self, case_id, logical_id, attempt, model_key, input_tokens, output_tokens):
        from code_engine.orchestration.pilot_budget import cost_nusd
        if case_id != self.case_id: raise BudgetStop("budget_case_mismatch")
        with lock(str(self.path) + ".dispatch.lock"):
            snap = super().snapshot(case_id)
            if any(r["state"] in ("DISPATCHED", "UNVERIFIABLE_SPEND") for r in snap["requests"]):
                raise BudgetStop("IN_FLIGHT_UNKNOWN_RECONCILIATION_REQUIRED")
            if len(snap["requests"]) >= self.config["max_dispatches"]: raise BudgetStop("max_dispatches_reached")
            if cost_nusd(input_tokens, output_tokens, self.models[model_key]) > money_nusd(self.config["max_request_usd"]):
                raise BudgetStop("single_request_cost_limit")
            return super().reserve(case_id, logical_id, attempt, model_key, input_tokens, output_tokens)

    def add_authorized_tranche(self, approval):
        raise BudgetStop("pilot_funding_tranches_cannot_fund_single_case_research")

    def snapshot(self, case_id=None):
        s = super().snapshot(case_id)
        s.update(settled_nusd=sum(r["charged"] or 0 for r in s["requests"]),
                 reserved_nusd=sum(r["reserved"] for r in s["requests"] if r["state"] in ("RESERVED","REJECTED")),
                 known_rejection_reserved_nusd=sum(r["reserved"] for r in s["requests"] if r["state"] == "REJECTED"),
                 unknown_nusd=sum(r["reserved"] for r in s["requests"] if r["state"] in ("DISPATCHED", "UNVERIFIABLE_SPEND")),
                 authorization_scope=self.authorization_scope, max_dispatches=self.config["max_dispatches"])
        return s

class PlannerClient:
    """case_factory client: exact request/cache identities and one accounted send."""
    api_call_cost = 1

    def __init__(self, budget, transport, root, continue_work):
        self.budget = budget; self.transport = transport; self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True); self.continue_work = continue_work

    def extract_json(self, prompt, **kwargs):
        model = self.budget.models["planner"]
        body = {"model": model["model"], "messages": [{"role": "user", "content": prompt}],
                "response_format": {"type": "json_object"}, "max_tokens": model["max_output_tokens"]}
        key = digest({"provider": model["provider"], "body": body})
        with lock(self.root / (key + ".lock")):
            for attempt in range(1, self.budget.config["max_attempts"] + 1):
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
                else:
                    if not self.continue_work(): raise BudgetStop("cancel_requested")
                    if len(canonical(body).encode()) > model["max_input_tokens"]: raise BudgetStop("planner_input_token_bound")
                    rid = self.budget.reserve(self.budget.case_id, "planner:" + key, attempt, "planner",
                                              model["max_input_tokens"], model["max_output_tokens"])
                    atomic(self.root / (stem + ".intent.json"), {"request_id": rid, "body": body, "body_sha256": digest(body)})
                    self.budget.dispatch(rid)
                    # Exceptions after dispatch retain the unknown reservation.
                    response = self.transport.send(model["provider"], body)
                    usage = response.get("usage") or {}
                    from code_engine.orchestration.pilot_budget import cost_nusd
                    i, o = usage.get("prompt_tokens"), usage.get("completion_tokens")
                    if type(i) is not int or type(o) is not int: raise BudgetStop("planner_usage_missing")
                    receipt = {"provider": model["provider"], "model": response.get("model"),
                               "input_tokens": i, "output_tokens": o, "cost_usd": str(Decimal(cost_nusd(i, o, model)) / 10**9)}
                    self.budget.settle(rid, receipt)
                    atomic(target, {"request_id": rid, "body_sha256": digest(body), "response": response,
                                    "response_sha256": digest(response), "model_identity": model})
                try:
                    return json.loads(response["choices"][0]["message"]["content"])
                except json.JSONDecodeError:
                    if attempt == self.budget.config["max_attempts"]: raise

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
