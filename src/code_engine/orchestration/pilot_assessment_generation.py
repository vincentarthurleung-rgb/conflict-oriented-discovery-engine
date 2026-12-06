"""Automatic, conservative B3/B4 candidates from retained native observations.

No model, equivalence ontology, causal judgment or authority is introduced.
Literal field recovery is deliberately incomplete: unsupported paraphrases stay
unknown. The existing B3/B4 validators consume the generated versioned packets.
"""
from __future__ import annotations

from copy import deepcopy
from itertools import combinations, islice
from pathlib import Path
import hashlib
import json

from code_engine.discovery.ai_review_shadow import content_hash, file_hash
from code_engine.orchestration.pilot_inclusion import VERSION as B3, question_identity
from code_engine.orchestration.pilot_comparison import VERSION as B4, FACETS, AXES, Proposition, PairAssessment, publication_identity_distinct
from code_engine.schemas.fulltext_observation import ExperimentalObservationV3
from pydantic import BaseModel, ConfigDict, create_model
from typing import Literal
from code_engine.orchestration.pilot_comparison import Facet

VERSION = 'native_source_assessment_generation_v1'


def native_evidence(record):
    """Consume the existing source/packet coordinate mapping, never re-localize."""
    envelope = json.loads(Path(record['core']).read_text())
    formal = ExperimentalObservationV3.model_validate(envelope['ExperimentalObservationV3']).model_dump(mode='json')
    source = record['source']; article = Path(source['article_path'])
    expected = source['binding']['source_sha256']
    if file_hash(article) != expected or formal['provenance']['fulltext_source_hash'] != expected:
        raise ValueError('B3_native_source_hash_mismatch')
    doc = json.loads(article.read_text()); identity = source['identity']
    if str(doc['pmid']) != str(identity['pmid']) or doc['pmcid'] != identity['pmcid']:
        raise ValueError('B3_article_identity_mismatch')
    if str(formal['provenance']['pmid']) != str(identity['pmid']) or formal['provenance']['pmcid'] != identity['pmcid']:
        raise ValueError('B3_native_publication_mismatch')
    packet = json.loads(Path(record['packet']).read_text())
    mapped = {}
    for span in packet['evidence_spans']: mapped.setdefault(span['evidence_span_id'], []).append(span)
    spans = []
    lineage=record.get('v3_lineage') or record.get('v3_lineage_material')
    for native in formal['provenance']['evidence_spans']:
        candidates=mapped.get(native['evidence_span_id'], [])
        if not candidates:
            raise ValueError('B3_missing_or_multi_region_evidence_mapping')
        segmented=any(span.get('evidence_segment_id') for span in candidates)
        grouped=any(span.get('parent_block_span') for span in candidates)
        if segmented or grouped:
            # Every physical source segment is rederived from the exact original
            # block and frozen window. A parent evidence ID alone proves nothing.
            if not lineage: raise ValueError('B3_grouped_window_lineage_required')
            from code_engine.fulltext.source_windows import mapped_evidence_segments,extraction_block
            window=lineage['window'];block=extraction_block(window,identity['pmcid'],identity['pmid'])
            source_blocks=lineage['source_blocks']
            if source_blocks.get(native['block_id'])!=block['text']: raise ValueError('B3_source_block_lineage_mismatch')
            matches=mapped_evidence_segments(window,native,block=block,segmented_structural=segmented)
            if len(matches)!=len(candidates) or any(any(span.get(k)!=v for k,v in expected_span.items()) for span,expected_span in zip(candidates,matches)):
                raise ValueError('B3_native_window_source_mapping_mismatch')
        elif len(candidates)!=1:
            raise ValueError('B3_missing_or_multi_region_evidence_mapping')
        elif any(native[k] != candidates[0].get(k) for k in ('block_id','text','text_hash','char_start','char_end')):
            raise ValueError('B3_native_packet_anchor_mismatch')
        for span in candidates:
            # Validate each original cell/run separately; their concatenation is
            # never substituted for a continuous source quotation.
            if not span.get('source_xml_pin'):
                section = doc['sections'][span['section_index']]
                text = section['text']; start, end = span['char_start'], span['char_end']
                if section.get('block_id') and section['block_id'] != span.get('block_id',section['block_id']):
                    raise ValueError('B3_source_block_mismatch')
                if span.get('source_section_text_sha256') and hashlib.sha256(text.encode()).hexdigest()!=span['source_section_text_sha256']:
                    raise ValueError('B3_source_section_hash_mismatch')
                if not (0 <= start < end <= len(text) and text[start:end] == span['text']):
                    raise ValueError('B3_source_coordinates_mismatch')
            if hashlib.sha256(span['text'].encode()).hexdigest() != span['text_hash']:
                raise ValueError('B3_source_quote_hash_mismatch')
            spans.append(deepcopy(span))
    return formal, spans


