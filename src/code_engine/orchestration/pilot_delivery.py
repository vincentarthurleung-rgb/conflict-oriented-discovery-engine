"""Deliver every attempted case through existing Atlas review infrastructure."""
from __future__ import annotations
from code_engine.discovery.ai_review_shadow import ShadowAuthority,content_hash
from code_engine.discovery.pilot_acceptance import validate_review_package,TERMINALS

CASE_TERMINALS=TERMINALS|{'MODEL_FAILED','ACQUISITION_FAILED','INTEGRITY_FAILED','BUDGET_STOP','ATLAS_EXPORT_FAILED','PARTIAL_RESOURCE_STOP',
    'MACHINE_FORMAL_CONFLICT_PUBLISHED','MACHINE_REVIEWED_NO_FORMAL_CONFLICT','MACHINE_REVIEW_INSUFFICIENT_EVIDENCE','EXHAUSTIVE_RECORD_BATCH_COMPLETED'}
STAGE_STATES={'executed','skipped','blocked','failed'}
STAGES_V1=('intake','source_selection_acquisition','immutable_handoff','builder_v4','quality_v2',
        'experimental_v3_core','ai_review','normalization_projection','shadow_alignment',
        'context_analysis','contradiction_classification','hypothesis','atlas_export')
STAGES_V2=STAGES_V1[:-1]+('dataset_export','atlas_export')
STAGES_V3=STAGES_V2[:6]+('source_grounded_linkage',)+STAGES_V2[6:]
STAGES_V4=STAGES_V3[:3]+('scientific_inclusion',)+STAGES_V3[3:]
# Optional AI review cannot prevent a prior deterministic extraction-only signal.
_pre_review=tuple(s for s in STAGES_V4 if s!='ai_review')
_index=_pre_review.index('normalization_projection')+1
STAGES_V5=_pre_review[:_index]+('initial_sign_discordance','ai_review')+_pre_review[_index:]

# v6 adds explicit post-extraction applicability, comparison generation and
# qualification-driven dispatch. Historical stage contracts remain readable.
STAGES=tuple(x for stage in STAGES_V5 for x in ((stage,'observation_applicability') if stage=='experimental_v3_core' else
    ('scientific_comparison_generation',stage) if stage=='shadow_alignment' else
    (stage,'formal_qualification_dispatch') if stage=='contradiction_classification' else (stage,)))

STAGES_V7=tuple(x for stage in STAGES if stage!='observation_applicability' for x in ((stage,'machine_scientific_admission','observation_applicability') if stage=='source_grounded_linkage' else
    (stage,'machine_publication') if stage=='hypothesis' else (stage,)))

STAGES_V10=tuple(x for stage in STAGES_V7 for x in ((stage,'machine_experimental_fact_publication') if stage=='machine_scientific_admission' else (stage,)))

# v8 is the historical exhaustive contract. Its provisional delivery envelope
# remains unchanged. v9 adds recovery transport semantics without changing the
# ordered scientific stages or granting any review/publication authority.
CASE_STAGE_CONTRACTS={
    'case_stages_v1':STAGES_V1,'case_stages_v2':STAGES_V2,
    'case_stages_v3':STAGES_V3,'case_stages_v4':STAGES_V4,
    'case_stages_v5':STAGES_V5,'case_stages_v6':STAGES,
    'case_stages_v7':STAGES_V7,'case_stages_v8':STAGES_V7,
    'case_stages_v9_recovery':STAGES_V7,'case_stages_v10_scientific_layers':STAGES_V10,
    'case_stages_v11_consolidated_repair':STAGES_V10,
}

def expected_case_stages(version):
    """Resolve an explicit contract; only absent legacy versions mean v1."""
    if version is None:return STAGES_V1
    if not isinstance(version,str) or version not in CASE_STAGE_CONTRACTS:
        raise ValueError('unknown_case_stage_contract')
    return CASE_STAGE_CONTRACTS[version]

def _recovery_machine_profile(manifest):
    recovery=manifest.get('stage_contract_version')=='case_stages_v9_recovery'
    if recovery and manifest.get('execution_profile')!='machine-reviewed-v1':
        raise ValueError('recovery_case_requires_explicit_machine_profile')
    layered=manifest.get('stage_contract_version') in ('case_stages_v10_scientific_layers','case_stages_v11_consolidated_repair')
    if layered and manifest.get('execution_profile')!='machine-reviewed-v2':
        raise ValueError('layered_case_requires_explicit_v2_profile')
    return recovery or layered

def make_case_package(manifest:dict,*,pairs:list[dict],artifacts:list[dict],costs:dict)->dict:
    expected_case_stages(manifest.get('stage_contract_version'))
    recovery_machine=_recovery_machine_profile(manifest)
    package={**ShadowAuthority().model_dump(mode='json'),'schema_version':'ai_provisional_case_attempt_v1',
             'case_id':manifest['case_id'],'evidence_mode':manifest['evidence_mode'],
             'question':manifest['question'],'terminal_state':manifest['terminal_state'],
             'reason':manifest['terminal_reason'],'sources':manifest.get('sources',[]),
             'run_manifest':manifest,'pair_packages':pairs,'artifacts':artifacts,'costs':costs,
             'uncertainty':'Missing evidence, failed stages and unresolved scientific judgments are retained; a terminal report is not a scientific finding.'}
    if manifest.get('stage_contract_version')=='case_stages_v7' or recovery_machine:
        package.update(schema_version='system_a_machine_case_attempt_v1',scope='MACHINE_REVIEWED_RESEARCH_RUN',
            scientific_authorization=bool(manifest.get('machine_publication_summary',{}).get('formal_conflicts')),human_gold=False,
            authority_label='SYSTEM_A_MACHINE_REVIEWED_NOT_HUMAN_GOLD',
            namespace='system_a_machine_review_v2' if manifest.get('stage_contract_version') in ('case_stages_v10_scientific_layers','case_stages_v11_consolidated_repair') else 'system_a_machine_review',
            execution_path='machine_reviewed',shadow_only=False)
    package['package_sha256']=content_hash(package);validate_case_package(package);return package


