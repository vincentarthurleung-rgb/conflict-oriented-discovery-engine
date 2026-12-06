"""Persistent first-five verification before expanding a V2 real workload."""
import json
from pathlib import Path

from .storage import atomic, digest, file_hash

VERSION = 'question_answer_first_five_v1'
PILOT_SIZE = 5


def select_pilot(queue, *, allowed_source=None, limit=PILOT_SIZE):
    """Freeze queue priority + stable identity; never select for effect direction."""
    import sqlite3
    selected, excluded = [], []
    with sqlite3.connect(queue.path) as db:
        db.row_factory = sqlite3.Row
        rows = db.execute("SELECT w.* FROM work w LEFT JOIN work_priority p ON p.kind=w.kind AND p.identity=w.identity WHERE w.kind='paper' ORDER BY coalesce(p.priority,20),w.identity").fetchall()
    for row in rows:
        source = json.loads(row['payload'])
        if digest(source) != row['identity']:
            raise ValueError('pilot_source_queue_identity_drift')
        reason = None
        if source.get('source_projection_review'):
            reason = 'source_projection_requires_review'
        elif allowed_source:
            reason = allowed_source(source)
        if reason:
            excluded.append({'identity': row['identity'], 'reason': reason})
        elif len(selected) < limit:
            selected.append({'identity': row['identity'], 'source_identity': source['identity'],
                             'source_sha256': source['binding']['source_sha256']})
    return {'schema_version': VERSION, 'selection': selected, 'excluded_from_pilot_not_from_queue': excluded,
            'selection_rule': 'original_queue_priority_then_stable_identity', 'paper_limit_for_full_task': None}


class PilotGate:
    def __init__(self, directory, queue, *, allowed_source=None):
        self.root = Path(directory); self.root.mkdir(parents=True, exist_ok=True)
        self.queue = queue; path = self.root / 'selection.json'
        if path.exists():
            self.selection = json.loads(path.read_text())
            expected = self.selection.pop('identity')
            if digest(self.selection) != expected:
                raise ValueError('pilot_selection_hash_drift')
            self.selection['identity'] = expected
            known = {r['identity']: json.loads(r['payload']) for r in queue.rows('paper')}
            for entry in self.selection['selection']:
                source = known.get(entry['identity'])
                if not source or source['binding']['source_sha256'] != entry['source_sha256']:
                    raise ValueError('pilot_selection_source_drift')
        else:
            self.selection = select_pilot(queue, allowed_source=allowed_source)
            self.selection['identity'] = digest(self.selection)
            atomic(path, self.selection)

    @property
    def identities(self):
        return [r['identity'] for r in self.selection['selection']]

    def evaluate(self, *, valid_fact_count, identities=None, require_facts=True, output_name='evaluation.json'):
        """Recompute from pinned packages; a saved PASS flag is never consumed."""
        rows = {r['identity']: r for r in self.queue.rows('paper')}
        packages, pending, technical, source_errors = [], [], [], []
        selected = self.identities if identities is None else identities
        for key in selected:
            row = rows[key]
            if row['state'] in ('PENDING', 'LEASED'):
                pending.append(key); continue
            if not row['result']:
                technical.append({'identity': key, 'reason': row.get('reason') or 'no_package'})
                continue
            result = json.loads(row['result']); pin = result.get('package')
            if not pin or file_hash(pin['path']) != pin['sha256']:
                raise ValueError('pilot_package_pin_drift')
            package = json.loads(Path(pin['path']).read_text()); manifest = package['run_manifest']
            packages.append(pin)
            if package['terminal_state'] in ('MODEL_FAILED','INTEGRITY_FAILED','BUDGET_STOP'):
                technical.append({'identity': key, 'reason': package['reason']})
            for item in manifest.get('exhaustive_scientific_inclusion', []):
                if item.get('scope_level') == 'observation' and item.get('assessment_state') == 'INVALID_ASSESSMENT':
                    technical.append({'identity': key, 'reason': 'actual_response_contract_invalid'})
            for obs in manifest.get('machine_admission_summary', {}).get('observations', []):
                reasons = [obs.get('reason',''), *obs.get('fact_gate',{}).get('reasons',[]),
                           *obs.get('fact_preflight',{}).get('blockers',[])]
                # Missing scientific links remain record-level pending work.
                # Only demonstrably wrong source/reference bindings are a
                # repeated technical failure of the extraction pipeline.
                if any(any(marker in reason for marker in ('literal_source_bound','source_mismatch','evidence_coordinate','cross_observation','component_reference_invalid')) for reason in reasons):
                    source_errors.append({'identity': key, 'observation_id': obs['observation_id'], 'reasons': reasons})
        blockers = []
        if technical: blockers.append('pilot_technical_or_response_contract_failure')
        if len(source_errors) >= 2: blockers.append('pilot_repeated_source_binding_failure')
        if not selected: blockers.append('no_processable_pilot_sources')
        if require_facts and not pending and valid_fact_count == 0: blockers.append('no_current_A_reviewed_experimental_facts')
        status = 'BLOCKED' if blockers else 'COLLECTING' if pending else 'PASSED'
        value = {'schema_version': VERSION, 'status': status, 'selection_identity': self.selection['identity'],
                 'selected': selected, 'pending': pending, 'verified_package_pins': packages,
                 'technical_failures': technical, 'source_binding_failures': source_errors,
                 'current_verified_fact_count': valid_fact_count, 'blockers': blockers,
                 'scientific_authorization': False, 'budget_or_attempts_reset': False,
                 'benchmark_marks_are_not_A_inputs': True}
        value['identity'] = digest(value)
        atomic(self.root / output_name, value)
        return value


