"""Opt-in segmented Quality evidence. Historical single-quote bridge is frozen."""
from __future__ import annotations
from copy import deepcopy

from code_engine.construction.builder_quality_bridge import (
    prepare_quality_candidates, require, sha, canonical, _strict_json,
    validate_construction_document, normalize_directional_relation,
    L1ExtractedClaim, quality, prechecks,
)
from code_engine.construction.source_quote_localization import (
    localize_source_quote_segments, SourceQuoteLocalizationError,
)
from scripts.search_plan_v24_alpha317a_safety_audits import leakage_failed
from scripts.search_plan_v24_alpha317c_reconcile_builder_offline import candidate_id
from code_engine.orchestration.pilot_quality_contract import validate_live_quality_response

VERSION = 'segmented_quality_evidence_v1'


def prepare_segmented_quality_candidates(parsed, document, token, private_identity, *, localization_context=None):
    by_id, survivors, localizations = {}, [], []
    for position, candidate in enumerate(parsed['candidates']):
        cid = candidate_id(token, candidate)
        if cid in by_id:
            require(by_id[cid]['candidate'] == candidate, 'CANDIDATE_ID_COLLISION')
            by_id[cid]['original_array_positions'].append(position)
            continue
        try:
            one, accepted, localized = prepare_quality_candidates(
                {'candidates': [candidate]}, document, token, private_identity,
                localization_context=localization_context)
        except SourceQuoteLocalizationError as error:
            if localization_context is None or 'table_formatting_or_cross_cell' not in str(error):
                raise
            location = localize_source_quote_segments(candidate['construction_evidence_span']['exact_text'],
                                                       document, localization_context)
            record = {'candidate': deepcopy(candidate), 'location': location,
                      'original_array_positions': [position]}
            by_id[cid] = record
            localizations.append({'candidate_id': cid, 'candidate_payload_sha256': sha(canonical(candidate)),
                                  'localization': location})
            # Concatenation is used only to check forbidden identity leakage.
            visible_for_leakage = ' '.join(s['original_source_text'] for s in location['source_quote_segments'])
            if leakage_failed(candidate['neutral_proposition'], private_identity['title_1'], visible_for_leakage):
                continue
            survivors.append({'candidate_id': cid, 'candidate_payload_sha256': sha(canonical(candidate)),
                              'candidate': deepcopy(candidate), 'original_array_positions': [position],
                              'segmented_location': location})
        else:
            record = one[cid]
            record['original_array_positions'] = [position]
            by_id[cid] = record
            localizations.extend(localized)
            if accepted:
                accepted[0]['original_array_positions'] = record['original_array_positions']
                survivors.extend(accepted)
    survivors.sort(key=lambda row: (row['candidate_payload_sha256'], row['candidate_id']))
    return by_id, survivors, localizations


def _layout_context(location):
    # Explicit whitelist: source layout only, no permission/status/hashes/paths.
    def cell(value):
        keys = ('text', 'row', 'column', 'rowspan', 'colspan', 'rowspan_raw', 'colspan_raw',
                'scope_raw', 'headers_raw', 'source_xpath', 'tag')
        return {key: deepcopy(value[key]) for key in keys if key in value}
    layouts = []
    for segment in location['source_quote_segments']:
        table = segment.get('structural_source_lineage', {}).get('table_context')
        if table:
            material = {key: deepcopy(table[key]) for key in
                        ('table_xpath', 'source_headers_attribute', 'unresolved_header_ids') if key in table}
            if table.get('cell'):
                material['cell'] = cell(table['cell'])
            for key in ('header_cells', 'source_row_cells', 'explicit_header_references'):
                if key in table:
                    material[key] = [cell(row) if isinstance(row, dict) else deepcopy(row) for row in table[key]]
            layouts.append({'segment_index': segment['segment_index'], 'table': material})
    return layouts


