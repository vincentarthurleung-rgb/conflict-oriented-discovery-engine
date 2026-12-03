"""Versioned current acquisition projections; original journals stay immutable."""
from pathlib import Path
import json
import os
from .storage import canonical, digest, atomic, file_hash


def resolve_public(metadata, case_root, *, fetch=None):
    from .public_oa import resolve_metadata
    from .official_metadata_transport import fetch_public_oa
    return resolve_metadata(metadata,Path(case_root)/'public_oa',fetch=fetch or fetch_public_oa,
                            contact_email=os.environ.get('RESEARCH_CONTACT_EMAIL') or os.environ.get('UNPAYWALL_EMAIL'))


def acquire_expanded(metadata, case_root, original_acquirer, *, fetch=None):
    """Official identifier enrichment precedes normal PMC or verified OA JATS."""
    result=resolve_public(metadata,case_root,fetch=fetch)
    resolved={**metadata,**result.get('resolved_identifiers',{})}
    if result.get('identifier_status') in ('rejected','resolution_failed'):
        blocked=any('non_public_dns_address' in d.get('reason','') or d.get('reason','').startswith(('RuntimeError:official_metadata_transport_failed','TimeoutError:')) for d in result.get('dispositions',[]))
        return {'status':'failed','reason':'OFFICIAL_METADATA_SERVICE_UNAVAILABLE' if blocked else 'OFFICIAL_IDENTITY_REVIEW_REQUIRED','public_oa_inventory':result}
    if all(resolved.get(k) for k in ('pmid','pmcid','doi')):
        artifact=original_acquirer(resolved)
        return {**artifact,'official_identity_enrichment':result}
    if result.get('sources'):
        from .public_source_adapter import materialize_public_oa
        artifact=materialize_public_oa(result['sources'][0],metadata,Path(case_root)/'public_oa_derived')
        return {**artifact,'public_oa_inventory':result}
    return {'status':'unavailable','reason':'PUBLIC_OA_NO_VERIFIED_SUPPORTED_JATS',
            'public_oa_inventory':result,'scientific_authorization':False}


