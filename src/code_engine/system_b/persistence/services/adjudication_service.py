"""Adjudication workflow services."""
from __future__ import annotations

import json

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from code_engine.system_b.persistence.models import Adjudication, AdjudicationSource, Annotation, Assignment, GoldRecord, EvaluationProtocol, ReviewItem, User, UserOnboardingAcknowledgement, EvaluationProject, utcnow
from code_engine.system_b.persistence.services.agreement_service import compare_annotations, project_disagreements
from code_engine.system_b.persistence.services.audit_service import write_audit_event
from code_engine.system_b.persistence.services.review_service import StaleAnnotationRevision, canonical_json, review_item_to_dict
from code_engine.system_b.authorization import can_adjudicate_item


def _can_adjudicate(session: Session, *, identity: dict, project_id: str, review_item_id: str) -> bool:
    # reviewer is retained only for existing databases where an adjudicator
    # assignment predates the dedicated global role. Developer/Admin/Owner do
    # not inherit blind-review access from their global authority.
    assignment = session.execute(select(Assignment).where(
        Assignment.project_id == project_id,
        Assignment.review_item_id == review_item_id,
        Assignment.reviewer_user_id == identity.get("user_id"),
        Assignment.assignment_role == "adjudicator",
    )).scalar_one_or_none()
    return can_adjudicate_item(identity, assignment_owned=bool(assignment), double_submitted=True, disagreement=True)


def adjudication_queue(session: Session, *, identity: dict, project_id: str | None = None) -> list[dict]:
    rows = []
    project_ids = [project_id] if project_id else sorted({x.project_id for x in session.execute(select(Assignment)).scalars().all()})
    for pid in project_ids:
        for item in project_disagreements(session, project_id=pid):
            if item.get("status") != "needs_adjudication":
                continue
            if _can_adjudicate(session, identity=identity, project_id=pid, review_item_id=item["review_item_id"]):
                rows.append({**item, "project_id": pid})
    return rows


def adjudication_summary(session: Session, *, identity: dict) -> dict:
    if identity.get("role") not in {"adjudicator", "reviewer"}:
        raise PermissionError("adjudication_role_required")
    assignments = session.execute(select(Assignment).where(
        Assignment.reviewer_user_id == identity.get("user_id"),
        Assignment.assignment_role == "adjudicator",
    )).scalars().all()
    pending = waiting = 0
    for assignment in assignments:
        status = compare_annotations(session, project_id=assignment.project_id, review_item_id=assignment.review_item_id).get("status")
        if status == "needs_adjudication":pending += 1
        elif status in {"waiting_for_second_annotation", "needs_assignment", "not_gold_eligible"}:waiting += 1
    completed = session.execute(select(Adjudication).where(
        Adjudication.adjudicator_user_id == identity.get("user_id"),
        Adjudication.status == "submitted",
    )).scalars().all()
    return {
        "assigned_count": len(assignments), "pending_count": pending, "waiting_for_double_review_count": waiting,
        "completed_count": len(completed),
        "guideline_ambiguity_count": sum("[guideline_ambiguity]" in (row.notes or "") for row in completed),
        "insufficient_evidence_count": sum(row.final_label == "UNCLEAR" for row in completed),
    }


def adjudication_detail(session: Session, *, identity: dict, project_id: str, review_item_id: str) -> dict:
    if not _can_adjudicate(session, identity=identity, project_id=project_id, review_item_id=review_item_id):
        raise PermissionError("not_assigned_adjudicator")
    comparison = compare_annotations(session, project_id=project_id, review_item_id=review_item_id)
    if comparison.get("status") != "needs_adjudication":
        raise PermissionError("adjudication_not_available")
    annotations = session.execute(select(Annotation).where(Annotation.project_id == project_id, Annotation.review_item_id == review_item_id).order_by(Annotation.created_at)).scalars().all()
    item = session.get(ReviewItem, review_item_id)
    current = session.execute(select(Adjudication).where(Adjudication.project_id == project_id, Adjudication.review_item_id == review_item_id)).scalar_one_or_none()
    return {"project_id": project_id, "review_item_id": review_item_id, "review_item": review_item_to_dict(item) if item else None, "comparison": comparison, "current_revision": current.revision if current else 0, "annotations": [json.loads(canonical_json({
        "annotation_id": a.annotation_id,
        "assignment_id": a.assignment_id,
        "reviewer_label": f"Reviewer {chr(65 + index)}",
        "schema_id": a.schema_id,
        "schema_version": a.schema_version,
        "schema_hash": a.schema_hash,
        "final_label": a.final_label,
        "structured_fields": json.loads(a.structured_fields_json or "{}"),
        "revision": a.revision,
        "submitted_at": a.submitted_at.isoformat() if a.submitted_at else "",
    })) for index, a in enumerate(annotations)]}


