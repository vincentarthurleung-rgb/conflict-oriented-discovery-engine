"""Call the supplied ChemIR implementation instead of copying its schema or SQL."""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path
import sqlite3
import sys

from code_engine.corpus.paper_artifact_cache import artifact_content_hash


def load_module(path, name):
    path = Path(path).resolve()
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise ValueError(f"module unavailable: {path}")
    module = importlib.util.module_from_spec(spec)
    # manage.py imports its sibling method_registry.py.
    sys.path.insert(0, str(path.parent))
    try:
        spec.loader.exec_module(module)
    finally:
        sys.path.pop(0)
    return module


class ChemIR:
    def __init__(self, directory):
        self.directory = Path(directory).resolve()
        self.manage = load_module(self.directory / "manage.py", "molecular_editing_upstream_manage")
        self.validator = load_module(self.directory / "chemir_v3/validate_records.py", "molecular_editing_upstream_validator")
        self.fingerprint = {str(p.relative_to(self.directory)): artifact_content_hash(p) for p in (
            self.directory / "manage.py", self.directory / "method_registry.py",
            self.directory / "schema.sql", self.directory / "method_registry.sql",
            self.directory / "chemir_v3/validate_records.py", self.directory / "chemir_v3/reaction.schema.json",
        )}
        self.schema = json.loads((self.directory / "chemir_v3/reaction.schema.json").read_text())

    def validate(self, record):
        return self.validator.validate_record(record)


def readonly(path):
    path = Path(path).resolve()
    if not path.is_file():
        raise FileNotFoundError(path)
    con = sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=60)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA query_only=ON")
    return con


def records(con):
    return [dict(r) for r in con.execute("SELECT * FROM reactions WHERE deleted=0 ORDER BY paper_key,reaction_id")]


def pdf_assets(con):
    return [dict(r) for r in con.execute(
        "SELECT path,paper_key,role,sha256,size FROM reaction_assets "
        "WHERE deleted=0 AND role='source_pdf' AND lower(path) LIKE '%.pdf' ORDER BY path")]


def restore_asset(con, upstream, asset, root):
    relative = Path(asset["path"])
    if relative.is_absolute() or ".." in relative.parts:
        raise ValueError("unsafe asset path")
    target = Path(root).resolve() / relative
    if target.exists():
        if artifact_content_hash(target) != asset["sha256"]:
            raise ValueError("restored source hash drift")
        return target
    row = con.execute("SELECT * FROM file_blobs WHERE sha256=?", (asset["sha256"],)).fetchone()
    if row is None:
        raise ValueError("source blob unavailable")
    data = upstream.manage.decoded_blob(row)
    target.parent.mkdir(parents=True, exist_ok=True)
    temp = target.with_suffix(target.suffix + ".tmp")
    temp.write_bytes(data)
    temp.replace(target)
    return target
