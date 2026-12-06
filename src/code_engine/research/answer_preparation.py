"""Unpaid preparation from one sealed run. Never resumes or alters its queue."""
from pathlib import Path
from types import SimpleNamespace
import json
import sqlite3

from .storage import atomic, file_hash, digest


def prepare(case, run, output, *, identity_resources=None):
    case, run, output = (Path(p).resolve() for p in (case, run, output))
    if output.is_relative_to(case):
        raise ValueError('preparation_output_must_be_outside_historical_case')
    from .runner import ResearchRunner
    runner = ResearchRunner(case.parent, case.name)
    request = runner.request(run); report = runner.report(run)
    seal = run/'sealed.json'
    if not seal.is_file():raise ValueError('preparation_requires_sealed_run')
    manifest = report.get('exhaustive') or {}
    work = Path(manifest.get('work_directory') or (report.get('partial_progress') or {})['work_directory']).resolve()
    if not work.is_relative_to(case/'exhaustive'):raise ValueError('preparation_work_outside_case')
    from .status_projection import _budget
    budget = _budget(case, request)
    if budget['status'] != 'OBSERVED':raise ValueError('preparation_requires_verified_original_ledger')
    from .publication_identity import publication_key
    isolated = {publication_key(s) for s in budget.get('quarantined_sources',[])}
    from .answer_pilot import select_pilot
    queue = SimpleNamespace(path=work/'queue.sqlite')
    pilot = select_pilot(queue,allowed_source=lambda s:'existing_publication_quarantine' if publication_key(s['identity']) in isolated else None)
    selected = {s['identity'] for s in pilot['selection']}
    refs = {}
    for item in (report.get('partial_progress') or {}).get('artifacts',[]):
        pin = item.get('record_manifest')
        if pin:refs[(pin['path'],pin['sha256'])] = pin
    with sqlite3.connect(queue.path.as_uri()+'?mode=ro',uri=True) as db:
        db.row_factory=sqlite3.Row;db.execute('PRAGMA query_only=ON')
        queue_rows = [dict(r) for r in db.execute("SELECT * FROM work WHERE kind='paper'")]
    for row in queue_rows:
        if not row['result']:continue
        pin = json.loads(row['result']).get('package')
        if pin:
            if file_hash(pin['path']) != pin['sha256']:raise ValueError('preparation_package_hash_drift')
            package = json.loads(Path(pin['path']).read_text())
            ref = package['run_manifest'].get('retained_record_manifest')
            if ref:refs[(ref['path'],ref['sha256'])] = ref
    from .record_store import load_records
    from .machine_projection import project_reviewed_native
    from .scientific_identity import validate_identity_resources
    from .identity_triage import triage_tasks
    validate_identity_resources(identity_resources)
    records, tasks, seen = [], [], set()
    for pin in refs.values():
        for record in load_records(pin):
            oid = record['prepared']['ExperimentalObservationV3']['observation_id']
            signature = digest(record['prepared']['ExperimentalCore'])
            key = (oid, signature)
            if key in seen:continue
            seen.add(key);records.append(record)
            preview = project_reviewed_native(record['prepared'],policy_version='v2',identity_resources=identity_resources)
            tasks.extend(preview['identity_resolution_tasks'])
    selected_pubs = {publication_key(item['source_identity']) for item in pilot['selection']}
    selected_records = [r for r in records if publication_key(r['source']['identity']) in selected_pubs]
    from .answer_benchmark import source_check_packets, evaluate_reference
    reference = source_check_packets(selected_records)
    reference['selected_paper_inventory'] = pilot['selection']
    reference['identity'] = digest({k:v for k,v in reference.items() if k!='identity'})
    from .question_answer import answer_for_run, render_answer
    answer = answer_for_run(case,run,request,json.loads((run/'scientific_package.json').read_text()) if (run/'scientific_package.json').is_file() else {})
    output.mkdir(parents=True,exist_ok=True)
    for name,value in (('pilot_selection.json',pilot),('identity_source_triage.json',triage_tasks(tasks)),
                       ('development_reference.json',reference),('development_check.json',evaluate_reference(reference,answer,extracted_records=selected_records)),
                       ('question_evidence_answer.json',answer)):
        path=output/name
        if path.exists() and json.loads(path.read_text())!=value:
            raise ValueError('immutable_preparation_output_changed_use_new_directory:'+name)
        if not path.exists():atomic(path,value)
    (output/'question_evidence_answer.md').write_text(render_answer(answer),encoding='utf-8')
    summary = {'schema_version':'question_answer_preparation_v1','sealed_run':str(run),'sealed_run_sha256':file_hash(seal),
        'selected_pilot_papers':len(selected),'selected_papers_with_retained_records':len({publication_key(r['source']['identity']) for r in selected_records}),
        'retained_records_previewed':len(records),'triage_tasks':len(tasks),'identity_resource_pin':identity_resources,
        'blocking_unknown_nusd':budget['blocking_unknown_nusd'],'isolated_unknown_nusd':budget['isolated_unknown_nusd'],
        'real_pilot_executed':False,'real_answer_accepted':False,'new_model_sends':0,'new_model_cost_usd':'0',
        'source_check_reference_status':'NOT_ADJUDICATED_DEVELOPMENT_ONLY',
        'historical_case_mutations':False,'source_queue_remaining_work_discarded':False}
    atomic(output/'preparation.json',summary)
    return summary