def validate_case_package(p):
    if p.get('schema_version')=='ai_provisional_review_package_v1':return validate_review_package(p)
    m=p['run_manifest']
    expected=expected_case_stages(m.get('stage_contract_version'))
    recovery_machine=_recovery_machine_profile(m)
    machine=p.get('schema_version')=='system_a_machine_case_attempt_v1'
    if recovery_machine and not machine:raise ValueError('invalid_machine_package_authority')
    if not machine:ShadowAuthority.model_validate({k:p[k] for k in ShadowAuthority.model_fields})
    elif p.get('human_gold') is not False or not (m.get('stage_contract_version')=='case_stages_v7' or recovery_machine):raise ValueError('invalid_machine_package_authority')
    if p.get('schema_version') not in ('ai_provisional_case_attempt_v1','system_a_machine_case_attempt_v1') or p.get('terminal_state') not in CASE_TERMINALS:raise ValueError('invalid_case_attempt_terminal')
    if p.get('evidence_mode') not in ('authentic_seen_replay','authorized_new_pilot','development_research_run'):raise ValueError('synthetic_or_unknown_case_mode')
    if content_hash({k:v for k,v in p.items() if k!='package_sha256'})!=p.get('package_sha256'):raise ValueError('case_package_hash_mismatch')
    if p['evidence_mode']=='development_research_run' and m.get('scope',{}).get('review_scope')!='DEVELOPMENT_RESEARCH_RUN':raise ValueError('development_scope_required')
    if m['case_id']!=p['case_id'] or m['terminal_state']!=p['terminal_state'] or m['sources']!=p['sources'] or m['question']!=p['question'] or m['terminal_reason']!=p['reason']:raise ValueError('case_manifest_binding_mismatch')
    previous=m['input_sha256'];stage_names=[]
    for s in m['stages']:
        if s['case_id']!=p['case_id'] or s['status'] not in STAGE_STATES or not s['reason'] or s['previous_sha256']!=previous:raise ValueError('case_stage_lineage_invalid')
        if content_hash({k:v for k,v in s.items() if k!='stage_sha256'})!=s['stage_sha256']:raise ValueError('case_stage_hash_mismatch')
        previous=s['stage_sha256'];stage_names.append(s['stage'])
    if tuple(stage_names)!=expected or previous!=m['stage_chain_tip']:raise ValueError('case_stage_chain_invalid')
    for a in p['artifacts']:
        import hashlib
        if hashlib.sha256(a['utf8'].encode()).hexdigest()!=a['sha256']:raise ValueError('case_artifact_bytes_mismatch')
        if a['case_id']!=p['case_id']:raise ValueError('case_artifact_identity_mismatch')
    for pair in p['pair_packages']:
        validate_review_package(pair)
        if pair['case_id']!=p['case_id']:raise ValueError('case_pair_identity_mismatch')
        for member in pair['members']:
            if not any(s['identity']['pmcid']==member['pmcid'] and str(s['identity']['pmid'])==str(member['pmid']) and s['source_sha256']==member['hashes']['source'] for s in p['sources']):raise ValueError('case_pair_source_not_selected')
    if p['terminal_state']=='PROVISIONAL_CONTRADICTION' and not any(x['terminal_state']=='PROVISIONAL_CONTRADICTION' for x in p['pair_packages']):raise ValueError('case_cannot_invent_provisional_contradiction')
    if p['terminal_state']=='NO_CONTRADICTION_AFTER_COMPARISON' and not p['pair_packages']:raise ValueError('no_comparison_cannot_be_negative_finding')
    if not p['sources'] and p['pair_packages']:raise ValueError('zero_source_case_cannot_have_pair')
    if p['costs'].get('case_id') not in (None,p['case_id']):raise ValueError('cost_case_identity_mismatch')
    if any(r['case_id']!=p['case_id'] for r in p['costs']['requests']):raise ValueError('request_cost_case_identity_mismatch')
    if sum(r['charged'] if r['charged'] is not None else r['reserved'] for r in p['costs']['requests'])!=p['costs']['accounted_nusd']:raise ValueError('case_cost_total_mismatch')


def case_queue_row(p):
    validate_case_package(p)
    return {'review_item_id':'ai_case:'+p['package_sha256'],'case_id':p['case_id'],
            'item_type':'ai_provisional_case_review' if p['run_manifest'].get('stage_contract_version') in ('case_stages_v2','case_stages_v3','case_stages_v4','case_stages_v5','case_stages_v6') else 'ai_provisional_case_attempt','source_scope':p['evidence_mode'],
            'paper_title':p['question'],'evidence_sentence':p['terminal_state']+': '+p['reason'],
            'review_package':p}


def case_review_rows(package):
    """One attempt denominator plus independently assignable pair review units."""
    rows=[case_queue_row(package)]
    if package['run_manifest'].get('stage_contract_version') in ('case_stages_v2','case_stages_v3','case_stages_v4','case_stages_v5','case_stages_v6'):
        from code_engine.discovery.pilot_acceptance import review_queue_row
        for pair in package['pair_packages']:
            row=review_queue_row(pair);row['item_type']='ai_provisional_pair_review';rows.append(row)
    return rows
