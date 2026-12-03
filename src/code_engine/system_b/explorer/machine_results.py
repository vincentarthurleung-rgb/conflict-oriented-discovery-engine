"""One-way, read-only System A snapshots. Never reads B annotations or issuer keys."""
import json
from pathlib import Path
from code_engine.research.storage import file_hash


def read_results(research_root):
    from code_engine.research.machine_authority import runtime_fingerprint
    rows=[];invalid=[]
    for path in sorted(Path(research_root).glob('*/machine_results/atlas_snapshot.json')):
        try:
            snapshot=json.loads(path.read_text())
            if snapshot.get('namespace')!='system_a_machine_review':continue
            if snapshot.get('runtime_sha256')!=runtime_fingerprint():raise ValueError('system_a_runtime_or_entity_mapping_changed')
            authority=path.parents[1]/'.machine_authority'
            frontier=json.loads((authority/'source_frontier.json').read_text())
            revisions=json.loads((authority/'revision_frontier.json').read_text())
            for decision in snapshot['formal_conflicts']:
                for source in decision['source_bindings']:
                    if frontier.get(source['publication_identity'])!=source['source_sha256']:
                        raise ValueError('source_frontier_changed')
                    if revisions.get(source['observation_id'])!={k:source[k] for k in ('formal_sha256','core_sha256','source_sha256')}:
                        raise ValueError('native_revision_frontier_changed')
                    for pin in source['pins']:
                        if file_hash(pin['path'])!=pin['sha256']:raise ValueError('upstream_revision_changed')
                rows.append({'case_id':path.parents[1].name,'pair_id':decision['pair_id'],
                    'status':decision['status'],'caveats':decision.get('caveats',[]),
                    'decision':decision,'source_snapshot_sha256':file_hash(path),'human_gold':False})
        except (OSError,ValueError,KeyError,TypeError) as error:
            invalid.append({'case_id':path.parents[1].name,'reason':str(error)})
    return {'items':rows,'unavailable_snapshots':invalid,'system_b_decision_inputs':False,
            'basis':'Read-only System A machine-reviewed result snapshots','human_gold':False}
