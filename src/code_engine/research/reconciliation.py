"""Case-bound dispatch quarantine and evidence-only recovery.

Quarantine is an owner decision to leave a reservation unresolved, never a
supplier receipt or a scientific permission.  Only the local CLI executor calls
``issue``; ordinary JSON flags are deliberately not authorization inputs.
Constructing or inspecting this object does not create files or change a ledger.
"""
from __future__ import annotations

from decimal import Decimal
from pathlib import Path
import hashlib
import hmac
import json
import os
import re
import sqlite3

from code_engine.orchestration.pilot_budget import BudgetStop, cost_nusd
from .storage import atomic, canonical, digest, file_hash, lock

UNKNOWN = frozenset(("DISPATCHED", "UNVERIFIABLE_SPEND"))
CONTRACT = "research-request-isolation-v1"


class QuarantinedWork(BudgetStop):
    """The entire publication remains quarantined, including new renderers."""


def source_aliases(identity):
    """Conservative stable publication IDs; no fuzzy or semantic matching."""
    if not isinstance(identity, dict):
        raise BudgetStop("source_identity_required")
    aliases = {}
    for kind in ("pmid", "pmcid", "doi"):
        value = identity.get(kind)
        if value is None or value == "":
            continue
        value = str(value).strip()
        if kind == "pmid":
            if not re.fullmatch(r"[1-9][0-9]*", value):
                raise BudgetStop("invalid_publication_pmid")
        elif kind == "pmcid":
            value = value.upper()
            if not re.fullmatch(r"PMC[1-9][0-9]*", value):
                raise BudgetStop("invalid_publication_pmcid")
        else:
            value = re.sub(r"^(?:https?://(?:dx\.)?doi\.org/|doi:\s*)", "", value, flags=re.I).lower()
            if not re.fullmatch(r"10\.[0-9]{4,9}/\S+", value):
                raise BudgetStop("invalid_publication_doi")
        aliases[kind] = value
    if not aliases:
        raise BudgetStop("stable_publication_identity_required")
    return aliases


def _inside(path, root):
    path = Path(path).resolve()
    if not path.is_relative_to(root):
        raise BudgetStop("recovery_artifact_outside_case")
    return path


def _read(path):
    try:
        return json.loads(Path(path).read_text())
    except (OSError, ValueError, TypeError) as error:
        raise BudgetStop("recovery_artifact_missing_or_invalid") from error


def ledger_rows(budget):
    """Read the existing SQLite file without invoking a write transaction."""
    try:
        with sqlite3.connect(Path(budget.path).resolve().as_uri() + "?mode=ro", uri=True) as db:
            db.row_factory = sqlite3.Row
            fingerprint = db.execute("SELECT value FROM metadata WHERE key='config_hash'").fetchone()
            if fingerprint is None or fingerprint[0] != budget.fingerprint:
                raise BudgetStop("recovery_budget_fingerprint_mismatch")
            return [dict(row) for row in db.execute(
                "SELECT * FROM requests WHERE case_id=? ORDER BY request_id", (budget.case_id,))]
    except sqlite3.Error as error:
        raise BudgetStop("recovery_ledger_unreadable") from error


def _row(budget, request_id):
    rows = [row for row in ledger_rows(budget) if row["request_id"] == request_id]
    if len(rows) != 1:
        raise BudgetStop("recovery_request_not_in_case")
    return rows[0]


def _verified_download_projection(case_root, downloaded, artifact, source_hash):
    """Recognize a pinned local view only through its verified original XML.

    Selection packages bind the blinded view, whereas the download ledger binds
    the unprojected article. Neither hash is interchangeable with the other.
    This read-only check grants quarantine only, never scientific authority.
    """
    from .blind_source_projection import verify_projection, OWN_IDENTITY_VERSION, TABLE_IDENTITY_VERSION

    root = case_root / "source_views"
    for candidate in root.glob("*/article_text.json"):
        candidate = _inside(candidate, root)
        if file_hash(candidate) != source_hash:
            continue
        projected = _read(candidate)
        if projected.get("blinding_projection_version") not in (OWN_IDENTITY_VERSION, TABLE_IDENTITY_VERSION):
            raise BudgetStop("isolation_source_projection_contract_required")
        original, mapping = verify_projection(projected)
        handoff = artifact["handoff"]
        if (source_aliases(projected) != source_aliases(downloaded)
                or Path(original["original_xml_path"]).resolve() != Path(downloaded["original_xml_path"]).resolve()
                or original["original_xml_sha256"] != downloaded["original_xml_sha256"]
                or mapping["handoff_sha256"] != handoff["sha256"]
                or file_hash(handoff["path"]) != handoff["sha256"]):
            raise BudgetStop("isolation_source_projection_lineage_drift")
        return
    raise BudgetStop("isolation_source_download_hash_drift")


