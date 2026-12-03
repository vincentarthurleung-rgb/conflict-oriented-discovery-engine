"""Local System A source-bound operator decisions. No System B database access."""
import json
from pathlib import Path
from .storage import digest,file_hash
from .machine_policy import POLICY
from .machine_review import Review


def queue_items(case_root,*,fixture=False):
    root=Path(case_root)/('machine_results_offline' if fixture else 'machine_results')
    path=root/'pending_review.json'
    rows=json.loads(path.read_text())['items'] if path.exists() else []
    items=[]
    for row in rows:
        for item in row.get('review_items',[]):
            item={**item,'queue_item_id':digest([item['kind'],{k:v for k,v in item['binding'].items() if k!='pins'}]),
                'required_criteria':POLICY['required_'+item['kind']+'_checks'],'review_schema':Review.model_json_schema()}
            items.append(item)
    return items


def submit(case_root,review_file,reviewer,*,fixture=False):
    from .machine_authority import MachineAuthority
    from .storage import atomic
    value=json.loads(Path(review_file).read_text())
    if set(value)!={'queue_item_id','review'} or not reviewer.strip():raise ValueError('system_a_bound_operator_review_required')
    found=[x for x in queue_items(case_root,fixture=fixture) if x['queue_item_id']==value['queue_item_id']]
    if len(found)!=1:raise ValueError('pending_review_missing_or_ambiguous')
    item=found[0];review=Review.model_validate(value['review'])
    required=set(POLICY['required_'+item['kind']+'_checks'])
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
    # Recheck source pins before issuing any credential, including pair bindings.
    bindings=[item['binding'],*item['binding'].get('sources',[])]
    for binding in bindings:
        for pin in binding.get('pins',[]):
            if file_hash(pin['path'])!=pin['sha256']:raise ValueError('operator_source_revision_drift')
    authority=MachineAuthority(Path(case_root)/('.machine_authority_offline' if fixture else '.machine_authority'),fixture=fixture)
    pin=authority.submit_manual(item['kind'],item['binding'],review.model_dump(mode='json'),reviewer=reviewer)
    atomic(Path(case_root)/'last_operator_review.json',{'queue_item_id':item['queue_item_id'],'authorization':pin})
    return {'status':'RECORDED_NEW_RESUME_REQUIRED','queue_item_id':item['queue_item_id'],'authorization':pin,'human_gold':False}
