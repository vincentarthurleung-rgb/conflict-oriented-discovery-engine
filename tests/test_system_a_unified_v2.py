"""Unified V2 routing and recovery with external transports replaced only."""
import copy
import json
import pytest

from code_engine.research.machine_policy import POLICY_V2
from code_engine.research.runner import ResearchRunner
from code_engine.research.storage import atomic, digest
from tests.test_system_a_unified_machine_run import MachineTransport, offline
from tests.test_system_a_layered_v2 import ReviewTransportV2
from tests.test_unified_research_cli import config, controls


def test_unified_v2_uses_new_contract_and_retains_fail_closed_gates(tmp_path, monkeypatch):
    cfg, values = config(tmp_path)
    values['models']['machine_scientific_review'] = copy.deepcopy(values['models']['experimental_v3_core'])
    values['scientific_policy'] = {'id': POLICY_V2['id'], 'sha256': digest(POLICY_V2)}
    atomic(cfg, values)
    transport = MachineTransport()
    transport.reviewer = ReviewTransportV2()
    monkeypatch.setattr('code_engine.research.runner.get_transport', lambda *a, **kw: transport)
    runner = ResearchRunner(tmp_path / 'research', 'CASE')
    run = runner.store.create('androgen receptor affects skeletal muscle regeneration', controls(
        execution_profile='machine-reviewed-v2', execution_config=str(cfg),
        offline_recording=str(tmp_path / 'recording.json'), max_downloads=1, max_deep_papers=1))
    report = runner.execute(run)
    package = json.loads((run / 'scientific_package.json').read_text())
    manifest = package['run_manifest']
    assert manifest['stage_contract_version'] == 'case_stages_v10_scientific_layers', report
    assert 'machine_experimental_fact_publication' in {s['stage'] for s in manifest['stages']}
    assert report['schema_version'] == 'machine_research_report_v2'
    assert set(report['admission_layers']) == {'experimental_facts', 'strict_causal_records', 'formal_conflicts'}
    assert report['machine_publication']['namespace'] == 'offline_machine_review_test_v2'
    assert report['machine_publication']['fixture_namespace']
    # This retained external extraction fixture contains paraphrases. Integration
    # must preserve the literal-source gate rather than manufacture a positive.
    assert report['admission_layers'] == dict(experimental_facts=0, strict_causal_records=0, formal_conflicts=0)
    assert not report['scientific_authorization']
    sends = len(transport.sends)
    _, resumed = runner.resume(run)
    assert len(transport.sends) == sends
    assert resumed['schema_version'] == 'machine_research_report_v2'
    assert resumed['machine_publication']['fixture_namespace']


@pytest.mark.parametrize('fault_stage',['context_materialization','observation_applicability'])
def test_unified_v2_archive_io_failure_stops_before_later_admission(tmp_path,monkeypatch,fault_stage):
    cfg,values=config(tmp_path)
    values['models']['machine_scientific_review']=copy.deepcopy(values['models']['experimental_v3_core'])
    values['scientific_policy']={'id':POLICY_V2['id'],'sha256':digest(POLICY_V2)}
    atomic(cfg,values)
    transport=MachineTransport();transport.reviewer=ReviewTransportV2()
    monkeypatch.setattr('code_engine.research.runner.get_transport',lambda *a,**kw:transport)
    calls=[];sends_at_fault=[]
    def failed_archive(*args,**kwargs):
        calls.append(fault_stage)
        sends_at_fault.append(len(transport.reviewer.sends))
        raise OSError('synthetic_archive_io_failure:'+fault_stage)
    target=('code_engine.orchestration.pilot_context_assets.materialize_native_context'
        if fault_stage=='context_materialization' else
        'code_engine.orchestration.pilot_assessment_generation.generate_inclusion')
    monkeypatch.setattr(target,failed_archive)
    runner=ResearchRunner(tmp_path/'research','CASE')
    run=runner.store.create('androgen receptor affects skeletal muscle regeneration',controls(
        execution_profile='machine-reviewed-v2',execution_config=str(cfg),
        offline_recording=str(tmp_path/'recording.json'),max_downloads=1,max_deep_papers=1))
    report=runner.execute(run)
    manifest=json.loads((run/'scientific_package.json').read_text())['run_manifest']
    assert calls==[fault_stage]
    assert manifest['terminal_state']=='INTEGRITY_FAILED'
    assert 'synthetic_archive_io_failure:'+fault_stage in manifest['terminal_reason']
    stages={stage['stage']:stage for stage in manifest['stages']}
    # Topic applicability follows independent fact admission/publication. Its
    # failure must stop comparison, while retaining any earlier fact outcome.
    assert stages['machine_experimental_fact_publication']['status']==(
        'skipped' if fault_stage=='context_materialization' else 'executed')
    assert stages['scientific_comparison_generation']['status']=='skipped'
    assert len(transport.reviewer.sends)==sends_at_fault[0]
    assert report['admission_layers']==dict(experimental_facts=0,strict_causal_records=0,formal_conflicts=0)