def _validated_source_lineage(case_root, source):
    """Bind package aliases to the original verified download, not CLI claims."""
    aliases = source_aliases(source["identity"])
    path = case_root / "downloads.sqlite"
    try:
        with sqlite3.connect(path.as_uri() + "?mode=ro", uri=True) as db:
            db.row_factory = sqlite3.Row
            matches = list(db.execute("SELECT s.* FROM slots s JOIN aliases a ON s.id=a.id WHERE a.alias=?",
                                      ("pmcid:" + aliases["pmcid"],)))
            if len(matches) != 1 or matches[0]["state"] != "AVAILABLE":
                raise BudgetStop("isolation_verified_source_download_required")
            artifact = json.loads(matches[0]["artifact"])
            source_hash = source["source_sha256"]
            if file_hash(artifact["article_path"]) != artifact.get("source_sha256"):
                raise BudgetStop("isolation_source_download_hash_drift")
            article = _read(artifact["article_path"])
            if source_aliases(article) != aliases:
                raise BudgetStop("isolation_source_alias_mismatch")
            if artifact["source_sha256"] != source_hash:
                _verified_download_projection(case_root, article, artifact, source_hash)
    except (OSError, sqlite3.Error, KeyError, ValueError) as error:
        raise BudgetStop("isolation_verified_source_lineage_required") from error
    return aliases


def stable_logical_id(logical_id):
    """Keep stage/window identity while removing only the terminal raw digest."""
    prefix, separator, suffix = logical_id.rpartition(":")
    return prefix if separator and re.fullmatch(r"[0-9a-f]{64}", suffix) else logical_id


def attempt_action(budget, logical_id):
    """Plan a continuation without reserving, sending, deleting, or settling.

    Every stored row consumes one existing attempt. A pre-dispatch reservation
    can be reused only for the *exact* logical ID; a renderer change cannot
    reinterpret it as permission for a different request.
    """
    rows = [row for row in ledger_rows(budget)
            if stable_logical_id(row["logical_id"]) == stable_logical_id(logical_id)]
    rows.sort(key=lambda row: (row["attempt"], row["request_id"]))
    if any(row["state"] in UNKNOWN for row in rows):
        return {"action": "blocked", "reason": "unknown_lineage_send", "attempts_used": len(rows)}
    reserved = [row for row in rows if row["state"] == "RESERVED"]
    if reserved:
        if len(reserved) != 1 or reserved[0]["logical_id"] != logical_id:
            return {"action": "blocked", "reason": "reserved_request_identity_drift", "attempts_used": len(rows)}
        return {"action": "reuse_reserved", "request_id": reserved[0]["request_id"],
                "attempt": reserved[0]["attempt"], "attempts_used": len(rows)}
    exact_settled = [row for row in rows if row["state"] == "SETTLED" and row["logical_id"] == logical_id]
    if exact_settled:
        return {"action": "recover_settled", "request_id": exact_settled[-1]["request_id"],
                "attempt": exact_settled[-1]["attempt"], "attempts_used": len(rows)}
    if len(rows) >= budget.config["max_attempts"]:
        return {"action": "exhausted", "reason": "retry_limit", "attempts_used": len(rows)}
    return {"action": "retry" if rows else "first_attempt", "attempt": len(rows) + 1,
            "attempts_used": len(rows)}


