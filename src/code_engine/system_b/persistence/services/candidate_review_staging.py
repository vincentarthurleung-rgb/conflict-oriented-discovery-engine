"""Native Atlas candidate review binding, explicitly SOFTWARE_FIXTURE-only.

No identity system, scientific verifier, materializer or discovery implementation.
Production sessions have no enabling context; client fields cannot enable it.
"""
from __future__ import annotations

from copy import deepcopy
from pathlib import Path
import hashlib
import json

from code_engine.system_b.annotation_schemas.registry import canonical_json, get_schema
from code_engine.system_b.annotation_schemas.validation import SchemaValidationError, validate_annotation_payload

ITEM_TYPE = "source_grounding_linkage_candidate"
SCHEMA_ID = "candidate_linkage_review_draft_v1"
VERSION = "atlas_candidate_review_staging_v1"
SESSION_KEY = "candidate_review_software_fixture_staging"
MARKER = ".SOFTWARE_FIXTURE_ATLAS_STAGING"
POLICY_PATH = Path(__file__).resolve().parents[5] / "docs/contracts/candidate_linkage_review_policy_draft_v1.json"
AUTHORITY = {key: False for key in (
    "validated_source_grounded", "materializable", "machine_reuse_authorized", "scientific_authorization", "human_gold",
)}

