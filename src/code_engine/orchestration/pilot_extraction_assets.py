"""Connect immutable extraction assets to the budgeted pilot controller.

Only transport-supplied bytes count as original responses. Old JSON caches and
software transports remain explicitly reconstructed, parsed-only provenance.
"""
from datetime import datetime, timezone
import json
import hashlib
from pathlib import Path

from code_engine.discovery.ai_review_shadow import content_hash, file_hash
from code_engine.extraction_assets.archive import RawResponseArchive
from code_engine.extraction_assets.call_ledger import transition, CallLedger
from code_engine.extraction_assets.identities import stable_identity, source_snapshot_identity
from code_engine.extraction_assets.models import (
    AttemptStatus, SourceSnapshot, ProviderCallSpecification, ProviderCallAttempt,
    RawProviderResponse, ParsedExtractionCandidateRevision, IdentityProvenance,
    ExtractionFieldEvidence, ExtractionCoverageRecord,
)
from code_engine.extraction_assets.replayability import classify_replayability
from code_engine.extraction_assets.reextraction import deduplicate_by_block
from code_engine.extraction_assets.coverage import zero_api_options
from code_engine.extraction_assets.service import ExtractionAssetService
from code_engine.fulltext.source_windows import extraction_block
from code_engine.system_b.annotation_schemas.registry import canonical_json

VERSION = "pilot_extraction_asset_capture_v1"


