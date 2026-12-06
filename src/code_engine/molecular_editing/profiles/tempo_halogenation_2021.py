"""Explicit 2021 TEMPO paper adapter: source literal selectors and captures.

Paper-specific label ranges and prose grammar are intentionally isolated here.
This performs no database reads or name-to-SMILES conversion.
"""
from pathlib import Path
import json,re,hashlib
from code_engine.molecular_editing.sources import parse_pdf,evidence_window
from code_engine.molecular_editing.extract import evidence


def prepare(cfg):
    O=Path(cfg['output'])
    docs={key:parse_pdf(doc['path'],cfg['parse_cache'])[0] for key,doc in cfg['documents'].items()}
    text='\n\f\n'.join(p['text'] for p in docs['si']['pages']);offsets=[];total=0
    for p in docs['si']['pages']:offsets.append((total,total+len(p['text']),p));total+=len(p['text'])+3
    # Scope statements are frozen source-first, before any database matching.
    facts=[];fails=[];entries=[];wins={}
    for i,m in enumerate(re.finditer(r'The reaction of\s+S\d+\s*\(',text)):
     tail=text[m.start():];stop=re.search(r'1\s*H\s*[-–]?\s*NMR',tail);raw=tail[:stop.start()] if stop else tail[:1500]
     norm=re.sub(r'\s+',' ',raw.replace('\f',' '));prod=re.search(r'afford(?:s|ed)\s+([0-9.]+)\s*mg\s*\(\s*([0-9.]+)\s*%\s*\)\s*(?:of\s*)?(\d+)',norm)
     if not prod:fails.append({'offset':m.start(),'text':norm});continue
     pre=text[max(0,m.start()-700):m.start()]
     pre=re.sub(r'(?m)^\s*S\d+\s*$','',pre).replace('\f','')
     hm=re.search(r'([^\n]+(?:\n[^\n]+){0,2})\s*\((\d{1,2})\)\d*\s*$',pre)
     label=hm[2] if hm else prod[3];n=int(label)
     if not 1<=n<=69:continue
     spans=[]
     for start,end,page in offsets:
      a=max(start,m.start());b=min(end,m.start()+len(raw))
      if a>=b:continue
      quote=page['text'][a-start:b-start];w=evidence_window({'path':str(O/'sources/supporting_information.pdf'),'sha256':hashlib.sha256((O/'sources/supporting_information.pdf').read_bytes()).hexdigest()},docs['si'],page['page'],quote=quote)
      # This adapter already has exact offsets from the source-only joined
      # pages. A repeated short continuation must not degrade to whole-page
      # text just because whitespace matching is non-unique.
      if w['char_start']!=a-start or w['char_end']!=b-start:
       w.update(char_start=a-start,char_end=b-start,text=quote,linkage_status='exact_source_adapter_offsets')
       w['anchors']=[x for x in w['anchors'] if x['char_end']>a-start and x['char_start']<b-start]
      eid=f'entry_{label}_p{page["page"]}';w.update(id=eid,native_evidence={**evidence(w,f'SI scope entry product {label} actual experimental paragraph'), 'evidence_id':eid});wins[eid]=w;spans.append(eid)
     pre=text[max(0,m.start()-550):m.start()];heading=re.search(r'([^\n]+(?:\n[^\n]+)?)\s*\('+label+r'\)\d*\s*[^\n]*\n(?:\s*\n)*$',pre)
     # Literal heading remains a projection; authoritative identity is product number + source graph.
     name=hm[1].strip() if hm else 'source product '+label
     part=[]
     for a in re.finditer(r'([^(),]+?)\s*\(\s*([0-9.]+)\s*mg\s*,\s*([0-9.]+)\s*(mmol|mool)\s*\)',norm[:prod.start()]):
      nm=a[1];nm=re.sub(r'^.*The reaction of\s+','',nm);nm=re.sub(r'^.*?\band\s+','',nm);nm=nm.strip(' ,');part.append({'name':nm,'mass_mg':float(a[2]),'moles_mmol':float(a[3]) if a[4]=='mmol' else None,'literal_moles':a[3]+' '+a[4]})
     if not any(x['name']==re.search(r'\bS\d+',norm)[0] for x in part):
      a=re.search(r'(S\d+)\s*\(\s*([0-9.]+)\s*mmol\s*\)',norm)
      if a:part.insert(0,{'name':a[1],'mass_mg':None,'moles_mmol':float(a[2]),'literal_moles':a[2]+' mmol'})
     sm=re.search(r'\bin\s+([A-Za-z0-9]+)\s*\(\s*([0-9.]+)\s*mL\s*\)',norm)
     tm=re.search(r'\bat\s+([0-9.]+)\s*(?:o\s*)?°?\s*C\s+for\s+([0-9.]+)\s*(h|hour|min)',norm)
     if tm is None:tm=re.search(r'\bat\s+([0-9.]+)\s*(?:o\s*)?°?\s*C\s+in\s+\w+\s*\([^)]*\)\s*for\s+([0-9.]+)\s*(h|hour|min)',norm)
     alt={}
     for k,regex in [('without_catalyst',r'W/o catalyst\s*:\s*(trace|[0-9.]+\s*%)'),('DMSO',r'DMSO catalysis\s*:\s*(trace|[0-9.]+\s*%)')]:
      a=re.search(regex,norm,re.I)
      if a:alt[k]=a[1]
     f={'entry_key':'scope:'+label,'product_label':label,'product_name_literal':name,'substrate_label':re.search(r'\bS\d+',norm)[0],'participants':part,'solvent':{'name':sm[1],'volume_mL':float(sm[2])} if sm else None,'temperature_C':float(tm[1]) if tm else None,'duration':{'value':float(tm[2]),'unit':'min' if tm[3]=='min' else 'h'} if tm else None,'product_mass_mg':float(prod[1]),'isolated_yield_percent':float(prod[2]),'comparisons_as_reported':alt,'source_window_ids':spans,'literal':norm,'section':'B' if n<=29 else 'C' if n<=47 else 'D','source_label_conflict':{'heading':label,'body':prod[3]} if label!=prod[3] else None}
     if len(part)!=3 or tm is None:f['requires_local_parsing_review']=True
     facts.append(f);entries.append({'source_entry_key':f['entry_key'],'unit_kind':'reported_transformation_variant','category':'scope_'+f['section'],'compound_labels':[f['substrate_label'],label],'scope_status':'inside','scope_reason':'Source describes an actual substrate-to-product haloarylation, addition or aromatic C-H halogenation; experimental paragraph and graph are separately bound.','source_refs':[{'file':w['source'],'sha256':w['source_sha256'],'page':w['page'],'locator':w['native_evidence']['locator'],'quote':w['text']} for w in [wins[x] for x in spans]]})
    # Retain all reported assay tables and scientific controls as source units; no fabricated independent-run count.
    for page in docs['si']['pages'][:71]:
     for m in re.finditer(r'Supplementary Table\s+(\d+)\.([^\n]*)',page['text']):
      entries.append({'source_entry_key':'si:table:'+m[1],'unit_kind':'table_container','category':'optimization_or_control_container','compound_labels':[],'scope_status':'inside','scope_reason':'Table container, not one experiment; row extraction pending source image inventory.','source_refs':[{'file':str(O/'sources/supporting_information.pdf'),'sha256':hashlib.sha256((O/'sources/supporting_information.pdf').read_bytes()).hexdigest(),'page':page['page'],'locator':m[0],'quote':m[0]}]})
    (O/'scope_facts.json').write_text(json.dumps(facts,ensure_ascii=False,indent=2));(O/'source_snapshot.json').write_text(json.dumps({'entries':entries},ensure_ascii=False,indent=2));(O/'scope_source_windows.json').write_text(json.dumps(wins,ensure_ascii=False,indent=2));(O/'local_parse_failures.json').write_text(json.dumps(fails,ensure_ascii=False,indent=2))
    return {'scope_entries':len(facts),'prose_failures':len(fails),'database_read_for_source_extraction':False}