def literal_facet(value, spans, allowed=None):
    refs = [s['evidence_span_id'] for s in spans if isinstance(value, str) and value.strip()
            and value in s['text'] and (allowed is None or s['evidence_span_id'] in allowed)]
    return {'value': value if refs else None, 'evidence_refs': refs,
            'uncertainty': 'Literal source field only; semantic equivalence and scope require review' if refs
                else 'UNKNOWN: extracted value absent, paraphrased, or not in its bound evidence'}


def recovered_facets(formal, spans):
    exp, meas, result = (formal[k] for k in ('experiment', 'measurement', 'observation'))
    primary = [i for i in formal['interventions'] if i['role'] == 'primary']
    intervention = primary[0] if len(primary) == 1 else {}
    values = dict(entity=meas.get('measured_entity_mention'), factor=intervention.get('agent_mention'),
        focal_contrast=result.get('comparison_raw'), tested_arm=exp.get('comparison_arm_raw'),
        reference_arm=exp.get('control_arm_raw'), shared_conditions=intervention.get('condition_raw'),
        system=exp.get('model_system_raw'), species=exp.get('species_raw'),
        cell_type=exp.get('experimental_unit_raw'), tissue=exp.get('tissue_raw'),
        endpoint=meas.get('endpoint_raw'), assay=meas.get('assay_or_readout_raw'),
        time=intervention.get('duration_raw'), dose=intervention.get('dose_raw'), genotype=exp.get('genotype_raw'),
        statistical_interpretation=result.get('statistical_support_raw'))
    scopes = {k: meas['evidence_span_ids'] for k in ('entity','endpoint','assay')}
    scopes.update({k: intervention.get('evidence_span_ids', []) for k in ('factor','dose','time','shared_conditions')})
    scopes.update(focal_contrast=result['evidence_span_ids'], statistical_interpretation=result['evidence_span_ids'])
    return {k: literal_facet(values[k], spans, scopes.get(k)) for k in FACETS}


def generate_inclusion(request, record):
    formal, spans = native_evidence(record)
    facets = recovered_facets(formal, spans)
    mapping = {'entity':'entity', 'intervention':'factor', 'endpoint':'endpoint',
               'biological_system':'system', 'comparator':'reference_arm', 'timepoint':'time'}
    dims = []
    # Question criteria remain bound to the original intake; no outcome-based selection.
    for dimension, question in request.get('scientific_scope', request.get('scope', {})).items():
        if dimension not in (*mapping, 'study_design') or not isinstance(question, str) or not question: continue
        facet = facets.get(mapping.get(dimension), {'value':None, 'evidence_refs':[]})
        supported = facet['value'] is not None and question == facet['value']
        dims.append({'dimension':dimension, 'question_value':question,
            'assessment':'SUPPORTED' if supported else 'UNKNOWN', 'source_value':facet['value'],
            'evidence_refs':facet['evidence_refs'] if supported else []})
    return {'source_identity':record['source']['identity'],
        'source_content_sha256':record['source']['binding']['source_sha256'],
        'scope_level':'observation', 'scope_identity':formal['observation_id'],
        'observation_sha256':content_hash(formal), 'core_sha256':file_hash(record['core']),
        'transformation_version':VERSION, 'question_identity':question_identity(request),
        'dimension_assessments':dims, 'evidence_spans':spans,
        'source_fields':facets, 'reason':'Native observation and source anchors verified; only exact scoped field matches asserted',
        'producer':VERSION, 'scientific_authorization':False,
        'uncertainty':['Literal matching is not semantic applicability approval',
                       'Unknown question constraints are not exclusion', 'Publication/cohort independence not established']}


