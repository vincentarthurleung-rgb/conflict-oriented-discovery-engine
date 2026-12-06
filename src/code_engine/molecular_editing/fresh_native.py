"""Source-first native ChemIR assembly for a bounded new-paper profile.

Reuses page windows, model receipts, ChemIR validators and the upstream importer.
No database record is used to populate an experimental field.
"""
from copy import deepcopy
from collections import Counter,defaultdict
from pathlib import Path
import json,hashlib,re,sqlite3
from code_engine.corpus.io import atomic_write_json,atomic_write_jsonl
from .upstream import ChemIR,readonly
from .sources import digest
from .chemistry import check_structures


def read(path):return json.loads(Path(path).read_text())
def bound(spec):
    path=Path(spec['path'])
    if hashlib.sha256(path.read_bytes()).hexdigest()!=spec['sha256']:raise ValueError('source-only artifact dependency changed: '+str(path))
    return read(path)

def claim(ids,kind='observed',availability='pre_experiment',note=None):
    q={'kind':kind,'availability':availability,'evidence_ids':list(dict.fromkeys(ids))}
    if note:q['note']=note
    return q

def quantity(value,unit,ids,kind='observed',availability='pre_experiment',status='not_reported'):
    return {'status':'known' if value is not None else status,'value':value,'unit':unit if value is not None else None,'relation':'eq' if value is not None else None,'claim':claim(ids,kind,availability)}

def source_index(cfg):
    from .incremental import documents
    documents(cfg) # verify exact source hashes before any parser/cache reuse
    if cfg.get('source_adapter')=='tempo_halogenation_2021':
        from .profiles.tempo_halogenation_2021 import prepare
        prepare(cfg)
    snap=bound(cfg['source_snapshot'])
    out=Path(cfg['output'])
    atomic_write_json(out/'source_inventory_frozen.json',{'entries':snap['entries'],'database_read_for_source_extraction':False,'sha256':digest(snap['entries'])})
    atomic_write_jsonl(out/'source_units.jsonl',snap['entries'])
    return {'source_units':len(snap['entries']),'database_read_for_source_extraction':False,'actual_independent_experiment_count':None,'full_document_coverage_claimed':False}


