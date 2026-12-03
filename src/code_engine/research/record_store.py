"""Version-bound native records for exhaustive batches; no flags grant authority."""
from pathlib import Path
import json
from .storage import atomic, file_hash, digest


def export_records(records, directory):
    rows = []
    for record in records:
        row = json.loads(json.dumps(record, default=lambda v: str(v) if isinstance(v,Path) else (_ for _ in ()).throw(TypeError(type(v).__name__))))
        pins = []
        for name in ('core','packet','prompt'):
            path = Path(row[name]).resolve(); row[name] = str(path)
            pins.append({'path':str(path),'sha256':file_hash(path)})
        source = Path(row['source']['article_path']).resolve()
        pins.append({'path':str(source),'sha256':row['source']['binding']['source_sha256']})
        row['_retained_pins'] = pins
        rows.append(row)
    path = Path(directory) / 'retained_records.json'
    atomic(path,{'schema_version':'exhaustive_native_record_store_v1','records':rows})
    return {'path':str(path.resolve()),'sha256':file_hash(path)}


def load_records(pin):
    path = Path(pin['path'])
    if file_hash(path) != pin['sha256']: raise ValueError('retained_record_manifest_hash_drift')
    doc = json.loads(path.read_text())
    if doc['schema_version'] != 'exhaustive_native_record_store_v1': raise ValueError('invalid_retained_record_contract')
    from code_engine.orchestration.pilot_assessment_generation import native_evidence
    rows = []
    for record in doc['records']:
        for ref in record['_retained_pins']:
            if file_hash(ref['path']) != ref['sha256']: raise ValueError('retained_record_artifact_hash_drift')
        for name in ('core','packet','prompt'): record[name] = Path(record[name])
        native_evidence(record)
        # Rebuild preparation from actual Core bytes, never trust serialized
        # eligibility, entity resolutions or a self-reported admission status.
        from code_engine.fulltext.experimental_projection_handoff import prepare_experimental_handoff
        record['prepared'] = prepare_experimental_handoff(json.loads(record['core'].read_text()),record['core'].parent)
        rows.append(record)
    return rows


def restore_review(record, store):
    """Reuse authenticated Core/Context reviews without changing their frontier."""
    from .machine_authority import native_binding
    from .machine_review import context_review_material
    pin = record['machine_review_authorization']
    receipt = json.loads(Path(pin['path']).read_text()); binding = receipt['binding']
    envelope = json.loads(record['core'].read_text())
    native = native_binding(envelope)
    if any(binding.get(k) != v for k,v in native.items()): raise ValueError('retained_review_native_version_mismatch')
    if not store.verify(pin,kind='core',binding=binding) or not store.current_binding(binding):
        raise ValueError('retained_core_review_not_authenticated_or_stale')
    if binding['source_sha256'] != record['source']['binding']['source_sha256']:
        raise ValueError('retained_review_source_mismatch')
    # Packet pin must be the one authenticated by the issuer.
    if not any(p['sha256']==file_hash(record['packet']) for p in binding['pins']):
        raise ValueError('retained_packet_not_authenticated')
    store.bindings[native['observation_id']] = binding
    record['prepared']['machine_review_authorization'] = pin
    from .machine_projection import project_reviewed_native
    record['prepared'] = project_reviewed_native(record['prepared'])
    from code_engine.normalization.core_eligibility import core_graph_eligibility
    gate = core_graph_eligibility(record['prepared'])
    row = {'observation_id':native['observation_id'],'human_gold':False,'core_gate':gate,
        'core_review':{'status':'APPROVED','authorization':pin},'review_items':[],'reused_authenticated_review':True}
    cpin = record.get('context_asset_pin'); auth = record.get('context_review_authorization')
    if not cpin or not auth:
        row['status']='PENDING_REVIEW'
        row['reason']='Retained Core review has no authenticated Context review'
        return row
    if file_hash(cpin['path']) != cpin['sha256']: raise ValueError('retained_context_hash_drift')
    context = json.loads(Path(cpin['path']).read_text())
    cbinding = {'native':native,'context_content_sha256':digest(context_review_material(context))}
    if not store.verify(auth,kind='context',binding=cbinding): raise ValueError('retained_context_review_not_authenticated')
    row['context_review'] = {'status':'APPROVED','authorization':auth}
    row['status'] = 'AUTHORIZED_MACHINE_CORE_AND_CONTEXT_REVIEWED' if gate.get('eligible') and gate.get('conflict_eligible') else 'BLOCKED_EXISTING_CORE_GATES'
    return row