class IsolationRegistry:
    """Authenticated append-only quarantines for one existing research Case."""

    def __init__(self, case_root, budget):
        self.case_root = Path(case_root).resolve()
        self.budget = budget
        self.root = self.case_root / "request_recovery"
        if Path(budget.path).resolve().parent != self.case_root:
            raise BudgetStop("recovery_case_ledger_root_mismatch")

    def _key(self, *, create=False):
        path = self.root / ".issuer_key"
        if create and not path.exists():
            # The caller holds the registry lock. A missing key must never be
            # silently replaced if authorization records already exist.
            if any(self.root.glob("*.isolation.json")):
                raise BudgetStop("isolation_signing_key_missing")
            fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(fd, "wb") as stream:
                stream.write(os.urandom(32)); stream.flush(); os.fsync(stream.fileno())
        try:
            if path.is_symlink() or path.stat().st_mode & 0o077:
                raise BudgetStop("isolation_signing_key_permissions")
            key = path.read_bytes()
            if len(key) != 32:
                raise BudgetStop("isolation_signing_key_invalid")
            return key
        except OSError as error:
            raise BudgetStop("isolation_signing_key_missing") from error

    @staticmethod
    def _mac(key, payload):
        return hmac.new(key, canonical(payload).encode(), hashlib.sha256).hexdigest()

    def issue(self, request_id, *, pending_path, sealed_run, source_package,
              owner_authorization_ref):
        """Local controlled CLI entrypoint, following explicit owner approval.

        The owner reference is audit provenance only. The source aliases are
        derived from the sealed execution package, never supplied as permission
        flags by a JSON document. This leaves every ledger and pending byte intact.
        """
        row = _row(self.budget, request_id)
        if row["state"] not in UNKNOWN or row["charged"] is not None:
            raise BudgetStop("isolation_requires_unknown_unsettled_request")
        if not isinstance(owner_authorization_ref, str) or not owner_authorization_ref.strip():
            raise BudgetStop("explicit_owner_isolation_authorization_required")
        raw_digest = row["logical_id"].rsplit(":", 1)[-1]
        if not re.fullmatch(r"[0-9a-f]{64}", raw_digest):
            raise BudgetStop("isolation_exact_request_identity_required")
        pending_path = _inside(pending_path, self.case_root)
        expected = self.case_root / "shared_model_cache" / ("raw_v1_" + raw_digest + ".pending")
        if pending_path != expected or _read(pending_path) != {"case_id": self.budget.case_id, "request_id": request_id}:
            raise BudgetStop("isolation_pending_binding_mismatch")
        sealed_run = _inside(sealed_run, self.case_root / "runs")
        report_path, state_path = sealed_run / "report.json", sealed_run / "state.json"
        seal = _read(sealed_run / "sealed.json")
        if seal.get("report_sha256") != file_hash(report_path) or seal.get("state_sha256") != file_hash(state_path):
            raise BudgetStop("isolation_run_seal_mismatch")
        report = _read(report_path)
        costs = report.get("costs", {})
        if (report.get("case_id") != self.budget.case_id or costs.get("config_sha256") != self.budget.fingerprint
                or row not in costs.get("requests", [])):
            raise BudgetStop("isolation_sealed_request_binding_mismatch")
        source_package = _inside(source_package, self.case_root)
        work_root = report.get("exhaustive", {}).get("work_directory")
        if not work_root or not source_package.is_relative_to(_inside(work_root, self.case_root / "exhaustive")):
            raise BudgetStop("isolation_source_package_not_in_sealed_execution")
        package = _read(source_package)
        if (package.get("case_id") != self.budget.case_id
                or package.get("package_sha256") != digest({k: v for k, v in package.items() if k != "package_sha256"})
                or row not in package.get("costs", {}).get("requests", [])):
            raise BudgetStop("isolation_source_package_mismatch")
        # Every matching source must agree. A multi-source package cannot use an
        # arbitrary source to quarantine unrelated work and release this send.
        sources = [source for source in package.get("sources", [])
                   if source.get("identity", {}).get("pmcid")
                   and re.search(r"(?:^|:)" + re.escape(source["identity"]["pmcid"]) + r"(?:_|:|$)", row["logical_id"])]
        if len(sources) != 1 or not sources[0].get("source_sha256"):
            raise BudgetStop("isolation_publication_lineage_unresolved")
        identity = _validated_source_lineage(self.case_root, sources[0])
        pins = [{"path": str(path), "sha256": file_hash(path)} for path in
                (pending_path, sealed_run / "sealed.json", report_path, state_path, source_package)]
        payload = {"contract": CONTRACT, "case_id": self.budget.case_id,
                   "budget_sha256": self.budget.fingerprint, "request": row,
                   "raw_request_identity_sha256": raw_digest,
                   "source_identity": identity, "source_sha256": sources[0]["source_sha256"],
                   "pins": pins, "owner_authorization_ref": owner_authorization_ref,
                   "supplier_settlement": False, "scientific_authorization": False}
        self.root.mkdir(parents=True, exist_ok=True)
        with lock(self.root / ".issuer.lock"):
            path = self.root / (request_id + ".isolation.json")
            if path.exists():
                existing = self.validated()
                value = next((item for item in existing if item["request"]["request_id"] == request_id), None)
                if value != payload:
                    raise BudgetStop("isolation_authorization_is_immutable")
                return value
            key = self._key(create=True)
            atomic(path, {"payload": payload, "signature": self._mac(key, payload)})
        return payload

    def validated(self):
        paths = sorted(self.root.glob("*.isolation.json")) if self.root.exists() else []
        if not paths:
            return []
        key = self._key()
        rows = {row["request_id"]: row for row in ledger_rows(self.budget)}
        records = []
        for path in paths:
            envelope = _read(path)
            payload, signature = envelope.get("payload"), envelope.get("signature")
            if not isinstance(payload, dict) or not isinstance(signature, str) or not hmac.compare_digest(signature, self._mac(key, payload)):
                raise BudgetStop("isolation_signature_invalid")
            if (payload.get("contract") != CONTRACT or payload.get("case_id") != self.budget.case_id
                    or payload.get("budget_sha256") != self.budget.fingerprint
                    or payload.get("supplier_settlement") is not False
                    or payload.get("scientific_authorization") is not False):
                raise BudgetStop("isolation_case_or_contract_mismatch")
            row = payload.get("request", {})
            if path.stem != row.get("request_id", "") + ".isolation" or rows.get(row.get("request_id")) != row:
                raise BudgetStop("isolation_ledger_drift")
            if row.get("state") not in UNKNOWN or row.get("charged") is not None:
                raise BudgetStop("isolation_unknown_reservation_required")
            for pin in payload.get("pins", []):
                pin_path = _inside(pin["path"], self.case_root)
                try:
                    valid = file_hash(pin_path) == pin["sha256"]
                except OSError as error:
                    raise BudgetStop("isolation_pinned_artifact_missing") from error
                if not valid:
                    raise BudgetStop("isolation_pinned_artifact_drift")
            source_aliases(payload["source_identity"])
            records.append(payload)
        return records

    def blocking_unknown_nusd(self):
        isolated = {record["request"]["request_id"] for record in self.validated()}
        return sum(row["reserved"] for row in ledger_rows(self.budget)
                   if row["state"] in UNKNOWN and row["request_id"] not in isolated)

    def assert_source_allowed(self, identity):
        aliases = source_aliases(identity)
        for record in self.validated():
            original = record["source_identity"]
            if any(original.get(key) == value for key, value in aliases.items()):
                raise QuarantinedWork("publication_lineage_quarantined:" + record["request"]["request_id"])

    def assert_logical_allowed(self, logical_id):
        """A second guard for exact legacy PMCID keys, not an alias substitute."""
        for record in self.validated():
            pmcid = record["source_identity"].get("pmcid")
            if pmcid and re.search(r"(?:^|:)" + re.escape(pmcid) + r"(?:_|:|$)", logical_id):
                raise QuarantinedWork("publication_lineage_quarantined:" + record["request"]["request_id"])


