"""Recovery delivery compatibility is checked before any external work."""
from types import SimpleNamespace

import pytest

from code_engine.orchestration.pilot_case import PilotCaseExecutor, CaseIntegrity
from code_engine.research.machine_authority import runtime_inputs


def test_incompatible_delivery_stages_stop_before_backend_or_budget(tmp_path, monkeypatch):
    def forbidden(*args, **kwargs):
        raise AssertionError('must fail before backend dependencies or paid work')
    backend = SimpleNamespace(machine_reviewed=True, dependency_manifest=forbidden)
    budget = SimpleNamespace(reserve=forbidden, dispatch=forbidden)
    executor = PilotCaseExecutor(tmp_path / 'science', SimpleNamespace(), budget, backend)
    monkeypatch.setattr('code_engine.orchestration.pilot_delivery.expected_case_stages', lambda version: ())
    with pytest.raises(CaseIntegrity, match='execution_delivery_stage_contract_mismatch'):
        executor.run({'case_id': 'CASE', 'execution_profile': 'machine-reviewed-v1',
                      'recovery_contract': 'targeted_pipeline_recovery_v1'})
    assert not (tmp_path / 'science/CASE').exists()


def test_machine_authority_binds_delivery_contract_implementation():
    assert runtime_inputs()['src/code_engine/orchestration/pilot_delivery.py']
    assert runtime_inputs()['src/code_engine/orchestration/pilot_replay.py']


def test_cancelled_partial_attempt_does_not_start_empty_continuation(tmp_path, monkeypatch):
    backend=SimpleNamespace(continue_work=lambda:False)
    executor=PilotCaseExecutor(tmp_path/'science',SimpleNamespace(),SimpleNamespace(),backend)
    partial={'terminal_state':'PARTIAL_RESOURCE_STOP','package_sha256':'original-package',
             'run_manifest':{'fulltext_coverage':{'source':{'completed_windows':7}}}}
    calls=[]
    def checkpoint(request):
        calls.append(request)
        return partial
    monkeypatch.setattr(executor,'_run_locked',checkpoint)
    assert executor.run({'case_id':'CASE','resume_partial':True}) is partial
    assert len(calls)==1
    assert not (tmp_path/'science/.CASE_continuations').exists()


def test_human_report_shows_actual_scope_and_partial_diagnostics():
    from code_engine.research.reporting import evidence_inventory
    from code_engine.research.runner import req_text
    report = {'case_id':'CASE','run_id':'RUN','status':'BLOCKED',
              'scope':'MACHINE_REVIEWED_RESEARCH_RUN','question':'Question',
              'conclusion':'No scientific admission inferred','stages':{},
              'evidence_inventory':evidence_inventory([]),
              'partial_progress':{'retained_experimental_records':29,
                                  'formal_admitted_records':None,'scientific_authorization':False}}
    text=req_text(report)
    assert 'Scope: MACHINE_REVIEWED_RESEARCH_RUN' in text
    assert '"retained_experimental_records": 29' in text
    assert '"formal_admitted_records": null' in text
