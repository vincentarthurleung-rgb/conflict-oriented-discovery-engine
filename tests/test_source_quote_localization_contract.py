"""Software-only contract/negative tests. No model or Quality PASS issuance."""
from pathlib import Path
import copy,json,hashlib,socket
import pytest
from code_engine.construction.source_quote_localization import (
    context_from_window,localize_source_quote,localize_for_quality,SourceQuoteLocalizationError,VERSION,
    verify_localized_quote_audit,
)
from code_engine.fulltext.source_windows import plan_windows,construction_window
from code_engine.construction.builder_quality_bridge import project_quality_accepted_builder_claims
from code_engine.orchestration.pilot_backend import ExistingStagesBackend
from code_engine.discovery.ai_review_shadow import content_hash
from code_engine.system_b.annotation_schemas.registry import canonical_json

ROOT=Path(__file__).resolve().parents[1]
BASE='Drug α at 80\u00a0μM reduced response by 10.45% (p < 0.05) versus vehicle.'


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    def deny(*a,**kw):raise AssertionError('NO_NETWORK_LOCALIZATION_TEST')
    monkeypatch.setattr(socket.socket,'connect',deny);monkeypatch.setattr(socket,'getaddrinfo',deny)


def setup(tmp_path,texts=None,authorized=None):
    texts=texts or [BASE]
    article={'pmcid':'SOFTWARE_SOURCE','pmid':'SOFTWARE_ONLY','sections':[{'section_title':'results','text':t} for t in texts]}
    path=tmp_path/'SOFTWARE_SOURCE.json';path.write_text(canonical_json(article));sha=hashlib.sha256(path.read_bytes()).hexdigest()
    fragments=plan_windows(article,sha)['windows']
    window={'window_id':'window_'+content_hash(fragments)[:24],'section_title':'Software Results','fragments':fragments,'text':'\n\n'.join(t for t in texts)}
    token='src_'+'1'*64;doc=construction_window(window,token)
    ids=[p['span_id'] for i,p in enumerate(doc['paragraphs']) if authorized is None or i in authorized]
    ctx=context_from_window(doc,window,source_artifact=path,expected_source_sha256=sha,authorized_anchor_ids=ids)
    return doc,ctx,window,token


def test_exact_first_keeps_original_bytes_and_no_whitespace_operation(tmp_path):
    doc,c,_,_=setup(tmp_path);r=localize_source_quote(BASE,doc,c)
    assert r['localization_status']=='EXACT_SOURCE_MATCH' and r['exact_match_boolean']
    assert not r['permitted_whitespace_differences']
    assert r['raw_model_quote_sha256']==r['original_source_text_sha256']


def test_genuine_failure_shape_nbsp_is_one_to_one_audited_equivalence(tmp_path):
    doc,c,_,_=setup(tmp_path);quote=BASE.replace('\u00a0',' ');r=localize_source_quote(quote,doc,c)
    assert r['localization_status']=='PERMITTED_WHITESPACE_EQUIVALENT' and not r['exact_match_boolean']
    assert r['raw_model_quote']==quote and r['original_source_text']==BASE
    assert r['raw_model_quote_sha256']!=r['original_source_text_sha256']
    assert len(r['permitted_whitespace_differences'])==1
    co=r['original_source_coordinates'];assert co['char_start']==0 and co['char_end']==len(BASE)
    assert not r['scientific_quality_assessed'] and not r['scientific_authorization']


def test_reverse_space_to_model_nbsp_is_allowed_at_identical_position(tmp_path):
    source=BASE.replace('\u00a0',' ');d,c,_,_=setup(tmp_path,[source]);r=localize_source_quote(BASE,d,c)
    assert r['original_source_text']==source and not r['exact_match_boolean']


def test_trailing_ascii_space_is_explicitly_bounded_and_audited(tmp_path):
    d,c,_,_=setup(tmp_path,['An endpoint increased.']);r=localize_source_quote('An endpoint increased.  ',d,c)
    assert not r['exact_match_boolean'] and r['original_source_text']=='An endpoint increased.'
    assert r['permitted_whitespace_differences']==[{'operation':'IGNORE_MODEL_TRAILING_U0020_AT_QUOTE_BOUNDARY','quote_char_start':22,'quote_char_end':24,'count':2}]