def generate_comparison(request, ledger, records):
    byid = {r['scope_identity']:r for r in ledger['rows'] if r['scope_level']=='observation'}
    props = []; dependencies = []
    for record in records:
        formal, spans = native_evidence(record); oid = formal['observation_id']
        row = byid.get(oid)
        if not row or row['assessment_state'] != 'ASSESSED' or row['decision']=='EXCLUDED': continue
        facets = row.get('source_fields') or recovered_facets(formal, spans); result = formal['observation']
        desc = literal_facet(result['observed_result'], spans, result['evidence_span_ids'])
        direction = {'positive':'increase','negative':'decrease'}.get(formal['candidate_relation']['lexical_direction'], 'unknown')
        if desc['value'] is None: direction = 'unknown'
        # A sign 0 or nonsignificant result is never converted to zero effect.
        oriented = all(facets[k]['value'] for k in ('focal_contrast','tested_arm','reference_arm'))
        prop = Proposition(key=oid, scope_identity=oid, experiment_identity=formal['experiment']['experiment_id'],
            native_observation_id=oid, retained_native_pins=[{'path':str(record['core'].resolve()), 'sha256':file_hash(record['core'])}],
            facets=facets, factor_role='unresolved',
            result={'direction':direction, 'description':desc,
                    'effect_size':literal_facet(result.get('quantitative_result_raw'), spans, result['evidence_span_ids']),
                    'comparator_orientation':'tested_vs_reference' if oriented else 'unresolved'},
            missing_information=[k for k,v in facets.items() if v['value'] is None]+['cohort_independence','scientific_authorization'],
            provenance=VERSION)
        props.append(prop.model_dump(mode='json'))
        dependencies.extend([{'path':str(Path(record['source']['article_path']).resolve()),'sha256':record['source']['binding']['source_sha256']},
                             {'path':str(Path(record['packet']).resolve()),'sha256':file_hash(record['packet'])}])
    pairs = []
    mapping = dict(biological_entity='entity', intervention='factor', contrast='focal_contrast', endpoint='endpoint',
                   assay='assay', system='system', conditions='shared_conditions')
    cross_paper=((a,b) for a,b in combinations(props,2) if publication_identity_distinct(byid[a['key']]['source_identity'],byid[b['key']]['source_identity']) is True)
    allowed_pairs = request.get('comparison_pair_keys')
    if allowed_pairs is not None:
        allowed_pairs = {tuple(sorted(pair)) for pair in allowed_pairs}
        cross_paper = ((a,b) for a,b in cross_paper if tuple(sorted((a['key'],b['key']))) in allowed_pairs)
    for a,b in islice(cross_paper, request.get('max_pairs')):
        axes = []
        for axis in AXES:
            if axis == 'source_support':
                av = [s['evidence_span_id'] for s in byid[a['key']]['evidence_spans']]
                bv = [s['evidence_span_id'] for s in byid[b['key']]['evidence_spans']]
                decision = 'MATCH'; reason = 'Both native source identities and exact evidence coordinates verified; support sufficiency not approved'
            else:
                af,bf = (p['facets'][mapping[axis]] for p in (a,b)); av,bv=af['evidence_refs'],bf['evidence_refs']
                decision = 'UNKNOWN' if af['value'] is None or bf['value'] is None else 'MATCH' if af['value']==bf['value'] else 'DIFFERENT'
                reason = 'Exact source field comparison only; different text is not a formal incompatibility or equivalence decision'
            axes.append(dict(dimension=axis,decision=decision,evidence_refs_a=av,evidence_refs_b=bv,reason=reason))
        contexts=[]
        for key in ('system','time','dose','genotype','shared_conditions'):
            av,bv=(p['facets'][key]['value'] for p in (a,b))
            state='missing_both' if av is None and bv is None else 'missing_a' if av is None else 'missing_b' if bv is None else 'same' if av==bv else 'different'
            contexts.append(dict(axis=key,facet=key,status=state,reason='Source-specific literal context; differences retained without causal explanation'))
        pairs.append(PairAssessment(left=a['key'],right=b['key'],axes=axes,contexts=contexts,producer=VERSION).model_dump(mode='json'))
    return {'schema_version':B4,'question_identity':question_identity(request),'propositions':props,'pairs':pairs,
            'dependency_pins':dependencies,'producer':VERSION,'scientific_authorization':False}