def assemble(cfg):
    from .incremental import build_nodes
    from rdkit import Chem
    out=Path(cfg['output']);u=ChemIR(cfg['upstream']);_,windows=build_nodes(cfg)
    source_windows=bound(cfg['source_fact_windows'])
    for eid,w in source_windows.items():windows[eid]={**w,'id':eid,'locator':w['native_evidence']['locator']}
    atomic_write_json(out/'evidence_windows.json',windows)
    protocols=read(out/(cfg['protocol_node']+'.json'))['protocols'];graphs={};rejected=[]
    for node in cfg['graph_nodes']:
        for g in read(out/(node+'.json'))['graphs']:graphs[g['key']]={**g,'node':node}
    for correction in cfg.get('graph_corrections',[]):
        old=deepcopy(graphs.get(correction['key']))
        if digest(old)!=correction['before_sha256']:raise ValueError('graph correction baseline changed')
        graphs[correction['key']]={**correction['after'],'node':'declared_assistant_source_graph_correction','previous':old,'correction_reason':correction['reason']}
    for key,g in graphs.items():
        if key in cfg.get('graph_evidence_overrides',{}):g['original_provider_evidence_ids']=g.get('evidence_ids',[]);g['evidence_ids']=cfg['graph_evidence_overrides'][key]
        smi=g.get('smiles');mol=Chem.MolFromSmiles(smi) if smi else None;checks=cfg.get('graph_checks',{}).get(key,{});errors=[]
        if smi and mol is None:errors.append('invalid SMILES')
        if mol is not None:
            counts=Counter(a.GetSymbol() for a in mol.GetAtoms())
            if any(counts[k]!=v for k,v in checks.get('elements',{}).items()):errors.append('source element-count constraint failed')
            if checks.get('halogen_neighbor') and any(a.GetNeighbors()[0].GetSymbol()!=checks['halogen_neighbor'] for a in mol.GetAtoms() if a.GetSymbol() in ('Cl','Br','I')):errors.append('source halogen-neighbour constraint failed')
            if key in cfg.get('omit_absolute_atom_stereo_keys',[]):
                for atom in mol.GetAtoms():atom.SetChiralTag(Chem.ChiralType.CHI_UNSPECIFIED)
                g['raw_stereo_smiles']=smi;g['smiles']=Chem.MolToSmiles(mol);g.setdefault('uncertainties',[]).append('Absolute atom chirality not asserted; source relative stereo remains in evidence.')
        if key in cfg.get('graph_quarantine',{}):errors.append(cfg['graph_quarantine'][key])
        if errors:rejected.append({'key':key,'proposal':deepcopy(g),'errors':errors});g['smiles']=None;g.setdefault('uncertainties',[]).extend(errors)
    atomic_write_jsonl(out/'rejected_graph_proposals.jsonl',rejected);atomic_write_json(out/'shared_structure_index.json',graphs)
    facts=bound(cfg['native_source_facts'])
    for node in cfg.get('experiment_nodes',[]):facts+=read(out/(node+'.json'))['experiments']
    if cfg.get('source_adapter')=='tempo_halogenation_2021' and cfg.get('table_inventory_nodes'):
        from .profiles.tempo_halogenation_2021 import expand_reported_experiments
        facts=expand_reported_experiments(cfg,facts)
    atomic_write_json(out/'all_source_experiment_facts.json',facts)
    selected=cfg.get('selected_entry_keys')
    if selected:facts=[f for f in facts if f['entry_key'] in selected]
    if len({f['entry_key'] for f in facts})!=len(facts):raise ValueError('duplicate source experiment key; reconcile repeated reports before export')
    records=[];failures=[];queue=[]
    for f in facts:
        try:
            ids=f['source_window_ids'];proto=deepcopy(protocols[f['section']]);pids=proto['evidence_ids'];allids=set(ids+pids)
            allids.update(proto['default_solvent']['evidence_ids']);species=[];inputs=[];graph_audit={};conflicts=deepcopy(f.get('conflicts',[]));unresolved=[]
            def species_add(sid,name,key,eids):
                g=deepcopy(graphs.get(key,{'key':key,'smiles':None,'evidence_ids':eids,'basis':'no exact source graph','uncertainties':['No confirmed source graph; source name/label retained.']}))
                geids=g.get('evidence_ids') or eids;allids.update(geids);smi=g.get('smiles')
                if not set(geids)<=set(windows):raise ValueError('unregistered graph evidence')
                species.append({'species_id':sid,'name':name,'structure_status':'known' if smi else 'unresolved','smiles':smi,'mapped_smiles':None,'structure_id':None,'claim':claim(geids,'project_inferred' if smi else 'observed',note='Source graph transcription candidate pending human chemical review.' if smi else 'Only source identity/label is retained; no name-to-confirmed-SMILES conversion.')})
                graph_audit[sid]={'source_name_evidence_ids':eids,'graph_proposal':g,'human_confirmed':False}
                unresolved.append({'field':'/species/'+str(len(species)-1)+'/smiles','reason':'Source graph candidate needs chemical review.' if smi else 'Exact molecular graph unresolved.','evidence_ids':geids})
            def participant(p,sid,iid,role):
                species_add(sid,p['name'],p.get('graph_key',re.sub(r'\s+','',p['name'])),ids)
                amounts=[]
                for field,kind,unit in [('mass_mg','mass','mg'),('moles_mmol','moles','mmol'),('equivalents','equivalents','equiv'),('loading_mol_percent','loading','mol%')]:
                    if p.get(field) is not None:amounts.append({'kind':kind,'quantity':quantity(p[field],unit,ids,kind=p.get(field+'_claim_kind','observed')),'relative_to_input_id':'in_substrate' if kind in ('equivalents','loading') else None})
                if p.get('literal_moles','').endswith('mool'):
                    amounts.append({'kind':'moles','quantity':quantity(None,None,ids,status='unresolved'),'relative_to_input_id':None});unresolved.append({'field':'/inputs/'+iid+'/amounts','reason':'Original unit printed mool; not silently converted to mmol. Literal '+p['literal_moles'],'evidence_ids':ids})
                inputs.append({'input_id':iid,'species_id':sid,'roles':[role],'amounts':amounts,'claim':claim(ids)})
            main_ids=[]
            roles=['substrate','reagent','catalyst'];sids=['substrate','reagent','catalyst'];iids=['in_substrate','in_reagent','in_catalyst']
            for p,role,sid,iid in zip(f['participants'],roles,sids,iids):participant(p,sid,iid,role);main_ids.append(iid)
            if not inputs or inputs[0]['roles']!=['substrate']:raise ValueError('missing source substrate')
            sol=f.get('solvent') or proto['default_solvent'];solids=ids if f.get('solvent') else sol['evidence_ids'];allids.update(solids)
            species_add('solvent',sol['name'],sol['name'],solids);inputs.append({'input_id':'in_solvent','species_id':'solvent','roles':['solvent'],'amounts':[{'kind':'volume','quantity':quantity(sol.get('volume_mL'),'mL',solids),'relative_to_input_id':None}],'claim':claim(solids)});main_ids.append('in_solvent')
            species_add('product',f['product_name_literal'],f.get('product_graph_key',f['product_label']),ids)
            if f.get('workup_mode','preparative')=='assay':
                # Optimization/controls do not inherit an unrelated preparative workup.
                operations=[{'operation_id':'charge','sequence':1,'kind':'charge','input_ids':main_ids,'parameters':[],'claim':claim(ids)}, {'operation_id':'hold','sequence':2,'kind':'hold','input_ids':main_ids,'parameters':[],'claim':claim(ids)}, {'operation_id':'assay','sequence':3,'kind':'other','input_ids':[],'parameters':[],'note':f.get('analysis','Source-reported yield; no preparative workup inherited.'),'claim':claim(ids,'observed','post_experiment')}]
            else:
                species+=proto['auxiliary_species'];inputs+=proto['auxiliary_inputs'];operations=proto['operations']
                # General procedures authorize the workup sequence, never a
                # contradictory default amount/temperature in an entry's note.
                for s in species:
                    if s['species_id'] in {x['species_id'] for x in proto['auxiliary_species']} and s.get('smiles'):
                        s['claim']={**s['claim'],'kind':'project_inferred','note':'Standard auxiliary graph representation; source reports the named material, not a verified SMILES.'}
            for op in operations:
                op['input_ids']=[x for x in op['input_ids'] if x!='in_catalyst' or 'in_catalyst' in main_ids]
                if op['kind']=='charge':op['note']='Charge the materials and amounts in this record inputs; entry-specific recipe overrides shared defaults.'
                if op['kind']=='hold':
                    op['parameters']=[{'name':'temperature','quantity':quantity(f.get('temperature_C'),'degC',ids)},{'name':'duration','quantity':quantity((f.get('duration') or {}).get('value'),(f.get('duration') or {}).get('unit'),ids)}]
                    op.setdefault('settings',{})['solvent_as_reported']=sol['name'];op['note']='Source entry temperature and duration as encoded in parameters; no numeric default inferred.'
                    if f.get('atmosphere'):op['settings']['atmosphere_as_reported']=f['atmosphere']
            if f.get('workup_mode')=='assay':unresolved.append({'field':'/operations/workup','reason':'No preparative workup inherited. Own assay table or explicitly compared result only.','evidence_ids':ids})
            post=claim(ids,'observed','post_experiment');basis=f.get('measurement_basis','isolated');value=f.get('isolated_yield_percent');raw=f.get('yield_as_reported');q=quantity(value,'%',ids,availability='post_experiment',status='unresolved' if raw else 'not_reported')
            outcome={'experiment_status':'performed','target_status':'detected' if value is not None and value>0 or raw and raw.lower()=='trace' or f.get('target_detected_as_reported') else 'unknown','target_species_ids':['product'],'observed':[{'species_id':'product','role':'target','claim':post}] if value is not None and value>0 or raw and raw.lower()=='trace' or f.get('target_detected_as_reported') else [],'findings':[],'measurements':[{'measurement_id':'yield','kind':'yield','species_ids':['product'],'quantity':q,'basis_input_id':'in_substrate','basis':basis,'scope':'single_product','analysis':f.get('analysis','Source-reported '+basis+' yield.') + (' Literal: '+raw if raw else '')}],'claim':post}
            if f.get('product_mass_mg') is not None:outcome['measurements'].append({'measurement_id':'isolated_mass','kind':'other','species_ids':['product'],'quantity':quantity(f['product_mass_mg'],'mg',ids,availability='post_experiment'),'basis_input_id':'in_substrate','basis':'isolated','scope':'single_product','analysis':'Literal isolated product mass, distinct from percent yield.'})
            if f.get('source_label_conflict'):conflicts.append({'field':'product label','reports':f['source_label_conflict'],'resolution':'unresolved_heading_graph_versus_body_label','evidence_ids':ids})
            for key,value2 in f.get('source_report_conflicts',{}).items():conflicts.append({'field':key,'reports':value2,'resolution':'unresolved_source_context_or_typographical_discrepancy'})
            nameids=[e['evidence_id'] for e in [windows[k]['native_evidence'] for k in ids]]
            r={'schema_version':'3.0.0','record_type':'reaction_instance','reaction_id':cfg['candidate_prefix']+re.sub(r'[^A-Za-z0-9_-]','-',f['entry_key']),'origin':'literature','curation_status':'draft','relationships':{'method_ids':[],'route_id':None,'replicate_of':None,'substrate_group_id':None},'species':species,'inputs':inputs,'operations':operations,'outcome':outcome,'mapping':{'status':'unavailable','reaction_smiles':None,'input_species_ids':[],'product_species_ids':[],'missing_reason':'No human-verified atom mapping; source graphs are pending chemical review.','claim':claim([],'unknown','unknown')},'net_edits':[],'mechanism':{'status':'unannotated','pathways':[]},'evidence':[windows[eid]['native_evidence'] for eid in sorted(allids)],'assets':[],'extensions':{'extraction':{'experiment_class':'editing','study_roles':[f.get('category','substrate_scope')],'task_masks':{'yield':False,'site':False,'mechanism_auxiliary':False,'method_recommendation':False},'conflicts':conflicts,'unresolved_fields':unresolved},'source_extraction':{'entry_key':f['entry_key']},'fresh_source':{'paper_doi':cfg['doi'],'source_event_key':digest([cfg['doi'],f['entry_key']]),'source_only_fields':True,'base_record_id':None,'human_verified':False,'source_fact':f,'graph_provenance':graph_audit,'protocol_inheritance':{'status':'explicit_section_applicability' if f.get('workup_mode','preparative')!='assay' else 'not_inherited_preparative_workup','quote':proto['applicability_quote'],'evidence_ids':pids},'sources':cfg['documents'],'activity_measurements':'not_reported_in_selected_experimental_sources'}}}
            errors=u.validate(r)
            if errors:raise ValueError('native ChemIR validation: '+' | '.join(errors[:8]))
            diagnostics=check_structures(r)
            if any(x['status']=='invalid_smiles' for x in diagnostics['structure_reports']):raise ValueError('invalid graph was not quarantined')
            records.append(r);queue.append({'candidate_id':r['reaction_id'],'entry_key':f['entry_key'],'review_status':'pending','unresolved_fields':unresolved,'conflicts':conflicts,'structure_checks':diagnostics})
        except Exception as e:failures.append({'entry_key':f['entry_key'],'error':str(e)})
    atomic_write_jsonl(out/'source_native_before_database_match.jsonl',records)
    atomic_write_jsonl(out/'extraction_failures.jsonl',failures);atomic_write_jsonl(out/'review_queue.jsonl',queue)
    return records,failures