def test_source_suffix_spaces_can_remain_outside_an_exact_substring(tmp_path):
    d,c,_,_=setup(tmp_path,['An endpoint increased.  ']);r=localize_source_quote('An endpoint increased.',d,c)
    assert r['exact_match_boolean'] and r['body_document_end_offset']==22
    assert d['body_text'].endswith('  ')


@pytest.mark.parametrize('old,new',[('80','81'),('10.45%','10.46%'),('0.05','0.005'),('vehicle','placebo'),('α','β'),('μM','µM'),('reduced','increased'),('<','>'),('response','responses')])
def test_substantive_differences_are_never_normalized(tmp_path,old,new):
    d,c,_,_=setup(tmp_path);q=BASE.replace('\u00a0',' ').replace(old,new)
    with pytest.raises(SourceQuoteLocalizationError,match='SOURCE_QUOTE_NOT_FOUND'):localize_source_quote(q,d,c)


@pytest.mark.parametrize('source,quote',[
    ('Change −10%.','Change -10%.'),('Dose-dependent effect.','Dose–dependent effect.'),
    ('Value 1.0.','Value 1,0.'),('Drug  80 μM.','Drug 80 μM.'),
    ('Drug\t80 μM.','Drug 80 μM.'),('Value.','Value.\t'),('Value.','Value.\n'),
    ('Drug 80 μM.','Drug 80\u202fμM.'),('Protein ABC1 changed.','Protein ABCI changed.'),
    ('A legitimate endpoint.','An unrelated claim.'),
])
def test_no_broad_whitespace_punctuation_symbol_or_entity_matching(tmp_path,source,quote):
    d,c,_,_=setup(tmp_path,[source])
    with pytest.raises(SourceQuoteLocalizationError,match='SOURCE_QUOTE_NOT_FOUND'):localize_source_quote(quote,d,c)


def test_multiple_equivalent_locations_in_independent_figures_fail(tmp_path):
    d,c,_,_=setup(tmp_path,[BASE,BASE])
    with pytest.raises(SourceQuoteLocalizationError,match='SOURCE_QUOTE_AMBIGUOUS'):localize_source_quote(BASE.replace('\u00a0',' '),d,c)
    with pytest.raises(SourceQuoteLocalizationError,match='SOURCE_QUOTE_AMBIGUOUS'):localize_source_quote(BASE,d,c)


def test_wrong_body_region_and_unrelated_caption_legend_are_not_authorized(tmp_path):
    d,c,_,_=setup(tmp_path,['Authorized Results.',BASE,'* p < 0.05, compared with control.'],authorized=[0])
    for q in (BASE,BASE.replace('\u00a0',' '),'* p < 0.05, compared with control.'):
        with pytest.raises(SourceQuoteLocalizationError,match='SOURCE_QUOTE_OUTSIDE_AUTHORIZED_BODY'):localize_source_quote(q,d,c)


@pytest.mark.parametrize('kind',['source_file','source_hash','anchor_id','coordinates','document','identity'])
def test_corrupted_source_anchor_or_context_fails_even_for_exact_quotes(tmp_path,kind):
    d,c,_,_=setup(tmp_path)
    if kind=='source_file':Path(c['source_artifact']).write_text('{}')
    elif kind=='source_hash':c['source_sha256']='0'*64
    elif kind=='anchor_id':c['authorized_anchor_ids']=['NOT_A_REAL_ANCHOR']
    elif kind=='coordinates':c['paragraph_source_map'][0]['source_char_start']=1
    elif kind=='document':d['body_text']+=' corruption'
    else:c['source_identity']['pmcid']='OTHER_SOURCE'
    with pytest.raises(SourceQuoteLocalizationError,match='SOURCE_ANCHOR_INTEGRITY_FAILURE'):localize_source_quote(BASE,d,c)


def test_without_explicit_context_legacy_matching_never_enables_fallback(tmp_path):
    d,c,_,_=setup(tmp_path)
    assert localize_for_quality(BASE,d)['exact_match_boolean']
    with pytest.raises(SourceQuoteLocalizationError,match='SOURCE_QUOTE_NOT_FOUND'):localize_for_quality(BASE.replace('\u00a0',' '),d)