def file_hash(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()

def digest(value):
    return hashlib.sha256(canonical_json(value).encode()).hexdigest()

def load(path):
    return json.loads(Path(path).read_bytes())

def policy_identity():
    p = load(POLICY_PATH)
    if p["status"] != "DRAFT_NOT_APPROVED" or p["approved_for_human_use"] is not False:
        raise ValueError("candidate_review_policy_not_fixture_draft")
    return {"policy_id": p["policy_id"], "version": p["version"], "status": p["status"], "sha256": file_hash(POLICY_PATH)}

def require_staging(session, *, namespace=None, user=None):
    """Trusted app/test context only, in SQLite memory or an explicitly marked dir."""
    if session.info.get(SESSION_KEY) is not True or session.bind.dialect.name != "sqlite" or namespace == "production":
        raise PermissionError("candidate_review_fixture_staging_only")
    database = session.bind.url.database
    if database not in (None, "", ":memory:"):
        path = Path(database).resolve()
        marker = path.parent / MARKER
        if not marker.is_file() or marker.read_text().strip() != VERSION:
            raise PermissionError("candidate_review_database_not_marked_staging")
    if user is not None and (not user.enabled or not user.username.startswith("sfx_")):
        raise PermissionError("candidate_review_software_fixture_identity_required")

def build_review_rows(preview_path, handoff_path, http_path):
    """Import exact previously prepared evidence; no new scientific extraction."""
    preview_path, handoff_path, http_path = (Path(p).resolve() for p in (preview_path, handoff_path, http_path))
    preview, handoff = load(preview_path), load(handoff_path)
    source = handoff["source_identity"]
    if file_hash(http_path) != source["genuine_V3_HTTP_sha256"]:
        raise ValueError("candidate_review_genuine_HTTP_changed")
    original = {r["candidate_identity"]: r for r in handoff["candidates"]}
    if len(original) != 8 or len(preview["items"]) != 8:
        raise ValueError("candidate_review_inventory_changed")
    rows = []
    for projection in preview["items"]:
        item = projection["preview_item"]
        candidate = item["candidate"]
        if candidate != original.get(candidate["candidate_identity"]):
            raise ValueError("candidate_review_handoff_record_changed")
        package = {"version": VERSION, "origin": "SOFTWARE_FIXTURE_STAGING", "authority": AUTHORITY,
            "preview_item": deepcopy(item), "policy_identity": policy_identity(),
            "schema_sha256": get_schema(SCHEMA_ID).sha256,
            "inputs": {str(p): file_hash(p) for p in (preview_path, handoff_path, http_path, Path(source["ArticleJSON_path"]), Path(candidate["candidate_file"]))}}
        package["package_sha256"] = digest(package)
        validate_package(package)
        rows.append({"review_item_id": "candidate_review:" + package["package_sha256"],
            "case_id": "SOFTWARE_FIXTURE_FMNT_CANDIDATE_REVIEW", "item_type": ITEM_TYPE,
            "source_scope": "SOFTWARE_FIXTURE_STAGING_AUTHENTIC_SEEN_EVIDENCE",
            "candidate_review": package, "subject": candidate["source_endpoint_identity"],
            "relation": candidate["linkage_type"], "object": candidate["target_endpoint_identity"],
            "pmcid": source["pmcid"], "pmid": source["pmid"],
            "evidence_sentence": candidate["candidate_specific_supporting_argument"]})
    if len({r["review_item_id"] for r in rows}) != 8:
        raise ValueError("candidate_review_duplicate_inventory")
    return rows

def validate_package(package):
    if package.get("version") != VERSION or package.get("origin") != "SOFTWARE_FIXTURE_STAGING" or package.get("authority") != AUTHORITY:
        raise ValueError("candidate_review_not_fixture_or_authority_injection")
    if package.get("package_sha256") != digest({k: v for k, v in package.items() if k != "package_sha256"}):
        raise ValueError("candidate_review_package_hash_mismatch")
    if package.get("policy_identity") != policy_identity() or package.get("schema_sha256") != get_schema(SCHEMA_ID).sha256:
        raise ValueError("candidate_review_stale_policy_or_schema")
    inputs = package["inputs"]
    for p, h in inputs.items():
        if file_hash(p) != h:
            raise ValueError("candidate_review_bound_input_changed")
    preview_paths = [p for p in inputs if Path(p).name == "CANDIDATE_INTAKE_PREVIEW.json"]
    handoff_paths = [p for p in inputs if Path(p).name == "REVIEW_RECORDS_PENDING.json"]
    if len(preview_paths) != 1 or len(handoff_paths) != 1:
        raise ValueError("candidate_review_original_input_bindings_missing")
    item = package["preview_item"]
    candidates = [p["preview_item"] for p in load(preview_paths[0])["items"] if p["preview_item"]["preview_item_id"] == item["preview_item_id"]]
    if candidates != [item]:
        raise ValueError("candidate_review_source_parent_or_scope_changed")
    handoff = load(handoff_paths[0])
    candidate = item["candidate"]
    if candidate not in handoff["candidates"] or item["pending_handoff_sha256"] != file_hash(handoff_paths[0]):
        raise ValueError("candidate_review_handoff_binding_mismatch")
    source = item["source_identity"]
    if source != handoff["source_identity"] or file_hash(source["ArticleJSON_path"]) != source["ArticleJSON_sha256"]:
        raise ValueError("candidate_review_source_identity_mismatch")
    required_inputs = {source["ArticleJSON_path"]: source["ArticleJSON_sha256"],
        candidate["candidate_file"]: candidate["candidate_file_sha256"]}
    if any(inputs.get(p) != h for p, h in required_inputs.items()) or source["genuine_V3_HTTP_sha256"] not in inputs.values():
        raise ValueError("candidate_review_required_source_or_HTTP_binding_missing")
    if candidate["review_status"] != "PENDING_REVIEW" or candidate["human_decision"] is not None:
        raise ValueError("candidate_review_original_decision_changed")
    article = load(source["ArticleJSON_path"])
    if article["pmcid"] != source["pmcid"]:
        raise ValueError("candidate_review_wrong_article")
    for evidence in item["evidence"].values():
        anchor = evidence["anchor"]
        if anchor["source_document_id"] != source["pmcid"] or hashlib.sha256(anchor["text"].encode()).hexdigest() != anchor["text_hash"]:
            raise ValueError("candidate_review_wrong_evidence")
        for m in evidence["original_coordinates"]:
            if article["sections"][m["section_index"]]["text"][m["char_start"]:m["char_end"]] != m["text"]:
                raise ValueError("candidate_review_wrong_source_coordinates")
    return package

def validate_item(session, item, *, user=None):
    require_staging(session, namespace=item.namespace, user=user)
    row = json.loads(item.payload_json)
    if item.source_hash != hashlib.sha256(item.payload_json.encode()).hexdigest():
        raise ValueError("candidate_review_stored_hash_mismatch")
    package = validate_package(row["candidate_review"])
    if item.review_item_id != "candidate_review:" + package["package_sha256"]:
        raise ValueError("candidate_review_item_identity_mismatch")
    return package

def bind_and_validate_fields(session, item, fields, payload, *, user, submitted):
    package = validate_item(session, item, user=user)
    schema = get_schema(SCHEMA_ID)
    if schema.instructions_hash != package["policy_identity"]["sha256"]:
        raise ValueError("candidate_review_instructions_policy_mismatch")
    if payload.get("response_origin") not in (None, "SOFTWARE_FIXTURE"):
        raise ValueError("candidate_review_non_fixture_response")
    bound = {"package_sha256": package["package_sha256"], "policy_sha256": package["policy_identity"]["sha256"], "response_origin": "SOFTWARE_FIXTURE", **AUTHORITY}
    for key, value in bound.items():
        if key in fields and (type(fields[key]) is not type(value) or fields[key] != value):
            raise ValueError("candidate_review_response_binding_mismatch:" + key)
        if key in payload and (type(payload[key]) is not type(value) or payload[key] != value):
            raise ValueError("candidate_review_response_binding_mismatch:" + key)
    values = validate_annotation_payload(schema, {**fields, **bound}, allow_draft=not submitted)
    if submitted:
        for key in ("justification", "scientific_scope"):
            if not isinstance(values.get(key), str) or not values[key].strip():
                raise SchemaValidationError("candidate_review_justification_and_scope_required", field_errors={key: "required"})
        known = {e["anchor"]["anchor_id"] for e in package["preview_item"]["evidence"].values()}
        refs = values.get("evidence_anchor_ids", [])
        if not set(refs) <= known or (values["final_label"] != "ABSTAIN" and not refs):
            raise SchemaValidationError("candidate_review_evidence_binding_invalid", field_errors={"evidence_anchor_ids": "invalid_or_missing"})
        if values["final_label"] in {"ABSTAIN", "UNCERTAIN"} and not values.get("abstention_or_uncertainty_reason", "").strip():
            raise SchemaValidationError("candidate_review_reason_required")
    return values