def match_and_export(cfg,records):
    from rdkit import Chem
    out=Path(cfg['output']);u=ChemIR(cfg['upstream']);pairs=defaultdict(list);source_matches=[]
    def pair(r):
        species={s['species_id']:s for s in r['species']};subs=[species[i['species_id']] for i in r['inputs'] if 'substrate' in i['roles']];prods=[species[s] for s in r['outcome']['target_species_ids']]
        if len(subs)!=1 or len(prods)!=1 or not subs[0].get('smiles') or not prods[0].get('smiles'):return None
        molecules=[Chem.MolFromSmiles(s['smiles']) for s in [subs[0],prods[0]]]
        if any(m is None for m in molecules):return None
        return tuple(Chem.MolToSmiles(m,isomericSmiles=False) for m in molecules)
    with readonly(cfg['database']) as c:
        old=[dict(x) for x in c.execute('select * from reactions where deleted=0')]
    for row in old:
        r=json.loads(row['record_json']);p=pair(r)
        if p:pairs[p].append(row)
        if cfg['doi'].lower() in row['record_json'].lower():source_matches.append(row)
    results=[];export=[]
    for r in records:
        p=pair(r);same=pairs.get(p,[]) if p else [];key=r['extensions']['source_extraction']['entry_key']
        exact=[x for x in source_matches if json.loads(x['record_json']).get('extensions',{}).get('fresh_source',{}).get('source_event_key')==r['extensions']['fresh_source']['source_event_key']]
        category='duplicate_source_experiment' if exact else 'same_transformation_experimental_identity_unresolved' if same else 'cross_paper_match_unresolved_missing_graph' if p is None else 'new_source_experiment_candidate'
        # Matching is appended after the immutable source-only export. Identical
        # structures alone never merge separate experiments or imply duplication.
        results.append({'candidate_id':r['reaction_id'],'source_entry_key':key,'classification':category,'exact_source_record_ids':[x['reaction_id'] for x in exact],'same_graph_pair_record_ids':[x['reaction_id'] for x in same],'graph_pair_match_available':p is not None,'reason':'Exact DOI+source event match only counts as duplicate. Matching reactant/product graphs alone requires condition/run comparison; no automatic merge.'})
        if not exact:export.append(r)
    atomic_write_jsonl(out/'database_matches.jsonl',results);atomic_write_jsonl(out/'chemir_candidates.jsonl',export);atomic_write_jsonl(out/'new_experiment_candidates.jsonl',[r for r in export if next(x for x in results if x['candidate_id']==r['reaction_id'])['classification']=='new_source_experiment_candidate'])
    summary={'source_native_records':len(records),'exported_candidates':len(export),'classification_counts':dict(Counter(x['classification'] for x in results)),'existing_record_supplements':0,'evidence_only_repairs':0,'independent_experimental_runs_verified':None,'human_reviewed':0,'original_database_records':len(old)}
    write_review_exports(cfg,records,results,summary)
    # Potential repetitions inside one paper remain separate source records.
    # Dose normalization below is solely a matching feature, never a fact patch.
    groups=defaultdict(list)
    for r in records:
        f=deepcopy(r['extensions']['fresh_source']['source_fact']);parts=[]
        scale=f['participants'][0].get('moles_mmol')
        for p in f['participants']:
            dose=p.get('moles_mmol')
            if dose is None and scale is not None and p.get('loading_mol_percent') is not None:dose=scale*p['loading_mol_percent']/100
            parts.append([p['name'],dose])
        k=digest([f['substrate_label'],f['product_label'],parts,f.get('solvent'),f.get('temperature_C'),f.get('duration'),f.get('measurement_basis','isolated'),f.get('atmosphere')])
        groups[k].append({'candidate_id':r['reaction_id'],'source_entry_key':f['entry_key'],'result':f.get('yield_as_reported') or f.get('isolated_yield_percent')})
    potentials=[{'condition_key':k,'classification':'possible_repeat_or_distinct_run_same_conditions','records':v,'action':'retain_separate_pending_run_identity; no automatic merge'} for k,v in groups.items() if len(v)>1]
    atomic_write_jsonl(out/'within_paper_pending_matches.jsonl',potentials);summary['within_paper_possible_repeat_groups']=len(potentials)
    atomic_write_json(out/'export_summary.json',summary);return summary


