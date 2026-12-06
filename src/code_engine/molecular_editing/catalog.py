"""Read-only cross-package gap census. Source leads are NOT counted reactions."""
from collections import Counter,defaultdict
import json,re
from pathlib import Path
from code_engine.corpus.io import atomic_write_json,atomic_write_jsonl
from .upstream import readonly,pdf_assets
from .sources import parse_pdf,locator_pages,normalize


def census(cfg):
    out=Path(cfg['output']);out.mkdir(parents=True,exist_ok=True)
    with readonly(cfg['database']) as c:
        assets=pdf_assets(c);rows=[dict(r) for r in c.execute('select * from reactions where deleted=0')]
    docs={};by_paper=defaultdict(list);parse_failures=[];leads=[]
    import hashlib
    for a in assets:
        path=Path(cfg['source_root'])/a['path']
        if not path.exists():parse_failures.append({'source':str(path),'paper_key':a['paper_key'],'reason':'local source unavailable'});continue
        try:
            if hashlib.sha256(path.read_bytes()).hexdigest()!=a['sha256']:raise ValueError('asset hash drift')
            parsed,hit=parse_pdf(path,cfg['parse_cache'])
            d={**a,'absolute_path':str(path.resolve()),'parsed':parsed,'parse_cache_hit':hit};docs[a['path']]=d;by_paper[a['paper_key']].append(d)
            # Independent page leads. Never equate a procedure heading, table,
            # compound label or NMR repetition with one performed reaction.
            auxiliary=bool(re.search(r'peer.review|author.correction|literature_sources',a['path'],re.I))
            for page in ([] if auxiliary else parsed['pages']):
                if re.search(r'(?im)^\s*(?:\d+[.)]?\s*)?NMR\s+spectra\s*$',page['text']):break
                tags=[]
                if re.search(r'(?i)(?:general\s+procedure|supporting\s+table|optimization|optimisation|substrate\s+scope|limitations|unsuccessful)',page['text']):tags.append('procedure_table_or_scope_page')
                for m in re.finditer(r'(?m)^(?P<title>[^\n]{4,160})\[(?P<label>[1-9][0-9]*[a-zA-Z]{0,2})\][ \t]*$',page['text']):
                    if re.search(r'reported|spectroscopic|Following|general procedure|[µμ]mol|desired product|\d+\.\d+',m[0],re.I):continue
                    leads.append({'paper_key':a['paper_key'],'source':str(path.resolve()),'sha256':a['sha256'],'page':page['page'],'label':m['label'],'quote':m[0],'unit_kind':'unclassified_source_heading','experiment_match_status':'not_yet_adjudicated','is_new_reaction':None})
        except Exception as e:parse_failures.append({'source':str(path),'paper_key':a['paper_key'],'reason':str(e)})
    grouped=defaultdict(list)
    for r in rows:grouped[r['paper_key']].append(r)
    gaps=[];per_paper=[]
    for paper,rs in sorted(grouped.items()):
        available=by_paper[paper];has_paper=any(Path(a['path']).name=='paper.pdf' for a in available);has_si=any(re.search(r'supporting_information\.pdf|MOESM1_ESM\.pdf$',Path(a['path']).name,re.I) for a in available)
        gc=Counter();affected=set();unknown_graphs=0;unresolved_source_matches=0
        for row in rs:
            record=json.loads(row['record_json']);unknown_graphs+=sum(s['structure_status']!='known' for s in record['species'])
            evidence_by_id={e['evidence_id']:e for e in record['evidence']}
            bound={}
            for eid,ev in evidence_by_id.items():
                candidates=[d for d in available if Path(d['path']).name==Path(ev['source']).name]
                if len(candidates)!=1:continue
                d=candidates[0];pages=locator_pages(ev['locator'])
                bound[eid]=[(d,p) for p in pages if 1<=p<=len(d['parsed']['pages'])]
            for oi,op in enumerate(record['operations']):
                for pi,param in enumerate(op['parameters']):
                    q=param['quantity'];note=q['claim'].get('note','')
                    if param['name']=='temperature' and q['status']=='known' and q['claim']['kind'] in ('derived','computed','project_inferred') and re.search(r'room temperature|ambient|\brt\b|conventional',note,re.I):
                        refs=[]
                        for eid in q['claim']['evidence_ids']:
                            for d,p in bound.get(eid,[]):
                                text=d['parsed']['pages'][p-1]['text']
                                if re.search(r'\brt\b|room temperature|ambient temperature',text,re.I):refs.append({'evidence_id':eid,'source':d['absolute_path'],'sha256':d['sha256'],'page':p,'locator':evidence_by_id[eid]['locator']})
                        if refs:
                            gaps.append({'paper_key':paper,'reaction_id':row['reaction_id'],'base_hash':row['record_hash'],'field':f'/operations/{oi}/parameters/{pi}/quantity','gap_kind':'numeric_normalization_of_qualitative_source','state':'source_bound_candidate_needs_field_context_check','source_refs':refs,'current':q,'note':'This is a representation repair candidate, not a missing/new experiment or proof of chemical error.'});gc['qualitative_temperature_representation']+=1;affected.add(row['reaction_id'])
            # Missing operation ordering is only a lead: source context must bind
            # the correct procedure before any general method can be inherited.
            kinds={o['kind'] for o in record['operations']}
            if record['operations'] and not ({'charge','add'}&kinds):
                source_refs=[]
                procedure_ids=set(record['outcome']['claim']['evidence_ids'])
                procedure_ids.update(eid for op in record['operations'] for eid in op['claim']['evidence_ids'])
                for eid,bindings in bound.items():
                    if eid not in procedure_ids:continue # reagent-identity/preparation evidence is not this reaction's workup
                    for d,p in bindings:
                        text=d['parsed']['pages'][p-1]['text']
                        if re.search(r'\bcharged\b|was added|were added|dissolved in',text,re.I):source_refs.append({'source':d['absolute_path'],'sha256':d['sha256'],'page':p,'locator':evidence_by_id[eid]['locator']})
                if source_refs:
                    gaps.append({'paper_key':paper,'reaction_id':row['reaction_id'],'base_hash':row['record_hash'],'field':'/operations','gap_kind':'possible_missing_operation_order','state':'pending_exact_entry_or_protocol_binding','source_refs':source_refs[:4],'note':'Same-page text is insufficient for inheritance. Not auto-extracted.'});gc['possible_operation_order']+=1;affected.add(row['reaction_id'])
        per_paper.append({'paper_key':paper,'existing_records':len(rs),'accessible_main_pdf':has_paper,'accessible_si_pdf':has_si,'eligible_for_main_and_si_trial':has_paper and has_si,
              'source_files':len(available),'source_heading_leads':sum(x['paper_key']==paper for x in leads),'record_gap_candidates':len(affected),'field_gap_candidates':sum(gc.values()),'gap_kinds':dict(gc),
              'unresolved_species_in_existing_records':unknown_graphs,'full_reaction_coverage_audited':False,'new_reactions_confirmed':None,
              'next_action':'bind exact entry and explicit procedure, then extract selected missing fields' if has_paper and has_si else 'recover missing main/SI before any full-package coverage claim'})
    # Already exported proposals suppress repeated extraction only; they never
    # count as human-reviewed coverage. Require both base and source hash match.
    if cfg.get('review_database') and Path(cfg['review_database']).exists():
        from .incremental import pointer_get
        with readonly(cfg['review_database']) as c:
            staged=[dict(r) for r in c.execute('select * from code_extraction_latest_candidates')]
        for gap in gaps:
            reusable=[]
            for s in staged:
                if s['paper_key']!=gap['paper_key'] or s['base_reaction_id']!=gap['reaction_id'] or s['base_record_hash']!=gap['base_hash']:continue
                r=json.loads(s['record_json']);manifest=json.loads(s['source_manifest_json']);hashes=set(manifest['source_hashes'].values())
                if not hashes.intersection(ref['sha256'] for ref in gap['source_refs']):continue
                if gap['gap_kind']=='numeric_normalization_of_qualitative_source':
                    try:fixed=pointer_get(r,gap['field'])['status']!='known'
                    except (KeyError,IndexError):fixed=False
                else:fixed=bool({'charge','add'}&{o['kind'] for o in r['operations']})
                if fixed:reusable.append(s['candidate_id'])
            gap['existing_pending_candidate_ids']=reusable;gap['incremental_action']='skip_reextraction_pending_human_review' if reusable else 'needs_exact_source_binding_before_extraction'
        for row in per_paper:
            selected=[g for g in gaps if g['paper_key']==row['paper_key']]
            row['field_gaps_already_proposed_pending_review']=sum(bool(g.get('existing_pending_candidate_ids')) for g in selected)
            row['field_gaps_remaining_for_binding']=len(selected)-row['field_gaps_already_proposed_pending_review']
    atomic_write_jsonl(out/'package_coverage.jsonl',per_paper);atomic_write_jsonl(out/'field_gaps.jsonl',gaps);atomic_write_jsonl(out/'unclassified_source_leads.jsonl',leads);atomic_write_jsonl(out/'source_failures.jsonl',parse_failures)
    import csv
    with (out/'package_coverage.csv').open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(per_paper[0]));w.writeheader()
        for r in per_paper:w.writerow({k:json.dumps(v,ensure_ascii=False) if isinstance(v,(dict,list)) else v for k,v in r.items()})
    summary={'packages':len(per_paper),'records':len(rows),'accessible_pdfs':len(docs),'complete_main_and_si_packages':sum(r['eligible_for_main_and_si_trial'] for r in per_paper),
      'field_gap_candidates':len(gaps),'unique_records_with_gap_candidates':len({(g['paper_key'],g['reaction_id']) for g in gaps}),
      'independent_source_heading_leads':len(leads),'unclassified_source_leads_are_not_new_reactions':True,'parse_failures':len(parse_failures),'model_calls':0,
      'scope':'Local census, not full experiment-by-experiment coverage or completed extraction.'}
    summary['field_gaps_already_proposed_pending_review']=sum(bool(g.get('existing_pending_candidate_ids')) for g in gaps)
    summary['field_gaps_remaining_for_binding']=len(gaps)-summary['field_gaps_already_proposed_pending_review']
    atomic_write_json(out/'summary.json',summary);return summary