class InclusionDimension(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)
    dimension: Literal['entity','intervention','endpoint','biological_system','comparator','timepoint','study_design']
    question_value: str
    source_value: str | None
    assessment: Literal['SUPPORTED','MISMATCH','UNKNOWN']
    evidence_refs: list[str]


class InclusionProposal(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)
    dimension_assessments: list[InclusionDimension]
    source_fields: dict[str, Facet]
    reason: str
    uncertainty: list[str]


# V1 remains frozen. V2 makes the exact facet set visible to the provider,
# rather than requiring an undocumented post-response dictionary key check.
INCLUSION_CONTRACT_V2 = 'source_applicability_candidate_v2'
INCLUSION_CONTRACT_V3 = 'source_applicability_candidate_v3_literal_fields'
LITERAL_FIELD_RULE = (
    'Each source_fields.*.value and dimension_assessments.*.source_value is either null or an exact, case-sensitive, '
    'contiguous substring of at least one cited source_evidence.text. Evidence IDs alone do not prove a value. '
    'Do not return normalized categories, expanded abbreviations, paraphrases, combined fragments, inferred species, '
    'or a question term unless that exact string occurs in cited source text. '
    'Raw names belong in value; explanations belong in uncertainty or reason. '
    'When a literal value cannot be cited, use null and evidence_refs=[]; never repair a value by guessing. '
    'A missing or nonliteral field is a technical contract failure, not scientific UNKNOWN.'
)
InclusionFacetsV2 = create_model(
    'InclusionFacetsV2', __config__=ConfigDict(extra='forbid', strict=True),
    **{name: (Facet, ...) for name in FACETS},
)


class InclusionProposalV2(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)
    dimension_assessments: list[InclusionDimension]
    source_fields: InclusionFacetsV2
    reason: str
    uncertainty: list[str]


class InclusionDimensionV3(InclusionDimension):
    uncertainty: str | None = None


class InclusionProposalV3(InclusionProposalV2):
    dimension_assessments: list[InclusionDimensionV3]


def _inclusion_dimensions(candidate):
    """Freeze exactly the dimensions already derived from intake, not outcomes."""
    dimensions = []
    seen = set()
    for row in candidate['dimension_assessments']:
        dimension, question_value = row['dimension'], row['question_value']
        if dimension in seen or dimension not in InclusionDimension.model_fields['dimension'].annotation.__args__:
            raise ValueError('B3_duplicate_or_unsupported_frozen_dimension')
        if not isinstance(question_value, str) or not question_value.strip():
            raise ValueError('B3_frozen_dimension_question_required')
        seen.add(dimension)
        dimensions.append({'dimension': dimension, 'question_value': question_value})
    return dimensions