def write_review_exports(cfg,records,matches,summary):
    """Thin source/native review projection; never changes candidate authority."""
    import csv,html
    from urllib.parse import quote
    out=Path(cfg['output']);by={x['candidate_id']:x for x in matches};coverage=[];cards=[]
    for r in records:
        f=r['extensions']['fresh_source']['source_fact'];m=by[r['reaction_id']]
        refs=[{'file':e['source'],'locator':e['locator']} for e in r['evidence']]
        coverage.append({'source_entry_key':f['entry_key'],'unit_kind':'reported_experiment_variant','match_category':m['classification'],'candidate_id':r['reaction_id'],'compound_labels':[f['substrate_label'],f['product_label']],'source_refs':refs,'source_window_ids':f['source_window_ids'],'independent_run_verified':False,'review_status':'pending'})
        links=[]
        for e in r['evidence']:
            page=re.search(r'PDF p\.(\d+)',e['locator'])
            href=quote(str(Path(e['source']).relative_to(out)))+('#page='+page[1] if page else '')
            # Native locator is authoritative even when a PDF viewer ignores
            # page fragments; the sidecar stores exact parsed page/char spans.
            links.append('<a href="'+html.escape(href,quote=True)+'">'+html.escape(e['evidence_id']+' · '+e['locator'])+'</a>')
        detail={'source_fact':f,'inputs':r['inputs'],'operations':r['operations'],'outcome':r['outcome'],'species':r['species'],'conflicts':r['extensions']['extraction']['conflicts'],'unresolved_fields':r['extensions']['extraction']['unresolved_fields'],'graph_provenance':r['extensions']['fresh_source']['graph_provenance']}
        cards.append('<article id="'+html.escape(f['entry_key'],quote=True)+'"><h2>'+html.escape(r['reaction_id'])+'</h2><p>draft · 待审 · '+html.escape(m['classification'])+'</p><p>'+'<br>'.join(links)+'</p><details><summary>原文字段、结构候选、操作、结果和待审项</summary><pre>'+html.escape(json.dumps(detail,ensure_ascii=False,indent=2))+'</pre></details></article>')
    sidecars=['repeated_source_positions','pending_source_experiments','prior_comparative_reports']
    for name in sidecars:
        path=out/(name+'.jsonl')
        if path.exists():coverage.extend([json.loads(x) for x in path.read_text().splitlines() if x])
    snapshot=bound(cfg['source_snapshot'])
    coverage.extend({**x,'match_category':'not_an_experiment_container'} for x in snapshot['entries'] if x['unit_kind']=='table_container')
    coverage.extend(deepcopy(cfg.get('additional_source_coverage',[])))
    atomic_write_jsonl(out/'coverage.jsonl',coverage)
    atomic_write_jsonl(out/'pending_matches.jsonl',[x for x in coverage if 'unresolved' in x['match_category'] or 'pending' in x['match_category'] or 'insufficient' in x['match_category']])
    with (out/'coverage.csv').open('w',encoding='utf-8-sig',newline='') as stream:
        writer=csv.writer(stream);writer.writerow(['source_entry','unit_kind','match_category','candidate_id','source_windows','source_refs_or_reason'])
        for x in coverage:writer.writerow([x['source_entry_key'],x.get('unit_kind','repeated_occurrence'),x['match_category'],x.get('candidate_id',x.get('candidate_entry_key','')),json.dumps(x.get('source_window_ids',[]),ensure_ascii=False),json.dumps(x.get('source_refs',x.get('reason')),ensure_ascii=False)])
    cov={'source_units':len(coverage),'unit_kinds':dict(Counter(x.get('unit_kind','repeated_occurrence') for x in coverage)),'categories':dict(Counter(x['match_category'] for x in coverage)),'source_derived_before_database_match':True,'independent_experiment_count':None,'full_document_coverage_claimed':False,'coverage_boundary':'Native scope paragraphs, main Fig3, SI Tables1-10 and explicitly inventoried controls/comparisons. Containers, compounds, repeated positions are not reaction counts.'}
    atomic_write_json(out/'coverage_summary.json',cov)
    (out/'review.html').write_text('<!doctype html><html lang="zh-CN"><meta charset="utf-8"><title>新文献 ChemIR 待审与证据</title><style>body{font:16px system-ui;max-width:1100px;margin:auto;padding:28px;background:#f5f6f7}article{background:white;margin:16px 0;padding:20px;border-radius:12px}pre{white-space:pre-wrap;overflow-wrap:anywhere}a{color:#164b95}h2{font-size:18px}</style><h1>新文献候选与原文对照</h1><p>所有记录未人工审核。SMILES可解析不代表结构正确；原子映射未生成，任务掩码关闭。</p><p><a href="coverage.csv">覆盖表</a> · <a href="pending_matches.jsonl">待定匹配</a> · <a href="review_queue.jsonl">逐记录待审</a> · <a href="chemir_candidates.jsonl">完整 ChemIR JSONL</a></p><pre>'+html.escape(json.dumps({**summary,'coverage':cov},ensure_ascii=False,indent=2))+'</pre>'+''.join(cards)+'</html>')


