"""One-way, read-only System A snapshots. Never reads B annotations or issuer keys."""
import json
from pathlib import Path
from code_engine.research.storage import file_hash,digest


def _public_hash(pin):
    path=Path(pin['path']).resolve()
    if path.name=='.issuer_key':raise ValueError('private_issuer_material_is_not_display_input')
    if file_hash(path)!=pin['sha256']:raise ValueError('public_snapshot_pin_changed')
    return pin['sha256']


def _verify_runtime(snapshot,case):
    from code_engine.research.machine_authority import runtime_inputs,runtime_fingerprint
    if snapshot['namespace']=='system_a_machine_review':
        if snapshot.get('runtime_sha256')!=runtime_fingerprint():
            raise ValueError('system_a_runtime_or_entity_mapping_changed')
        return
    from code_engine.research.machine_policy import POLICY_V2
    if (snapshot.get('schema_version')!='system_a_layered_results_snapshot_v2' or
            snapshot.get('policy_sha256')!=digest(POLICY_V2)):
        raise ValueError('layered_snapshot_policy_or_schema_invalid')
    metadata=snapshot['public_verification']
    if (set(metadata)!={'schema_version','runtime_inputs','identity_resources','scientific_policy_binding','policy_id'}
            or metadata.get('schema_version')!='system_a_public_snapshot_verification_v1' or metadata.get('policy_id')!=POLICY_V2['id']):
        raise ValueError('layered_snapshot_public_verification_missing')
    current=runtime_inputs()
    for field,marker in (('identity_resources','explicit_identity_resources'),
                         ('scientific_policy_binding','scientific_policy_binding')):
        pin=metadata.get(field)
        if pin is not None:
            if field=='scientific_policy_binding' and Path(pin['path']).resolve().parent!=(case/'.scientific_policy_bindings').resolve():
                raise ValueError('scientific_policy_display_binding_outside_case')
            current[marker]=_public_hash(pin)
    if metadata.get('runtime_inputs')!=current or snapshot.get('runtime_sha256')!=digest(current):
        raise ValueError('system_a_runtime_or_public_resource_changed')


def _verify_sources(sources,frontier,revisions):
    if not sources:raise ValueError('snapshot_source_bindings_missing')
    for source in sources:
        if not source.get('pins'):raise ValueError('snapshot_source_artifact_pins_missing')
        if frontier.get(source['publication_identity'])!=source['source_sha256']:
            raise ValueError('source_frontier_changed')
        if revisions.get(source['observation_id'])!={k:source[k] for k in ('formal_sha256','core_sha256','source_sha256')}:
            raise ValueError('native_revision_frontier_changed')
        for pin in source['pins']:_public_hash(pin)


def _fact_row(fact,case,snapshot_hash,frontier,revisions):
    if fact.get('schema_version')!='reviewed_experimental_fact_v1' or fact.get('admission_layer')!='reviewed_experimental_fact':
        raise ValueError('experimental_fact_snapshot_type_invalid')
    if any(fact.get(key) is not False for key in ('cross_publication_reuse_authorized','causal_eligible','conflict_eligible','publication_eligible')):
        raise ValueError('experimental_fact_claims_higher_layer_permission')
    sources=fact['source_bindings'];_verify_sources(sources,frontier,revisions)
    if len(sources)!=1:raise ValueError('experimental_fact_requires_single_source_binding')
    source=sources[0];formal=fact['ExperimentalObservationV3'];core=fact['ExperimentalCore']
    if (source['observation_id']!=formal['observation_id'] or source['formal_sha256']!=digest(formal)
            or source['core_sha256']!=digest(core)):
        raise ValueError('experimental_fact_native_payload_changed')
    return {'case_id':case.name,'observation_id':formal['observation_id'],
        'status':'REVIEWED_EXPERIMENTAL_FACT','admission_layer':'reviewed_experimental_fact',
        'fact':fact,'source_snapshot_sha256':snapshot_hash,'causal_eligible':False,
        'conflict_eligible':False,'human_gold':False,
        'display_verification':'public_hashes_only_not_scientific_authority'}


def read_results(research_root):
    rows=[];facts=[];invalid=[]
    for path in sorted(Path(research_root).glob('*/machine_results/atlas_snapshot.json')):
        try:
            snapshot=json.loads(path.read_text())
            if snapshot.get('namespace') not in ('system_a_machine_review','system_a_machine_review_v2'):continue
            case=path.parents[1];_verify_runtime(snapshot,case)
            authority=path.parents[1]/'.machine_authority'
            frontier=json.loads((authority/'source_frontier.json').read_text())
            revisions=json.loads((authority/'revision_frontier.json').read_text())
            snapshot_hash=file_hash(path)
            for decision in snapshot['formal_conflicts']:
                try:
                    _verify_sources(decision['source_bindings'],frontier,revisions)
                    rows.append({'case_id':path.parents[1].name,'pair_id':decision['pair_id'],
                        'status':decision['status'],'caveats':decision.get('caveats',[]),
                        'decision':decision,'source_snapshot_sha256':snapshot_hash,'human_gold':False,
                        'display_verification':'public_hashes_only_not_scientific_authority'})
                except (OSError,ValueError,KeyError,TypeError) as error:
                    invalid.append({'case_id':case.name,'kind':'formal_conflict','reason':str(error)})
            if snapshot['namespace']=='system_a_machine_review_v2':
                for fact in snapshot.get('experimental_facts',[]):
                    try:facts.append(_fact_row(fact,case,snapshot_hash,frontier,revisions))
                    except (OSError,ValueError,KeyError,TypeError) as error:
                        invalid.append({'case_id':case.name,'kind':'experimental_fact','reason':str(error)})
        except (OSError,ValueError,KeyError,TypeError) as error:
            invalid.append({'case_id':path.parents[1].name,'reason':str(error)})
    return {'items':rows,'experimental_facts':facts,'unavailable_snapshots':invalid,'system_b_decision_inputs':False,
            'layer_counts':{'reviewed_experimental_facts':len(facts),'formal_conflicts':len(rows)},
            'basis':'Read-only System A machine-reviewed result snapshots',
            'display_verification':'public_hashes_only_not_scientific_authority','human_gold':False}
