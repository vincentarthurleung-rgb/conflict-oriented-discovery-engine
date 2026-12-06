"""Explicit scientific-policy upgrades, independent of immutable spend approval.

Only the local operator entrypoint issues these bindings. They do not authorize
money, reconcile a request, remove quarantine, or turn historical reviews into
v2 credentials. Existing financial approval and ledger fingerprints stay exact.
"""
from pathlib import Path
import hashlib
import hmac
import json
import os

from .storage import atomic, canonical, digest, file_hash, lock
from .machine_policy import POLICY_ID, POLICY_V2, policy_for, validate_policy

VERSION = 'system_a_scientific_policy_binding_v1'


def _execution_contract_transition(config):
    task = config.get('task_binding')
    if task is not None and (not isinstance(task, dict)
            or task.get('execution_profile') != 'machine-reviewed-v1'):
        raise ValueError('approved_task_query_or_execution_contract_mismatch')
    return {'from_execution_profile': 'machine-reviewed-v1',
        'to_execution_profile': 'machine-reviewed-v2',
        'predecessor_task_binding': task,
        'query_and_coverage_unchanged': True, 'financial_contract_unchanged': True}


def validate_task_binding(case, config, controls, query):
    """Preserve the exact approved task; permit only its signed V1→V2 upgrade."""
    task = config.get('task_binding')
    if not task:
        return True
    mismatch = 'approved_task_query_or_execution_contract_mismatch'
    if (not isinstance(task, dict) or task.get('query_sha256') != digest(query)
            or task.get('coverage_mode') != controls.get('coverage_mode')):
        raise ValueError(mismatch)
    previous = task.get('execution_profile')
    selected = controls.get('execution_profile')
    if previous == selected:
        return True
    if (previous != 'machine-reviewed-v1' or selected != 'machine-reviewed-v2'
            or not controls.get('scientific_policy_binding')):
        raise ValueError(mismatch)
    try:
        resolved = resolve_policy(case, config, controls)
    except (OSError, KeyError, TypeError, ValueError) as error:
        raise ValueError(mismatch) from error
    if resolved['policy_id'] != POLICY_V2['id'] or not resolved['policy_binding']:
        raise ValueError(mismatch)
    return True


def issue_binding(case, config_path, *, authorization_ref, identity_resources=None):
    case = Path(case).resolve(); config_path = Path(config_path).resolve()
    config = json.loads(config_path.read_text())
    validate_policy(config)
    if config['case_id'] != case.name or not isinstance(authorization_ref, str) or not authorization_ref.strip():
        raise ValueError('scientific_policy_explicit_case_authorization_required')
    if config['scientific_policy']['id'] != POLICY_ID:
        raise ValueError('scientific_policy_binding_requires_v1_predecessor')
    from .status_projection import inspect_execution_config, _lock_observation
    inspected = inspect_execution_config(config_path, case_id=case.name,
        cli_cap=config['case_cap_usd'], offline=config.get('kind')=='offline_billing_fixture')
    if inspected['status'] != 'VALID':
        raise ValueError('scientific_policy_requires_valid_existing_financial_approval')
    if _lock_observation(case) == 'held':
        raise ValueError('scientific_policy_cannot_change_active_execution')
    if identity_resources is not None:
        from .scientific_identity import validate_identity_resources
        validate_identity_resources(identity_resources)
    from code_engine.orchestration.pilot_budget import ModelBudget
    payload = {'schema_version':VERSION, 'case_id':case.name,
        'base_execution_config':{'path':str(config_path),'sha256':file_hash(config_path)},
        'budget_config_sha256':ModelBudget.pricing_fingerprint(config),
        'predecessor':config['scientific_policy'],
        'successor':{'id':POLICY_V2['id'],'sha256':digest(POLICY_V2)},
        'execution_contract_transition':_execution_contract_transition(config),
        'authorization_ref':authorization_ref.strip(),
        'scope':'SYSTEM_A_SCIENTIFIC_POLICY_ONLY_NO_SPEND_OR_RECOVERY_PERMISSION',
        'identity_resources':identity_resources, 'human_gold':False}
    root = case/'.scientific_policy_bindings'; root.mkdir(parents=True, exist_ok=True)
    with lock(root/'.lock'):
        key_path=root/'.issuer_key'
        if not key_path.exists():
            fd=os.open(key_path,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
            with os.fdopen(fd,'wb') as stream:stream.write(os.urandom(32))
        key=key_path.read_bytes()
        value={**payload,'signature':hmac.new(key,canonical(payload).encode(),hashlib.sha256).hexdigest()}
        path=root/(digest(payload)+'.json')
        if path.exists() and json.loads(path.read_text())!=value:
            raise ValueError('immutable_scientific_policy_binding_drift')
        if not path.exists():atomic(path,value)
    return {'path':str(path),'sha256':file_hash(path)}


def resolve_policy(case, config, controls):
    """Read-only resolution, with no implicit upgrade and no new issuer key."""
    selected = policy_for(controls.get('execution_profile','machine-reviewed-v1'))
    configured = config.get('scientific_policy')
    expected = {'id':selected['id'],'sha256':digest(selected)}
    pin = controls.get('scientific_policy_binding')
    resources = config.get('scientific_identity_resources')
    if configured != expected:
        if selected['version'] != 2 or not pin:
            raise ValueError('scientific_policy_explicit_binding_required')
        case=Path(case).resolve();path=Path(pin['path']).resolve();root=case/'.scientific_policy_bindings'
        if path.parent!=root or file_hash(path)!=pin['sha256']:
            raise ValueError('scientific_policy_binding_outside_case_or_drift')
        value=json.loads(path.read_text());signature=value.pop('signature')
        key=(root/'.issuer_key').read_bytes()
        from code_engine.orchestration.pilot_budget import ModelBudget
        if (value.get('schema_version')!=VERSION or value.get('case_id')!=case.name
                or value.get('predecessor')!=configured or value.get('successor')!=expected
                or value.get('budget_config_sha256')!=ModelBudget.pricing_fingerprint(config)
                or value.get('execution_contract_transition')!=_execution_contract_transition(config)
                or value.get('scope')!='SYSTEM_A_SCIENTIFIC_POLICY_ONLY_NO_SPEND_OR_RECOVERY_PERMISSION'
                or not value.get('authorization_ref')
                or not hmac.compare_digest(signature,hmac.new(key,canonical(value).encode(),hashlib.sha256).hexdigest())):
            raise ValueError('scientific_policy_binding_not_authenticated')
        base=value['base_execution_config']
        if file_hash(base['path'])!=base['sha256'] or json.loads(Path(base['path']).read_text())!=config:
            raise ValueError('scientific_policy_binding_financial_config_drift')
        resources=value.get('identity_resources')
    elif pin:
        raise ValueError('unnecessary_or_cross_policy_binding')
    validate_policy(config)
    if resources is not None:
        from .scientific_identity import validate_identity_resources
        validate_identity_resources(resources)
    options={'policy_id':selected['id'],'identity_resources':resources,'policy_binding':pin}
    if controls.get('review_field_contract') is not None:
        if selected['version']!=2 or controls.get('validation_mode')!='two-cohort-v1':
            raise ValueError('field_audit_requires_explicit_two_cohort_v2')
        if controls['review_field_contract'] not in ('candidate-field-audit-v1','candidate-field-audit-v2'):
            raise ValueError('unknown_review_field_contract')
        options['review_field_contract']=controls['review_field_contract']
    return options
