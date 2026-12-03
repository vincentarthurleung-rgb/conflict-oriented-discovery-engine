"""Local reference-survey diagnostics and size accounting; no external sends."""
from collections import Counter
from pathlib import Path
import json
import sqlite3
from .storage import atomic,file_hash


def audit(root):
    root=Path(root).resolve(); counts=Counter(); issues=[]; accepted=[]
    with sqlite3.connect('file:'+str(root/'reference.sqlite')+'?mode=ro',uri=True) as db:
        db.row_factory=sqlite3.Row
        rows=[dict(r) for r in db.execute('SELECT p.*,m.decision FROM papers p JOIN membership m USING(paper_key)')]
    for row in rows:
        meta=json.loads(row['metadata']);pmid=meta.get('pmid')
        journal=root/'sources'/str(pmid)/'journal'; index_path=journal/'evidence_index.json'
        outcome={'pmid':pmid,'pmcid':meta.get('pmcid'),'status':row['status'],'error':row['error']}
        if row['decision'] in ('metadata_failed','identity_unresolved'):
            category='METADATA_OR_IDENTITY_UNRESOLVED'
        elif row['status']=='pending':category='PENDING'
        elif not meta.get('pmcid') or not meta.get('doi'):
            category='UNSUPPORTED_NO_PMCID_OR_DOI'
        elif row['status']=='ineligible':category='CORRECTION_REFERENCE_GATE'
        elif row['status']=='failed':category='SOURCE_ADAPTER_VALIDATION_FAILED'
        elif row['status']=='available':category='PROCESSING_READY'
        elif row['status']=='pending':category='PENDING'
        else:category='NO_VERIFIED_HANDOFF'
        if index_path.exists():
            index=json.loads(index_path.read_text());outcome['evidence_index']={'path':str(index_path),'sha256':file_hash(index_path)}
            attempts=index.get('attempts',[])
            if attempts:
                last=attempts[-1]
                if last.get('gates'):
                    actual=json.loads(Path(last['gates']['artifact_path']).read_text())['actual']
                    outcome['last_gate_result']=actual
                    if row['status'] not in ('available','failed'):
                        if actual.get('oa_state')=='OA_SUBSET_INELIGIBLE':category='OA_SUBSET_INELIGIBLE'
                        elif actual.get('kind')=='jats_primary_identity_v2':category='JATS_IDENTITY_LICENSE_OR_BODY_REJECTED'
                else:
                    if row['status']!='available':category='TRANSPORT_OR_TECHNICAL_FAILURE'
            handoff=journal/'handoff.json'
            if handoff.exists():
                h=json.loads(handoff.read_text())
                for source in h.get('sources',[]):
                    pin=source['outputs']['canonical_body'];xml=source['outputs']['normalized_jats']
                    if any(file_hash(p['artifact_path'])!=p['sha256'] for p in (pin,xml)):
                        raise ValueError('reference_controller_body_hash_drift')
                    accepted.append({'pmid':pmid,'pmcid':meta.get('pmcid'),'body_characters':len(Path(pin['artifact_path']).read_text()),
                        'body_bytes':pin['byte_count'],'normalized_jats_pin':xml,
                        'processing_ready':row['status']=='available','adapter_state':row['status']})
        outcome['category']=category;counts[category]+=1
        if category!='PROCESSING_READY':issues.append(outcome)
    result={'schema_version':'reference_access_diagnostics_v1','candidate_dispositions':dict(counts),
        'controller_accepted_fulltexts':len(accepted),'processing_ready_fulltexts':sum(a['processing_ready'] for a in accepted),
        'controller_accepted_body_characters':sum(a['body_characters'] for a in accepted),
        'controller_accepted_adapter_blocked':sum(not a['processing_ready'] for a in accepted),
        'pending_candidates':counts.get('PENDING',0),'metadata_and_access_inventory_complete':counts.get('PENDING',0)==0,
        'technical_failures':counts.get('TRANSPORT_OR_TECHNICAL_FAILURE',0),
        'scientific_inclusion':'NOT_EVALUATED','model_calls':0}
    atomic(root/'access_diagnostics.json',result);atomic(root/'access_diagnostics_details.json',issues)
    atomic(root/'controller_accepted_body_sizes.json',accepted)
    return result

if __name__=='__main__':
    import argparse
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--root',type=Path,required=True)
    print(json.dumps(audit(p.parse_args().root),ensure_ascii=False))