def submit_adjudication(
    session: Session,
    *,
    identity: dict,
    project_id: str,
    review_item_id: str,
    payload: dict,
    request_context: dict | None = None,
) -> dict:
    if not _can_adjudicate(session, identity=identity, project_id=project_id, review_item_id=review_item_id):
        raise PermissionError("not_assigned_adjudicator")
    user = session.get(User, identity.get("user_id") or "")
    if not user:
        raise PermissionError("adjudicator_not_found")
    comparison = compare_annotations(session, project_id=project_id, review_item_id=review_item_id)
    if comparison.get("status") != "needs_adjudication":
        raise ValueError(comparison.get("status") or "not_ready_for_adjudication")
    item = session.get(ReviewItem, review_item_id)
    candidate_review = bool(item and item.item_type == "source_grounding_linkage_candidate")
    if candidate_review:
        from .candidate_review_staging import bind_and_validate_fields
        project = session.get(EvaluationProject, project_id)
        assignment = session.execute(select(Assignment).where(Assignment.project_id == project_id,
            Assignment.review_item_id == review_item_id, Assignment.reviewer_user_id == user.user_id,
            Assignment.assignment_role == "adjudicator")).scalar_one_or_none()
        if not project or project.status != "active" or not assignment or assignment.status not in {"assigned", "in_progress", "revisit"}:
            raise PermissionError("candidate_adjudication_project_or_assignment_closed")
        # Same native candidate schema and binding; no new adjudication service.
        fields = dict(payload.get("structured_gold") or {})
        if fields.get("final_label", payload.get("final_label")) != payload.get("final_label"):
            raise ValueError("candidate_review_conflicting_decisions")
        fields["final_label"] = payload.get("final_label")
        fields = bind_and_validate_fields(session, item, fields, payload, user=user, submitted=True)
        from code_engine.system_b.annotation_schemas import get_schema
        from .candidate_review_staging import SCHEMA_ID
        schema = get_schema(SCHEMA_ID)
        ack = session.execute(select(UserOnboardingAcknowledgement).where(
            UserOnboardingAcknowledgement.user_id == user.user_id, UserOnboardingAcknowledgement.project_id == project_id,
            UserOnboardingAcknowledgement.schema_id == schema.schema_id, UserOnboardingAcknowledgement.instructions_hash == schema.instructions_hash)).scalar_one_or_none()
        if not ack:
            raise PermissionError("onboarding_acknowledgement_required")
    current = session.execute(select(Adjudication).where(Adjudication.project_id == project_id, Adjudication.review_item_id == review_item_id)).scalar_one_or_none()
    expected = payload.get("expected_revision")
    if candidate_review and (type(expected) is not int or expected != (current.revision if current else 0)):
        raise StaleAnnotationRevision("candidate_adjudication_expected_revision_required_or_stale")
    if current and expected not in (None, "") and int(expected) != current.revision:
        raise StaleAnnotationRevision("stale_adjudication_revision")
    structured = payload.get("structured_gold") if isinstance(payload.get("structured_gold"), dict) else {}
    if candidate_review:
        structured = fields
    source_annotation = session.get(Annotation, comparison.get("annotation_a_id") or "") if comparison.get("annotation_a_id") else None
    now = utcnow()
    if current:
        adjudication = current
        adjudication.revision += 1
    else:
        adjudication = Adjudication(project_id=project_id, review_item_id=review_item_id, adjudicator_user_id=user.user_id, adjudicator_username_snapshot=user.username)
        session.add(adjudication)
        session.flush()
        for annotation_id in (comparison.get("annotation_a_id"), comparison.get("annotation_b_id")):
            if annotation_id:
                session.add(AdjudicationSource(adjudication_id=adjudication.adjudication_id, annotation_id=annotation_id))
    adjudication.status = "submitted"
    adjudication.final_label = str(payload.get("final_label") or "").upper()
    adjudication.structured_gold_json = canonical_json(structured)
    adjudication.notes = str(payload.get("notes") or "")
    adjudication.schema_version = str(payload.get("schema_version") or "atlas_gold_v1")
    adjudication.schema_id = str(payload.get("schema_id") or (source_annotation.schema_id if source_annotation else "claim_review_v1"))
    adjudication.schema_hash = str(payload.get("schema_hash") or (source_annotation.schema_hash if source_annotation else ""))
    if candidate_review:
        from code_engine.system_b.annotation_schemas import get_schema
        from .candidate_review_staging import SCHEMA_ID
        schema = get_schema(SCHEMA_ID)
        adjudication.schema_id, adjudication.schema_version, adjudication.schema_hash = schema.schema_id, schema.version, schema.sha256
    adjudication.submitted_at = now
    protocol = session.execute(select(EvaluationProtocol).where(EvaluationProtocol.project_id == project_id, EvaluationProtocol.frozen == True).order_by(EvaluationProtocol.version.desc())).scalar_one_or_none()  # noqa: E712
    if protocol and not candidate_review:
        candidate_revision = (session.execute(select(func.max(GoldRecord.candidate_revision)).where(GoldRecord.project_id == project_id, GoldRecord.review_item_id == review_item_id)).scalar() or 0) + 1
        session.add(GoldRecord(
            project_id=project_id,
            protocol_id=protocol.protocol_id,
            review_item_id=review_item_id,
            adjudication_id=adjudication.adjudication_id,
            final_gold_label=adjudication.final_label,
            structured_gold_json=adjudication.structured_gold_json,
            schema_id=adjudication.schema_id,
            schema_version=adjudication.schema_version,
            schema_hash=adjudication.schema_hash,
            status="candidate",
            candidate_revision=candidate_revision,
            gold_dataset_version=None,
            gold_version=candidate_revision,
        ))
    write_audit_event(session, action="adjudication_submitted", object_type="adjudication", object_id=adjudication.adjudication_id, actor=identity, project_id=project_id, review_item_id=review_item_id, metadata={"revision": adjudication.revision,
        **({"response_origin": "SOFTWARE_FIXTURE", "scientific_authorization": False} if candidate_review else {})}, **(request_context or {}))
    return {"adjudication_id": adjudication.adjudication_id, "project_id": project_id, "review_item_id": review_item_id, "status": adjudication.status, "revision": adjudication.revision}
