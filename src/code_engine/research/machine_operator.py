"""Local System A source-bound operator decisions. No System B database access."""
import json
from pathlib import Path
import sqlite3
from .storage import digest,file_hash
from .machine_policy import POLICY,policy_for
from .machine_review import Review,ReviewV2


def _authority_options(case_root, *, fixture=False, run_id=None):
    """Resolve the frozen run and approval without opening any mutable ledger."""
    case=Path(case_root).resolve()
    if not (case/'latest.json').exists() and run_id is None:
        # Old synthetic engineering fixtures predate ResearchRun controls. This
        # explicit offline-only compatibility path cannot select V2 or live IO.
        if fixture and (case/'.machine_authority_offline/.issuer_key').is_file():
            return {'policy_id':POLICY['id'],'identity_resources':None,'policy_binding':None}
        raise ValueError('system_a_operator_requires_frozen_research_run')
    from .storage import RunStore
    run=RunStore(case.parent,case.name).resolve(run_id)
    request=json.loads((run/'request.json').read_text());controls=request['controls']
    if controls.get('execution_profile') not in ('machine-reviewed-v1','machine-reviewed-v2'):
        raise ValueError('system_a_operator_machine_profile_required')
    if bool(controls.get('offline')) != fixture:
        raise ValueError('system_a_operator_fixture_namespace_mismatch')
    config_path=Path(controls['execution_config'])
    from .status_projection import inspect_execution_config
    config=json.loads(config_path.read_text())
    inspected=inspect_execution_config(config_path,case_id=case.name,
        cli_cap=controls.get('model_budget_usd',config['case_cap_usd']),offline=fixture)
    if inspected['status']!='VALID':raise ValueError('system_a_operator_financial_approval_invalid')
    ledger=case/('costs-offline.sqlite' if fixture else 'costs.sqlite')
    if ledger.is_file():
        with sqlite3.connect(ledger.resolve().as_uri()+'?mode=ro',uri=True) as db:
            db.execute('PRAGMA query_only=ON')
            metadata=dict(db.execute('SELECT key,value FROM metadata'))
        if metadata.get('config_hash')!=inspected['config_sha256']:
            raise ValueError('system_a_operator_budget_configuration_drift')
    from .scientific_binding import resolve_policy
    return resolve_policy(case,config,controls)


def operator_authority(case_root, *, fixture=False, run_id=None, writable=False):
    """Open an existing authority; read paths never call its writing constructor."""
    from .machine_authority import MachineAuthority
    options=_authority_options(case_root,fixture=fixture,run_id=run_id)
    root=Path(case_root).resolve()/('.machine_authority_offline' if fixture else '.machine_authority')
    if not (root/'.issuer_key').is_file():
        raise ValueError('system_a_existing_issuer_key_required')
    if writable:
        return MachineAuthority(root,fixture=fixture,**options)
    authority=MachineAuthority.__new__(MachineAuthority)
    authority.root=root;authority.fixture=fixture
    authority.policy=policy_for(options['policy_id']);authority.policy_id=authority.policy['id']
    authority.policy_sha256=digest(authority.policy)
    authority.identity_resources=options['identity_resources'];authority.policy_binding=options['policy_binding']
    authority.review_field_contract=options.get('review_field_contract')
    authority.namespace=('offline_machine_review_test' if fixture else 'system_a_machine_review')+('_v2' if authority.policy['version']==2 else '')
    authority.runtime_files=authority._runtime_inputs();authority.runtime_sha256=digest(authority.runtime_files)
    authority._key=(root/'.issuer_key').read_bytes();authority.bindings={}
    return authority