def write_asset(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    raw = canonical_json(value) + "\n"
    if path.exists():
        if path.read_text() != raw:
            raise ValueError("immutable_extraction_asset_drift:" + path.name)
    else:
        with path.open("x") as stream:
            stream.write(raw)
    return {"path": str(path.resolve()), "sha256": file_hash(path)}


class ExtractionCapture:
    def __init__(self, root, archive, stage, key, payload, body, request_identity, *, request_id, fixture, reused=False, attempt_sequence=1):
        self.root = Path(root) / content_hash([stage, key, request_id])[:24]
        self.archive = RawResponseArchive(archive)
        self.service = ExtractionAssetService(self.archive)
        self.stage, self.request_identity = stage, request_identity
        self.fixture, self.reused = fixture, reused
        self.raw_bytes = None
        self.original_bytes = False
        self.summary = None
        article = payload["article"]
        source = Path(payload["source_artifact"])
        if file_hash(source) != payload["source_sha256"]:
            raise ValueError("extraction_snapshot_source_hash_drift")
        window = payload.get("window")
        self.block = extraction_block(window, article["pmcid"], article["pmid"]) if window else {
            "block_id": article["pmcid"] + ":complete_source", "text": "\n\n".join(s["text"] for s in article["sections"])}
        self.provenance = IdentityProvenance(producer=VERSION, producer_version="1",
            source_artifact_refs=[str(source.resolve())], offline=fixture or reused)
        snap = dict(source_snapshot_id="source:" + content_hash([payload["source_sha256"], self.block]),
            document_id=article["pmcid"], pmid=str(article["pmid"]), pmcid=article["pmcid"],
            source_kind="exact_extraction_window", block_id=self.block["block_id"], input_text=self.block["text"],
            input_text_sha256=hashlib.sha256(self.block["text"].encode()).hexdigest(),
            source_file_identity=payload["source_sha256"], source_file_sha256=payload["source_sha256"],
            extraction_scope="exact_prompt_source_window_not_whole_publication", source_snapshot_completeness="complete",
            provenance=self.provenance)
        self.snapshot = SourceSnapshot(**snap, identity=source_snapshot_identity(snap))
        self.source_pin = write_asset(self.root / "source_snapshot.json", self.snapshot.model_dump(mode="json"))
        self.prompt_pin = write_asset(self.root / "provider_request.json", body)
        spec = dict(provider_call_spec_id="spec:" + content_hash(request_identity),
            source_snapshot_identity=self.snapshot.identity, prompt_identity=content_hash(body["messages"]),
            prompt_template_identity=stage, rendered_prompt_sha256=content_hash(body["messages"]),
            response_schema_identity=content_hash({"stage": stage, "request": body}),
            model_provider=request_identity["provider"], model_name=body["model"],
            non_secret_parameters={k: v for k, v in body.items() if k != "messages"},
            max_tokens=body.get("max_tokens"), parser_contract_identity=VERSION,
            call_dedup_identity="provider_request:" + content_hash(request_identity))
        self.spec = ProviderCallSpecification(**spec, identity=stable_identity("provider_call_specification_v1", spec))
        write_asset(self.root / "call_specification.json", self.spec.model_dump(mode="json"))
        attempt = dict(provider_call_attempt_id=request_id, provider_call_spec_identity=self.spec.identity,
            call_dedup_identity=self.spec.call_dedup_identity, attempt_sequence=attempt_sequence,
            status=AttemptStatus.prepared, real_api_call=not fixture and not reused, provenance=self.provenance,
            state_history=["prepared"])
        self.attempt = ProviderCallAttempt(**attempt, identity=stable_identity("provider_call_attempt_v1", attempt))
        self.attempt = transition(self.attempt, AttemptStatus.cache_hit if reused else AttemptStatus.provider_in_flight)
        write_asset(self.root / "attempt_started.json", self.attempt.model_dump(mode="json"))

    def received(self, raw_bytes):
        """Called by the live transport before its JSON parser."""
        if not isinstance(raw_bytes, bytes):
            raise TypeError("transport_raw_response_must_be_bytes")
        if self.raw_bytes is not None and self.raw_bytes != raw_bytes:
            raise ValueError("multiple_responses_for_one_extraction_attempt")
        self.raw_bytes = raw_bytes
        self.original_bytes = True
        path, digest = self.archive.persist(raw_bytes, self.spec.call_dedup_identity)
        self.raw_pin = {"path": str(path.resolve()), "sha256": digest, "original_provider_bytes": True}
        write_asset(self.root / "raw_persisted.json", self.raw_pin)

    def finish(self, raw, parser):
        representation = "original_provider_bytes" if self.original_bytes else (
            "offline_transport_object_snapshot" if self.fixture else "legacy_cached_object_snapshot")
        data = self.raw_bytes if self.original_bytes else canonical_json(raw).encode()
        # A reconstructed JSON snapshot is useful for replay but is never
        # upgraded to exact provider-byte lineage.
        def parse_bytes(value):
            decoded=json.loads(value)
            if self.original_bytes and raw and decoded != raw:
                raise ValueError('original_response_cached_object_binding_mismatch')
            return parser(decoded)
        attempt, result, error, raw_identity = self.service.persist_then_parse(self.attempt, data, parse_bytes)
        self.attempt = attempt
        path, digest = self.archive.persist(data, self.spec.call_dedup_identity)
        self.raw_pin = {"path": str(path.resolve()), "sha256": digest, "original_provider_bytes": self.original_bytes}
        if isinstance(result, dict) and result.get("incomplete", {}).get("provider_parse_error"):
            self.attempt = transition(attempt, AttemptStatus.validation_pending)
            self.attempt = transition(self.attempt, AttemptStatus.schema_validation_failed,
                                      failure_kind="native_schema_validation")
        write_asset(self.root / "attempt_result.json", self.attempt.model_dump(mode="json"))
        ledger = CallLedger([self.attempt])
        write_asset(self.root / "call_ledger.json", {"attempts": [self.attempt.model_dump(mode="json")],
            "reusable_raw_identity": ledger.reusable_raw_identity(self.spec.call_dedup_identity),
            "provider_dispatch_control": "existing_SourceModelCache_and_ModelBudget"})
        response = RawProviderResponse(raw_response_id=raw_identity, identity=raw_identity,
            provider_call_attempt_identity=self.attempt.identity, provider_call_spec_identity=self.spec.identity,
            call_dedup_identity=self.spec.call_dedup_identity, response_received_at=datetime.now(timezone.utc).isoformat(),
            raw_response_path=str(path.resolve()), raw_response_sha256=digest, raw_response_byte_count=len(data),
            raw_response_content_type="application/json" if self.original_bytes else "application/vnd.code.reconstructed-transport-snapshot+json",
            response_complete=bool(raw.get("choices") and raw["choices"][0].get("finish_reason") == "stop"),
            truncation_detected=bool(raw.get("choices") and raw["choices"][0].get("finish_reason") == "length"),
            secret_redaction_applied=False, usage_metadata={"representation": representation, "usage": raw.get("usage", {})},
            provenance=self.provenance)
        write_asset(self.root / "response_record.json", response.model_dump(mode="json"))
        parsed = (result or {}).get("incomplete", {}).get("formal_v3") if self.stage == "experimental_v3_core" else result
        revision = dict(parsed_candidate_revision_id="parsed:" + content_hash([raw_identity, VERSION]),
            raw_response_identity=raw_identity, source_snapshot_identity=self.snapshot.identity,
            provider_call_spec_identity=self.spec.identity, parser_name="pilot_backend.derive_response", parser_version=VERSION,
            parser_contract_identity=VERSION, extraction_schema_name=self.stage, extraction_schema_version=self.stage,
            parsed_payload=parsed, parsed_payload_sha256=content_hash(parsed) if parsed is not None else None,
            parse_status="parse_failed" if error or parsed is None else "parsed",
            parser_error_codes=[str(error)] if error else [], provenance=self.provenance)
        candidate = ParsedExtractionCandidateRevision(**revision, identity=stable_identity("parsed_extraction_candidate_revision_v1", revision))
        parsed_pin = write_asset(self.root / "parsed_candidate.json", candidate.model_dump(mode="json"))
        field_rows, coverage_rows = [], []
        try:provider_payload=json.loads(raw["choices"][0]["message"]["content"])
        except (ValueError,KeyError,IndexError,TypeError):provider_payload={}
        def provider_field(observation, group, name):
            if self.stage == "joint_extraction_v2_candidate":
                return observation["capture_groups"][group].get(name)
            matches=[row for row in provider_payload.get("experimental_observations", [])
                     if row.get("experiment", {}).get("experiment_label_raw")==observation["experiment"].get("experiment_label_raw")
                     and row.get("observation", {}).get("observed_result")==observation["observation"].get("observed_result")]
            if len(matches)!=1:return None  # Ambiguous hydration correspondence remains unknown.
            source=matches[0]
            if group.startswith("interventions."):
                items=source.get("interventions",[]);index=int(group.split(".")[1])
                source=items[index] if index<len(items) else {}
            else:source=source.get(group,{})
            alias={"experimental_unit_raw":"cell_line_or_type_raw", "agent_mention":"agent_or_drug_mention",
                   "target_mention":"intervention_target_mention", "method_raw":"intervention_method_raw"}
            return source.get(alias.get(name,name))
        observations = []
        if self.stage == "experimental_v3_core" and isinstance(parsed, dict):
            observations = parsed.get("experimental_observations", [])
        elif self.stage == "joint_extraction_v2_candidate" and isinstance(parsed, dict):
            # Reuse the same field-evidence/coverage machinery without converting
            # V2 candidates to Native V3 or granting any Core authority.
            for obs in parsed.get("candidate", {}).get("observations", []):
                groups = {}
                for group, identity in (("experimental_factors", "factor_local_id"), ("measurements", "measurement_local_id"), ("observed_results", "result_local_id")):
                    for component in obs[group]:
                        values = {k: v for k, v in component.items()
                                  if k.endswith("_raw") or k in ("raw_text", "qualitative_result")}
                        groups[group + "." + component[identity]] = {**values, "evidence_span_ids": component["evidence_refs"]}
                for key, item in obs["local_context"].items():
                    groups["local_context." + key] = {"value": item["value"], "evidence_span_ids": item["evidence_refs"]}
                observations.append({"observation_id": obs["observation_local_id"], "evidence_span_ids": obs["evidence_refs"],
                    "provenance": {"evidence_spans": parsed["source_evidence"]}, "capture_groups": groups})
            for scope in parsed.get("candidate", {}).get("experiment_scopes", []):
                observations.append({"observation_id": "scope:" + scope["scope_local_id"], "evidence_span_ids": [],
                    "provenance": {"evidence_spans": parsed["source_evidence"]}, "capture_groups": {
                        "shared_context." + key: {"value": item["value"], "evidence_span_ids": item["evidence_refs"]}
                        for key, item in scope["shared_context"].items()}})
        if observations:
            for observation in observations:
                spans = {s["evidence_span_id"]: s for s in observation["provenance"]["evidence_spans"]}
                if "capture_groups" in observation:
                    groups = list(observation["capture_groups"].items())
                else:
                    groups = [(k, observation[k]) for k in ("experiment", "measurement", "observation")]
                    groups += [("interventions." + str(i), row) for i, row in enumerate(observation["interventions"])]
                for group, values in groups:
                    for name, value in values.items():
                        if not (name.endswith("_raw") or name.endswith("_mention") or name in ("observed_result", "raw_text", "qualitative_result", "value")):
                            continue
                        field_path = group + "." + name
                        refs = values.get("evidence_span_ids", observation["evidence_span_ids"])
                        anchors = [r for r in refs if r in spans and isinstance(value, str) and value and value in spans[r]["text"]]
                        present = value is not None
                        provider_value=provider_field(observation,group,name)
                        provided = present and type(provider_value) is type(value) and provider_value == value
                        state = "present" if anchors else "not_extracted" if not present else "invalid"
                        ident = stable_identity("extraction_field_evidence_v1", {"parsed": candidate.identity,
                            "observation": observation["observation_id"], "path": field_path})
                        field = ExtractionFieldEvidence(field_evidence_id=ident, identity=ident,
                            parsed_candidate_revision_identity=candidate.identity, observation_candidate_id=observation["observation_id"],
                            field_path=field_path, field_role=name, raw_text=value if anchors else None,
                            extracted_value=value, provider_value=value if provided else None, value_state=state, evidence_anchor_ids=anchors,
                            source_snapshot_identity=self.snapshot.identity, source_block_id=self.block["block_id"],
                            character_spans=[(spans[r]["char_start"], spans[r]["char_end"]) for r in anchors],
                            anchor_status="exact" if anchors else "unresolved", anchor_validation_status="validated_exact" if anchors else "unresolved",
                            field_schema_status="valid", field_validation_status="source_bound_candidate",
                            normalization_status="unresolved", provenance=self.provenance)
                        field_rows.append(field.model_dump(mode="json"))
                        cid = stable_identity("extraction_coverage_ledger_v1", {"field": ident})
                        coverage_rows.append(ExtractionCoverageRecord(coverage_record_id=cid, identity=cid,
                            source_snapshot_identity=self.snapshot.identity, raw_response_identity=raw_identity,
                            parsed_candidate_revision_identity=candidate.identity, observation_candidate_id=observation["observation_id"],
                            field_path=field_path, capture_profile_identity=VERSION, requested_by_prompt=True,
                            representable_in_response_schema=True, returned_by_provider=provided,
                            preserved_in_raw_response=self.original_bytes and provided, preserved_in_parsed_payload=True,
                            field_evidence_record_present=True, anchor_supplied=bool(refs), anchor_validated=bool(anchors),
                            value_state_available=True, raw_text_available=bool(anchors), extracted_value_available=present,
                            canonical_value_available=False, deterministic_validation_available=True, normalization_available=False,
                            source_presence_status="confirmed_present" if anchors else "unknown", parser_replay_possible=self.original_bytes,
                            validation_replay_possible=True, normalization_replay_possible=False,
                            zero_api_schema_migration_possible=True, provider_reextraction_required=False, source_reingestion_required=False,
                            blocking_reason_codes=[] if anchors else ["field_missing_or_not_literal_source_bound"]).model_dump(mode="json"))
        fields_pin = write_asset(self.root / "field_evidence.json", field_rows)
        coverage_pin = write_asset(self.root / "coverage_ledger.json", coverage_rows)
        needs=[{'source_snapshot_identity':self.snapshot.identity,'block_id':self.block['block_id'],
            'observation_candidate_ids':[r['observation_candidate_id']], 'missing_capture_profile_fields':[r['field_path']]}
            for r in coverage_rows if r['blocking_reason_codes']]
        plan_pin=write_asset(self.root/'selective_reextraction_plan.json',{'requirements':deduplicate_by_block(needs),
            'zero_api_options':zero_api_options({'preserved_in_raw_response':self.original_bytes,
                'preserved_in_parsed_payload':parsed is not None,'deterministic_validation_available':True}),
            'status':'REVIEW_REQUIREMENTS_ONLY_NOT_EXECUTION','provider_call_authorized':False})
        replay = classify_replayability(source_available=True, source_complete=True,
            raw_available=self.original_bytes, raw_hash_valid=self.archive.verify(path, digest),
            parsed_available=parsed is not None, parser_identity_available=True).value
        self.summary = {"stage": self.stage, "request_id": self.attempt.provider_call_attempt_id,
            "source_snapshot": self.source_pin, "parsed_candidate": parsed_pin, "raw_response": self.raw_pin,
            "parsed_candidate_identity": candidate.identity, "source_snapshot_identity": self.snapshot.identity,
            "field_evidence": fields_pin, "coverage_ledger": coverage_pin, "field_count": len(field_rows),
            "selective_reextraction_plan":plan_pin,
            "representation": representation, "replayability_status": replay, "parse_status": candidate.parse_status,
            "attempt_status": self.attempt.status.value, "reused": self.reused,
            "scientific_authorization": False, "real_api_call": self.attempt.real_api_call}
        write_asset(self.root / "capture_summary.json", self.summary)
        if error:
            raise error
        for record in (result or {}).get("records", []):
            record["extraction_asset_capture"] = self.summary
        return result

    def failed(self, error):
        if self.raw_bytes is not None:
            # Exact bytes survive even when the transport's outer JSON parser fails.
            self.finish({}, lambda raw: (_ for _ in ()).throw(ValueError("provider_response_parse_failed:" + str(error))))
        else:
            status = AttemptStatus.provider_http_failed if getattr(error, "http_status", None) else AttemptStatus.provider_transport_failed
            attempt = transition(self.attempt, status, failure_kind=type(error).__name__)
            write_asset(self.root / "attempt_result.json", attempt.model_dump(mode="json"))
