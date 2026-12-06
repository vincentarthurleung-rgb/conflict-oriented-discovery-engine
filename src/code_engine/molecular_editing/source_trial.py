"""Source-first trials: bounded multimodal packets, auditable corrections, staged revisions.

Source annotations and correction patches are data, never silent model authority.
No operation in this module updates canonical reactions or review states.
"""
from __future__ import annotations
import copy
import csv
import hashlib
import json
from pathlib import Path
import sqlite3
from collections import Counter

from code_engine.corpus.io import atomic_write_json, atomic_write_jsonl
from .literature import literature_inventory, reconcile_inventory
from .model import ModelRunner, load_env
from .upstream import ChemIR, readonly


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def read(path):
    return json.loads(Path(path).read_text())


def index(cfg):
    out = Path(cfg['output']); out.mkdir(parents=True, exist_ok=True)
    inventory = literature_inventory(cfg['paper_pdf'], cfg['si_pdf'], cfg['parse_cache'], read(cfg['annotations']))
    # Freeze independent source inventory before even opening the database.
    atomic_write_json(out/'independent_source_index.json', inventory)
    atomic_write_jsonl(out/'independent_source_entries.jsonl', inventory['entries'])
    with readonly(cfg['database']) as con:
        rows = [dict(r) for r in con.execute('SELECT * FROM reactions WHERE deleted=0 AND paper_key=?', (cfg['paper_key'],))]
    coverage = reconcile_inventory(inventory, rows, read(cfg['bindings']))
    atomic_write_jsonl(out/'entry_coverage.jsonl', coverage)
    names = ['existing_record_complete_within_bounded_source_check', 'existing_record_experimental_fields_missing',
             'literature_entry_not_in_database', 'uncertain_if_already_recorded']
    counts = Counter(x['coverage_status'] for x in coverage)
    summary = {'source_entries':len(coverage), 'existing_database_records':len(rows),
               'classification':{n:counts[n] for n in names}, 'inventory_independent_of_database':True,
               'inventory_sha256':inventory['entries_sha256']}
    atomic_write_json(out/'coverage_summary.json', summary)
    with (out/'entry_coverage.csv').open('w',encoding='utf-8-sig',newline='') as f:
        writer=csv.writer(f);writer.writerow(['source_entry_key','labels','coverage_status','existing_reaction_ids','field_gaps','source_locations'])
        for e in coverage:
            writer.writerow([e['source_entry_key'],','.join(e['compound_labels']),e['coverage_status'],','.join(e['existing_reaction_ids']),json.dumps(e['field_gaps'],ensure_ascii=False),'; '.join(f"{r['file']} p.{r['page']} {r['locator']}" for r in e['source_refs'])])
    return summary


def validate_sources(cfg, packets):
    for key in ('paper_pdf','si_pdf'):
        if sha(cfg[key]) != cfg['source_hashes'][key]:
            raise ValueError('source file changed: regenerate affected packets and annotations')
    if packets['no_database_records_supplied_to_model'] is not True:
        raise ValueError('source-only packet contract absent')
    for group in packets['groups']:
        for ev in group['task']['evidence_registry']:
            if Path(ev['source']).resolve() not in {Path(cfg[k]).resolve() for k in ('paper_pdf','si_pdf')}:
                raise ValueError('unexpected evidence source')
    fingerprints=ChemIR(cfg['upstream']).fingerprint
    for g in packets['groups']:
        if g['task']['upstream_fingerprints'] != fingerprints:
            raise ValueError('upstream schema/validator changed: rebuild packets')
    # Bind prompt, images and source packets independently of their mutable paths.
    if sha(cfg['model_tasks']) != cfg['model_tasks_sha256']:
        raise ValueError('model packet manifest drift')
    for path,digest in cfg['image_hashes'].items():
        if sha(path) != digest: raise ValueError('source image drift')


def extract(cfg, *, dry_run=False):
    packets=read(cfg['model_tasks']);validate_sources(cfg,packets)
    if dry_run:
        return {'groups':[{ 'name':p['name'],'cases':p['task']['cases'],'image_count':len(p['images'])} for p in packets['groups']],
                'budgets':cfg['model'], 'will_not_dispatch':True}
    load_env(cfg['env_file'])
    runner=ModelRunner(Path(cfg['model_cache']),cfg['model'])
    for group in packets['groups']:
        try:
            packet=runner.extract_packet(group['task'],ChemIR(cfg['upstream']).schema,
                      system=packets['system_prompt'],images=group['images'])
            atomic_write_json(Path(cfg['output'])/f"provider_{group['name']}.json",packet)
        finally:
            atomic_write_json(Path(cfg['output'])/'model_usage.json',runner.stats())
    return runner.stats()