def bridge_inputs(tmp_path):
    d,c,w,token=setup(tmp_path)
    b={'document':d,'token':token,'source':{'identity':{'pmcid':'SOFTWARE_SOURCE','pmid':'SOFTWARE_ONLY','doi':None}},'private_identity':{'pmcid':'SOFTWARE_SOURCE','pmid':'SOFTWARE_ONLY','doi':None,'title_1':'Unrelated fixture title'},'source_localization_context':c}
    backend=ExistingStagesBackend(repository=ROOT,catalog=type('Catalog',(),{})(),transport=None,pricing={})
    bm=backend.builder_request(b)
    candidate={'actor_or_intervention':'Drug α','action':'treatment','relation_direction':'DECREASES','response_or_endpoint':'response','biological_unit':'SOFTWARE_UNIT','species':None,'intrinsic_conditioning':None,'intrinsic_therapy_context':None,'intrinsic_disease_or_genotype_context':None,'neutral_proposition':'SOFTWARE_FIXTURE_ONLY','construction_evidence_span':{'exact_text':BASE.replace('\u00a0',' ')}}
    br={'model':'deepseek-flash','choices':[{'finish_reason':'stop','message':{'content':canonical_json({'source_record_token':token,'candidates':[candidate]})}}]}
    qm=backend.quality_request(b,bm,br)
    criterion=qm['expected_response_schema']['properties']['judgments']['items']['properties']['criteria']['required']
    obj={'schema_version':'PropositionQualityAdjudicationV2','source_group_id':qm['quality_payload']['source_group_id'],'judgments':[{'schema_version':'PropositionQualityAdjudicationV2','candidate_id':p['candidate_id'],'criteria':{k:'UNRESOLVED' for k in criterion},'evidence_support_reference':p['evidence']['exact_evidence_span']} for p in qm['quality_payload']['candidate_packets']]}
    qr={'model':'deepseek-flash','choices':[{'finish_reason':'stop','message':{'content':canonical_json(obj)}}]}
    return dict(document=d,private_source_token=token,source_identity=b['source']['identity'],private_identity=b['private_identity'],builder_request_manifest=bm,builder_response_raw=canonical_json(br).encode(),builder_response_sha256=content_hash(br),quality_request_manifest=qm,quality_response_raw=canonical_json(qr).encode(),quality_response_sha256=content_hash(qr))


def test_existing_renderer_and_bridge_recompute_policy_without_issuing_quality_pass(tmp_path):
    args=bridge_inputs(tmp_path);before=copy.deepcopy(args);qm=args['quality_request_manifest']
    assert qm['quality_payload']['candidate_packets'][0]['evidence']['exact_evidence_span']==BASE
    assert not qm['source_quote_localizations'][0]['localization']['exact_match_boolean']
    result=project_quality_accepted_builder_claims(**args)
    assert not result['claims'] and result['quality_accepted_count']==0
    assert args==before


def test_quality_audit_tampering_is_rejected_before_claim_consumption(tmp_path):
    args=bridge_inputs(tmp_path);args['quality_request_manifest']['source_quote_localizations'][0]['localization']['exact_match_boolean']=True
    with pytest.raises(ValueError,match='SOURCE_LOCALIZATION_AUDIT_MISMATCH'):project_quality_accepted_builder_claims(**args)


@pytest.mark.parametrize('change',['none','number','exact_flag','operation','source_hash'])
def test_consumer_rechecks_quote_audit_without_creating_a_quality_decision(tmp_path,change):
    d,c,_,_=setup(tmp_path);quote=BASE.replace('\u00a0',' ');r=localize_source_quote(quote,d,c)
    if change=='none':assert verify_localized_quote_audit(quote,r)==BASE;return
    if change=='number':r['original_source_text']=r['original_source_text'].replace('80','81')
    elif change=='exact_flag':r['exact_match_boolean']=True
    elif change=='operation':r['permitted_whitespace_differences']=[]
    else:r['original_source_coordinates']['source_sha256']='0'*64
    with pytest.raises(SourceQuoteLocalizationError,match='SOURCE_ANCHOR_INTEGRITY_FAILURE'):verify_localized_quote_audit(quote,r)
