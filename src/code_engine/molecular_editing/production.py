"""Incremental production ledger. No literature-specific extraction answers.

A logical gap is independent of array position, record/source version and batch.
Source searches are evidence leads, never procedure-inheritance authorization.
"""
from collections import Counter
from pathlib import Path
import json,re,sqlite3,hashlib
from code_engine.corpus.io import atomic_write_json,atomic_write_jsonl
from .upstream import readonly
from .sources import parse_pdf,digest,locator_pages


def load(path):return json.loads(Path(path).read_text())
def lines(path):return [json.loads(x) for x in Path(path).read_text().splitlines() if x]

def semantic_field(gap,record):
    parts=gap['field'].strip('/').split('/')
    if len(parts)>=5 and parts[0]=='operations' and parts[2]=='parameters':
        op=record['operations'][int(parts[1])];param=op['parameters'][int(parts[3])]
        return '/operations[id='+op['operation_id']+']/parameters[name='+param['name']+']/'+ '/'.join(parts[4:])
    return gap['field']

def identity(gap,record):
    semantic=semantic_field(gap,record)
    return 'GAP-'+digest([gap['paper_key'],gap['reaction_id'],semantic,gap['gap_kind']])[:24],semantic

def source_search(gap,record,cfg,parsed):
    """Inspect original primary evidence pages, adjacent pages and cited recipes.

    Exact quotations and search range retained even when no reliable binding is
    found. Name/label hits and same-page procedure references are only leads.
    """
    wanted={};sources={r['source']:r['sha256'] for r in gap['source_refs']}
    primary=set(record['outcome']['claim']['evidence_ids'])
    primary.update(eid for o in record['operations'] for eid in o['claim']['evidence_ids'])
    for ref in gap['source_refs']:wanted.setdefault(ref['source'],set()).add(ref['page'])
    for ev in record['evidence']:
        if ev['evidence_id'] not in primary:continue
        for path in sources:
            if Path(ev['source']).name==Path(path).name:wanted.setdefault(path,set()).update(locator_pages(ev['locator']))
    scopes=[];hits=[]
    cache_key=digest({'contract':'gap_search_v1','gap':gap,'record':record})
    cache_path=Path(cfg['parse_cache'])/'production_binding_search'/(cache_key+'.json')
    for path in wanted:
        if path not in parsed:
            actual=hashlib.sha256(Path(path).read_bytes()).hexdigest()
            if actual!=sources[path]:raise ValueError('gap source hash drift')
            parsed[path]=parse_pdf(path,cfg['parse_cache'])[0]
    if cache_path.exists():return {**load(cache_path),'cache_hit':True}
    for path,pages in wanted.items():
        if path not in parsed:
            actual=hashlib.sha256(Path(path).read_bytes()).hexdigest()
            if actual!=sources[path]:raise ValueError('gap source hash drift')
            parsed[path]=parse_pdf(path,cfg['parse_cache'])[0]
        doc=parsed[path];selected=sorted({p+d for p in pages for d in (-1,0,1) if 1<=p+d<=len(doc['pages'])})
        scopes.append({'source':path,'sha256':sources[path],'pdf_pages':selected,'selection':'original primary/procedure evidence pages plus immediate neighbours; not all-source audit'})
        for page in selected:
            text=doc['pages'][page-1]['text']
            for m in re.finditer(r'(?im)^.*(?:following (?:the )?general procedure[^\n]*|\bwas (?:added|charged|dissolved)[^\n]*|\bwere (?:added|charged)[^\n]*|\b(?:room temperature|rt)\b[^\n]*).*(?:\n[^\n]{0,200})?',text):
                hits.append({'source':path,'sha256':sources[path],'page':page,'char_start':m.start(),'char_end':m.end(),'quote':m[0][:500],'authority':'search_lead_only'})
    result={'searched_sources':scopes,'leads':hits,'binding_confirmed':False,'reason':'No automatic inheritance from proximity/name hits. Exact entry and explicit procedure/override still require scoped extraction or review.'}
    atomic_write_json(cache_path,result)
    return {**result,'cache_hit':False}