def integrate(cfg):
    from .pipeline import integrate_snapshot
    out=Path(cfg['output']);target=Path(cfg['output_database']);u=ChemIR(cfg['upstream']);records=[json.loads(x) for x in (out/'chemir_candidates.jsonl').read_text().splitlines()]
    if target.exists():
        with readonly(target) as c:
            for r in records:
                old=c.execute('select record_hash from reactions where paper_key=? and reaction_id=?',(cfg['paper_key'],r['reaction_id'])).fetchone()
                if old is None or old['record_hash']!=u.manage.record_hash(r):raise ValueError('existing review copy differs from export; use a new review snapshot path')
        return {'new_records_this_run':0,'exact_export_already_present':len(records),'output_database':str(target),'original_database_modified':False}
    seed=cfg.get('seed_review_database',cfg['database']);patches=[];changed=[]
    with readonly(seed) as con:
        for r in records:
            old=con.execute('select record_json,record_hash from reactions where paper_key=? and reaction_id=?',(cfg['paper_key'],r['reaction_id'])).fetchone()
            p={'reaction_id':r['reaction_id'],'paper_key':cfg['paper_key'],'new_reaction':old is None,'base_record_hash':old['record_hash'] if old else None,'proposed_hash':u.manage.record_hash(r)}
            if old and old['record_hash']!=p['proposed_hash']:
                prior=json.loads(old['record_json']);meta=prior.get('extensions',{}).get('fresh_source',{})
                if not cfg.get('allow_own_draft_revisions') or prior['curation_status']!='draft' or meta.get('human_verified') is not False or meta.get('source_event_key')!=r['extensions']['fresh_source']['source_event_key'] or any(prior['extensions']['extraction']['task_masks'].values()):raise ValueError('only explicitly authorized own unreviewed draft revisions may use revision seed')
            patches.append(p)
            if old is None or old['record_hash']!=p['proposed_hash']:changed.append((r,p))
    atomic_write_jsonl(out/'patch_manifest.jsonl',patches)
    batch=out/'integration_revision_batch' if cfg.get('allow_own_draft_revisions') else out
    if not changed:raise ValueError('No changes to integrate; use the existing identical review snapshot')
    if batch!=out:
        atomic_write_jsonl(batch/'chemir_candidates.jsonl',[r for r,p in changed]);atomic_write_jsonl(batch/'patch_manifest.jsonl',[p for r,p in changed])
    thin={'input_db':seed,'upstream_database':cfg['upstream'],'output_dir':str(batch),'local_packages':[{'paper_key':cfg['paper_key'],'sources':[{'file':d['path']} for d in cfg['documents'].values()]}]}
    result=integrate_snapshot(thin,target=target)
    result.update(new_records_this_run=sum(p['new_reaction'] for r,p in changed),own_draft_revisions_this_run=sum(not p['new_reaction'] for r,p in changed),unchanged_exports=len(records)-len(changed))
    atomic_write_json(out/'integration.json',result);return result


def run(cfg,command):
    from .incremental import extract
    if command=='workflow-index':return source_index(cfg)
    if command=='workflow-extract':return extract(cfg)
    if command=='workflow-dry-run':return {'coverage':source_index(cfg),'plan':extract(cfg,preview=True)}
    if command=='workflow-integrate':return integrate(cfg)
    if command=='workflow-export':
        records,failures=assemble(cfg)
        return {**match_and_export(cfg,records),'failed_tasks':len(failures)}
    if command=='workflow-run':
        index=source_index(cfg);model=extract(cfg)
        if model.get('stopped'):return {'coverage':index,'extraction':model,'stopped':True}
        records,failures=assemble(cfg);export=match_and_export(cfg,records)
        result={'coverage':index,'extraction':model,'export':export,'failed_tasks':len(failures)}
        if not failures:result['integration']=integrate(cfg)
        atomic_write_json(Path(cfg['output'])/'run_result.json',result);return result
    raise ValueError(command)
