"""B verifies public hashes for display only, without A issuer keys or authority."""
import json
from pathlib import Path
import socket

import pytest

from code_engine.research.storage import atomic,digest,file_hash
from code_engine.research.machine_publication import PublicationStore
from code_engine.system_b.explorer.machine_results import read_results
from tests.test_system_a_layered_v2 import execute


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    def deny(*a,**kw):raise AssertionError('NO_NETWORK_OR_PAID_MODELS')
    monkeypatch.setattr(socket.socket,'connect',deny)
    monkeypatch.setattr(socket,'getaddrinfo',deny)


def snapshot_fixture(tmp_path, *, binding=False):
    records,authority,transport,invoke,admission,gates,dispatch=execute(tmp_path/'evidence')
    root=tmp_path/'research';case=root/'CASE';results=case/'machine_results'
    publisher=PublicationStore(results,authority)
    publisher.publish_facts(records)
    snapshot=publisher.publish(dispatch['decisions'])
    # Read-only display fixture, not a production scientific credential. B must
    # never inspect the fixture issuer key or promote this into A's authority.
    snapshot['namespace']='system_a_machine_review_v2'
    for name in ('source_frontier.json','revision_frontier.json'):
        atomic(case/'.machine_authority'/name,json.loads((authority.root/name).read_text()))
    if binding:
        target=case/'.scientific_policy_bindings/synthetic-public-binding.json'
        atomic(target,{'schema_version':'SYNTHETIC_PUBLIC_DISPLAY_FIXTURE','case_id':case.name})
        pin={'path':str(target.resolve()),'sha256':file_hash(target)}
        snapshot['public_verification']['scientific_policy_binding']=pin
        snapshot['public_verification']['runtime_inputs']['scientific_policy_binding']=pin['sha256']
        snapshot['runtime_sha256']=digest(snapshot['public_verification']['runtime_inputs'])
    path=results/'atlas_snapshot.json';atomic(path,snapshot)
    return root,case,path,snapshot,records,authority


def pins(root):
    return {str(p.relative_to(root)):file_hash(p) for p in root.rglob('*') if p.is_file()}


@pytest.mark.parametrize('binding',[False,True])
def test_v2_public_resource_fingerprint_displays_facts_and_conflicts_separately_without_keys(tmp_path,monkeypatch,binding):
    root,case,path,snapshot,records,authority=snapshot_fixture(tmp_path,binding=binding)
    before=pins(tmp_path)
    original=Path.read_bytes
    def public_only(path):
        if path.resolve().name=='.issuer_key':raise AssertionError('B_MUST_NOT_READ_ISSUER_KEY')
        return original(path)
    monkeypatch.setattr(Path,'read_bytes',public_only)
    result=read_results(root)
    assert result['layer_counts']=={'reviewed_experimental_facts':2,'formal_conflicts':1}
    assert not result['unavailable_snapshots']
    assert all(row['status']=='REVIEWED_EXPERIMENTAL_FACT' and row['causal_eligible'] is False for row in result['experimental_facts'])
    assert len(result['items'])==1 and 'fact' not in result['items'][0]
    assert result['display_verification']=='public_hashes_only_not_scientific_authority'
    assert result['system_b_decision_inputs'] is False and result['human_gold'] is False
    monkeypatch.setattr(Path,'read_bytes',original)
    assert pins(tmp_path)==before


@pytest.mark.parametrize('fault',['resource','binding','manifest','runtime','policy','missing_metadata'])
def test_v2_public_metadata_drift_hides_snapshot_without_mutating_a(tmp_path,fault):
    root,case,path,snapshot,records,authority=snapshot_fixture(tmp_path,binding=True)
    if fault=='resource':Path(snapshot['public_verification']['identity_resources']['path']).write_text('{}')
    elif fault=='binding':Path(snapshot['public_verification']['scientific_policy_binding']['path']).write_text('{}')
    elif fault=='manifest':snapshot['public_verification']['runtime_inputs']['invented_source']='a'*64
    elif fault=='runtime':snapshot['runtime_sha256']='a'*64
    elif fault=='policy':snapshot['policy_sha256']='a'*64
    else:snapshot.pop('public_verification')
    atomic(path,snapshot);before=pins(tmp_path)
    result=read_results(root)
    assert not result['items'] and not result['experimental_facts']
    assert result['unavailable_snapshots']
    assert pins(tmp_path)==before


def test_one_stale_fact_keeps_other_current_facts_and_never_grants_conflict_permission(tmp_path):
    root,case,path,snapshot,records,authority=snapshot_fixture(tmp_path)
    snapshot['formal_conflicts']=[]
    snapshot['experimental_facts'][0]['causal_eligible']=True
    atomic(path,snapshot);before=pins(tmp_path)
    result=read_results(root)
    assert len(result['experimental_facts'])==1 and not result['items']
    assert result['experimental_facts'][0]['causal_eligible'] is False
    assert result['unavailable_snapshots'][0]['reason']=='experimental_fact_claims_higher_layer_permission'
    assert pins(tmp_path)==before


def test_fact_native_drift_or_source_artifact_change_is_not_displayed(tmp_path):
    root,case,path,snapshot,records,authority=snapshot_fixture(tmp_path)
    snapshot['formal_conflicts']=[]
    snapshot['experimental_facts'][0]['ExperimentalObservationV3']['observation']['observed_result']='forged value'
    atomic(path,snapshot)
    result=read_results(root)
    assert len(result['experimental_facts'])==1
    assert any(item['reason']=='experimental_fact_native_payload_changed' for item in result['unavailable_snapshots'])
    oid=result['experimental_facts'][0]['observation_id']
    remaining=next(r for r in records if json.loads(Path(r['core']).read_text())['ExperimentalObservationV3']['observation_id']==oid)
    Path(remaining['source']['article_path']).write_text('{}')
    result=read_results(root)
    assert not result['experimental_facts']


def test_private_issuer_pin_is_rejected_without_reading_key(tmp_path,monkeypatch):
    root,case,path,snapshot,records,authority=snapshot_fixture(tmp_path)
    snapshot['public_verification']['identity_resources']={'path':str(authority.root/'.issuer_key'),'sha256':'a'*64}
    atomic(path,snapshot)
    original=Path.read_bytes
    def public_only(path):
        if path.resolve().name=='.issuer_key':raise AssertionError('B_MUST_NOT_READ_ISSUER_KEY')
        return original(path)
    monkeypatch.setattr(Path,'read_bytes',public_only)
    result=read_results(root)
    assert not result['items'] and not result['experimental_facts']
    assert result['unavailable_snapshots'][0]['reason']=='private_issuer_material_is_not_display_input'


def test_offline_namespace_does_not_enter_b_production_display(tmp_path):
    root,case,path,snapshot,records,authority=snapshot_fixture(tmp_path)
    snapshot['namespace']='offline_machine_review_test_v2';atomic(path,snapshot)
    result=read_results(root)
    assert not result['items'] and not result['experimental_facts']


def test_stale_conflict_does_not_hide_other_valid_experimental_facts(tmp_path):
    root,case,path,snapshot,records,authority=snapshot_fixture(tmp_path)
    Path(records[0]['source']['article_path']).write_text('{}')
    result=read_results(root)
    assert not result['items'] and len(result['experimental_facts'])==1
    assert {row['kind'] for row in result['unavailable_snapshots']}=={'formal_conflict','experimental_fact'}