def build_segmented_quality_payload(token, survivors, document, private_identity):
    require(1 <= len(survivors) <= 3, 'QUALITY_GROUP_CARDINALITY')
    require(survivors == sorted(survivors, key=lambda item: (item['candidate_payload_sha256'], item['candidate_id'])),
            'QUALITY_GROUP_CANDIDATE_ORDER_NOT_CANONICAL')
    packets = []
    for item in survivors:
        if 'segmented_location' not in item:
            packets.extend(prechecks.build_quality_payload(token, [item], document, private_identity)['candidate_packets'])
            continue
        candidate, location = item['candidate'], item['segmented_location']
        evidence = {'evidence_segments': [{'segment_index': row['segment_index'], 'text': row['original_source_text']}
                                        for row in location['source_quote_segments']],
                    'table_layout_context': _layout_context(location), 'continuous_quote': location['continuous_quote']}
        packet = {'candidate_id': item['candidate_id'], 'scientific_fields': {key: candidate[key] for key in prechecks.SCIENTIFIC_FIELDS},
                  'neutral_proposition': candidate['neutral_proposition'], 'evidence': evidence}
        for segment in evidence['evidence_segments']:
            audited = {**packet, 'evidence': {'exact_evidence_span': segment['text'], 'bounded_local_context': segment['text']}}
            quality.audit_quality_payload({'source_group_id': quality.source_group_id(token), 'candidate_packets': [audited]},
                                           {**private_identity, 'private_source_token': token})
        # Layout text receives the same identity/blinding check as direct evidence.
        audited = {**packet, 'evidence': {'exact_evidence_span': canonical(evidence['table_layout_context']).decode(),
                                        'bounded_local_context': ''}}
        quality.audit_quality_payload({'source_group_id': quality.source_group_id(token), 'candidate_packets': [audited]},
                                       {**private_identity, 'private_source_token': token})
        packets.append(packet)
    return {'source_group_id': quality.source_group_id(token), 'candidate_packets': packets}