def read_results(case_root, *, fixture=False, run_id=None):
    """Verify existing results read-only; stale history is reported, never retired."""
    authority=operator_authority(case_root,fixture=fixture,run_id=run_id)
    from .machine_publication import PublicationStore
    root=Path(case_root)/('machine_results_offline' if fixture else 'machine_results')
    database=root/'results.sqlite';decisions=[];facts=[];invalid=[];history=0;fact_history=0
    publisher=PublicationStore.__new__(PublicationStore)
    publisher.root=root;publisher.database=database;publisher.authority=authority
    if database.is_file():
        with sqlite3.connect(database.resolve().as_uri()+'?mode=ro',uri=True) as db:
            db.execute('PRAGMA query_only=ON')
            tables={r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            if 'results' in tables:
                history=db.execute('SELECT count(*) FROM results').fetchone()[0]
                for identity,raw in db.execute('SELECT identity,payload FROM results WHERE active=1 ORDER BY identity'):
                    payload=json.loads(raw)
                    if publisher.valid(payload):decisions.append(payload)
                    else:invalid.append({'identity':identity,'kind':'decision','reason':'not_currently_verifiable'})
            if authority.policy['version']==2 and 'experimental_facts' in tables:
                fact_history=db.execute('SELECT count(*) FROM experimental_facts').fetchone()[0]
                for identity,raw in db.execute('SELECT identity,payload FROM experimental_facts WHERE active=1 ORDER BY identity'):
                    payload=json.loads(raw)
                    # Rebuild the in-memory index only from the exact binding
                    # authenticated by the fact receipt, without frontier edits.
                    for binding in payload.get('source_bindings',[]):
                        pin=payload.get('experimental_fact_authorization') or {}
                        if authority.current_binding(binding) and authority.verify(pin,kind='fact',binding=binding):
                            authority.bindings[binding['observation_id']]=binding
                    if publisher.valid_fact(payload):facts.append(payload)
                    else:invalid.append({'identity':identity,'kind':'fact','reason':'not_currently_verifiable'})
    result={'schema_version':'system_a_layered_results_snapshot_v2' if authority.policy['version']==2 else 'system_a_machine_results_snapshot_v1',
        'mode':'READ_ONLY','policy_id':authority.policy_id,'policy_sha256':authority.policy_sha256,
        'namespace':authority.namespace,'runtime_sha256':authority.runtime_sha256,'decisions':decisions,
        'formal_conflicts':[d for d in decisions if d['formal_conflict_confirmed']],
        'hypotheses':[h for d in decisions for h in d.get('hypotheses',[])],
        'history_count':history,'unverifiable_active_history':invalid,'human_gold':False,
        'system_b_decision_inputs':False,'model_sends':0,'network_probes':0}
    if authority.policy['version']==2:
        result.update(experimental_facts=facts,fact_history_count=fact_history,
            layer_counts={'reviewed_experimental_facts':len(facts),'formal_conflicts':len(result['formal_conflicts'])})
    return result


def queue_items(case_root,*,fixture=False,run_id=None):
    root=Path(case_root)/('machine_results_offline' if fixture else 'machine_results')
    path=root/'pending_review.json'
    rows=json.loads(path.read_text())['items'] if path.exists() else []
    if not rows:return []
    authority=operator_authority(case_root,fixture=fixture,run_id=run_id)
    doc=json.loads(path.read_text())
    if doc.get('policy_sha256')!=authority.policy_sha256:raise ValueError('operator_pending_policy_binding_mismatch')
    policy=authority.policy;schema=ReviewV2 if policy['version']==2 else Review
    items=[]
    for row in rows:
        for item in row.get('review_items',[]):
            item={**item,'queue_item_id':digest([item['kind'],{k:v for k,v in item['binding'].items() if k!='pins'}]),
                'required_criteria':policy['required_'+item['kind']+'_checks'],'review_schema':schema.model_json_schema(),
                'policy_id':authority.policy_id,'policy_sha256':authority.policy_sha256}
            items.append(item)
    return items


def submit(case_root,review_file,reviewer,*,fixture=False,run_id=None):
    from .storage import atomic
    value=json.loads(Path(review_file).read_text())
    if set(value)!={'queue_item_id','review'} or not reviewer.strip():raise ValueError('system_a_bound_operator_review_required')
    found=[x for x in queue_items(case_root,fixture=fixture,run_id=run_id) if x['queue_item_id']==value['queue_item_id']]
    if len(found)!=1:raise ValueError('pending_review_missing_or_ambiguous')
    item=found[0];policy=policy_for(item['policy_id']);schema=ReviewV2 if policy['version']==2 else Review
    review=schema.model_validate(value['review'])
    required=set(policy['required_'+item['kind']+'_checks'])
    if len(review.criteria)!=len(required) or {c.name for c in review.criteria}!=required:raise ValueError('operator_criteria_incomplete')
    if len(review.factors)!=len(item['factor_ids']) or {f.factor_id for f in review.factors}!=set(item['factor_ids']):raise ValueError('operator_factor_coverage_incomplete')
    refs={e['review_evidence_id']:e for e in item['evidence']}
    for c in [*review.criteria,*review.factors]:
        if not set(c.evidence_refs)<=refs.keys():raise ValueError('operator_unknown_source_evidence')
        if c.status in ('PASS','assessed') and not c.evidence_refs:raise ValueError('operator_missing_source_support')
        if item['kind']=='pair' and c.status in ('PASS','assessed') and {refs[r]['endpoint'] for r in c.evidence_refs}!={'a','b'}:raise ValueError('operator_pair_requires_both_sources')
    if review.overall=='PASS' and any(c.status!='PASS' for c in review.criteria):raise ValueError('operator_overall_inconsistent')
    for factor in review.factors:
        if factor.status=='assessed' and (factor.severity is None or factor.explanation is None):raise ValueError('operator_assessed_effect_missing')
        if factor.status!='assessed' and (factor.severity is not None or factor.explanation is not None):raise ValueError('operator_unknown_effect_must_be_null')
        if factor.severity=='minor' and not factor.caveat:raise ValueError('operator_minor_requires_caveat')
    if policy['version']==2:
        if item['kind']=='applicability':
            plan=item.get('candidate',{}).get('applicability_plan',{})
            expected={f['factor_id'] for f in plan.get('factors',[])}
            if not expected or len(review.applicability)!=len(expected) or {f.factor_id for f in review.applicability}!=expected:
                raise ValueError('operator_applicability_factor_coverage_incomplete')
            for factor in review.applicability:
                if not set(factor.evidence_refs)<=refs.keys():raise ValueError('operator_unknown_applicability_evidence')
                if factor.applicability=='not_applicable' and (not factor.evidence_refs or
                        {refs[r]['endpoint'] for r in factor.evidence_refs}!={'a','b'}):
                    raise ValueError('operator_not_applicable_requires_both_sources')
        elif review.applicability:raise ValueError('operator_unexpected_applicability_payload')
    # Recheck source pins before issuing any credential, including pair bindings.
    bindings=[item['binding'],*item['binding'].get('sources',[])]
    for binding in bindings:
        for pin in binding.get('pins',[]):
            if file_hash(pin['path'])!=pin['sha256']:raise ValueError('operator_source_revision_drift')
    authority=operator_authority(case_root,fixture=fixture,run_id=run_id,writable=True)
    pin=authority.submit_manual(item['kind'],item['binding'],review.model_dump(mode='json'),reviewer=reviewer)
    atomic(Path(case_root)/'last_operator_review.json',{'queue_item_id':item['queue_item_id'],'authorization':pin})
    return {'status':'RECORDED_NEW_RESUME_REQUIRED','queue_item_id':item['queue_item_id'],'authorization':pin,'human_gold':False}
