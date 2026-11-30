"""Run-scoped, authenticated System A review receipts; flags grant no authority."""
from contextlib import contextmanager
from contextvars import ContextVar
from pathlib import Path
import hashlib
import hmac
import json
import os

from .storage import canonical, digest, file_hash, atomic, lock
from .machine_policy import POLICY_SHA256, POLICY_ID

_CURRENT = ContextVar("system_a_machine_authority", default=None)


def current_authority():
    return _CURRENT.get()


def native_binding(row):
    formal = row.get("ExperimentalObservationV3") or row.get("formal_v3_native_payload") or row.get("fulltext_l1_v2_observation")
    core = row.get("ExperimentalCore") or row.get("experimental_core")
    if not formal or not core:
        raise ValueError("review_requires_native_core_components")
    return {"observation_id": formal["observation_id"], "formal_sha256": digest(formal), "core_sha256": digest(core)}


class MachineAuthority:
    def __init__(self, root, *, fixture=False):
        self.root = Path(root).resolve()
        self.root.mkdir(parents=True, exist_ok=True)
        self.fixture = fixture
        self.namespace = "offline_machine_review_test" if fixture else "system_a_machine_review"
        key_path = self.root / ".issuer_key"
        with lock(self.root / ".issuer.lock"):
            if not key_path.exists():
                fd = os.open(key_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
                with os.fdopen(fd, "wb") as f: f.write(os.urandom(32)); f.flush(); os.fsync(f.fileno())
            self._key = key_path.read_bytes()
        self.bindings = {}

    @contextmanager
    def active(self):
        token = _CURRENT.set(self)
        try: yield self
        finally: _CURRENT.reset(token)

    def register(self, record):
        row = json.loads(Path(record["core"]).read_text())
        binding = native_binding(row)
        source = Path(record["source"].get("origin_article_path") or record["source"]["article_path"]).resolve()
        if file_hash(source) != record["source"]["binding"]["source_sha256"]:
            raise ValueError("machine_review_source_hash_drift")
        pins = [{"path": str(source), "sha256": file_hash(source)},
                {"path": str(Path(record["core"]).resolve()), "sha256": file_hash(record["core"])},
                {"path": str(Path(record["packet"]).resolve()), "sha256": file_hash(record["packet"])}]
        value = {**binding, "source_sha256": pins[0]["sha256"], "pins": pins}
        old = self.bindings.get(binding["observation_id"])
        if old and {k:v for k,v in old.items() if k!='pins'} != {k:v for k,v in value.items() if k!='pins'}:
            raise ValueError("machine_review_observation_collision")
        self.bindings[binding["observation_id"]] = value
        return value

    def _mac(self, value):
        return hmac.new(self._key, canonical(value).encode(), hashlib.sha256).hexdigest()

    def issue(self, kind, binding, lanes, decision):
        if len(lanes) != 2 or {x["lane"] for x in lanes} != {"A", "B"}:
            raise ValueError("two_isolated_review_lanes_required")
        if lanes[0]["request_sha256"] == lanes[1]["request_sha256"]:
            raise ValueError("review_lanes_not_isolated")
        if len({x["model"] for x in lanes}) != 1:
            raise ValueError("same_model_policy_required")
        for lane in lanes:
            if lane["fixture"] != self.fixture:
                raise ValueError("review_receipt_namespace_mismatch")
            for pin in lane["pins"]:
                if file_hash(pin["path"]) != pin["sha256"]:
                    raise ValueError("machine_review_receipt_hash_drift")
        payload = {"schema_version": "system_a_machine_authorization_v1", "kind": kind,
                   "policy_id": POLICY_ID, "policy_sha256": POLICY_SHA256, "namespace": self.namespace,
                   "binding": binding, "lanes": lanes, "decision": decision, "human_gold": False}
        identity = digest(payload)
        value = {**payload, "identity": identity, "signature": self._mac(payload)}
        path = self.root / "authorizations" / (identity + ".json")
        with lock(self.root / ".issuer.lock"):
            if path.exists() and json.loads(path.read_text()) != value:
                raise ValueError("immutable_machine_authorization_drift")
            if not path.exists(): atomic(path, value)
        return {"identity": identity, "path": str(path), "sha256": file_hash(path)}

    def verify(self, pin, *, kind, binding):
        try:
            path = Path(pin["path"]).resolve()
            if path.parent != self.root / "authorizations" or file_hash(path) != pin["sha256"]: return False
            value = json.loads(path.read_text())
            signature = value.pop("signature"); identity = value.pop("identity")
            if identity != pin["identity"] or digest(value) != identity or not hmac.compare_digest(signature,self._mac(value)): return False
            if value["kind"] != kind or value["binding"] != binding or value["namespace"] != self.namespace or value["policy_sha256"] != POLICY_SHA256: return False
            for lane in value["lanes"]:
                for ref in lane["pins"]:
                    if file_hash(ref["path"]) != ref["sha256"]: return False
            for ref in binding.get("pins", []):
                if file_hash(ref["path"]) != ref["sha256"]: return False
            return value["decision"] == "approved"
        except (OSError,ValueError,KeyError,TypeError): return False

    def accepts_native(self, row):
        try:
            native = native_binding(row)
            binding = self.bindings.get(native["observation_id"])
            if not binding or any(binding[k] != v for k,v in native.items()): return False
            return self.verify(row.get("machine_review_authorization") or {}, kind="core", binding=binding)
        except (ValueError,KeyError,TypeError): return False
