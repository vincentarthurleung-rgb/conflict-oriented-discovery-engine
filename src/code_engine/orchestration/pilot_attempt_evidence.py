"""Durable transport evidence, independent of scientific review authority.

The controller invokes ``received_http`` before parsing or raising for a status.
Only the authenticated, unredacted response is eligible for reconciliation;
neither a completed event nor a provider JSON field proves billable usage.
The evidence root and its issuer key must be controlled by the executor.
"""
from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
import hashlib
import hmac
import json
import os
import re
import uuid

from code_engine.research.storage import canonical, digest, lock

VERSION = "paid_attempt_transport_evidence_v1"
_SECRET_KEY = re.compile(r"(?:authorization|api[_-]?key|access[_-]?token|refresh[_-]?token|secret|password|credential|^token$)", re.I)
_BEARER = re.compile(rb"(?i)\bBearer\s+[A-Za-z0-9._~+/=-]+")
_JSON_SECRET = re.compile(rb'(?i)("(?:api[_-]?key|access[_-]?token|refresh[_-]?token|token|authorization|password|secret|credential)"\s*:\s*")[^"\r\n]*(")')
_KEY_TOKEN = re.compile(rb"\bsk-[A-Za-z0-9_-]{8,}\b")
_ASSIGNED_SECRET = re.compile(rb"(?i)(\b(?:api[_-]?key|access[_-]?token|refresh[_-]?token|token|password|secret|credential)\s*[=:]\s*)[^\s,;&\"']+")
_AUTHORIZATION_LINE = re.compile(rb"(?i)(\bauthorization\s*:\s*)(?:Basic|Bearer)\s+[^\s,;&\"']+")
_REQUEST_HEADERS = frozenset(("x-request-id", "request-id", "x-ds-request-id", "x-amzn-requestid", "cf-ray"))


def _secrets(value):
    result = set()
    if isinstance(value, dict):
        for key, item in value.items():
            if _SECRET_KEY.search(str(key)) and isinstance(item, str) and item:
                result.add(item.encode())
            result.update(_secrets(item))
    elif isinstance(value, (list, tuple)):
        for item in value:
            result.update(_secrets(item))
    return result


def _redact_bytes(data, secrets=()):
    for secret in sorted(secrets, key=len, reverse=True):
        data = data.replace(secret, b"[REDACTED]")
    data = _BEARER.sub(b"Bearer [REDACTED]", data)
    data = _JSON_SECRET.sub(rb"\1[REDACTED]\2", data)
    data = _ASSIGNED_SECRET.sub(rb"\1[REDACTED]", data)
    data = _AUTHORIZATION_LINE.sub(rb"\1[REDACTED]", data)
    return _KEY_TOKEN.sub(b"[REDACTED]", data)


def _safe(value, secrets=()):
    if isinstance(value, dict):
        return {str(k): "[REDACTED]" if _SECRET_KEY.search(str(k)) else _safe(v, secrets) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_safe(v, secrets) for v in value]
    if isinstance(value, str):
        return _redact_bytes(value.encode(), secrets).decode()
    if value is None or isinstance(value, (bool, int, float)):
        return value
    return _safe(str(value), secrets)


def sanitized_exception(error, *, secrets=(), max_depth=8):
    """Bounded exception metadata; never traceback frames or their locals."""
    secrets = tuple(s.encode() if isinstance(s, str) else s for s in (*secrets,*(os.environ[k] for k in ('DEEPSEEK_API_KEY','OPENAI_API_KEY') if os.environ.get(k))))
    chain, seen, current = [], set(), error
    while current is not None and id(current) not in seen and len(chain) < max_depth:
        seen.add(id(current))
        chain.append({"type": type(current).__name__, "message": _safe(str(current)[:8192], secrets),
                      "relation": "cause" if current.__cause__ is not None else "context"})
        current = current.__cause__ if current.__cause__ is not None else (
            None if current.__suppress_context__ else current.__context__)
    return {"exception_chain": chain, "chain_truncated": current is not None}


def _sync_directory(path):
    descriptor = os.open(path, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0))
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


