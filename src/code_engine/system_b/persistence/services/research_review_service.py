"""Isolated development review using Atlas users, assignments and annotation history."""
from pathlib import Path
import json
from sqlalchemy import select
from code_engine.system_b.persistence.models import (
    SystemSetting, User, EvaluationProject, ReviewItem, Assignment, Annotation, AnnotationEvent, utcnow)
from code_engine.system_b.persistence.services.audit_service import write_audit_event
from code_engine.system_b.persistence.services.review_service import annotation_to_dict
from code_engine.research.storage import canonical, digest

SCOPE = "DEVELOPMENT_RESEARCH_RUN"
KIND = "development_research_run"
RUBRIC = ("planning", "relevance", "facts", "control", "dose", "time", "measurement",
          "direction", "comparability", "evidence_support")
LABELS = ("CORRECT", "PARTIAL", "INCORRECT", "NOT_ASSESSABLE")
SCHEMA = {"id":"development_research_assessment_v2", "version":"2", "rubric":RUBRIC,"labels":LABELS,
          "candidate_notes":"exact_report_candidate_revision_v1", "scientific_authority":False}

def require_scope(session):
    flag = session.get(SystemSetting, "research_review_scope")
    if not flag or flag.value != SCOPE: raise PermissionError("isolated_development_database_required")
    # A tagged database with production projects is not a development database.
    if session.scalar(select(EvaluationProject.project_id).where(EvaluationProject.namespace == "production").limit(1)):
        raise PermissionError("production_project_present")

def owner_assignment(session, item_id, identity):
    require_scope(session)
    user = session.get(User, identity.get("user_id"))
    if not identity.get("authenticated") or not user or not user.enabled or user.role != "owner":
        raise PermissionError("authenticated_owner_required")
    item = session.get(ReviewItem, item_id)
    if not item or item.item_type != KIND or item.namespace != "test": raise KeyError("research_review_not_found")
    row = session.scalar(select(Assignment).where(Assignment.review_item_id == item_id,
                          Assignment.reviewer_user_id == user.user_id))
    if not row: raise PermissionError("development_assignment_required")
    project = session.get(EvaluationProject, row.project_id)
    if project.namespace != "test" or project.description != SCOPE or project.status != "active":
        raise PermissionError("development_project_not_active")
    payload = json.loads(item.payload_json)
    if digest(payload) != item.source_hash: raise ValueError("review_package_hash_drift")
    return user, item, row, payload

def deliver(session, report, owner_username):
    require_scope(session)
    if report.get("scope") != SCOPE or report.get("scientific_authorization") is not False:
        raise ValueError("development_report_required")
    import hashlib
    for artifact in report.get("artifacts", []):
        if hashlib.sha256(artifact["utf8"].encode()).hexdigest() != artifact["sha256"]:
            raise ValueError("development_artifact_hash_mismatch")
    owner = session.scalar(select(User).where(User.username == owner_username, User.enabled == True, User.role == "owner"))
    if owner is None: raise PermissionError("existing_owner_required")
    item_id = "research_" + digest(report)
    old = session.get(ReviewItem, item_id)
    if old: return {"item_id": item_id, "status": "EXISTS", "review_path": "/owner/research-run/" + item_id}
    project = EvaluationProject(name=SCOPE + " " + report["case_id"], description=SCOPE, namespace="test",
                                status="active", created_by_user_id=owner.user_id)
    session.add(project); session.flush()
    item = ReviewItem(review_item_id=item_id, case_id=report["case_id"], item_type=KIND,
                      source_scope=SCOPE, payload_json=canonical(report), source_hash=digest(report), import_run_id=report["run_id"], namespace="test")
    session.add(item); session.flush()
    session.add(Assignment(project_id=project.project_id, review_item_id=item_id, reviewer_user_id=owner.user_id,
                           assignment_role="expert", status="assigned", assigned_by_user_id=owner.user_id))
    write_audit_event(session, action="development_research_delivered", object_type="review_item",
                      object_id=item_id, actor={"user_id": owner.user_id, "username": owner.username},
                      project_id=project.project_id, case_id=report["case_id"], metadata={"scope": SCOPE, "activation": False})
    return {"item_id": item_id, "status": "DELIVERED", "review_path": "/owner/research-run/" + item_id}

def detail(session, item_id, identity):
    user, item, assignment, payload = owner_assignment(session, item_id, identity)
    annotation = session.scalar(select(Annotation).where(Annotation.review_item_id == item_id,
                                Annotation.reviewer_user_id == user.user_id))
    events = [] if annotation is None else [json.loads(r.full_snapshot_json) for r in session.scalars(
        select(AnnotationEvent).where(AnnotationEvent.annotation_id == annotation.annotation_id).order_by(AnnotationEvent.new_revision))]
    return {"report": payload, "candidate_revisions":{p['pair_id']:digest(p) for p in (payload.get('evidence_inventory',{}).get('comparison') or {}).get('pairs',[])}, "rubric": RUBRIC, "labels": LABELS,
            "assessment": annotation_to_dict(annotation) if annotation else None,
            "history": events, "scope": SCOPE}

