"""Local durable Research Run control; no science or network lives here."""
from __future__ import annotations
from contextlib import contextmanager
from pathlib import Path
from datetime import datetime, timezone
import fcntl, hashlib, json, os, re, sqlite3, uuid

MAX_DOWNLOADS = 499  # historical bounded contract only

def exhaustive(controls):
    return controls.get("coverage_mode") == "exhaustive"

def validate_controls(controls):
    goal=controls.get('research_goal')
    if goal is not None and goal not in ('question-answer-first-v1','full-scientific-chain'):
        raise ValueError('unknown_research_goal')
    if goal=='question-answer-first-v1' and controls.get('execution_profile')!='machine-reviewed-v2':
        raise ValueError('question_answer_first_requires_v2_profile')
    if exhaustive(controls):
        if any(controls.get(k) is not None for k in ("max_downloads", "max_deep_papers", "max_pairs")):
            raise ValueError("exhaustive_mode_forbids_selection_caps_use_bounded_mode")
        if type(controls.get("batch_size", 20)) is not int or controls.get("batch_size", 20) < 1:
            raise ValueError("positive_batch_size_required")
    else:
        if type(controls.get("max_downloads")) is not int or not 1 <= controls["max_downloads"] <= MAX_DOWNLOADS:
            raise ValueError("max_downloads_must_be_1_to_499")
        if any(type(controls.get(k)) is not int or controls[k] < 0 for k in ("max_deep_papers", "max_pairs")):
            raise ValueError("negative_processing_capacity")

def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))

def digest(value):
    return hashlib.sha256(canonical(value).encode()).hexdigest()

def file_hash(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()

def ident(value):
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,119}", value):
        raise ValueError("invalid_case_or_run_id")
    return value

def atomic(path, value):
    path = Path(path); path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name("." + path.name + "." + uuid.uuid4().hex)
    with temp.open("x") as stream:
        stream.write(canonical(value) + "\n"); stream.flush(); os.fsync(stream.fileno())
    os.replace(temp, path)

@contextmanager
def lock(path, *, blocking=True):
    path = Path(path); path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a") as stream:
        fcntl.flock(stream, fcntl.LOCK_EX | (0 if blocking else fcntl.LOCK_NB))
        yield