def _freeze(path, data):
    """Atomic, immutable publication; a crash can leave only an ignored temp."""
    if path.exists():
        if path.read_bytes() != data:
            raise ValueError("attempt_evidence_immutable_drift")
        return
    temp = path.with_name("." + path.name + "." + uuid.uuid4().hex)
    try:
        fd = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        try:
            os.link(temp, path)
        except FileExistsError:
            if path.read_bytes() != data:
                raise ValueError("attempt_evidence_immutable_drift")
        _sync_directory(path.parent)
    finally:
        temp.unlink(missing_ok=True)


def _key(root, *, create):
    path = root / ".issuer_key"
    if create:
        root.mkdir(parents=True, exist_ok=True)
        with lock(root / ".issuer.lock"):
            if not path.exists():
                _freeze(path, os.urandom(32))
    value = path.read_bytes()
    if len(value) != 32:
        raise ValueError("attempt_evidence_invalid_issuer_key")
    return value


def _directory(root, request_id):
    return root / "requests" / hashlib.sha256(request_id.encode()).hexdigest()


def _load(directory, key):
    events, previous = [], None
    for index, path in enumerate(sorted(directory.glob("[0-9]*.json"))):
        if path.name != f"{index:08d}.json":
            raise ValueError("attempt_evidence_chain_gap")
        row = json.loads(path.read_bytes())
        signature = row.pop("signature")
        if not hmac.compare_digest(signature, hmac.new(key, canonical(row).encode(), hashlib.sha256).hexdigest()):
            raise ValueError("attempt_evidence_invalid_signature")
        if row["previous_sha256"] != previous or row["sequence"] != index or row["schema_version"] != VERSION:
            raise ValueError("attempt_evidence_chain_drift")
        previous = digest({**row, "signature": signature})
        events.append({**row, "signature": signature})
    return events