def inclusion_proposal_schema_v2(dimensions, *, contract_version="v2"):
    """One source of truth for rendering and validation of the V2 contract."""
    schema = (InclusionProposalV3 if contract_version == "v3" else InclusionProposalV2).model_json_schema()
    rows = schema['properties']['dimension_assessments']
    rows['minItems'] = rows['maxItems'] = len(dimensions)
    # The provider can see the exact frozen question values and that every
    # dimension must occur once. Runtime acceptance checks the same binding.
    if dimensions:
        variants = [
            {'allOf': [{'$ref': '#/$defs/InclusionDimensionV3' if contract_version == 'v3' else '#/$defs/InclusionDimension'},
                       {'properties': {k: {'const': v} for k, v in binding.items()}}]}
            for binding in dimensions
        ]
        rows['items'] = {'oneOf': variants}
        rows['allOf'] = [{'contains': variant, 'minContains': 1, 'maxContains': 1}
                         for variant in variants]
    return schema



def _literal_field_contract(spans):
    evidence, seen_segments = {}, set()
    for span in spans:
        identity, text = span.get('evidence_span_id'), span.get('text')
        if not isinstance(identity, str) or not isinstance(text, str):
            raise ValueError('B3_literal_evidence_index_invalid')
        segment = span.get('evidence_segment_id')
        if identity in evidence and (not segment or any(not row.get('segment_id') for row in evidence[identity])):
            raise ValueError('B3_literal_evidence_index_invalid')
        if segment and segment in seen_segments:
            raise ValueError('B3_literal_evidence_segment_collision')
        if segment:
            seen_segments.add(segment)
        evidence.setdefault(identity, []).append({
            'segment_id': segment, 'text_sha256': hashlib.sha256(text.encode()).hexdigest(),
            'coordinates_sha256': content_hash({key: span.get(key) for key in
                ('section_index', 'char_start', 'char_end', 'source_xpath', 'source_xml_pin', 'source_region_id')}),
        })
    return {'version': INCLUSION_CONTRACT_V3, 'source_field_names': list(FACETS),
            'value_policy': 'exact_case_sensitive_contiguous_substring_of_one_cited_physical_evidence_segment',
            'missing_value': None, 'missing_evidence_refs': [], 'evidence_segments': evidence}


def inclusion_model_payload(request, record, candidate, *, contract_version='v1'):
    if contract_version not in ('v1', 'v2', 'v3'):
        raise ValueError('B3_unknown_inclusion_contract')
    formal, spans = native_evidence(record)
    payload = {'prompt_version':VERSION+':B3', 'prompt':
        'Return JSON only using the supplied schema. Extract source-bound fields and propose observation applicability to the frozen research question. '
        'This is a candidate assessment, not scientific authorization. Each present source_value and facet value must be a literal substring '
        'of its cited authorized evidence. Preserve unknowns, observation scope and comparator roles. Do not assess conflicts or infer causal authority. '
        'Do not use title/abstract topic overlap as experimental support. Do not invent missing methods or equate nonsignificance with zero effect.',
        'input':{'question':request['question'],'criteria':request.get('scientific_scope',request.get('scope',{})),
                 'observation':formal,'source_evidence':spans,'output_schema':InclusionProposal.model_json_schema()}}
    if contract_version in ('v2', 'v3'):
        dimensions = _inclusion_dimensions(candidate)
        expected = {row['dimension']: row['question_value'] for row in dimensions}
        criteria = {k: v for k, v in payload['input']['criteria'].items()
                    if k in InclusionDimension.model_fields['dimension'].annotation.__args__
                    and isinstance(v, str) and v}
        if expected != criteria:
            raise ValueError('B3_frozen_dimensions_do_not_cover_request')
        payload['prompt_version'] = INCLUSION_CONTRACT_V3 if contract_version == 'v3' else INCLUSION_CONTRACT_V2
        payload['prompt'] += (
            ' Include all sixteen named source_fields keys, including unknown fields. '
            'For missing values use null and an empty evidence_refs list, with explicit uncertainty. '
            'Return each frozen dimension exactly once with its unchanged question_value. '
            'UNKNOWN is a valid scientific assessment; malformed JSON or an incomplete contract is a technical failure. '
            'A known source_value still needs literal source evidence when its applicability assessment is UNKNOWN.'
        )
        payload['input']['inclusion_contract'] = {
            'version': payload['prompt_version'], 'frozen_dimensions': dimensions,
        }
        payload['input']['output_schema'] = inclusion_proposal_schema_v2(dimensions, contract_version=contract_version)
        if contract_version == 'v3':
            payload['prompt'] += ' ' + LITERAL_FIELD_RULE
            payload['input']['literal_field_contract'] = _literal_field_contract(spans)
        validate_inclusion_model_request(payload)
    return payload