class RunStore:
    def __init__(self, root, case_id):
        self.root = Path(root).resolve(); self.case_id = ident(case_id)
        self.case = self.root / self.case_id

    def create(self, query, controls):
        if not query.strip(): raise ValueError("query_required")
        validate_controls(controls)
        self.case.mkdir(parents=True, exist_ok=True)
        with lock(self.case / ".case.lock"):
            cp = self.case / "case.json"
            if cp.exists():
                old = json.loads(cp.read_text())
                if old["query"] != query: raise ValueError("case_query_is_immutable_use_new_case_id")
                if old.get("coverage_mode", "bounded") != controls.get("coverage_mode", "bounded"):
                    raise ValueError("case_coverage_contract_is_immutable_use_new_case_id")
                if old["max_downloads"] is not None and (controls["max_downloads"] is None or controls["max_downloads"] > old["max_downloads"]):
                    raise ValueError("case_download_limit_cannot_be_increased_by_new_run")
            else: atomic(cp, {"case_id": self.case_id, "query": query, "max_downloads": controls["max_downloads"], "coverage_mode": controls.get("coverage_mode", "bounded")})
            rid = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S") + "_" + uuid.uuid4().hex[:12]
            path = self.case / "runs" / rid; path.mkdir(parents=True)
            request = {"schema_version": "development_research_run_v1", "case_id": self.case_id,
                       "run_id": rid, "query": query, "controls": controls,
                       "scope": "DEVELOPMENT_RESEARCH_RUN", "created_at": datetime.now(timezone.utc).isoformat()}
            atomic(path / "request.json", request)
            atomic(path / "state.json", {"status": "CREATED", "stages": {}, "request_sha256": digest(request)})
            atomic(self.case / "latest.json", {"run_id": rid})
            return path

    def resolve(self, run_id=None):
        if run_id is None:
            run_id = json.loads((self.case / "latest.json").read_text())["run_id"]
        path = self.case / "runs" / ident(run_id)
        if not (path / "request.json").is_file(): raise FileNotFoundError("research_run_not_found")
        request = json.loads((path / "request.json").read_text())
        state = json.loads((path / "state.json").read_text())
        if state["request_sha256"] != digest(request): raise ValueError("run_request_hash_drift")
        return path

    @staticmethod
    def event(path, stage, status, *, reason="", inputs=None, outputs=None):
        state = json.loads((path / "state.json").read_text())
        history = path / "events.jsonl"
        previous = digest(json.loads((path / "request.json").read_text()))
        if history.exists():
            for line in history.read_text().splitlines():
                row = json.loads(line); expected = row.pop("event_sha256")
                if row["previous_sha256"] != previous or digest(row) != expected: raise ValueError("event_chain_tampered")
                previous = expected
        files = {}
        for p in outputs or []:
            p = Path(p)
            files[str(p.relative_to(path))] = file_hash(p)
        row = {"stage": stage, "status": status, "reason": reason, "inputs": inputs or {},
               "outputs": files, "schema_version": "research_stage_event_v1",
               "scientific_authorization": False, "previous_sha256": previous,
               "occurred_at": datetime.now(timezone.utc).isoformat()}
        row["event_sha256"] = digest(row)
        with history.open("a") as f:
            f.write(canonical(row) + "\n"); f.flush(); os.fsync(f.fileno())
        state["stages"][stage] = row; state["status"] = status
        atomic(path / "state.json", state)
        return row

    @staticmethod
    def checkpoint(path, stage):
        row = json.loads((path / "state.json").read_text())["stages"].get(stage)
        if not row or row["status"] != "COMPLETED": return False
        if any(file_hash(path / p) != h for p, h in row["outputs"].items()):
            raise ValueError("checkpoint_artifact_hash_drift")
        return True

