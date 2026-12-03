"""Unified v7 runner with real scientific services and fake external bytes only."""
import copy
import json
import socket
import pytest
from code_engine.research.storage import atomic
from code_engine.research.machine_policy import POLICY_ID,POLICY_SHA256
from code_engine.research.runner import ResearchRunner
from tests.test_unified_research_cli import config,controls
from tests.test_research_extraction_assets_integration import BytesTransport
from tests.test_system_a_machine_pipeline import ReviewTransport


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    def deny(*a,**kw):raise AssertionError('NO_REAL_NETWORK_OR_PAID_CALLS')
    for name in ('connect','connect_ex'):monkeypatch.setattr(socket.socket,name,deny)
    monkeypatch.setattr(socket,'getaddrinfo',deny)


class MachineTransport(BytesTransport):
    def __init__(self):super().__init__();self.reviewer=ReviewTransport()
    def send(self,provider,body,*,raw_response_sink=None):
        if body['messages'][0]['content'].startswith('System A machine scientific review v1.'):
            self.sends.append(body)
            return self.reviewer.send(provider,body,raw_response_sink=raw_response_sink)
        return super().send(provider,body,raw_response_sink=raw_response_sink)


def test_actual_v7_runner_and_resume_do_not_resend_or_use_b(tmp_path,monkeypatch):
    cfg,values=config(tmp_path)
    values['models']['machine_scientific_review']=copy.deepcopy(values['models']['experimental_v3_core'])
    values['scientific_policy']={'id':POLICY_ID,'sha256':POLICY_SHA256};atomic(cfg,values)
    transport=MachineTransport();monkeypatch.setattr('code_engine.research.runner.get_transport',lambda *a,**kw:transport)
    runner=ResearchRunner(tmp_path/'research','CASE')
    run=runner.store.create('androgen receptor affects skeletal muscle regeneration',controls(
        execution_profile='machine-reviewed-v1',execution_config=str(cfg),offline_recording=str(tmp_path/'recording.json'),
        max_downloads=1,max_deep_papers=1))
    report=runner.execute(run)
    package=json.loads((run/'scientific_package.json').read_text())
    assert package['run_manifest']['stage_contract_version']=='case_stages_v7',report
    assert package['schema_version']=='system_a_machine_case_attempt_v1'
    assert report['scope']=='MACHINE_REVIEWED_RESEARCH_RUN' and not report['human_gold']
    assert report['machine_publication']['fixture_namespace']
    if not transport.reviewer.sends:
        # The legacy external fixture deliberately contains paraphrased Core
        # components. A must reject these before paying for scientific review.
        rows=report['evidence_inventory']['machine_admission']['observations']
        assert rows and all('core_component_not_literal_source_bound' in r.get('reason','') for r in rows)
        assert not report['scientific_authorization']
    assert all(not ({'system_b_annotations','candidate_notes','gold'} & p.keys()) for p in transport.reviewer.sends)
    sends=len(transport.sends)
    continued,second=runner.resume(run)
    assert len(transport.sends)==sends
    assert second['machine_publication']['fixture_namespace']