def validate_inclusion_model_request(payload, *, request_body=None):
    """Validate V2 payload and the actual rendered paid request before reserve.

    V1 is intentionally untouched. The optional body check prevents a backend
    renderer from silently losing schema, frozen criteria, or JSON instructions.
    """
    if payload.get('prompt_version') not in (INCLUSION_CONTRACT_V2, INCLUSION_CONTRACT_V3):
        raise ValueError('B3_v2_request_contract_required')
    value = payload.get('input', {})
    contract = value.get('inclusion_contract', {})
    if contract.get('version') != payload['prompt_version']:
        raise ValueError('B3_v2_request_contract_missing')
    dimensions = contract.get('frozen_dimensions')
    if not isinstance(dimensions, list):
        raise ValueError('B3_frozen_dimensions_required')
    normalized = _inclusion_dimensions({'dimension_assessments': dimensions})
    if normalized != dimensions:
        raise ValueError('B3_frozen_dimension_shape_mismatch')
    criteria = {k: v for k, v in value.get('criteria', {}).items()
                if k in InclusionDimension.model_fields['dimension'].annotation.__args__
                and isinstance(v, str) and v}
    if {row['dimension']: row['question_value'] for row in dimensions} != criteria:
        raise ValueError('B3_frozen_dimensions_do_not_cover_request')
    if value.get('output_schema') != inclusion_proposal_schema_v2(dimensions, contract_version='v3' if payload['prompt_version'] == INCLUSION_CONTRACT_V3 else 'v2'):
        raise ValueError('B3_v2_output_schema_drift')
    prompt = payload.get('prompt')
    if not isinstance(prompt, str) or 'Return JSON only using the supplied schema.' not in prompt:
        raise ValueError('B3_v2_json_instruction_missing')
    if payload['prompt_version'] == INCLUSION_CONTRACT_V3:
        if LITERAL_FIELD_RULE not in prompt or value.get('literal_field_contract') != _literal_field_contract(value.get('source_evidence', [])):
            raise ValueError('B3_v3_literal_field_contract_drift')
    if request_body is not None:
        messages = request_body.get('messages', [])
        if (len(messages) != 2 or messages[0] != {'role': 'system', 'content': prompt}
                or messages[1].get('role') != 'user'
                or set(messages[1]) != {'role', 'content'}
                or request_body.get('response_format') != {'type': 'json_object'}):
            raise ValueError('B3_v2_actual_request_contract_mismatch')
        try:
            actual_input = json.loads(messages[1]['content'])
        except (TypeError, ValueError) as error:
            raise ValueError('B3_v2_actual_request_input_invalid') from error
        if actual_input != value:
            raise ValueError('B3_v2_actual_request_input_drift')
    return True