def apply_patches(records, patches):
    """Compare-and-swap every edit. Retain raw payload and every before/after value."""
    result=copy.deepcopy(records); by_id={r['reaction_id']:r for r in result}
    for p in patches:
        if not p.get('reason') or not p.get('source_refs'): raise ValueError('unattributed correction')
        obj=by_id[p['reaction_id']];parts=p['pointer'].strip('/').split('/')
        for part in parts[:-1]: obj=obj[int(part)] if isinstance(obj,list) else obj[part]
        key=int(parts[-1]) if isinstance(obj,list) else parts[-1]
        if obj[key] != p['before']: raise ValueError(f"correction base drift {p['reaction_id']} {p['pointer']}")
        obj[key]=copy.deepcopy(p['after'])
    return result


def export(cfg):
    out=Path(cfg['output']);packets=read(cfg['model_tasks']);validate_sources(cfg,packets)
    raw=[r for p in packets['groups'] for r in read(out/f"provider_{p['name']}.json")['records']]
    if len({r['reaction_id'] for r in raw})!=len(raw): raise ValueError('duplicate extraction id')
    corrections=read(cfg['corrections'])
    if sha(cfg['corrections']) != cfg['corrections_sha256']: raise ValueError('correction manifest drift')
    records=apply_patches(raw,corrections)
    upstream=ChemIR(cfg['upstream']); checks=[]; pending=[]; complete=[]; variants=[]
    from rdkit import Chem
    from rdkit.Chem import rdMolDescriptors
    for r in records:
        if r['curation_status']!='draft' or any(r['extensions']['extraction']['task_masks'].values()): raise ValueError('unsafe candidate authority')
        if any(e['verification']!='unverified' for e in r['evidence']):raise ValueError('unexpected human approval')
        if r['mapping']['status']!='unavailable' or r['net_edits']:raise ValueError('unexpected inferred mapping promotion')
        errors=upstream.validate(r)
        if errors: raise ValueError(f"{r['reaction_id']}: {errors}")
        ids={e['evidence_id'] for e in r['evidence']}
        def claims(obj):
            if isinstance(obj,dict):
                if 'evidence_ids' in obj and not set(obj['evidence_ids'])<=ids: raise ValueError('dangling evidence reference')
                for value in obj.values(): claims(value)
            elif isinstance(obj,list):
                for value in obj: claims(value)
        claims(r)
        for species in r['species']:
            if species.get('smiles'):
                if species['claim']['kind']!='project_inferred':raise ValueError('unreviewed structure presented as observation')
                mol=Chem.MolFromSmiles(species['smiles'])
                if mol is None:raise ValueError('unparseable candidate graph')
                checks.append({'reaction_id':r['reaction_id'],'species_id':species['species_id'],
                               'rdkit_parse':True,'candidate_formula':rdMolDescriptors.CalcMolFormula(mol),
                               'human_chemical_confirmation':False,'image_checks':r['extensions']['source_trial']['structure_source_images']})
        pending.append({'reaction_id':r['reaction_id'],'entry_key':r['extensions']['source_extraction']['entry_key'],
                        'issues':r['extensions']['source_trial']['unresolved_fields'],
                        'conflicts':r['extensions']['source_trial']['conflicts'],
                        'review_status':'pending_human_review'})
        (variants if r['extensions']['source_trial']['experimental_binding']=='unresolved_shared_variant' else complete).append(r)
    atomic_write_jsonl(out/'chemir_extracted_candidates.jsonl',complete)
    atomic_write_jsonl(out/'ambiguous_variant_candidates.jsonl',variants)
    atomic_write_jsonl(out/'all_candidates.jsonl',records)
    atomic_write_jsonl(out/'corrections_audit.jsonl',corrections)
    atomic_write_jsonl(out/'structure_checks.jsonl',checks)
    atomic_write_jsonl(out/'review_queue.jsonl',pending)
    conflicts=[{'reaction_id':p['reaction_id'],'conflict':c} for p in pending for c in p['conflicts']]
    atomic_write_jsonl(out/'conflicts.jsonl',conflicts)
    # Compare against old rows only AFTER source-native extraction/export.
    bindings=read(cfg['bindings']);comparisons=[]
    with readonly(cfg['database']) as con:
        for r in records:
            key=r['extensions']['source_extraction']['entry_key'];old_ids=bindings[key]
            for rid in old_ids:
                row=con.execute('SELECT record_json,record_hash FROM reactions WHERE reaction_id=? AND paper_key=? AND deleted=0',(rid,cfg['paper_key'])).fetchone()
                old=json.loads(row['record_json']); comparisons.append({'candidate_id':r['reaction_id'],'existing_id':rid,
                    'base_hash':row['record_hash'],'old_curation_status':old['curation_status'],
                    'old_inputs':old['inputs'],'candidate_inputs':r['inputs'],'old_operations':old['operations'],
                    'candidate_operations':r['operations'],'old_outcome':old['outcome'],'candidate_outcome':r['outcome']})
    atomic_write_jsonl(out/'experimental_field_comparison.jsonl',comparisons)
    coverage_path=out/'entry_coverage.jsonl'
    coverage={e['source_entry_key']:e for e in map(json.loads,coverage_path.read_text().splitlines())} if coverage_path.exists() else {}
    enriched=[r['reaction_id'] for r in complete if coverage.get(r['extensions']['source_extraction']['entry_key'],{}).get('coverage_status')=='existing_record_experimental_fields_missing']
    summary={'source_native_complete_candidate_records':len(complete),'ambiguous_variant_candidates':len(variants),
             'confirmed_new_reactions':0,'existing_record_full_candidate_reextractions':len(complete),
             'existing_records_with_experimental_field_additions':len(enriched),
             'experimental_field_addition_candidate_ids':enriched,
             'ambiguous_existing_combined_records_proposed_for_split':len({c['existing_id'] for c in comparisons if c['candidate_id'] in {r['reaction_id'] for r in variants}}),
             'provenance_only_repairs_this_trial':0,'records_pending_structure_confirmation':len(pending),
             'records_with_source_context_conflicts':len({c['reaction_id'] for c in conflicts}),
             'unresolved_source_context_conflicts':len(conflicts),'final_export_failures':0,
             'original_chemir_validation_passed':len(records),'human_reviewed_new_records':0,
             'fully_chemically_confirmed_records':0,'note':'Complete means source-native experimental candidate fields; all structures still need human confirmation. Existing full re-extractions overlap complete candidates and are not new experiments.'}
    atomic_write_json(out/'extraction_summary.json',summary)
    return summary