def _verified_response(budget, request_id, evidence_root, expected_identity=None, *, request_body=None):
    from code_engine.orchestration.pilot_attempt_evidence import read_verified
    if Path(evidence_root).resolve() != Path(budget.path).resolve().parent / "attempt_evidence":
        raise BudgetStop("reconciliation_controlled_evidence_root_required")
    row = _row(budget, request_id)
    evidence = read_verified(evidence_root, request_id, expected_identity=expected_identity)
    binding = evidence["binding"]
    identity = evidence["request_identity"]
    body = evidence["request_body"]
    # Redaction is intentional and immutable. Reconstruct only an in-memory
    # request from exact candidate bytes authenticated by the original HMAC
    # binding, never from a cache's self-reported verification flag.
    if request_body is not None:
        if (expected_identity is None or not isinstance(request_body, dict)
                or digest(expected_identity) != binding.get("request_identity_sha256")
                or digest(request_body) != binding.get("request_body_sha256")
                or expected_identity.get("body_sha256") != digest(request_body)):
            raise BudgetStop("recovery_original_request_binding_mismatch")
        identity = expected_identity
        body = request_body
        evidence = {**evidence, "request_identity": identity, "request_body": body,
                    "request_material_authenticated_reconstruction": not evidence["request_material_original"]}
    model = budget.models[row["model_key"]]
    raw_bound = row["logical_id"].endswith(":" + digest(identity))
    planner_bound = (row["model_key"] == "planner" and row["logical_id"] == "planner:" +
                     digest({"provider": model["provider"], "body": body}))
    if (binding.get("case_id") != budget.case_id or binding.get("request_id") != request_id
            or binding.get("logical_id") != row["logical_id"] or binding.get("attempt") != row["attempt"]
            or binding.get("stage") != row["model_key"]
            or binding.get("request_identity_sha256") != digest(identity)
            or binding.get("request_body_sha256") != digest(body)
            or identity.get("body_sha256") != digest(body) or not (raw_bound or planner_bound)):
        raise BudgetStop("reconciliation_transport_binding_mismatch")
    if evidence.get("verified_transport_original") is not True or not (evidence.get("request_material_original") is True or evidence.get("request_material_authenticated_reconstruction") is True):
        raise BudgetStop("reconciliation_original_transport_evidence_required")
    raw = evidence.get("raw_provider_response")
    response = evidence.get("response", {})
    if (not isinstance(raw, dict) or response.get("http_status") != 200
            or identity.get("provider", "").casefold() != model["provider"].casefold()
            or body.get("model") != model["model"] or raw.get("model") != model["model"]):
        raise BudgetStop("reconciliation_provider_identity_or_status_mismatch")
    usage = raw.get("usage") or {}
    i, o = usage.get("prompt_tokens"), usage.get("completion_tokens")
    if (type(i) is not int or type(o) is not int or min(i, o) < 0
            or i > model["max_input_tokens"] or o > model["max_output_tokens"]):
        raise BudgetStop("reconciliation_verified_usage_required")
    amount = cost_nusd(i, o, model)
    if amount > row["reserved"]:
        raise BudgetStop("reconciliation_usage_exceeds_reservation")
    if row["state"] == "SETTLED" and (row["charged"], row["input_tokens"], row["output_tokens"]) != (amount, i, o):
        raise BudgetStop("reconciliation_settled_usage_drift")
    return row, evidence, {"provider": model["provider"], "model": model["model"],
                           "input_tokens": i, "output_tokens": o,
                           "cost_usd": str(Decimal(amount) / 10**9)}, amount