def accept_inclusion_proposal(candidate, output, *, contract_version='v1'):
    if contract_version not in ('v1', 'v2', 'v3'):
        raise ValueError('B3_unknown_inclusion_contract')
    model = InclusionProposalV3 if contract_version == 'v3' else InclusionProposalV2 if contract_version == 'v2' else InclusionProposal
    proposal=model.model_validate(output).model_dump(mode='json')
    spans=candidate['evidence_spans']; evidence={}
    for span in spans:
        evidence.setdefault(span['evidence_span_id'], []).append(span)
    if contract_version in ('v2', 'v3'):
        if contract_version == 'v2' and len(evidence) != len(spans):
            raise ValueError('B3_duplicate_evidence_identity')
        if contract_version == 'v3':
            _literal_field_contract(spans)
        frozen = {d['dimension']: d['question_value'] for d in _inclusion_dimensions(candidate)}
        proposed = proposal['dimension_assessments']
        if (len(proposed) != len(frozen)
                or len({d['dimension'] for d in proposed}) != len(proposed)
                or {d['dimension']: d['question_value'] for d in proposed} != frozen):
            raise ValueError('B3_model_frozen_dimension_coverage_mismatch')
    if set(proposal['source_fields'])!=set(FACETS): raise ValueError('B3_all_source_facets_required')
    for value in proposal['source_fields'].values():
        if contract_version in ('v2', 'v3') and value['value'] is None and value['evidence_refs']:
            raise ValueError('B3_unknown_field_cannot_claim_evidence')
        if value['value'] is not None and (not value['evidence_refs'] or
            any(r not in evidence for r in value['evidence_refs']) or
            not any(value['value'] in segment['text'] for r in value['evidence_refs'] for segment in evidence[r])):
            raise ValueError('B3_model_field_not_literal_source_supported')
    for d in proposal['dimension_assessments']:
        needs_evidence = d['assessment']!='UNKNOWN' or (contract_version in ('v2', 'v3') and d['source_value'] is not None)
        if contract_version in ('v2', 'v3') and d['source_value'] is None and d['evidence_refs']:
            raise ValueError('B3_unknown_dimension_cannot_claim_evidence')
        if needs_evidence and (not d['source_value'] or not d['evidence_refs'] or
            any(r not in evidence for r in d['evidence_refs']) or
            not any(d['source_value'] in segment['text'] for r in d['evidence_refs'] for segment in evidence[r])):
            raise ValueError('B3_model_dimension_not_literal_source_supported')
    producer = INCLUSION_CONTRACT_V3 if contract_version == 'v3' else INCLUSION_CONTRACT_V2 if contract_version == 'v2' else VERSION
    return {**candidate,**proposal,'producer':producer+':budgeted_model_candidate'}


class ComparisonProposal(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)
    pairs: list[PairAssessment]


def comparison_model_payload(request, generated):
    return {'prompt_version':VERSION+':B4', 'prompt':
        'Return JSON with exactly a pairs list. Assess all eight semantic axes of the supplied independent-publication candidate pairs. '
        'Use only the source-bound propositions and quoted evidence. Non-UNKNOWN decisions require evidence references on both sides. '
        'Preserve different conditions; do not require identical dose, time or cells for preliminary review. '
        'Never use opposite outcome directions to establish proposition identity. Keep observational exposure separate from interventions. '
        'Use UNKNOWN when endpoint, assay or comparator meaning is unresolved. This proposes alignment only, not qualification, conflict, '
        'hypotheses, causal explanation or scientific authority. hypothesis must be null. All authority fields remain false/default.',
        'input':{'question':request['question'],'propositions':generated['propositions'],
                 'pairs_to_assess':generated['pairs'],'output_schema':ComparisonProposal.model_json_schema()}}


def accept_comparison_proposal(generated, output):
    if not isinstance(output,dict) or set(output)!={'pairs'} or not isinstance(output['pairs'],list):
        raise ValueError('B4_invalid_model_candidate_packet')
    pairs=[PairAssessment.model_validate(p) for p in output['pairs']]
    expected=[(p['left'],p['right']) for p in generated['pairs']]
    if [(p.left,p.right) for p in pairs]!=expected: raise ValueError('B4_model_pair_identity_or_cardinality_mismatch')
    if any(p.hypothesis is not None for p in pairs): raise ValueError('B4_model_cannot_generate_hypothesis')
    return {**generated,'pairs':[p.model_dump(mode='json') for p in pairs],'producer':VERSION+':budgeted_model_candidate'}