def track(cfg):
    out=Path(cfg['output']);out.mkdir(parents=True,exist_ok=True)
    gaps=lines(cfg['gap_inventory'])
    if cfg.get('gap_inventory_sha256') and hashlib.sha256(Path(cfg['gap_inventory']).read_bytes()).hexdigest()!=cfg['gap_inventory_sha256']:raise ValueError('frozen gap inventory changed; reconcile before production')
    resolutions={r['reaction_id']:r for r in cfg.get('resolution_bindings',[])}
    parsed={};current=[];searches=[];overlap=[]
    prior_ids=set(cfg.get('prior_batch_candidate_ids',[]))
    with readonly(cfg['database']) as con:
        records={(r['paper_key'],r['reaction_id']):dict(r) for r in con.execute('select * from reactions where deleted=0')}
    staged={}
    if cfg.get('review_database'):
        with readonly(cfg['review_database']) as con:
            for s in con.execute('select * from code_extraction_latest_candidates'):
                staged[s['candidate_id']]=dict(s)
    ledger=sqlite3.connect(out/'gap_ledger.sqlite3')
    ledger.executescript('''CREATE TABLE IF NOT EXISTS gap_events(event_hash TEXT PRIMARY KEY,gap_id TEXT NOT NULL,payload TEXT NOT NULL,created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
    CREATE TRIGGER IF NOT EXISTS gap_events_no_update BEFORE UPDATE ON gap_events BEGIN SELECT RAISE(ABORT,'append-only gap ledger'); END;
    CREATE TRIGGER IF NOT EXISTS gap_events_no_delete BEFORE DELETE ON gap_events BEGIN SELECT RAISE(ABORT,'append-only gap ledger'); END;''')
    for gap in gaps:
        base=records[(gap['paper_key'],gap['reaction_id'])];record=json.loads(base['record_json']);gid,field=identity(gap,record)
        version=digest([base['record_hash'],sorted({r['sha256'] for r in gap['source_refs']})])
        row={**gap,'gap_id':gid,'semantic_field':field,'dependency_version':version,'record_group_id':'REC-'+digest([gap['paper_key'],gap['reaction_id']])[:24], 'human_reviewed':False}
        proposed=gap.get('existing_pending_candidate_ids',[]);status='existing_pending_review' if proposed else 'searched_binding_unresolved'
        if base['record_hash']!=gap['base_hash']:status='stale_base_requires_rebinding'
        elif not proposed:
            try:
                search=source_search(gap,record,cfg,parsed);search.update(gap_id=gid,dependency_version=version,reaction_id=gap['reaction_id'])
                searches.append(search);row['source_search_key']=digest({k:v for k,v in search.items() if k!='cache_hit'})
            except (ValueError,OSError) as e:
                status='source_unavailable_or_changed';row['source_search_error']=str(e)
        if gap['reaction_id'] in resolutions:
            resolution=resolutions[gap['reaction_id']];s=staged.get(resolution['candidate_id'])
            if not s or s['base_record_hash']!=base['record_hash']:raise ValueError('resolution not safely staged for current baseline')
            r=json.loads(s['record_json']);windows=r['extensions']['incremental_provenance']['source_windows']
            if not set(resolution['evidence_ids'])<={w['id'] for w in windows}:raise ValueError('resolution lacks bounded source evidence')
            # Explicit operator-authored resolution declaration, preserved in cfg.
            row['resolution']=resolution;row['candidate_ids']=[s['candidate_id']];row['candidate_revision_hash']=s['candidate_hash'];status='new_pending_review'
        else:row['candidate_ids']=proposed
        row['processing_status']=status;current.append(row)
        if set(proposed)&prior_ids:overlap.append({'gap_id':gid,'reaction_id':gap['reaction_id'],'candidate_ids':sorted(set(proposed)&prior_ids)})
        payload=json.dumps(row,ensure_ascii=False,sort_keys=True);ledger.execute('insert or ignore into gap_events(event_hash,gap_id,payload)values(?,?,?)',(digest(row),gid,payload))
    ledger.commit();events=ledger.execute('select count(*) from gap_events').fetchone()[0];ledger.close()
    if len({r['gap_id'] for r in current})!=len(current):raise ValueError('logical duplicate gap in frozen inventory')
    groups={}
    for row in current:groups.setdefault(row['record_group_id'],{'record_group_id':row['record_group_id'],'reaction_id':row['reaction_id'],'gap_ids':[],'candidate_ids':[]});g=groups[row['record_group_id']];g['gap_ids'].append(row['gap_id']);g['candidate_ids']=sorted(set(g['candidate_ids'])|set(row['candidate_ids']))
    atomic_write_jsonl(out/'gap_status.jsonl',current);atomic_write_jsonl(out/'source_search.jsonl',searches);atomic_write_jsonl(out/'record_groups.jsonl',list(groups.values()))
    atomic_write_jsonl(out/'pending_binding.jsonl',[r for r in current if r['processing_status'] not in ('existing_pending_review','new_pending_review')])
    atomic_write_jsonl(out/'prior_batch_overlap.jsonl',overlap)
    summary={'logical_gaps':len(current),'unique_existing_records':len(groups),'states':dict(Counter(r['processing_status'] for r in current)),
      'previous_13_include_prior_11':len(overlap)==len(prior_ids)==11,'prior_batch_overlap_gaps':len(overlap),'prior_209_searched':len(searches),
      'source_search_cache_hits':sum(s.get('cache_hit',False) for s in searches),'source_searches_are_not_resolved_bindings':True,'gap_history_events':events,'new_reactions':0,'reviewed_promotions':0,'model_calls_for_tracking':0}
    atomic_write_json(out/'gap_summary.json',summary);return summary