def inspect_request(budget, request_id, *, evidence_root=None, expected_identity=None):
    """Read-only default for CLI reconciliation. No owner assertion settles spend."""
    row = _row(budget, request_id)
    result = {"request": row, "case_id": budget.case_id, "budget_sha256": budget.fingerprint,
              "can_settle": False, "ledger_changed": False}
    if evidence_root is None:
        return {**result, "reason": "verified_transport_evidence_required"}
    try:
        _, evidence, usage, amount = _verified_response(budget, request_id, evidence_root, expected_identity)
    except (BudgetStop, OSError, ValueError, KeyError, TypeError) as error:
        return {**result, "reason": str(error)}
    return {**result, "can_settle": row["state"] in ("DISPATCHED", "SETTLED"),
            "usage": usage, "charged_nusd": amount, "evidence_binding": evidence["binding"]}


def reconcile_request(budget, request_id, *, evidence_root, expected_identity=None, apply=False):
    """A verified replay is idempotent; applying requires an explicit CLI action.

    UNVERIFIABLE_SPEND retains its global budget block until a higher-level
    controlled executor validates all unknowns; this function never clears it.
    """
    if not apply:
        return inspect_request(budget, request_id, evidence_root=evidence_root, expected_identity=expected_identity)
    # Serialize competing reconciliation CLIs. SQLite serializes settlement,
    # but this lock also makes a second successful reconciliation an idempotent
    # read instead of a duplicate-settle error.
    with lock(str(budget.path) + ".reconcile.lock"):
        row, evidence, usage, amount = _verified_response(budget, request_id, evidence_root, expected_identity)
        if row["state"] == "SETTLED":
            changed = False
        elif row["state"] == "DISPATCHED":
            budget.settle(request_id, usage)
            changed = True
        else:
            raise BudgetStop("reconciliation_requires_dispatched_or_settled_request")
    return {"request_id": request_id, "state": "SETTLED", "charged_nusd": amount,
            "ledger_changed": changed, "usage": usage, "evidence_binding": evidence["binding"]}


def recover_settled_response(budget, request_id, *, evidence_root, expected_identity=None, request_body=None):
    """Return exact authenticated response material after a cache-write crash.

    The caller writes its existing cache format under its usual request lock.
    A redacted trace can use a candidate original request body only when both
    request digests match the authenticated original binding. No trace changes.
    This primitive never dispatches, clears a pending marker, or grants review.
    """
    row, evidence, usage, amount = _verified_response(budget, request_id, evidence_root, expected_identity,
                                                       request_body=request_body)
    if (row["state"] != "SETTLED" or row["charged"] != amount
            or row["input_tokens"] != usage["input_tokens"] or row["output_tokens"] != usage["output_tokens"]):
        raise BudgetStop("recovery_verified_settled_receipt_required")
    return {"origin_case_id": budget.case_id, "request_id": request_id,
            "raw_request_identity": evidence["request_identity"], "request_body": evidence["request_body"],
            "raw_provider_response": evidence["raw_provider_response"], "usage": usage,
            "settlement": "verified", "transport_response_bytes": evidence["raw_response_bytes"]}