def recover_sources(corpus, ledger, case_id, case_root, original_acquirer, *, continue_work=lambda:True, fetch=None):
    """Classify old failures, recover local bytes or the unsupported-source path.

    A verified adapter is called here before the existing download slot is
    updated. Caller JSON cannot be submitted as settlement authorization.
    """
    from .acquisition_recovery import classify_source_recovery
    from .official_metadata_transport import TRANSPORT_VERSION
    root=Path(case_root)/'acquisition_recovery';root.mkdir(exist_ok=True)
    with corpus.tx() as db:
        db.execute('CREATE TABLE IF NOT EXISTS source_recovery_projection(case_id TEXT,paper_key TEXT,payload TEXT,PRIMARY KEY(case_id,paper_key))')
        db.execute('CREATE TABLE IF NOT EXISTS source_lookup_recovery_attempts(case_id TEXT,paper_key TEXT,transport_version TEXT,state TEXT,payload TEXT,PRIMARY KEY(case_id,paper_key,transport_version))')
        db.execute('CREATE TABLE IF NOT EXISTS source_recovery_history(identity TEXT PRIMARY KEY,payload TEXT)')
        rows=[dict(r) for r in db.execute("SELECT p.* FROM papers p JOIN membership m USING(paper_key) WHERE m.case_id=? AND p.status IN ('unavailable','failed','ineligible') ORDER BY p.paper_key",(case_id,))]
    out=[]
    for row in rows:
        if not continue_work():break
        meta=json.loads(row['metadata']);old=json.loads(row['artifact']) if row['artifact'] else {}
        journal=original_acquirer.root/str(meta.get('pmid'))/'journal'
        classification=classify_source_recovery(meta,journal_path=journal,
            construction_failed='source identifier in model-visible' in (row.get('error') or ''))
        eligible_unsupported='Current verified OA/JATS adapter requires' in old.get('reason','')
        local=classification.get('local_verified_handoff_projection_allowed') is True
        with corpus.tx() as db:
            prior=db.execute('SELECT payload FROM source_recovery_projection WHERE case_id=? AND paper_key=?',(case_id,row['paper_key'])).fetchone()
        lookup_retry=False
        if prior:
            previous=json.loads(prior[0]);inventory=previous.get('artifact',{}).get('public_oa_inventory',{})
            failures=inventory.get('dispositions',[])
            lookup_retry=(previous.get('source_lookup_transport_version')!=TRANSPORT_VERSION
                and previous.get('original_metadata_sha256')==digest(meta)
                and previous.get('status')=='failed' and len(failures)==1
                and failures[0].get('provider')=='ncbi_idconv'
                and failures[0].get('reason')=='ValueError:non_public_dns_address'
                and not (journal/'request_manifest.json').exists())
            if not lookup_retry:continue
            with corpus.tx() as db:
                created=db.execute("INSERT OR IGNORE INTO source_lookup_recovery_attempts VALUES(?,?,?,'RESERVED',?)",
                    (case_id,row['paper_key'],TRANSPORT_VERSION,canonical({'original_projection_sha256':digest(previous),'metadata_sha256':digest(meta),'failure':'pre_network_non_public_dns_address'}))).rowcount
                if not created:continue
                db.execute('INSERT OR IGNORE INTO source_recovery_history VALUES(?,?)',(digest(previous),prior[0]))
        artifact=None
        try:
            if local:artifact=original_acquirer.recover_local(meta)
            elif eligible_unsupported or lookup_retry:artifact=acquire_expanded(meta,case_root,original_acquirer,fetch=fetch)
            if artifact and artifact.get('status')=='available':
                path=Path(artifact['article_path'])
                if file_hash(path)!=artifact['source_sha256'] or not json.loads(path.read_text()).get('sections'):
                    raise ValueError('recovered_fulltext_hash_or_body_invalid')
                identity=artifact['verified_identity']
                if str(identity.get('pmid'))!=str(meta.get('pmid')):raise ValueError('recovery_primary_identity_drift')
                with ledger.tx() as db:
                    aliases=ledger.aliases(meta)
                    slots={r[0] for a in aliases for r in db.execute('SELECT id FROM aliases WHERE alias=?',(a,))}
                    if len(slots)!=1:raise ValueError('recovery_original_download_slot_required')
                    key=next(iter(slots));state=db.execute('SELECT state FROM slots WHERE id=?',(key,)).fetchone()[0]
                    if state not in ('UNKNOWN','UNAVAILABLE','AVAILABLE'):raise ValueError('recovery_download_state_conflict')
                    for alias in ledger.aliases(identity):
                        existing=db.execute('SELECT id FROM aliases WHERE alias=?',(alias,)).fetchone()
                        if existing and existing[0]!=key:raise ValueError('recovery_identity_alias_conflict')
                        db.execute('INSERT OR IGNORE INTO aliases VALUES(?,?)',(alias,key))
                    db.execute('CREATE TABLE IF NOT EXISTS recovery_history(id TEXT PRIMARY KEY,slot_id TEXT,payload TEXT)')
                    audit={'contract':'verified_source_recovery_v1','previous_state':state,'artifact':artifact,'original_metadata_sha256':digest(meta)}
                    db.execute('INSERT OR IGNORE INTO recovery_history VALUES(?,?,?)',(digest(audit),key,canonical(audit)))
                    db.execute("UPDATE slots SET state='AVAILABLE',artifact=? WHERE id=?",(canonical(artifact),key))
                with corpus.tx() as db:
                    db.execute("UPDATE papers SET status='available',artifact=?,error=NULL WHERE paper_key=?",(canonical(artifact),row['paper_key']))
                classification={'status':'RECOVERED_AVAILABLE','source_downloads':0 if local else 'see_source_evidence','scientific_authorization':False}
            elif artifact:
                classification={**classification,'status':artifact['status'],'artifact':artifact}
                with corpus.tx() as db:
                    db.execute('UPDATE papers SET status=?,artifact=?,error=? WHERE paper_key=?',
                        (artifact['status'],canonical(artifact),artifact.get('reason'),row['paper_key']))
        except Exception as error:
            classification={**classification,'status':'SOURCE_RECOVERY_REVIEW_REQUIRED','error':type(error).__name__+':'+str(error)}
        value={'paper_key':row['paper_key'],'original_metadata_sha256':digest(meta),'source_lookup_transport_version':TRANSPORT_VERSION,**classification}
        if lookup_retry:value['previous_projection_sha256']=digest(previous)
        pin=root/(digest(value)+'.json');atomic(pin,value)
        with corpus.tx() as db:
            if lookup_retry:
                if db.execute('UPDATE source_recovery_projection SET payload=? WHERE case_id=? AND paper_key=? AND payload=?',
                    (canonical(value),case_id,row['paper_key'],prior[0])).rowcount!=1:raise ValueError('source_lookup_projection_drift')
                db.execute("UPDATE source_lookup_recovery_attempts SET state='COMPLETED',payload=? WHERE case_id=? AND paper_key=? AND transport_version=?",(canonical(value),case_id,row['paper_key'],TRANSPORT_VERSION))
            else:db.execute('INSERT OR IGNORE INTO source_recovery_projection VALUES(?,?,?)',(case_id,row['paper_key'],canonical(value)))
        out.append(value)
    return {'contract':'classified_acquisition_recovery_v1','rows':out,'model_sends':0}


def source_support_inventory(coverage):
    """Unavailable bytes and an unimplemented/unconfigured search are distinct."""
    pending=[];providers={};formats={}
    for paper in coverage.get('papers',[]):
        if paper.get('status')=='available':continue
        value=paper.get('artifact')
        artifact=json.loads(value) if isinstance(value,str) else value or {}
        inventory=artifact.get('public_oa_inventory') or artifact.get('official_identity_enrichment') or {}
        reasons=[]
        for row in inventory.get('dispositions',[]):
            if row.get('status') in ('provider_not_configured','resolution_failed','rejected','provider_failed','doi_unavailable','correction_relation_unresolved'):
                reasons.append(row['status']);provider=row.get('provider','unknown')
                providers[provider]=providers.get(provider,0)+1
        for row in inventory.get('candidates',[]):
            if row.get('status')=='format_unsupported':
                reasons.append('format_unsupported');kind=row.get('format') or row.get('content_type') or 'unsupported'
                formats[kind]=formats.get(kind,0)+1
        if 'Current verified OA/JATS adapter requires' in artifact.get('reason',''):
            reasons.append('legacy_adapter_unsupported')
        if 'CORRECTION_REFERENCE_UNRESOLVED' in artifact.get('reason',''):
            reasons.append('correction_relation_unresolved')
        if artifact.get('reason')=='PUBLIC_OA_OFFLINE_NO_RECORDED_PROVIDER_TRANSPORT':
            reasons.append('provider_transport_not_recorded')
        if reasons:pending.append({'paper_key':paper['paper_key'],'reasons':sorted(set(reasons))})
    return {'contract':'source_support_inventory_v1','unsupported_or_unconfigured_papers':len(pending),
            'providers':providers,'unsupported_formats':formats,'pending':pending,
            'scientific_exclusion':False}