class TwoCohortGate(PilotGate):
    """A frozen development cohort then the next five; never a full-task cap."""
    VERSION = 'question_answer_two_cohort_v1'

    def __init__(self, directory, queue, *, allowed_source=None, development_reference=None, progress_context=None):
        self.progress_context=progress_context
        root = Path(directory); root.mkdir(parents=True, exist_ok=True)
        path = root / 'selection.json'
        if not path.exists():
            value = select_pilot(queue, allowed_source=allowed_source, limit=2 * PILOT_SIZE)
            value.update(schema_version=self.VERSION, cohort_size=PILOT_SIZE,
                         selection_rule='original_queue_priority_then_stable_identity_two_cohorts',
                         cohort_authority='development_regression_then_generalization_not_independent_gold')
            if development_reference:
                from .publication_identity import publication_key
                expected=development_reference['publication_identities']
                if [publication_key(row['source_identity']) for row in value['selection'][:PILOT_SIZE]]!=expected:
                    raise ValueError('development_cohort_changed_after_autonomous_acquisition')
                value['development_reference']=development_reference
            value['identity'] = digest(value)
            atomic(path, value)
        super().__init__(directory, queue, allowed_source=allowed_source)
        if self.selection.get('schema_version') != self.VERSION:
            raise ValueError('two_cohort_selection_contract_mismatch')
        if self.selection.get('development_reference') != development_reference:
            raise ValueError('development_cohort_reference_drift')

    def _inspect_packaged_stages(self, value):
        rows = {row['identity']: row for row in self.queue.rows('paper')}
        limitations = []
        for key in value['selected']:
            row = rows[key]
            if self.progress_context is not None:
                from .machine_admission_progress import read_record_progress
                context=self.progress_context
                progress=read_record_progress(self.root.parent/'papers'/key/'science'/context['case_id']/
                    'admission_record_progress'/context['run_id'],**context)
                seen={(item['identity'],item.get('observation_id')) for item in value['technical_failures']}
                for entry in progress['records']:
                    diagnostic=entry['diagnostic'];identity=(key,entry['binding']['observation_id'])
                    if diagnostic.get('failure_class')=='TECHNICAL_VALIDATION_FAILURE' and identity not in seen:
                        value['technical_failures'].append({'identity':key,'observation_id':identity[1],
                            'stage':'machine_scientific_admission','reason':diagnostic.get('reason') or
                            'recorded_machine_response_contract_invalid','progress_phase':entry['phase']})
                        seen.add(identity)
            if not row['result'] or row['state'] in ('PENDING', 'LEASED'):
                continue
            package = _read_pinned_package(row)
            # A paper may finish its executor with a scientific pending state
            # while a record failed the actual machine response contract.
            # Inspect the retained per-record outcome before expanding the
            # cohort. Scientific unknowns and attempt-limit pending items are
            # not technical failures. Historical first-five logic is unchanged.
            for observation in package['run_manifest'].get('machine_admission_summary', {}).get('observations', []):
                if (observation.get('failure_class') == 'TECHNICAL_VALIDATION_FAILURE'
                        and not any(item['identity']==key and item.get('observation_id')==observation['observation_id']
                            for item in value['technical_failures'])):
                    value['technical_failures'].append({'identity':key,
                        'observation_id':observation['observation_id'],
                        'stage':'machine_scientific_admission',
                        'reason':observation.get('reason') or 'machine_response_contract_invalid'})
            for source, coverage in package['run_manifest'].get('fulltext_coverage', {}).items():
                for window, stages in coverage.get('window_states', {}).items():
                    for stage, outcome in stages.items():
                        status = outcome.get('status')
                        if status in ('failed', 'failed_validation'):
                            value['technical_failures'].append({'identity':key, 'window_id':window,
                                'stage':stage, 'reason':outcome.get('reason') or status})
                        elif status in ('source_replan_pending', 'source_review_required','source_constraint'):
                            limitations.append({'identity':key,'window_id':window,'stage':stage,
                                                'reason':outcome.get('reason') or status})
        if value['technical_failures'] and 'pilot_technical_or_response_contract_failure' not in value['blockers']:
            value['blockers'].append('pilot_technical_or_response_contract_failure')
        if value['blockers']:
            value['status'] = 'BLOCKED'
        return limitations

    def evaluate(self, *, valid_fact_count, question_fact_count=None):
        first = self.identities[:PILOT_SIZE]
        initial = super().evaluate(valid_fact_count=valid_fact_count, identities=first,
                                   require_facts=False, output_name='development_evaluation.json')
        limitations = self._inspect_packaged_stages(initial)
        initial['identity'] = digest({k:v for k,v in initial.items() if k!='identity'})
        atomic(self.root/'development_evaluation.json', initial)
        if initial['status'] == 'PASSED':
            value = super().evaluate(valid_fact_count=valid_fact_count,
                                     output_name='combined_evaluation.json')
            limitations = self._inspect_packaged_stages(value)
            value['identity'] = digest({k:v for k,v in value.items() if k!='identity'})
            atomic(self.root/'combined_evaluation.json', value)
            active = 'GENERALIZATION'
        else:
            value, active = initial, 'DEVELOPMENT_REGRESSION'
        if len(self.identities) != 2 * PILOT_SIZE:
            value['blockers'].append('two_cohort_requires_ten_processable_sources')
        if not value['pending'] and active == 'GENERALIZATION' and question_fact_count == 0:
            value['blockers'].append('no_current_question_supported_fact')
        if value['blockers']:
            value['status'] = 'BLOCKED'
        value.update(schema_version=self.VERSION, active_cohort=active,
                     cohort_size=PILOT_SIZE, full_selection=self.identities,
                     question_supported_fact_count=question_fact_count,
                     explicit_source_limitations=limitations)
        value['identity'] = digest({k:v for k,v in value.items() if k!='identity'})
        atomic(self.root/'evaluation.json', value)
        return value

    @property
    def active_identities(self):
        rows = {row['identity']:row for row in self.queue.rows('paper')}
        first = self.identities[:PILOT_SIZE]
        return first if any(rows[k]['state'] in ('PENDING', 'LEASED') for k in first) else self.identities[PILOT_SIZE:]