def save_assessment(session, item_id, identity, payload):
    user, item, assignment, report = owner_assignment(session, item_id, identity)
    current = session.scalar(select(Annotation).where(Annotation.review_item_id == item_id,
                             Annotation.reviewer_user_id == user.user_id))
    expected = payload.get("expected_revision")
    from code_engine.system_b.persistence.services.review_service import StaleAnnotationRevision
    if type(expected) is not int or expected != (current.revision if current else 0):
        raise StaleAnnotationRevision("stale_development_assessment_revision")
    if payload.get("final_label") not in LABELS: raise ValueError("invalid_development_label")
    scores = payload.get("scores")
    if not isinstance(scores, dict) or set(scores) != set(RUBRIC) or any(v not in LABELS for v in scores.values()):
        raise ValueError("complete_development_rubric_required")
    # Evidence refs must identify existing report artifacts, not arbitrary URLs/files.
    refs = payload.get("source_refs", [])
    allowed = {a["sha256"] for a in report.get("artifacts", [])}
    if not isinstance(refs, list) or any(r not in allowed for r in refs): raise ValueError("unbound_source_reference")
    # Candidate notes are version-bound development corrections, never a review
    # authority, mutated source assessment, or input to formal admission.
    inventory=report.get("evidence_inventory", {})
    candidates={}
    for row in (inventory.get("observation_applicability") or {}).get("rows", []):
        candidates[row['scope_identity']]=row['source_content_sha256']
    for row in (inventory.get("comparison") or {}).get("pairs", []):
        candidates[row['pair_id']]=digest(row)
    corrections=payload.get("candidate_notes", [])
    if not isinstance(corrections,list): raise ValueError("candidate_notes_list_required")
    seen=set()
    for note in corrections:
        if (not isinstance(note,dict) or set(note)!={'candidate_id','source_revision_sha256','note'} or
            note['candidate_id'] not in candidates or candidates[note['candidate_id']]!=note['source_revision_sha256'] or
            not isinstance(note['note'],str) or not 1<=len(note['note'])<=20000 or note['candidate_id'] in seen):
            raise ValueError("candidate_note_identity_or_revision_invalid")
        seen.add(note['candidate_id'])
    fields = {"assessment_kind": "DEVELOPMENT_ASSESSMENT", "scores": scores, "source_refs": refs,
              "candidate_notes":corrections, "report_sha256": item.source_hash, "scientific_authorization": False,
              "human_gold": False, "trusted_grounding": False}
    if any(payload.get(k) not in (None, False) for k in ("human_gold", "scientific_authorization", "trusted_grounding")):
        raise ValueError("development_assessment_cannot_grant_authority")
    previous = current.revision if current else None
    if current:
        current.revision += 1
    else:
        current = Annotation(project_id=assignment.project_id, review_item_id=item_id, assignment_id=assignment.assignment_id,
                    reviewer_user_id=user.user_id, reviewer_username_snapshot=user.username,
                    reviewer_display_name_snapshot=user.display_name, reviewer_role_snapshot=user.role,
                    namespace="test", schema_id=SCHEMA["id"], schema_version=SCHEMA["version"],
                    schema_hash=digest(SCHEMA), revision=1)
        session.add(current)
    current.schema_id=SCHEMA["id"];current.schema_version=SCHEMA["version"];current.schema_hash=digest(SCHEMA)
    current.final_label = payload["final_label"]; current.notes = str(payload.get("notes", ""))[:20000]
    current.structured_fields_json = canonical(fields); current.status = "submitted"; current.review_disposition = "submitted"
    current.submitted_at = utcnow(); current.updated_at = utcnow()
    session.flush(); assignment.status = "submitted"
    snap = annotation_to_dict(current)
    session.add(AnnotationEvent(annotation_id=current.annotation_id, project_id=assignment.project_id, review_item_id=item_id,
        actor_user_id=user.user_id, actor_username_snapshot=user.username, action="development_assessment_saved",
        previous_revision=previous, new_revision=current.revision, changed_fields_json=canonical(fields),
        full_snapshot_json=canonical(snap)))
    write_audit_event(session, action="development_assessment_saved", object_type="annotation",
        object_id=current.annotation_id, actor=identity, project_id=assignment.project_id,
        review_item_id=item_id, metadata={"scope": SCOPE, "human_gold": False, "revision": current.revision})
    return snap
