"""Run deltas over the cumulative financial ledger; never spending authority."""
from pathlib import Path
from collections import Counter
import json

from .storage import atomic, digest, file_hash


def ledger_delta(before, after):
    old = {row['request_id']: row for row in before}
    new = [row for row in after if row['request_id'] not in old]
    sent = [row for row in after if row['state'] != 'RESERVED' and
            (row['request_id'] not in old or old[row['request_id']]['state'] == 'RESERVED')]
    settled = [row for row in after if row['state'] == 'SETTLED' and
               (row['request_id'] not in old or old[row['request_id']]['charged'] is None)]
    sent_ids = {row['request_id'] for row in sent}
    return {'schema_version':'research_ledger_delta_v1', 'financial_authority':False,
            'new_reservations':len(new), 'new_dispatches':len(sent),
            'confirmed_new_model_responses':sum(row['request_id'] in sent_ids for row in settled),
            'prior_send_settlements':sum(row['request_id'] not in sent_ids for row in settled),
            'new_charge_nusd':sum(row['charged'] or 0 for row in after)-sum(row['charged'] or 0 for row in before),
            'dispatches_by_model_key':dict(Counter(row['model_key'] for row in sent)),
            'new_dispatch_rows':sent}


def pin_start(run, rows):
    path = Path(run)/'execution_ledger_start.json'
    if path.exists():
        doc = json.loads(path.read_text())
        if doc.get('identity') != digest({k:v for k,v in doc.items() if k!='identity'}):
            raise ValueError('execution_ledger_start_hash_drift')
        return doc['rows']
    doc = {'schema_version':'research_ledger_start_v1','rows':rows,'financial_authority':False}
    doc['identity'] = digest(doc)
    atomic(path,doc)
    return rows


def for_run(run, rows):
    run = Path(run)
    if (run/'sealed.json').exists():
        return _sealed_interval(run)
    # A live projection intentionally follows the current ledger. Execution
    # ownership is resolved by status_projection, not by this financial view.
    path = run/'execution_ledger_start.json'
    if not path.exists():
        return {'status':'UNKNOWN_HISTORICAL_BASELINE_NOT_RECORDED','financial_authority':False}
    return ledger_delta(_baseline(path), rows)


def _baseline(path):
    doc = json.loads(path.read_text())
    if doc.get('identity') != digest({k:v for k,v in doc.items() if k!='identity'}):
        raise ValueError('execution_ledger_start_hash_drift')
    return doc['rows']


def _unknown_closed(reason):
    return {'status':reason, 'financial_authority':False,
            'accounting_scope':'SEALED_RUN_INTERVAL',
            'current_cumulative_budget_included':False}


def _sealed_interval(run):
    """Use only the sealed interval; later runs cannot extend an old run.

    The current ledger is deliberately not accepted here. The status projection
    reports its current cumulative budget separately. A closed-run diagnostic is
    trusted only after verifying the seal and the sealed baseline artifact pin.
    No historical report, baseline or financial record is rewritten.
    """
    report_path, state_path = run/'report.json', run/'state.json'
    seal = json.loads((run/'sealed.json').read_text())
    if (seal.get('report_sha256') != file_hash(report_path)
            or seal.get('state_sha256') != file_hash(state_path)):
        raise ValueError('execution_accounting_seal_hash_drift')
    report = json.loads(report_path.read_text())
    path = Path(run)/'execution_ledger_start.json'
    if not path.exists():
        return _unknown_closed('UNKNOWN_HISTORICAL_BASELINE_NOT_RECORDED')
    baseline = _baseline(path)
    pins = [entry for entry in report.get('artifacts', [])
            if entry.get('path') == 'execution_ledger_start.json']
    if not pins:
        return _unknown_closed('UNKNOWN_HISTORICAL_BASELINE_NOT_SEALED')
    if len(pins) != 1 or pins[0].get('sha256') != file_hash(path):
        raise ValueError('execution_ledger_start_sealed_artifact_drift')
    accounting = report.get('execution_accounting')
    counts = ('new_reservations', 'new_dispatches', 'confirmed_new_model_responses',
              'prior_send_settlements', 'new_charge_nusd')
    if (not isinstance(accounting, dict)
            or accounting.get('schema_version') != 'research_ledger_delta_v1'
            or accounting.get('financial_authority') is not False
            or any(type(accounting.get(key)) is not int for key in counts)
            or any(accounting[key] < 0 for key in counts if key != 'new_charge_nusd')
            or not isinstance(accounting.get('dispatches_by_model_key'), dict)
            or not isinstance(accounting.get('new_dispatch_rows'), list)):
        return _unknown_closed('UNKNOWN_HISTORICAL_CLOSED_INTERVAL_NOT_RECORDED')
    dispatches = accounting['dispatches_by_model_key']
    if (any(not isinstance(key, str) or type(value) is not int or value < 0
            for key, value in dispatches.items())
            or sum(dispatches.values()) != accounting['new_dispatches']
            or len(accounting['new_dispatch_rows']) != accounting['new_dispatches']):
        return _unknown_closed('UNKNOWN_HISTORICAL_CLOSED_INTERVAL_NOT_RECORDED')
    # When the report includes its ledger endpoint, verify the interval against
    # that immutable endpoint. Never substitute today's cumulative ledger.
    costs = report.get('costs')
    endpoint = costs.get('requests') if isinstance(costs, dict) else None
    if isinstance(endpoint, list):
        expected = ledger_delta(baseline, endpoint)
        if any(accounting.get(key) != value for key, value in expected.items()):
            raise ValueError('execution_accounting_sealed_interval_mismatch')
    return {**accounting, 'accounting_scope':'SEALED_RUN_INTERVAL',
            'current_cumulative_budget_included':False,
            'interval_source':'VERIFIED_SEALED_REPORT'}