class DownloadLedger:
    """Case-wide identity-alias and conservative slot ledger, across all runs."""
    def __init__(self, path, cap):
        if cap is not None and (type(cap) is not int or not 1 <= cap <= MAX_DOWNLOADS): raise ValueError("invalid_download_cap")
        self.path = Path(path); self.path.parent.mkdir(parents=True, exist_ok=True); self.cap = cap
        with self.tx() as d:
            d.executescript("CREATE TABLE IF NOT EXISTS slots(id TEXT PRIMARY KEY,state TEXT,artifact TEXT);"
                           "CREATE TABLE IF NOT EXISTS aliases(alias TEXT PRIMARY KEY,id TEXT REFERENCES slots(id));"
                           "CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY,value TEXT);")
            old = d.execute("SELECT value FROM meta WHERE key='cap'").fetchone()
            old_cap = None if not old or old[0] == "unlimited" else int(old[0])
            if old and old_cap is not None and (cap is None or cap > old_cap): raise ValueError("case_download_limit_increase_forbidden")
            d.execute("INSERT OR IGNORE INTO meta VALUES('cap',?)", ("unlimited" if cap is None else str(cap),))
            self.cap = min(cap, old_cap) if cap is not None and old_cap is not None else cap

    @contextmanager
    def tx(self):
        d = sqlite3.connect(self.path, timeout=30); d.row_factory = sqlite3.Row
        try:
            d.execute("PRAGMA journal_mode=WAL"); d.execute("BEGIN IMMEDIATE")
            yield d; d.commit()
        except BaseException:
            d.rollback(); raise
        finally: d.close()

    @staticmethod
    def aliases(meta):
        from code_engine.corpus.identity import normalize_doi
        result = []
        for name in ("pmid", "pmcid", "doi"):
            v = meta.get(name)
            if v:
                value = normalize_doi(str(v)) if name == "doi" else str(v).strip().upper()
                result.append(name + ":" + value)
        if not result: raise ValueError("source_identity_missing")
        return result

    def reserve(self, metadata):
        aliases = self.aliases(metadata)
        with self.tx() as d:
            keys = {r[0] for a in aliases for r in d.execute("SELECT id FROM aliases WHERE alias=?", (a,))}
            if len(keys) > 1: raise ValueError("source_alias_collision_requires_reconciliation")
            if keys:
                key = keys.pop(); row = d.execute("SELECT * FROM slots WHERE id=?", (key,)).fetchone()
                for a in aliases: d.execute("INSERT OR IGNORE INTO aliases VALUES(?,?)", (a, key))
                if row["state"] == "AVAILABLE":
                    artifact = json.loads(row["artifact"])
                    if file_hash(artifact["article_path"]) != artifact["source_sha256"]: raise ValueError("download_cache_hash_drift")
                    return key, artifact
                if row["state"] in ("RESERVED", "UNKNOWN"): raise ValueError("download_in_flight_unknown_requires_reconciliation")
                return key, json.loads(row["artifact"])
            count = d.execute("SELECT count(*) FROM slots WHERE state IN ('AVAILABLE','RESERVED','UNKNOWN')").fetchone()[0]
            if self.cap is not None and count >= self.cap: raise ValueError("case_download_cap_reached")
            key = digest(aliases)
            d.execute("INSERT INTO slots VALUES(?,'RESERVED',NULL)", (key,))
            for a in aliases: d.execute("INSERT INTO aliases VALUES(?,?)", (a, key))
            return key, None

    def settle(self, key, artifact):
        if artifact.get("status") == "available":
            article = json.loads(Path(artifact["article_path"]).read_text())
            if not article.get("sections") or file_hash(artifact["article_path"]) != artifact["source_sha256"]:
                raise ValueError("download_body_or_hash_invalid")
        with self.tx() as d:
            if d.execute("UPDATE slots SET state=?,artifact=? WHERE id=? AND state='RESERVED'",
                         ("AVAILABLE" if artifact.get("status") == "available" else "UNAVAILABLE",
                          canonical(artifact), key)).rowcount != 1: raise ValueError("download_slot_not_reserved")

    def unknown(self, key):
        with self.tx() as d: d.execute("UPDATE slots SET state='UNKNOWN' WHERE id=? AND state='RESERVED'", (key,))

    def snapshot(self):
        with self.tx() as d:
            counts = dict(d.execute("SELECT state,count(*) FROM slots GROUP BY state").fetchall())
        return {"max_downloads": self.cap, "counts": counts, "success_count": counts.get("AVAILABLE", 0),
                "pending_or_unknown": counts.get("RESERVED", 0) + counts.get("UNKNOWN", 0)}

def local_accounting(case):
    """Read existing research ledgers without creating or migrating any database."""
    result = {"downloads": None, "model_ledgers": {}}
    path = Path(case) / "downloads.sqlite"
    if path.is_file():
        with sqlite3.connect("file:" + str(path) + "?mode=ro", uri=True) as db:
            counts = dict(db.execute("SELECT state,count(*) FROM slots GROUP BY state"))
            raw_cap = db.execute("SELECT value FROM meta WHERE key='cap'").fetchone()[0]
            cap = None if raw_cap == "unlimited" else int(raw_cap)
        result["downloads"] = {"counts": counts, "success_count": counts.get("AVAILABLE",0),
                               "max_downloads": cap}
    for name in ("costs.sqlite", "costs-offline.sqlite"):
        p = Path(case) / name
        if not p.is_file(): continue
        with sqlite3.connect("file:" + str(p) + "?mode=ro", uri=True) as db:
            db.row_factory = sqlite3.Row
            rows = [dict(x) for x in db.execute("SELECT * FROM requests")]
        result["model_ledgers"][name] = {
            "requests": rows,
            "settled_nusd": sum(x["charged"] or 0 for x in rows),
            "reserved_nusd": sum(x["reserved"] for x in rows if x["state"]=="RESERVED"),
            "unknown_nusd": sum(x["reserved"] for x in rows if x["state"] in ("DISPATCHED","UNVERIFIABLE_SPEND")),
            "fixture_accounting_not_actual_API_spend": name=="costs-offline.sqlite"}
    return result