def experiment_signature(f, *, result=False):
    """Exact reported identity/scale/conditions; no structure-only merging."""
    import copy
    p=[{k:v for k,v in x.items() if k in ('name','moles_mmol','loading_mol_percent')} for x in f['participants']]
    value=[f['substrate_label'],f['product_label'],p,f.get('solvent'),f.get('temperature_C'),f.get('duration'),f.get('measurement_basis','isolated'),f.get('atmosphere')]
    if result:value.extend([f.get('isolated_yield_percent'),(f.get('yield_as_reported') or '').lower().replace('%','').strip() if f.get('isolated_yield_percent') is None else None])
    # Ignore loading if the same source gives an explicit molar amount.
    for x in p:
        if x.get('moles_mmol') is not None:x.pop('loading_mol_percent',None)
    return json.dumps(value,sort_keys=True,ensure_ascii=False)


def expand_reported_experiments(cfg,facts):
    """Bounded paper adapter for source table rows and their repeated positions.

    This is not a general table recognizer. Source images/model packets remain
    immutable. Identity-ambiguous tables are inventoried, not forced into rows.
    """
    from copy import deepcopy
    O=Path(cfg['output']);facts=deepcopy(facts);by={f['entry_key']:f for f in facts};occurrences=[];pending=[]
    tables={t['table_id']:t for n in cfg['table_inventory_nodes'] for t in json.loads((O/(n+'.json')).read_text())['tables']}
    if cfg.get('remaining_control_node'):
        packet=json.loads((O/(cfg['remaining_control_node']+'.json')).read_text());pending.extend(packet['pending_experiments'])
    pending.extend(deepcopy(cfg.get('pending_source_annotations',[])))
    for item in pending:
        if item['source_entry_key'] in cfg.get('pending_source_evidence_notes',{}):item['additional_source_conflict']=cfg['pending_source_evidence_notes'][item['source_entry_key']]
    for f in facts:
        if f.get('isolated_yield_percent') is None and re.fullmatch(r'[0-9.]+\s*%',f.get('yield_as_reported','')):
            f['isolated_yield_percent']=float(f['yield_as_reported'].rstrip('%').strip());f['numeric_capture_basis']='Local literal percentage capture; measurement_basis retained independently.'
    # Source scheme for Fig3 is explicitly open air. SI Table1 is the same
    # 30-row report in the same order; whole protocol prose says2mL whereas
    # both table-specific captions say1mL. Preserve both, use the row caption.
    for f in facts:
        if f['entry_key'].startswith('main:fig3:'):
            f['atmosphere']='air'
            f.setdefault('source_notes',[]).append('SI S5 generic assay prose says MeCN2.0mL; Fig3 and SI Table1 own footnote say1.0mL. Row-specific caption selected, generic prose discrepancy retained.')
            f.setdefault('source_report_conflicts',{})['generic_assay_solvent_volume']=[{'value':2.0,'unit':'mL','evidence_ids':['table_si5']},{'value':1.0,'unit':'mL','evidence_ids':['graph_S1','table_si6']}]
    for tid,t in tables.items():
        for row in t['rows']:
            key=tid+':'+row['row'];ids=list(dict.fromkeys(t['source_window_ids']+row['source_window_ids']))
            if t['identity_issues']:
                pending.append({'source_entry_key':key,'unit_kind':'reported_experiment_variant','match_category':'pending_source_identity','reason':t['identity_issues'],'source_window_ids':ids,'source_row':row,'base_conditions':t['base_conditions']});continue
            base=t['base_conditions'];label=re.search(r'\d+',str(base['product_label']))[0];sub=re.search(r'S\d+',base['substrate_label'])[0];cat=row['catalyst_name']
            reagent=base['reagent_name']
            # SI Table1 includes three explicit X blocks, not all DCDMH.
            if tid=='SI:1':
                index=int(row['row']);label='1' if index<=24 else '2' if index<=28 else '3';reagent={'1':'DCDMH','2':'DBDMH','3':'DIDMH'}[label]
            parts=[{'name':sub,'mass_mg':None,'moles_mmol':base['substrate_mmol']},{'name':reagent,'mass_mg':None,'moles_mmol':base['reagent_mmol']}]
            if cat:
                loading=row.get('catalyst_loading_mol_percent');moles=base['catalyst_mmol'] if loading is None else None
                part={'name':cat,'mass_mg':None,'moles_mmol':moles}
                if loading is not None:part['loading_mol_percent']=loading
                parts.append(part)
            def local(k):return row.get(k) if row.get(k) is not None else base.get(k)
            f={'entry_key':key,'section':'B' if int(label)<=29 else 'C' if int(label)<=47 else 'D','product_label':label,'product_name_literal':'source product '+label,'substrate_label':sub,'participants':parts,'solvent':{'name':local('solvent_name'),'volume_mL':base['solvent_volume_mL']},'temperature_C':local('temperature_C'),'duration':{'value':local('duration_h'),'unit':'h'},'isolated_yield_percent':row['yield_percent'],'yield_as_reported':row['yield_as_reported'],'measurement_basis':base['measurement_basis'],'workup_mode':'assay','category':'optimization_or_control','source_window_ids':ids,'atmosphere':local('atmosphere'),'analysis':base['measurement_basis']+' yield; internal standard: '+str(base.get('internal_standard'))+'. '+row['notes'],'source_table':{'table_id':tid,'row':row,'base_conditions':base}}
            if not f['solvent']['name'] or f['temperature_C'] is None or f['duration']['value'] is None:
                pending.append({'source_entry_key':key,'unit_kind':'reported_experiment_variant','match_category':'insufficient_own_conditions','source_window_ids':ids,'source_row':row,'base_conditions':base});continue
            if tid=='SI:1':
                target=by['main:fig3:'+row['row']]
                if experiment_signature(f,result=True)!=experiment_signature(target,result=True):
                    pending.append({'source_entry_key':key,'unit_kind':'repeated_occurrence','match_category':'pending_cross_report_reconciliation','source_window_ids':ids,'source_row':row,'candidate_entry_key':target['entry_key']});continue
            else:
                # A table row repeating the exact main assay (including scale,
                # reagent, catalyst, conditions, method and result) is a source
                # alias. Different scale or catalyst remains a separate record.
                identical=[x for x in facts if x['entry_key'].startswith('main:fig3:') and experiment_signature(x,result=True)==experiment_signature(f,result=True)]
                target=identical[0] if len(identical)==1 else None
            if target is not None:
                target['source_window_ids']=list(dict.fromkeys(target['source_window_ids']+ids));target.setdefault('repeated_source_positions',[]).append({'entry_key':key,'source_window_ids':ids,'literal_source_row':row})
                occurrences.append({'source_entry_key':key,'match_category':'repeated_source_position','candidate_entry_key':target['entry_key'],'source_window_ids':ids,'reason':'Same reported assay including scale, reagents, conditions, measurement basis and result. No assertion of independent physical run.'})
            else:facts.append(f);by[key]=f
    scopes=[f for f in facts if f['entry_key'].startswith('scope:')]
    fig={x['product_label']:x for x in json.loads((O/'scope_D_graphs.json').read_text())['reported_values']}
    prior=[]
    for f in scopes:
        # Comparative absence-of-catalyst values are actual separately labelled
        # conditions, never another outcome of the catalytic preparative run.
        comp=f.get('comparisons_as_reported',{});raw=comp.get('without_catalyst')
        if raw is not None:
            x=deepcopy(f);x['entry_key']='control:no_catalyst:'+f['product_label'];x['participants']=x['participants'][:2];x['product_mass_mg']=None;x['category']='without_catalyst_control';x['workup_mode']='assay';x['atmosphere']='air';x['source_window_ids']=list(dict.fromkeys(x['source_window_ids']+['graph_D']));x['measurement_basis']='isolated';x['analysis']='Explicit without-catalyst comparative result, isolated basis from Fig6 caption; no unreported workup or product mass inherited.';x['yield_as_reported']=raw;x['isolated_yield_percent']=None if raw.lower()=='trace' else float(raw.rstrip('%').strip());x['comparisons_as_reported']={}
            other=fig.get(f['product_label'],{}).get('without_catalyst_as_reported')
            if other and other.lower().replace(' ','')!=raw.lower().replace(' ',''):
                x['source_report_conflicts']={'without_catalyst_yield':[{'value':raw,'evidence_ids':f['source_window_ids']},{'value':other,'evidence_ids':['graph_D']}]};x['isolated_yield_percent']=None;x['yield_as_reported']='SI '+raw+'; main '+other;x['result_binding_status']='unresolved_source_conflict'
                # Both81% and trace explicitly report target detection; only
                # the amount conflicts. Unknown yield is not nondetection.
                x['target_detected_as_reported']=(raw.lower()=='trace' or raw.rstrip('%').strip().replace('.','',1).isdigit() and float(raw.rstrip('%'))>0) and (other.lower()=='trace' or other.rstrip('%').strip().replace('.','',1).isdigit() and float(other.rstrip('%'))>0)
            facts.append(x)
        if 'DMSO' in comp:
            cited=fig.get(f['product_label'],{}).get('DMSO_as_reported_or_null') is not None
            prior.append({'source_entry_key':'comparison:DMSO:'+f['product_label'],'unit_kind':'comparative_report_pending_attribution','product_label':f['product_label'],'yield_as_reported':comp['DMSO'],'source_window_ids':list(dict.fromkeys(f['source_window_ids']+['graph_D'])),'match_category':'explicit_prior_work_comparator_run_attribution_pending' if cited else 'source_comparator_run_attribution_pending','reason':'Fig6 red comparator explicitly cites reference76; independent rerun not established.' if cited else 'SI gives a DMSO comparison; individual dose/result/run provenance cannot simply be inherited from the separate TEMPO preparation. Current-paper versus prior-work execution remains pending.','prior_doi':'10.1038/s41929-019-0398-0' if cited else None,'prior_report_overlap_manifest':str(O/'prior_diclofenac_comparison.json') if f['product_label']=='60' else None})
    # Explicit, declared source-context discrepancies are not corrected answers.
    for key,reports in cfg.get('source_context_discrepancies',{}).items():
        x=next(f for f in facts if f['entry_key']==key);x.setdefault('source_report_conflicts',{}).update(deepcopy(reports))
        for reports2 in reports.values():
            for report in reports2:x['source_window_ids']=list(dict.fromkeys(x['source_window_ids']+report.get('evidence_ids',[])))
    (O/'repeated_source_positions.jsonl').write_text(''.join(json.dumps(x,ensure_ascii=False)+'\n' for x in occurrences))
    (O/'pending_source_experiments.jsonl').write_text(''.join(json.dumps(x,ensure_ascii=False)+'\n' for x in pending))
    (O/'prior_comparative_reports.jsonl').write_text(''.join(json.dumps(x,ensure_ascii=False)+'\n' for x in prior))
    return facts