class AttemptEvidence:
    """One paid transport attempt, with case-wide issuer and request identity."""

    def __init__(self, root, *, case_id, request_id, logical_id, stage, attempt,
                 request_identity, request_body):
        if not all(isinstance(v, str) and v for v in (case_id, request_id, logical_id, stage)):
            raise ValueError("attempt_evidence_identity_required")
        if type(attempt) is not int or attempt < 1:
            raise ValueError("attempt_evidence_positive_attempt_required")
        self.root = Path(root).resolve()
        self.request_id = request_id
        self.directory = _directory(self.root, request_id)
        self.directory.mkdir(parents=True, exist_ok=True)
        _sync_directory(self.directory.parent)
        _sync_directory(self.root)
        self.key = _key(self.root, create=True)
        self.secrets = _secrets(request_identity) | _secrets(request_body) | {os.environ[k].encode() for k in ('DEEPSEEK_API_KEY','OPENAI_API_KEY') if os.environ.get(k)}
        self.binding = {"case_id": case_id, "request_id": request_id, "logical_id": logical_id,
                        "stage": stage, "attempt": attempt, "request_identity_sha256": digest(request_identity),
                        "request_body_sha256": digest(request_body)}
        self.request = {"request_identity": _safe(request_identity, self.secrets),
                        "request_body": _safe(request_body, self.secrets)}

    def _append(self, kind, payload):
        with lock(self.directory / ".lock"):
            events = _load(self.directory, self.key)
            if events and events[0]["binding"] != self.binding:
                raise ValueError("attempt_evidence_request_binding_drift")
            for event in events:
                if event["kind"] == kind and event["payload"] == payload:
                    return self._pin(self.directory / f"{event['sequence']:08d}.json")
            if kind in ("prepared", "received_http", "completed") and any(event["kind"] == kind for event in events):
                raise ValueError("attempt_evidence_event_drift")
            if kind != "prepared" and not events:
                raise ValueError("attempt_evidence_not_prepared")
            row = {"schema_version": VERSION, "kind": kind, "binding": self.binding,
                   "sequence": len(events), "previous_sha256": digest(events[-1]) if events else None,
                   "recorded_at": datetime.now(timezone.utc).isoformat(), "payload": payload}
            row["signature"] = hmac.new(self.key, canonical(row).encode(), hashlib.sha256).hexdigest()
            path = self.directory / f"{len(events):08d}.json"
            _freeze(path, (canonical(row) + "\n").encode())
            return self._pin(path)

    @staticmethod
    def _pin(path):
        return {"path": str(path), "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}

    def prepared(self):
        return self._append("prepared", self.request)

    def received_http(self, status, headers, body, *, original_provider_bytes=True):
        """Persist before status checks or parsing; write failure must stop parsing."""
        if type(status) is not int or not 100 <= status <= 599 or not isinstance(body, bytes):
            raise ValueError("attempt_evidence_http_status_and_bytes_required")
        safe_body = _redact_bytes(body, self.secrets)
        path = self.directory / "http-body.bin"
        with lock(self.directory / ".body.lock"):
            _freeze(path, safe_body)
        original = original_provider_bytes is True and safe_body == body
        response = {"http_status": status, "provider_request_ids": {
            str(k).lower(): _safe(str(v)[:1024], self.secrets)
            for k, v in headers.items() if str(k).lower() in _REQUEST_HEADERS},
            "body": self._pin(path), "original_bytes_preserved": original,
            "representation": ("original_provider_bytes" if original else "redacted_transport_bytes"
                               if safe_body != body else "reconstructed_or_fixture_bytes")}
        return self._append("received_http", response)

    def failed(self, error, phase="dispatch"):
        """Best effort without masking the primary exception or copying locals."""
        try:
            return self._append("failed", {"phase": _safe(phase, self.secrets),
                                            **sanitized_exception(error, secrets=self.secrets)})
        except BaseException as evidence_error:
            if hasattr(error, "add_note"):
                error.add_note("Attempt evidence write failed: " + type(evidence_error).__name__)
            return None

    def completed(self, settlement, cache_pin=None):
        """An operational observation; no independent budget or science authority."""
        return self._append("completed", {"settlement": _safe(settlement, self.secrets),
                                          "cache_pin": _safe(cache_pin, self.secrets)})


def read_verified(root, request_id, *, expected_identity=None):
    """Read only. Verify issuer, full chain, request identity and response bytes.

    No issuer key is created during reads. Callers still validate provider model,
    usage and budget binding; HTTP errors and self-reported settlement grant no
    permission to release reserved funds or resend a dispatched request.
    """
    root = Path(root).resolve()
    directory = _directory(root, request_id)
    events = _load(directory, _key(root, create=False))
    if not events or events[0]["kind"] != "prepared":
        raise ValueError("attempt_evidence_missing_preparation")
    binding = events[0]["binding"]
    if binding["request_id"] != request_id or any(e["binding"] != binding for e in events):
        raise ValueError("attempt_evidence_request_binding_drift")
    if expected_identity is not None and digest(expected_identity) != binding["request_identity_sha256"]:
        raise ValueError("attempt_evidence_expected_identity_mismatch")
    response = next((e["payload"] for e in events if e["kind"] == "received_http"), None)
    if response is not None:
        path = directory / "http-body.bin"
        if response["body"]["path"] != str(path) or hashlib.sha256(path.read_bytes()).hexdigest() != response["body"]["sha256"]:
            raise ValueError("attempt_evidence_body_drift")
    request = events[0]["payload"]
    material_original = (digest(request["request_identity"]) == binding["request_identity_sha256"]
                         and digest(request["request_body"]) == binding["request_body_sha256"])
    original = response is not None and response["original_bytes_preserved"] is True
    raw_bytes = (directory / "http-body.bin").read_bytes() if original else None
    try:
        raw_response = json.loads(raw_bytes) if raw_bytes is not None else None
    except (ValueError, UnicodeError):
        raw_response = None
    return {"schema_version": VERSION, "binding": binding, "events": events, "response": response,
            "request_identity": request["request_identity"], "request_body": request["request_body"],
            "request_material_original": material_original, "raw_response_bytes": raw_bytes,
            "raw_provider_response": raw_response,
            "verified_transport_original": original,
            "scientific_authorization": False, "settlement_authorization": False}