def project_segmented_quality_accepted_builder_claims(
    *, document: dict, private_source_token: str, source_identity: dict,
    private_identity: dict, builder_request_manifest: dict,
    builder_response_raw: bytes, builder_response_sha256: str,
    quality_request_manifest: dict, quality_response_raw: bytes,
    quality_response_sha256: str,
) -> dict[str, Any]:
    """Caller verifies immutable source admission/roots; this checks every join.

    No file or network access. Public bibliographic identity stays controller
    side. Only exact, source-bound QUALITY_PASS candidates become L1 claims.
    """
    validate_construction_document(document, private_source_token)
    require(source_identity.get("pmid") and source_identity.get("pmcid"), "SOURCE_IDENTITY_REQUIRED")
    require(all(private_identity.get(k) == source_identity.get(k)
                for k in ("pmid", "pmcid")), "PRIVATE_SOURCE_IDENTITY_MISMATCH")
    if source_identity.get("doi") is not None:
        require(private_identity.get("doi") == source_identity["doi"], "SOURCE_DOI_MISMATCH")
    document_sha = sha(canonical(document))
    bm, qm = builder_request_manifest, quality_request_manifest
    require(document_sha == bm["construction_document_sha256"] == qm["construction_document_sha256"], "DOCUMENT_HASH_MISMATCH")
    require(sha(canonical(bm["request"])) == bm["request_sha256"] == qm["builder_request_sha256"], "BUILDER_REQUEST_HASH_MISMATCH")
    require(sha(canonical(qm["request"])) == qm["request_sha256"], "QUALITY_REQUEST_HASH_MISMATCH")
    require(sha(builder_response_raw) == builder_response_sha256 == qm["builder_response_sha256"], "BUILDER_RESPONSE_HASH_MISMATCH")
    require(sha(quality_response_raw) == quality_response_sha256, "QUALITY_RESPONSE_HASH_MISMATCH")
    require(bm["scientific_source_input_sha256"] == sha(canonical({
        "abstract_text": document["abstract_text"], "body_text": document["body_text"]})), "BUILDER_SOURCE_INPUT_MISMATCH")
    require(bm["opaque_source_token_sha256"] == sha(private_source_token.encode()) == qm["private_source_token_sha256"], "SOURCE_TOKEN_HASH_MISMATCH")
    br, qr = _strict_json(builder_response_raw), _strict_json(quality_response_raw)
    for response, manifest in ((br, bm), (qr, qm)):
        require(response["model"] == manifest["request"]["model"], "PROVIDER_MODEL_MISMATCH")
        require(len(response["choices"]) == 1 and response["choices"][0]["finish_reason"] == "stop", "INCOMPLETE_PROVIDER_RESPONSE")
    schema = bm["expected_response_schema"]
    expected_user = ("Source token: " + private_source_token + "\nAbstract: " + document["abstract_text"]
                     + "\nBody: " + document["body_text"] + "\nOutput schema: " + canonical(schema).decode() + "\n")
    require(bm["request"]["messages"][1]["content"] == expected_user, "BUILDER_VISIBLE_INPUT_MISMATCH")
    parsed = _strict_json(br["choices"][0]["message"]["content"].encode())
    prechecks.validate_builder_response(canonical(parsed), private_source_token, schema)
    localization_context = qm.get("source_localization_context")
    if localization_context is not None:
        require(qm.get("source_quote_localization_policy") == VERSION and
                qm.get("source_localization_context_sha256") == sha(canonical(localization_context)), "SOURCE_LOCALIZATION_CONTEXT_MISMATCH")
        require(localization_context.get("source_identity") == {k: str(source_identity[k]) for k in ("pmcid", "pmid")}, "SOURCE_LOCALIZATION_IDENTITY_MISMATCH")
    by_id, survivors, localizations = prepare_segmented_quality_candidates(
        parsed, document, private_source_token, private_identity, localization_context=localization_context)
    expected_payload = build_segmented_quality_payload(private_source_token, survivors, document, private_identity)
    if localization_context is not None:
        require(localizations == qm.get("source_quote_localizations"), "SOURCE_LOCALIZATION_AUDIT_MISMATCH")
    require(expected_payload == qm["quality_payload"], "QUALITY_INPUT_CANDIDATE_OR_EVIDENCE_MISMATCH")
    packets = expected_payload["candidate_packets"]
    # The exact model-visible packet list must actually occur in the frozen request.
    require(canonical(packets).decode() in qm["request"]["messages"][1]["content"], "QUALITY_VISIBLE_INPUT_MISMATCH")
    quality_parsed = _strict_json(qr["choices"][0]["message"]["content"].encode())
    judgments = validate_live_quality_response(quality_parsed, payload=expected_payload, schema=qm["expected_response_schema"])
    eligible = {j["candidate_id"] for j in judgments if quality.quality_result(j["criteria"])["overall_quality_state"] == "QUALITY_ELIGIBLE"}
    claims = []
    for cid, record in by_id.items():
        if cid not in eligible:
            continue
        candidate, location = record["candidate"], record["location"]
        if location.get("matching_policy_version") == "source_quote_segments_v1":
            segments = location["source_quote_segments"]
            claim = L1ExtractedClaim(
                claim_id=cid, paper_id=source_identity["pmid"], chunk_id=location["source_localization_audit"]["anchor_id"],
                chunk_hash=sha(canonical(segments)), domain_id="general_biomedical",
                prompt_profile_id=bm["builder_v4_version"], prompt_version=bm["selected_abstraction_variant"],
                output_schema_version="BuilderOutputSchemaV4", extraction_policy_version=VERSION,
                model_name=br["model"], model_family=bm["provider"], compiled_prompt_hash=bm["prompt_sha256"],
                subject_raw=candidate["actor_or_intervention"], object_raw=candidate["response_or_endpoint"],
                relation_raw=candidate["relation_direction"], evidence_sentence="", evidence_quote="",
                record_kind="builder_quality_segmented_reviewable_claim", candidate_id=cid,
                quality_candidate_id=cid, quality_source_group_id=expected_payload["source_group_id"],
                quality_criterion_states=next(j["criteria"] for j in judgments if j["candidate_id"] == cid),
                neutral_proposition=candidate["neutral_proposition"], builder_candidate=deepcopy(candidate),
                original_array_positions=record["original_array_positions"], source_identity=deepcopy(source_identity),
                source_quote_segments=deepcopy(segments), source_quote_localization=deepcopy(location),
                segmented_construction_document=deepcopy(document), segmented_source_context=deepcopy(localization_context),
                source_scope="full_text", evidence_tier="fulltext_evidence", experimental_observation_verified=False,
                canonical_graph_eligible=False, conflict_reasoning_eligible=False, scientific_authorization=False,
                context={k: candidate[k] for k in ("species", "biological_unit", "intrinsic_conditioning", "intrinsic_therapy_context", "intrinsic_disease_or_genotype_context")},
                source_bindings={"construction_document_sha256": document_sha, "builder_request_sha256": bm["request_sha256"],
                                 "builder_response_sha256": builder_response_sha256, "quality_request_sha256": qm["request_sha256"],
                                 "quality_response_sha256": quality_response_sha256})
            claims.append(claim.model_dump(mode="json"))
            continue
        start, end = location["body_document_start_offset"], location["body_document_end_offset"]
        paragraph = next(p for p in document["paragraphs"] if p["span_id"] == location["anchor_id"])
        context = {k: candidate[k] for k in ("species", "biological_unit", "intrinsic_conditioning", "intrinsic_therapy_context", "intrinsic_disease_or_genotype_context")}
        relation = normalize_directional_relation(candidate["relation_direction"])
        # Unknown types, statement role, design, and direct sign remain unknown.
        claim = L1ExtractedClaim(
            claim_id=cid, paper_id=source_identity["pmid"], chunk_id=location["anchor_id"], chunk_hash=sha(paragraph["text"].encode()),
            domain_id="general_biomedical", prompt_profile_id=bm["builder_v4_version"], prompt_version=bm["selected_abstraction_variant"],
            output_schema_version="BuilderOutputSchemaV4", extraction_policy_version=VERSION, model_name=br["model"],
            model_family=bm["provider"], compiled_prompt_hash=bm["prompt_sha256"],
            subject_raw=candidate["actor_or_intervention"], object_raw=candidate["response_or_endpoint"],
            relation_raw=candidate["relation_direction"], relation_family=relation.relation_family, direction=relation.direction,
            polarity_type=relation.polarity_type, context=context, species=candidate["species"] or "",
            evidence_sentence=document["body_text"][start:end], evidence_quote=document["body_text"][start:end],
            section=" / ".join(paragraph["section_headings"]),
            record_kind="builder_quality_reviewable_claim", candidate_id=cid, neutral_proposition=candidate["neutral_proposition"],
            builder_candidate=deepcopy(candidate), original_array_positions=record["original_array_positions"],
            evidence_span={"source_field": "body", "start_offset": start, "end_offset": end, "coordinate_end_semantics": "exclusive", "offset_unit": "Unicode code point", "exact_text": document["body_text"][start:end], "anchor_id": location["anchor_id"]},
            source_scope="full_text", evidence_tier="fulltext_evidence", source_identity=deepcopy(source_identity),
            quality_candidate_id=cid, quality_source_group_id=expected_payload["source_group_id"],
            quality_criterion_states=next(j["criteria"] for j in judgments if j["candidate_id"] == cid),
            context_authority="builder_reported_not_independently_experiment_validated",
            experimental_observation_verified=False,
            unavailable_experimental_fields=["validated_endpoint_types", "comparator", "dose", "route", "validated_measurement", "observation_result", "validated_intervention_semantics"],
            source_bindings={"construction_document_sha256": document_sha, "body_utf8_sha256": sha(document["body_text"].encode()),
                             "builder_request_sha256": bm["request_sha256"], "builder_response_sha256": builder_response_sha256,
                             "quality_request_sha256": qm["request_sha256"], "quality_response_sha256": quality_response_sha256,
                             "source_token_sha256": sha(private_source_token.encode())},
        )
        output = claim.model_dump(mode="json")
        if localization_context is not None:
            # A future real Quality decision may consume this record; an
            # equivalent quote must never be relabeled as verbatim evidence.
            output["source_quote_localization"] = record["location"]
        claims.append(output)
    return {"claims": claims, "quality_accepted_count": len(eligible), "quality_not_accepted_ids": sorted(set(by_id) - eligible),
            "exact_duplicate_candidates_removed": sum(len(r["original_array_positions"]) - 1 for r in by_id.values()),
            "experimental_observations_created": 0}

