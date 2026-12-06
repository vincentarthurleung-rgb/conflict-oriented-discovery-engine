"""Run deltas over the cumulative financial ledger; never spending authority."""
from pathlib import Path
from collections import Counter
import json

from .storage import atomic, digest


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
    path = Path(run)/'execution_ledger_start.json'
    if not path.exists():
        return {'status':'UNKNOWN_HISTORICAL_BASELINE_NOT_RECORDED','financial_authority':False}
    doc = json.loads(path.read_text())
    if doc.get('identity') != digest({k:v for k,v in doc.items() if k!='identity'}):
        raise ValueError('execution_ledger_start_hash_drift')
    return ledger_delta(doc['rows'],rows)
