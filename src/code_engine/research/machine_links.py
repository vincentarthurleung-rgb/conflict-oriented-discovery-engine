"""Materialize only explicitly source-cited, agreed System A review links."""
from copy import deepcopy
import json
from pathlib import Path
from .storage import digest
from .machine_review import derive
from code_engine.extraction_assets.experimental_core.identities import core_identity
from code_engine.fulltext.experimental_projection_handoff import prepare_experimental_handoff
from code_engine.orchestration.pilot_extraction_assets import write_asset


def materialize_reviewed_links(record,review,evidence,store,directory, *, review_kind="core"):
    pin=review['authorization'];authorization=json.loads(Path(pin['path']).read_text())
    if not store.verify(pin,kind=review_kind,binding=authorization['binding']):raise ValueError('link_materialization_requires_authenticated_review')
    if review_kind not in (('core','fact') if store.policy['version']==2 else ('core',)):
        raise ValueError('reviewed_link_materialization_invalid_kind')
    if authorization['lanes']:
        expected=[]
        for lane in authorization['lanes']:
            # Reparse under the contract in this exact signed request. A new
            # field-audited response cannot be passed back to the old V2 schema
            # during downstream component materialization.
            request=json.loads(Path(lane['pins'][0]['path']).read_text())
            payload=json.loads(request['messages'][-1]['content'])
            expected.append(derive(json.loads(Path(lane['pins'][-1]['path']).read_bytes()),
                policy_version=store.policy_id,request_payload=payload))
    else:
        expected=[json.loads(Path(authorization['system_a_manual_resolution']['path']).read_text())['review']]
    if expected!=review['reviews']:raise ValueError('link_review_payload_modified')
    proposals=review['reviews'][0].get('link_proposals',[])
    if not proposals:return None
    envelope=json.loads(Path(record['core']).read_text());core=deepcopy(envelope['ExperimentalCore'])
    # Both lanes already agree on endpoints, relation and exact cited anchors.
    by_id={};groups={}
    for group,idkey in (('factors','factor_id'),('measurements','measurement_id'),('results','observed_result_id')):
        groups[group]={x[idkey]:x for x in core[group]};by_id.update(groups[group])
    allowed={'factor_applies_to_measurement':('factors','measurements'),'measurement_produces_result':('measurements','results'),
        'result_compared_against_factor':('results','factors'),'result_uses_baseline':('results','factors'),
        'factor_precedes_factor':('factors','factors'),'factor_cooccurs_with_factor':('factors','factors')}
    sources={x['review_evidence_id']:x for x in evidence}
    new_links=[]
    for proposal in proposals:
        left,right=allowed[proposal['relation_type']]
        if proposal['source_ref'] not in groups[left] or proposal['target_ref'] not in groups[right]:
            raise ValueError('review_link_cross_observation_or_wrong_component_type')
        if not proposal['evidence_refs'] or not set(proposal['evidence_refs'])<=sources.keys():raise ValueError('review_link_unknown_evidence')
        refs={sources[r]['anchor_id'] for r in proposal['evidence_refs']}
        for endpoint in (proposal['source_ref'],proposal['target_ref']):
            component=by_id[endpoint]
            present=set(component.get('evidence_anchor_ids',[]))
            if present:
                if not present.intersection(refs):raise ValueError('review_link_missing_endpoint_evidence')
            else:
                raw=component.get('raw_text')
                bound={sources[r]['anchor_id'] for r in proposal['evidence_refs'] if isinstance(raw,str) and raw and raw in sources[r]['text']}
                if not bound:raise ValueError('review_link_missing_literal_factor_support')
                component['evidence_anchor_ids']=sorted(bound)
        new_links.append({'relation_type':proposal['relation_type'],'source_ref':proposal['source_ref'],
            'target_ref':proposal['target_ref'],'evidence_anchor_ids':sorted(refs),'order':None,
            'derivation_method':'system_a_dual_review_explicit_source_link','validation_status':'valid','authority_status':'authoritative'})
        if proposal['relation_type']=='result_compared_against_factor':
            result=by_id[proposal['source_ref']]
            result['comparison_factor_refs']=sorted(set(result['comparison_factor_refs'])|{proposal['target_ref']})
        if proposal['relation_type']=='result_uses_baseline':
            result=by_id[proposal['source_ref']]
            if result.get('baseline_ref') not in (None,proposal['target_ref']):raise ValueError('review_link_conflicting_baselines')
            result['baseline_ref']=proposal['target_ref']
    parent=core['revision']['identity']
    policy_hash=store.policy_sha256
    revision=core_identity('structured_experimental_observation_revision_v1',{'parent':parent,'core':core,
        'reviewed_links':proposals,'policy':policy_hash})
    mapping={parent:revision}
    for group,idkey,kind in (('factors','factor_id','experimental_factor_record_v1'),('measurements','measurement_id','measurement_record_v1'),('results','observed_result_id','observed_result_record_v1')):
        for component in core[group]:mapping[component[idkey]]=core_identity(kind,{'parent_component':component['identity'],'revision':revision})
    provenance={**core['revision']['provenance'],'producer':'system_a_reviewed_link_materialization_v1','producer_version':'1',
        'source_artifact_refs':['parent_core_revision:'+parent,'reviewed_links_sha256:'+digest(proposals)],
        'deterministic_rule_refs':[policy_hash,'dual_agreed_explicit_links_only'],'offline':True}
    for group,idkey in (('factors','factor_id'),('measurements','measurement_id'),('results','observed_result_id')):
        for component in core[group]:
            component.update(identity=mapping[component[idkey]],observation_revision_identity=revision,provenance=provenance)
            component[idkey]=component['identity']
            if group=='results':
                component['measurement_ref']=mapping.get(component['measurement_ref'],component['measurement_ref'])
                component['comparison_factor_refs']=[mapping[r] for r in component['comparison_factor_refs']]
                if component.get('baseline_ref'):component['baseline_ref']=mapping[component['baseline_ref']]
    links={}
    for link in [*core['linkages'],*new_links]:
        value={k:v for k,v in link.items() if k not in ('identity','linkage_id')}
        value.update(observation_revision_identity=revision,source_ref=mapping.get(value['source_ref'],value['source_ref']),
            target_ref=mapping.get(value['target_ref'],value['target_ref']),provenance=provenance)
        ident=core_identity('experimental_observation_linkage_v1',value)
        links[(value['relation_type'],value['source_ref'],value['target_ref'])]={**value,'identity':ident,'linkage_id':ident}
    core['linkages']=list(links.values())
    core['revision'].update(identity=revision,structured_observation_revision_id=revision,provenance=provenance,
        experimental_factor_ids=[x['factor_id'] for x in core['factors']],measurement_ids=[x['measurement_id'] for x in core['measurements']],
        observed_result_ids=[x['observed_result_id'] for x in core['results']],linkage_record_ids=[x['linkage_id'] for x in core['linkages']])
    result={**envelope,'ExperimentalCore':core,'machine_linkage_parent':{'core_identity':parent,'review':pin}}
    prepared=prepare_experimental_handoff(result,Path(record['core']))
    target=Path(directory)/digest(revision)[:24]
    core_pin=write_asset(target/'core.json',result)
    packet=json.loads(Path(record['packet']).read_text());packet['Core_revision_id']=revision
    packet_pin=write_asset(target/'packet.json',packet)
    return {'core':Path(core_pin['path']),'packet':Path(packet_pin['path']),'prepared':prepared,
        'parent_core':str(record['core']),'parent_review':pin}
