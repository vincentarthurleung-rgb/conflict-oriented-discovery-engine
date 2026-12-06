"""The final provider body and selected authority bind the new review mode."""
from copy import deepcopy
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from code_engine.cli.research import build_parser
from code_engine.orchestration.pilot_backend import ExistingStagesBackend
from code_engine.research.machine_authority import MachineAuthority
from code_engine.research.review_field_audit import VERSION
from tests.test_review_field_audit import payload, body_and_response, raw


def backend(contract=VERSION):
    return ExistingStagesBackend(repository=Path.cwd(), catalog=SimpleNamespace(fingerprint='SYNTHETIC'),
        transport=SimpleNamespace(fixture=True), pricing={'machine_scientific_review': {'max_input_tokens': 131072}},
        machine_reviewed=True, scientific_policy='machine-dual-review-v2', consolidated_repair=True,
        review_field_contract=contract)


def test_cli_and_backend_preserve_explicit_contract_in_fingerprint():
    args = build_parser().parse_args(['run', '--query', 'software fixture', '--case-id', 'SOFTWARE',
        '--review-field-contract', VERSION])
    assert args.review_field_contract == VERSION
    assert backend().fingerprint != backend(None).fingerprint
    pending = payload()
    body = backend().prepare_model_request('machine_scientific_review', pending,
        provider='deepseek', model='SYNTHETIC', max_output_tokens=32768)
    actual = json.loads(body['messages'][-1]['content'])
    assert actual['field_audit_contract'] == VERSION and actual['required_field_audit']
    assert 'field_audit_contract' not in pending


def test_backend_rechecks_actual_body_after_renderer_and_before_reservation(monkeypatch):
    from code_engine.research import machine_review
    original = machine_review.request_body
    def corrupted(*args, **kwargs):
        body = original(*args, **kwargs)
        actual = json.loads(body['messages'][-1]['content'])
        actual['required_field_audit'].pop()
        body['messages'][-1]['content'] = json.dumps(actual)
        return body
    monkeypatch.setattr(machine_review, 'request_body', corrupted)
    with pytest.raises(ValueError, match='actual_request_mismatch'):
        backend().prepare_model_request('machine_scientific_review', payload(),
            provider='deepseek', model='SYNTHETIC', max_output_tokens=32768)


def test_backend_parser_requires_actual_new_field_response():
    _, body, _, response = body_and_response()
    value = backend().derive_response('machine_scientific_review', payload(), raw(response), request_body=body)
    assert value['field_audit']
    old = deepcopy(response)
    old.pop('field_audit')
    with pytest.raises(ValueError, match='field_audit'):
        backend().derive_response('machine_scientific_review', payload(), raw(old), request_body=body)


def test_parser_uses_actual_request_policy_and_rejects_conflicting_expected_policy():
    from code_engine.research.machine_review import derive, request_body
    pending = payload()
    body = request_body(pending, model='SYNTHETIC', max_output_tokens=32768)
    response = {'criteria': [], 'factors': [], 'overall': 'PASS', 'link_proposals': [], 'applicability': []}
    # Historical callers select the policy in their signed payload. A backend
    # constructor's default must not reinterpret its response as a V1 schema.
    legacy_backend = ExistingStagesBackend(repository=Path.cwd(), catalog=object(),
        transport=SimpleNamespace(fixture=True), pricing={})
    assert legacy_backend.derive_response('machine_scientific_review', pending,
        raw(response), request_body=body) == response
    with pytest.raises(ValueError, match='request_policy_mismatch'):
        derive(raw(response), policy_version='v1', request_payload=pending)


def test_authority_contract_changes_runtime_and_does_not_revalidate_old_receipt(tmp_path):
    from tests.test_machine_facts_v2 import authorize
    from tests.test_system_a_machine_pipeline import synthetic_record
    record = synthetic_record(tmp_path / 'record', 0, 'decreased')
    previous, review = authorize(tmp_path, record)
    pin = review['authorization']
    binding = json.loads(Path(pin['path']).read_text())['binding']
    assert previous.verify(pin, kind='fact', binding=binding)
    current = MachineAuthority(previous.root, fixture=True, policy_id='machine-dual-review-v2',
        review_field_contract=VERSION)
    assert current.runtime_sha256 != previous.runtime_sha256
    assert not current.verify(pin, kind='fact', binding=binding)
