"""Declarative literature inventory + missing-field node DAG + native ChemIR patches.

No paper names, page numbers, compound IDs, yields or chemical answers belong
here. Selectors, bindings, scopes and manual patches are explicit profile data.
"""
from __future__ import annotations
from collections import Counter
from copy import deepcopy
import hashlib,json,re
from pathlib import Path
from code_engine.corpus.io import atomic_write_json,atomic_write_jsonl
from .sources import parse_pdf,evidence_window,digest,locator_pages
from .extract import evidence
from .upstream import ChemIR,readonly
from .incremental_model import IncrementalModel


def read(path):return json.loads(Path(path).read_text())
def sha(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()

def documents(cfg):
    result={}
    for name,doc in cfg['documents'].items():
        if sha(doc['path'])!=doc['sha256']:raise ValueError('source changed: refresh per-page selectors/provenance before running')
        parsed,hit=parse_pdf(doc['path'],cfg['parse_cache']);result[name]={'path':doc['path'],'sha256':doc['sha256'],'parsed':parsed,'cache_hit':hit}
    return result


def window(docs,sel):
    doc=docs[sel['document']];text=doc['parsed']['pages'][sel['page']-1]['text'];start=text.index(sel['start']) if sel.get('start') else 0
    end=text.index(sel['end'],start+len(sel.get('start',''))) if sel.get('end') else len(text)
    if sel.get('literal'):text=sel['literal'];start=doc['parsed']['pages'][sel['page']-1]['text'].index(text);end=start+len(text)
    else:text=text[start:end]
    if not text.strip():raise ValueError('empty source window')
    w=evidence_window({'path':doc['path'],'sha256':doc['sha256']},doc['parsed'],sel['page'],quote=text)
    return {'id':sel['id'],'document':sel['document'],'page':sel['page'],'locator':sel['locator'],'text':w['text'],
            'window_sha256':digest(w['text']),'source_sha256':doc['sha256'],'source':doc['path'],'char_start':w['char_start'],'char_end':w['char_end'],'native_evidence':dict(evidence(w,sel['locator']),evidence_id=sel['id'])}


def index(cfg):
    out=Path(cfg['output']);out.mkdir(parents=True,exist_ok=True);docs=documents(cfg);units=[]
    if cfg.get('source_snapshot'):
        frozen=read(cfg['source_snapshot']['path'])
        if sha(cfg['source_snapshot']['path'])!=cfg['source_snapshot']['sha256']:raise ValueError('source snapshot drift')
        units=deepcopy(frozen['entries'])
    else:
        # Rules select literal heading/table occurrences only. They do not infer
        # chemical scope, independent runs or structure identity.
        for rule in cfg['inventory_rules']:
            doc=docs[rule['document']]
            for page in doc['parsed']['pages']:
                if not rule['first_page']<=page['page']<=rule['last_page']:continue
                matches=list(re.finditer(rule['regex'],page['text'],re.M))
                for m in matches:
                    if rule.get('exclude_regex') and re.search(rule['exclude_regex'],m.group(0),re.I):continue
                    fields=m.groupdict();label=fields.get('label') or fields.get('row')
                    key=rule['key_template'].format(page=page['page'],**fields)
                    quote=m.group(0)
                    refs=[{'file':doc['path'],'sha256':doc['sha256'],'page':page['page'],'locator':rule['locator_template'].format(**fields),'quote':quote}]
                    if fields.get('label') and rule.get('link_explicit_label_on_next_page') and len(page['text'])-m.end()<600 and page['page']<len(doc['parsed']['pages']):
                        following=doc['parsed']['pages'][page['page']]['text'][:1100]
                        if re.search(r'\['+re.escape(fields['label'])+r'\]',following):
                            refs.append({'file':doc['path'],'sha256':doc['sha256'],'page':page['page']+1,'locator':'explicit same-label continuation '+fields['label'],'quote':following})
                    units.append({'source_entry_key':key,'unit_kind':rule['unit_kind'],'category':rule['category'],
                        'compound_labels':[label] if fields.get('label') else rule.get('compound_labels',[]),
                        'fields':fields,'scope_status':rule['scope_status'],'scope_reason':rule['scope_reason'],
                        'source_refs':refs,
                        'independent_execution_count':'not_established_by_reported_variant'})
        units.extend(deepcopy(cfg.get('source_annotations',[])))
    if len({e['source_entry_key'] for e in units})!=len(units):raise ValueError('duplicate source unit key')
    atomic_write_jsonl(out/'source_units.jsonl',units) # source-only freeze before DB
    frozen_hash=digest(units)
    bindings=read(cfg['bindings']) if cfg.get('bindings') else {}
    with readonly(cfg['database']) as con:
        rows=[dict(r) for r in con.execute('select * from reactions where paper_key=? and deleted=0',(cfg['paper_key'],))]
    coverage=[]
    for unit in units:
        key=unit['source_entry_key'];scope=unit.get('scope_status',cfg.get('scope_by_category',{}).get(unit['category'],'not_audited'))
        kind=unit.get('unit_kind','reported_experiment_variant')
        exact=[]
        if key in bindings:exact=[r for r in rows if r['reaction_id'] in bindings[key]]
        else:
            for row in rows:
                r=json.loads(row['record_json']);target=' '.join(s['name'] for s in r['species'] if s['species_id'] in r['outcome']['target_species_ids'])
                fields=unit.get('fields',{});label=fields.get('label')
                label_ok=bool(label and re.search(r'(?<![A-Za-z0-9])'+re.escape(label)+r'(?![A-Za-z0-9])',target,re.I))
                regex=unit.get('database_locator_regex')
                primary_ids=set(r['outcome']['claim']['evidence_ids'])
                primary_ids.update(eid for m in r['outcome']['measurements'] for eid in m['quantity']['claim']['evidence_ids'])
                loc_ok=any((not fields.get('row') or ev['evidence_id'] in primary_ids) and any(ref['page'] in locator_pages(ev['locator']) and (Path(ref['file']).name.lower()==Path(ev['source']).name.lower()) for ref in unit['source_refs']) and (not regex or re.search(regex,ev['locator'],re.I)) for ev in r['evidence'])
                if loc_ok and (label_ok or (fields.get('row') and regex)):exact.append(row)
        category='evidence_insufficient'
        if kind in ('compound','protocol','table_container','figure_container','repeated_occurrence'):
            category='not_an_experiment'
        elif scope=='outside':category='outside_target_scope'
        elif scope in ('not_audited','unknown'):category='evidence_insufficient'
        elif unit.get('binding_ambiguity') or unit.get('experimental_binding')=='shared_R_variants_not_proven_one_pot':category='pending_match'
        elif len(exact)==1:category='matched_existing_record'
        elif len(exact)>1:category='pending_match'
        elif key in cfg.get('confirmed_absent_entry_keys',[]):category='unrecorded_candidate'
        row={'source_entry_key':key,'unit_kind':kind,'category':unit['category'],'compound_labels':unit['compound_labels'],
             'match_category':category,'existing_reaction_ids':[r['reaction_id'] for r in exact],
             'scope_status':scope,'reason':unit.get('scope_reason') or cfg.get('scope_reasons',{}).get(unit['category'],'Scope/identity not yet fully reviewed.'),
             'source_refs':unit['source_refs'],'independent_execution_count':'not_established',
             'possible_repeated_reporting_group':cfg.get('possible_repeat_groups',{}).get(key)}
        coverage.append(row)
    atomic_write_jsonl(out/'coverage.jsonl',coverage)
    atomic_write_jsonl(out/'pending_matches.jsonl',[r for r in coverage if r['match_category'] in ('pending_match','evidence_insufficient')])
    referenced={rid for r in coverage for rid in r['existing_reaction_ids']}
    unmatched_rows=[{'reaction_id':r['reaction_id'],'paper_key':r['paper_key'],'status':'existing_database_record_not_bound_to_this_limited_source_inventory','record_hash':r['record_hash']} for r in rows if r['reaction_id'] not in referenced]
    atomic_write_jsonl(out/'database_rows_not_source_bound.jsonl',unmatched_rows)
    with (out/'coverage.csv').open('w',encoding='utf-8-sig') as f:
        import csv
        w=csv.writer(f);w.writerow(['entry','unit_kind','match_category','existing_records','scope_reason','source_positions'])
        for r in coverage:w.writerow([r['source_entry_key'],r['unit_kind'],r['match_category'],','.join(r['existing_reaction_ids']),r['reason'],'; '.join(f"{x['file']} p{x['page']} {x['locator']}" for x in r['source_refs'])])
    result={'source_units':len(units),'source_inventory_sha256':frozen_hash,'categories':dict(Counter(r['match_category'] for r in coverage)),
      'unit_kinds':dict(Counter(r['unit_kind'] for r in coverage)),'actual_independent_experiment_count':None,
      'unrecorded_claim_scope':'Only explicitly reviewed absence bindings; pending/insufficient units do not count as covered.',
      'full_document_coverage_claimed':False,'source_derived_before_database_match':True,'database_records':len(rows)}
    result['database_records_not_bound_to_limited_inventory']=len(unmatched_rows)
    atomic_write_json(out/'coverage_summary.json',result);return result


def build_nodes(cfg):
    docs=documents(cfg);windows={s['id']:window(docs,s) for s in cfg.get('windows',[])}
    nodes=[]
    for definition in cfg.get('nodes',[]):
        node=deepcopy(definition);selected=[windows[k] for k in node.pop('window_ids')]
        node['request']={**node.get('request',{}),'source_windows':[{'evidence_id':w['id'],'page':w['page'],'locator':w['locator'],'text':w['text']} for w in selected]}
        node['source_provenance']=[{k:w[k] for k in ('id','source','source_sha256','window_sha256','page','char_start','char_end')} for w in selected]
        for image in node.get('images',[]):
            if sha(image['path'])!=image['sha256']:raise ValueError('selected source image drift')
        nodes.append(node)
    return nodes,windows


def extract(cfg,preview=False):
    out=Path(cfg['output']);nodes,windows=build_nodes(cfg);runner=IncrementalModel(cfg)
    plans=[runner.request(n,preview=True) if n.get('engine','model')=='model' else {'node':n['id'],'stage':n['stage'],'engine':'local','key':digest(n['request']),'cache_hit':(out/(n['id']+'.json')).exists(),'estimate':{'conservative_budget_reservation':0,'monetary_estimate':0}} for n in nodes]
    if preview:
        result={'nodes':plans,'call_budget':cfg['model']['max_calls'],'token_budget':cfg['model']['max_total_tokens'],
                'uncached_calls':sum(not n['cache_hit'] and n.get('engine')!='local' for n in plans),'budget_reservation_uncached':sum(n['estimate']['conservative_budget_reservation'] for n in plans if not n['cache_hit']),
                'existing_receipt_import':cfg.get('reuse_export'),'provider_stage_token_estimates_available':False}
        result['calls_already_used']=len(runner.ledger['attempts'])
        result['remaining_new_calls']=max(0,cfg['model']['max_calls']-len(runner.ledger['attempts']))
        result['budget_warning']='Token reservations are conservative planning estimates, not a provider-enforced monetary billing cap.'
        atomic_write_json(out/'dry_run.json',result);return result
    progress=[]
    for n in nodes:
        try:
            if n.get('engine')=='local_source_rules':
                value={'patches':[],'source_window_hashes':[p['window_sha256'] for p in n['source_provenance']],'engine':'local_source_rules; declared source captures applied at compile stage'}
            else:value=runner.request(n)
            atomic_write_json(out/(n['id']+'.json'),value);progress.append({'node':n['id'],'status':'local_source_bound' if n.get('engine')=='local_source_rules' else 'received_or_cached'})
        except Exception as e:
            progress.append({'node':n['id'],'status':'stopped','error':str(e),'error_type':type(e).__name__})
            atomic_write_jsonl(out/'node_progress.jsonl',progress);atomic_write_json(out/'model_usage.json',runner.stats())
            return {'stopped':True,'failed_tasks':1,'progress':progress,'usage':runner.stats()}
        atomic_write_jsonl(out/'node_progress.jsonl',progress);atomic_write_json(out/'model_usage.json',runner.stats())
    return {'stopped':False,'usage':runner.stats()}


def pointer_get(obj,path):
    for key in path.strip('/').split('/'):obj=obj[int(key)] if isinstance(obj,list) else obj[key]
    return obj


def patch_record(record,patches,allowed,evidence_ids):
    obj=deepcopy(record);audit=[]
    for patch in patches:
        path=patch['path']
        if not any(path==a or path.startswith(a+'/') for a in allowed):raise ValueError('patch outside missing/uncertain fields')
        if patch['op'] not in ('add','replace'):raise ValueError('unsupported patch operation')
        if not patch.get('reason') or not patch.get('evidence_ids') or not set(patch['evidence_ids'])<=evidence_ids:raise ValueError('unattributed patch')
        parts=path.strip('/').split('/');parent=obj
        for key in parts[:-1]:parent=parent[int(key)] if isinstance(parent,list) else parent[key]
        k=parts[-1];before=None
        if isinstance(parent,list):
            if k=='-':parent.append(deepcopy(patch['value']))
            elif patch['op']=='add':parent.insert(int(k),deepcopy(patch['value']))
            else:before=deepcopy(parent[int(k)]);parent[int(k)]=deepcopy(patch['value'])
        else:
            before=deepcopy(parent.get(k));parent[k]=deepcopy(patch['value'])
        audit.append({**patch,'before':before,'candidate_record_id':record['reaction_id']})
    return obj,audit


def local_rules(record,rules,windows):
    """Explicit profile rules contain selectors/units, never extracted numbers."""
    r=deepcopy(record);audit=[]
    for rule in rules:
        w=windows[rule['window']];match=re.search(rule['regex'],w['text'],re.S)
        if not match:raise ValueError('local source rule did not bind')
        eid=w['id'];claim={'kind':'observed','availability':'post_experiment','evidence_ids':[eid]}
        before=deepcopy(r)
        if rule['kind']=='unresolved_named_species':
            name=match['name']
            if not any(s['species_id']==rule['species_id'] for s in r['species']):
                r['species'].append({'species_id':rule['species_id'],'name':name,'structure_status':'unresolved','smiles':None,'mapped_smiles':None,'claim':claim})
        elif rule['kind'] in ('input_quantities','product_quantities'):
            target=next(i for i in r['inputs'] if i['input_id']==rule['input_id']) if rule['kind']=='input_quantities' else None
            for group,spec in rule['captures'].items():
                v=float(match[group]);q={'status':'known','value':v,'unit':spec['unit'],'relation':'eq','claim':{**claim,'availability':'pre_experiment' if target else 'post_experiment'}}
                if target:
                    if not any(a['kind']==spec['kind'] and a['quantity'].get('value')==v and a['quantity'].get('unit')==spec['unit'] for a in target['amounts']):target['amounts'].append({'kind':spec['kind'],'quantity':q,'relative_to_input_id':None})
                else:
                    if not any(m['kind']=='other' and m['quantity'].get('value')==v and m['quantity'].get('unit')==spec['unit'] for m in r['outcome']['measurements']):
                        r['outcome']['measurements'].append({'measurement_id':rule['id']+'_'+group,'kind':'other','species_ids':[rule['species_id']],'quantity':q,'basis_input_id':rule['basis_input_id'],'basis':'isolated','scope':'single_product','analysis':'Literal isolated product '+spec['kind']+' from bounded source window.'})
        elif rule['kind']=='qualitative_temperature':
            op=pointer_get(r,rule['operation_path']);literal=match['temperature'];op.setdefault('settings',{})['temperature_as_reported']=literal
            for p in op['parameters']:
                if p['name']=='temperature':
                    prior=deepcopy(p['quantity']);p['quantity']={'status':'not_reported','value':None,'unit':None,'relation':None,'claim':{**claim,'availability':'pre_experiment','note':'Numeric setpoint not reported in this selected recipe; qualitative '+literal+' retained.'}}
                    r['extensions']['extraction'].setdefault('conflicts',[]).append({'field':rule['operation_path']+'/temperature','reports':[{'value':prior,'origin':'prior record/model normalized value'},{'value':literal,'evidence_ids':[eid]}],'resolution':'unresolved_contextual_numeric_normalization_not_measurement'})
        else:raise ValueError('unknown declared local rule')
        if r!=before:audit.append({'rule':rule['id'],'kind':rule['kind'],'evidence_ids':[eid],'source_window_sha256':w['window_sha256'],'before_record_hash':digest(before),'after_record_hash':digest(r),'reason':'Deterministic source selector/capture, no invented amount or structure.'})
    # A repeated value with the same chemical attribution and basis is one
    # measurement, not a new observation. Preserve source IDs in the survivor.
    measurements=[];seen={}
    for m in r['outcome']['measurements']:
        q=m['quantity'];unit=(q['unit'] or '').replace('μ','u').replace('µ','u')
        numeric=float(q['value']) if isinstance(q['value'],(int,float)) else q['value']
        key=digest([m['kind'],m['species_ids'],m.get('basis_input_id'),m['basis'],m['scope'],q['status'],numeric,unit,q['relation'],q['claim']['kind']])
        if key in seen:
            first=seen[key];first['quantity']['claim']['evidence_ids']=sorted(set(first['quantity']['claim']['evidence_ids'])|set(q['claim']['evidence_ids']))
            audit.append({'kind':'duplicate_measurement_removed','rejected':m,'retained_id':first['measurement_id'],'reason':'Same quantity, species attribution, basis and scope; no new independent observation.'})
        else:seen[key]=m;measurements.append(m)
    r['outcome']['measurements']=measurements
    return r,audit


def export(cfg):
    out=Path(cfg['output']);u=ChemIR(cfg['upstream']);nodes,windows=build_nodes(cfg)
    evidence_ids=set(windows);records=[];audits=[];failures=[];compile_progress=[]
    bindings=read(cfg['bindings'])
    if cfg.get('reuse_export'):
        reuse=cfg['reuse_export']
        if sha(reuse['path'])!=reuse['sha256']:raise ValueError('archived validated export drift')
        records=[json.loads(l) for l in Path(reuse['path']).read_text().splitlines() if l]
    else:
        shared={n['id']:read(out/(n['id']+'.json')) for n in nodes if n['stage']!='experimental_field_repair'}
        atomic_write_json(out/'shared_index.json',shared)
        with readonly(cfg['database']) as c:
            for case in cfg['cases']:
                base=c.execute('select * from reactions where paper_key=? and reaction_id=? and deleted=0',(cfg['paper_key'],case['base_id'])).fetchone()
                if base is None or base['record_hash']!=case['base_hash']:raise ValueError('base record drift')
                original=json.loads(base['record_json']);r=deepcopy(original)
                packet=read(out/(case['node']+'.json'))
                patches=packet['patch_sets'][case['patch_set']] if case.get('patch_set') else packet['patches']
                if case.get('derive_patch_metadata_from_claims'):
                    def claim_ids(value):
                        if isinstance(value,dict):
                            ids=set(value.get('evidence_ids',[]));return ids|set().union(*(claim_ids(v) for v in value.values()))
                        if isinstance(value,list):return set().union(*(claim_ids(v) for v in value))
                        return set()
                    patches=deepcopy(patches)
                    for patch in patches:
                        if case.get('patch_path_prefix'):
                            prefix=case['patch_path_prefix']
                            if not patch['path'].startswith(prefix+'/'):raise ValueError('patch-set prefix does not match case')
                            patch['path']=patch['path'][len(prefix):]
                        if case.get('namespace_duplicate_operation_ids_by_sequence') and patch['path']=='/operations':
                            counts=Counter(o['operation_id'] for o in patch['value'])
                            for op in patch['value']:
                                if counts[op['operation_id']]>1:op['operation_id']+='_sequence_'+str(op['sequence'])
                        if case.get('qualify_baseline_conflict_inference') and patch['path'].startswith('/extensions/extraction/conflicts/'):
                            patch['value']['claim']['kind']='project_inferred'
                            patch['value']['claim']['note']='Comparison against the prior database standard-condition reading; only the bounded local recipe is directly transcribed. Batch equivalence remains unconfirmed.'
                            for report in patch['value'].get('reported_values',[]):
                                report['source_context']='selected source recipe' if set(report.get('evidence_ids',[])) & evidence_ids else 'prior database standard-condition interpretation, not a separately established experimental batch'
                        patch.setdefault('reason','Patch envelope restored from source-attributed nested value claims; original provider packet retained unchanged.')
                        patch.setdefault('evidence_ids',sorted(claim_ids(patch['value']) & evidence_ids))
                        if case.get('omit_optional_model_naming') and patch['path']=='/species/-':patch['value'].pop('naming',None)
                related={case['node'],*case.get('shared_protocol_refs',[]),*[s['node'] for s in case.get('shared_structures',[])]}
                selected_ids={w for n in cfg['nodes'] if n['id'] in related for w in n['window_ids']}
                selected_windows={eid:windows[eid] for eid in sorted(selected_ids)}
                compile_key=digest({'contract':'native_incremental_compile_v6','base_hash':base['record_hash'],'case':case,
                    'node_outputs':{n:read(out/(n+'.json')) for n in related},'source_windows':{k:w['window_sha256'] for k,w in selected_windows.items()},
                    'upstream':u.fingerprint})
                compile_path=out/'compile_cache'/(compile_key+'.json')
                if compile_path.exists():
                    captured=read(compile_path);cached=deepcopy(captured['record'])
                    # Rebind file-level provenance only after the exact selected
                    # window and image/model results passed the same dependency key.
                    for w in cached['extensions']['incremental_provenance']['source_windows']:
                        current=selected_windows[w['id']]
                        for k in w:w[k]=current[k]
                    cached['evidence']=[deepcopy(selected_windows[e['evidence_id']]['native_evidence']) if e['evidence_id'] in selected_windows else e for e in cached['evidence']]
                    for e in cached['evidence']:e['verification']='unverified'
                    records.append(cached);audits.extend(captured['audit']);compile_progress.append({'candidate':case['candidate_id'],'cache_hit':True,'key':compile_key});continue
                audit_start=len(audits)
                r,audit=patch_record(r,patches,case['allowed_paths'],evidence_ids);audits+=audit
                if case.get('derive_patch_metadata_from_claims'):audits.append({'candidate_record_id':case['candidate_id'],'kind':'declared_packet_envelope_recovery','raw_packet_sha256':digest(packet),'transformed_patches_sha256':digest(patches),'optional_model_naming_omitted':case.get('omit_optional_model_naming',False),'new_experimental_facts_added':False})
                r,local_audit=local_rules(r,case.get('local_rules',[]),windows);audits.extend({'candidate_record_id':case['candidate_id'],**a} for a in local_audit)
                # Optional shared structure stage affects only explicitly listed species.
                for link in case.get('shared_structures',[]):
                    candidate=next(x for x in shared[link['node']]['structures'] if x['key']==link['key'])
                    species=next(s for s in r['species'] if s['species_id']==link['species_id'])
                    previous=deepcopy(species)
                    species.update(smiles=candidate['smiles'],structure_status='known' if candidate['smiles'] else 'unresolved',mapped_smiles=None,
                        claim={'kind':'project_inferred','availability':'pre_experiment','evidence_ids':candidate['evidence_ids'],'note':'Shared source-graph candidate; pending human chemical review. Baseline graph preserved in audit.'})
                    species['structure_id']=None # the prior graph's identity hash must not label an unreviewed replacement
                    audits.append({'candidate_record_id':r['reaction_id'],'path':'/species/'+link['species_id'],'before':previous,'value':deepcopy(species),'reason':'source image shared graph correction','evidence_ids':candidate['evidence_ids']})
                r['reaction_id']=case['candidate_id'];r['curation_status']='draft'
                ext=r['extensions'];ex=ext.setdefault('extraction',{})
                for conflict in ex.get('conflicts',[]):
                    if conflict.get('resolution')=='resolved':
                        conflict['prior_resolution']='resolved_in_original_record';conflict['resolution']='unresolved_pending_candidate_reassessment'
                ex['task_masks']={k:False for k in set(ex.get('task_masks',{}))|{'yield','site','mechanism_auxiliary','method_recommendation'}}
                ext['source_extraction']={'entry_key':case['entry_key']}
                old_mapping=deepcopy(r['mapping']);old_net=deepcopy(r['net_edits'])
                r['mapping']={'status':'unavailable','reaction_smiles':None,'input_species_ids':[],'product_species_ids':[],
                   'missing_reason':'Experimental-field repair does not establish a fresh mapping. Prior mapping retained only as baseline audit.',
                   'claim':{'kind':'unknown','availability':'unknown','evidence_ids':[]}}
                r['net_edits']=[];r['mechanism']={'status':'unannotated','pathways':[]}
                for s in r['species']:s['mapped_smiles']=None;s.pop('mapping_claim',None)
                if 'atom_mapping_review' in ex:ex['atom_mapping_review']={'status':'not_revalidated','basis':'Prior reviewed mapping remains in original record; no promotion for this candidate.'}
                ext['incremental_provenance']={'base_id':case['base_id'],'base_hash':case['base_hash'],'prior_mapping':old_mapping,'prior_net_edits':old_net,
                    'reused_existing_structures':[s['species_id'] for s in original['species'] if not any(x['species_id']==s['species_id'] for x in case.get('shared_structures',[]))],
                    'new_human_review':False,'shared_protocol_refs':case.get('shared_protocol_refs',[]),'source_scope':'selected missing/uncertain fields only, not fresh complete reaction extraction',
                    'source_windows':[{k:w[k] for k in ('id','source','source_sha256','page','locator','char_start','char_end','window_sha256')} for w in selected_windows.values()]}
                seen={e['evidence_id'] for e in r['evidence']}
                for w in selected_windows.values():
                    if w['id'] not in seen:r['evidence'].append(w['native_evidence'])
                for e in r['evidence']:e['verification']='unverified'
                for i,species in enumerate(r['species']):
                    field=f'/species/{i}/smiles'
                    if species['structure_status']!='known' and not any(x.get('field')==field for x in ex.get('unresolved_fields',[])):
                        ex.setdefault('unresolved_fields',[]).append({'field':field,'reason':'Source identity/name or material is retained without a confirmed molecular graph; no structure fabricated.','evidence_ids':species['claim']['evidence_ids']})
                import jsonschema
                errors=u.validate(r)+[str(e.message) for e in jsonschema.Draft202012Validator(u.schema).iter_errors(r)]
                if errors:failures.append({'candidate_id':case['candidate_id'],'errors':errors});continue
                records.append(r)
                atomic_write_json(compile_path,{'record':r,'audit':audits[audit_start:]})
                compile_progress.append({'candidate':case['candidate_id'],'cache_hit':False,'key':compile_key})
    for r in records:
        if u.validate(r):raise ValueError('invalid native ChemIR')
        if r['curation_status']!='draft' or any(r['extensions']['extraction']['task_masks'].values()):raise ValueError('review boundary')
    atomic_write_jsonl(out/'chemir_candidates.jsonl',records);atomic_write_jsonl(out/'field_patch_audit.jsonl',audits);atomic_write_jsonl(out/'extraction_failures.jsonl',failures)
    atomic_write_jsonl(out/'compile_progress.jsonl',compile_progress)
    queue=[]
    for r in records:
        issues=deepcopy(r['extensions']['extraction'].get('unresolved_fields',[]))
        new_graphs={s['species_id'] for c in cfg.get('cases',[]) if c['candidate_id']==r['reaction_id'] for s in c.get('shared_structures',[])}
        for i,s in enumerate(r['species']):
            if s['species_id'] in new_graphs:issues.append({'field':f'/species/{i}/smiles','reason':'Shared source-graph candidate needs human chemical confirmation; prior identity hash was cleared, not reassigned.','evidence_ids':s['claim']['evidence_ids']})
        queue.append({'candidate_id':r['reaction_id'],'review_status':'pending','unresolved_fields':issues,'conflicts':r['extensions']['extraction'].get('conflicts',[])})
    atomic_write_jsonl(out/'review_queue.jsonl',queue)
    summary={'exported_candidates':len(records),'new_full_reaction_extractions':0,'existing_record_field_repair_candidates':len(records) if not cfg.get('reuse_export') else 0,
         'archived_export_reused':len(records) if cfg.get('reuse_export') else 0,'failed_tasks':len(failures),'human_reviewed':0,
         'independent_new_experiments_confirmed':0}
    atomic_write_json(out/'export_summary.json',summary);return summary


def integrate(cfg):
    from .source_trial import stage_candidates
    export_result=export(cfg)
    if export_result['failed_tasks']:return export_result
    records=[json.loads(l) for l in (Path(cfg['output'])/'chemir_candidates.jsonl').read_text().splitlines()]
    stage_cfg={**cfg,'source_hashes':{k:d['sha256'] for k,d in cfg['documents'].items()},'model_tasks_sha256':digest(cfg.get('nodes',[])),
               'corrections_sha256':digest({'manual':cfg.get('manual_patches',[]),'cases':cfg.get('cases',[]),'reuse_export':cfg.get('reuse_export')})}
    return stage_candidates(stage_cfg,records)


def run(cfg,command):
    if cfg.get('mode')=='source_native':
        from .fresh_native import run as fresh_run
        return fresh_run(cfg,command)
    if command.startswith('workflow-production-') or command=='workflow-track-gaps':
        from .production import run as production_run,track
        return track(cfg) if command=='workflow-track-gaps' else production_run(cfg,dry_run=command.endswith('dry-run'))
    if command=='workflow-catalog-gaps':
        from .catalog import census
        return census(cfg)
    if command=='workflow-index':return index(cfg)
    if command=='workflow-dry-run':return {'coverage':index(cfg),'plan':extract(cfg,preview=True)}
    if command=='workflow-extract':return extract(cfg)
    if command=='workflow-export':return export(cfg)
    if command=='workflow-integrate':return integrate(cfg)
    if command=='workflow-run':
        result={'coverage':index(cfg),'extraction':extract(cfg)}
        if result['extraction'].get('stopped'):return {**result,'stopped':True}
        result['export']=export(cfg)
        if result['export']['failed_tasks']:return {**result,'failed_tasks':result['export']['failed_tasks']}
        result['integration']=integrate(cfg);return result
    raise ValueError(command)