def run(cfg,dry_run=False):
    """Daily batch wrapper dispatches the same declarative workflow per profile."""
    from .incremental import run as workflow
    out=Path(cfg['output']);out.mkdir(parents=True,exist_ok=True);results=[]
    cases=[]
    for path in cfg.get('profiles',[]):
        profile=load(path)
        cases.extend((profile['paper_key'],c) for c in profile.get('cases',[]))
    keys=[(p,c['base_id']) for p,c in cases]
    if len(keys)!=len(set(keys)):raise ValueError('merge same-record patches into one case before dispatch')
    if cfg.get('review_database') and Path(cfg['review_database']).exists():
        with readonly(cfg['review_database']) as con:
            prior=[dict(r) for r in con.execute('select * from code_extraction_latest_candidates')]
        for paper,case in cases:
            for old in prior:
                if old['paper_key']==paper and old['base_reaction_id']==case['base_id'] and old['candidate_id']!=case['candidate_id'] and old['candidate_id'] not in case.get('revises_candidate_ids',[]):
                    raise ValueError('existing pending proposal: explicitly revise/link instead of duplicate: '+old['candidate_id'])
    for path in cfg.get('profiles',[]):
        profile=load(path)
        try:
            result=workflow(profile,'workflow-dry-run' if dry_run else 'workflow-run')
        except Exception as e:
            failure={'profile':path,'status':'compile_or_integration_stopped','error_type':type(e).__name__,'reason':str(e),'progress_and_provider_receipts_preserved':True}
            atomic_write_json(out/'last_production_stop.json',failure)
            return {'stopped':True,'failed_tasks':1,'profiles':results,'failure':failure}
        results.append({'profile':path,'result':result})
        atomic_write_json(out/('production_preview.json' if dry_run else 'production_progress.json'),results)
        if result.get('stopped') or result.get('failed_tasks'):return {'stopped':True,'profiles':results}
    if dry_run:return {'profiles':results}
    summary=track(cfg)
    records=[];review=[];failures=[];usage=[]
    for path in cfg.get('profiles',[]):
        p=load(path);root=Path(p['output']);records+=lines(root/'chemir_candidates.jsonl');review+=lines(root/'review_queue.jsonl');failures+=lines(root/'extraction_failures.jsonl');usage.append({'profile':path,'usage':load(root/'model_usage.json')})
    # One production candidate per original record. Existing pending candidates
    # must be explicitly revised/linked rather than silently duplicated.
    baseids=[r['extensions']['incremental_provenance']['base_id'] for r in records]
    if len(set(baseids))!=len(baseids):raise ValueError('multiple new proposals for same baseline: merge in one case or declare revision first')
    atomic_write_jsonl(out/'existing_record_supplements.jsonl',records);atomic_write_jsonl(out/'new_reaction_candidates.jsonl',[])
    atomic_write_jsonl(out/'review_queue.jsonl',review);atomic_write_jsonl(out/'extraction_failures.jsonl',failures);atomic_write_json(out/'model_usage.json',usage)
    result={'gap_status':summary,'new_reaction_candidates':0,'existing_record_supplements':len(records),'provenance_only_repairs':0,'latest_new_pending_candidates':len(records),'extraction_failures':len(failures),'new_paper':cfg.get('new_paper_search_result'),'profiles':results}
    roots={load(p)['node_cache'] for p in cfg.get('profiles',[])}
    attempts=[a for root in roots for a in load(Path(root)/'ledger.json')['attempts']]
    result['actual_model_calls_total']=len(attempts)
    result['provider_total_tokens']=sum(a.get('usage',{}).get('total_tokens',0) for a in attempts)
    result['usage_complete']=all('total_tokens' in a.get('usage',{}) for a in attempts)
    result['billing_amount']=None
    with readonly(cfg['review_database']) as con:revision_count=con.execute('select count(*) from code_extraction_candidate_revisions').fetchone()[0]
    result['candidate_revision_rows_total']=revision_count
    result['candidate_revision_rows_added_since_production_seed']=revision_count-cfg['seed_review_revision_count'] if 'seed_review_revision_count' in cfg else None
    result['candidate_revision_rows_added_this_invocation']=sum(p['result']['integration']['inserted_candidate_revisions_this_run'] for p in results)
    atomic_write_json(out/'production_summary.json',result);return result