def _read_pinned_package(row):
    pin = json.loads(row['result'])['package']
    if file_hash(pin['path']) != pin['sha256']:
        raise ValueError('pilot_package_pin_drift')
    return json.loads(Path(pin['path']).read_text())


def development_reference(case, run_id):
    """Verify original pilot provenance after autonomous retrieval, read-only."""
    case=Path(case).resolve();run=case/'runs'/run_id
    if run.parent!=case/'runs' or run.resolve().parent!=case/'runs':raise ValueError('validation_reference_outside_case')
    report_path=run/'report.json';seal=json.loads((run/'sealed.json').read_text())
    if seal['report_sha256']!=file_hash(report_path) or seal['state_sha256']!=file_hash(run/'state.json'):
        raise ValueError('validation_reference_seal_drift')
    report=json.loads(report_path.read_text());work=Path(report['exhaustive']['work_directory']).resolve()
    if not work.is_relative_to(case/'exhaustive'):raise ValueError('validation_reference_work_outside_case')
    path=work/'answer_pilot/selection.json';value=json.loads(path.read_text())
    if digest({k:v for k,v in value.items() if k!='identity'})!=value['identity'] or value['identity']!=report['exhaustive']['answer_pilot']['selection_identity']:
        raise ValueError('validation_reference_selection_drift')
    from .publication_identity import publication_key
    return {'run_id':run_id,'report_sha256':file_hash(report_path),'selection_sha256':file_hash(path),
            'publication_identities':[publication_key(row['source_identity']) for row in value['selection']],
            'retrieval_seed':False,'scientific_authorization':False}