def canonical_snapshot(con):
    # Whole canonical rows, versions and method tables: detect any mutation.
    tables=['reactions','reaction_versions','method_registry_versions','method_registry_sources','reaction_method_links','editing_methods','method_protocols']
    result={}
    for table in tables:
        if con.execute('SELECT 1 FROM sqlite_master WHERE type=? AND name=?',('table',table)).fetchone():
            values=[tuple(r) for r in con.execute(f'SELECT * FROM "{table}" ORDER BY rowid')]
            result[table]={'count':len(values),'sha256':hashlib.sha256(json.dumps(values,ensure_ascii=False,default=str).encode()).hexdigest()}
    return result


def integrate(cfg):
    """Append exact native ChemIR revisions in a separate copy, leaving canonical states intact."""
    export(cfg)
    out=Path(cfg['output'])
    candidates=[json.loads(l) for l in (out/'all_candidates.jsonl').read_text().splitlines() if l]
    return stage_candidates(cfg,candidates)


def stage_candidates(cfg,candidates):
    """Shared append-only import boundary for validated native ChemIR records."""
    out=Path(cfg['output']);target=Path(cfg['output_database']).resolve();source=Path(cfg['database']).resolve()
    if target==source:raise ValueError('must use independent database copy')
    upstream=ChemIR(cfg['upstream']);bindings=read(cfg['bindings'])
    for record in candidates:
        if upstream.validate(record):raise ValueError('invalid ChemIR candidate')
        if record['curation_status']!='draft' or any(record['extensions']['extraction']['task_masks'].values()):raise ValueError('candidate authority required')
    with readonly(source) as original:
        before=canonical_snapshot(original)
        if not target.exists():
            temp=target.with_suffix('.building.sqlite3')
            if temp.exists():raise ValueError('incomplete copy exists; inspect before retry')
            with sqlite3.connect(temp) as dst:original.backup(dst,pages=4096)
            temp.replace(target)
    with upstream.manage.operation_lock(target), sqlite3.connect(target) as con:
        if canonical_snapshot(con)!=before:raise ValueError('target canonical data drift; no overwrite')
        con.execute('''CREATE TABLE IF NOT EXISTS code_extraction_candidate_revisions (
          candidate_hash TEXT PRIMARY KEY, candidate_id TEXT NOT NULL, paper_key TEXT NOT NULL,
          base_reaction_id TEXT NOT NULL, base_record_hash TEXT NOT NULL, record_json TEXT NOT NULL,
          source_manifest_json TEXT NOT NULL, authority TEXT NOT NULL CHECK(authority='draft_pending_review'),
          created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)''')
        con.execute('''CREATE TRIGGER IF NOT EXISTS code_candidates_no_update BEFORE UPDATE ON code_extraction_candidate_revisions BEGIN SELECT RAISE(ABORT,'append-only candidate history'); END''')
        con.execute('''CREATE TRIGGER IF NOT EXISTS code_candidates_no_delete BEFORE DELETE ON code_extraction_candidate_revisions BEGIN SELECT RAISE(ABORT,'append-only candidate history'); END''')
        con.execute('''CREATE VIEW IF NOT EXISTS code_extraction_latest_candidates AS SELECT r.* FROM code_extraction_candidate_revisions r WHERE r.rowid=(SELECT max(s.rowid) FROM code_extraction_candidate_revisions s WHERE s.paper_key=r.paper_key AND s.candidate_id=r.candidate_id)''')
        inserted=0
        for r in candidates:
            key=r['extensions']['source_extraction']['entry_key'];base_ids=bindings[key]
            if len(base_ids)!=1:raise ValueError('ambiguous base id')
            base=con.execute('SELECT record_hash FROM reactions WHERE reaction_id=? AND paper_key=? AND deleted=0',(base_ids[0],cfg['paper_key'])).fetchone()
            if base is None:raise ValueError('base disappeared')
            payload=upstream.manage.canonical(r);h=upstream.manage.record_hash(r)
            manifest=json.dumps({'source_hashes':cfg['source_hashes'],'model_tasks_sha256':cfg['model_tasks_sha256'],
                'corrections_sha256':cfg['corrections_sha256'],'upstream':upstream.fingerprint},sort_keys=True)
            existing=con.execute('SELECT record_json,base_record_hash FROM code_extraction_candidate_revisions WHERE candidate_hash=?',(h,)).fetchone()
            if existing and (existing[0]!=payload or existing[1]!=base[0]):raise ValueError('candidate/base drift')
            inserted+=con.execute('INSERT OR IGNORE INTO code_extraction_candidate_revisions(candidate_hash,candidate_id,paper_key,base_reaction_id,base_record_hash,record_json,source_manifest_json,authority) VALUES(?,?,?,?,?,?,?,?)',
                (h,r['reaction_id'],cfg['paper_key'],base_ids[0],base[0],payload,manifest,'draft_pending_review')).rowcount
        after=canonical_snapshot(con)
        if before!=after:raise ValueError('canonical data modified')
        count=con.execute('SELECT count(*) FROM code_extraction_candidate_revisions').fetchone()[0]
        latest_count=con.execute('SELECT count(*) FROM code_extraction_latest_candidates').fetchone()[0]
    result={'source_database':str(source),'output_database':str(target),'inserted_candidate_revisions_this_run':inserted,
            'candidate_revisions_total':count,'canonical_tables_unchanged':before==after,'canonical_snapshot':before,
            'latest_candidate_records':latest_count,
            'canonical_records_replaced':0,'human_review_states_changed':0,'registry_automatically_reconfirmed':False}
    atomic_write_json(out/'integration_report.json',result)
    return result


def run(cfg,command):
    if command=='source-dry-run':return {'coverage':index(cfg),'extraction_plan':extract(cfg,dry_run=True)}
    if command=='source-index':return index(cfg)
    if command=='source-extract':return extract(cfg)
    if command=='source-export':return export(cfg)
    if command=='source-integrate':return integrate(cfg)
    if command=='source-run':
        return {'coverage':index(cfg),'model':extract(cfg),'export':export(cfg),'integration':integrate(cfg)}
    raise ValueError(command)
