"""Exact candidate-field coverage for explicitly selected machine review.

This controller check binds what was assessed. It cannot establish that a model
correctly understood source scope, temporal roles or any other scientific claim.
"""
from copy import deepcopy
import json

VERSION = 'candidate-field-audit-v1'
MAX_FIELDS = 256
MAX_VALUE_CHARACTERS = 32000

# These are positions in the already whitelisted scientific candidate, not a
# recursive key blacklist. Source provenance and upstream judgments stay out.
NATIVE_FIELDS = {
    'experiment': ('experiment_label_raw', 'evidence_family_label_raw', 'experimental_design_raw',
        'design_type', 'design_type_raw', 'species_raw', 'model_system_raw', 'experimental_unit_raw',
        'tissue_raw', 'disease_model_raw', 'genotype_raw', 'cohort_raw', 'sample_raw',
        'comparison_arm_raw', 'control_arm_raw'),
    'measurement': ('measurement_dimension', 'measurement_dimension_raw', 'measured_entity_mention',
        'outcome_mention', 'assay_or_readout_raw', 'endpoint_raw'),
    'observation': ('observed_result', 'quantitative_result_raw', 'statistical_support_raw',
        'uncertainty_raw', 'comparison_raw', 'negation'),
    'candidate_relation': ('subject_mention', 'object_mention', 'relation_raw', 'lexical_direction',
        'lexical_direction_raw', 'evidence_design_raw'),
}
INTERVENTION_FIELDS = ('role', 'intervention_type', 'intervention_type_raw', 'target_mention',
    'agent_mention', 'method_raw', 'dose_raw', 'duration_raw', 'route_raw', 'condition_raw')
CORE_FIELDS = {
    'factors': ('role', 'raw_text', 'extracted_value'),
    'measurements': ('measured_entity_raw', 'measured_entity_extracted', 'property_or_endpoint_raw',
        'property_or_endpoint_extracted', 'measurement_semantic_level', 'method_raw', 'method_extracted',
        'unit_raw'),
    'results': ('qualitative_result', 'direction', 'sign',
        'statistical_statement', 'significance_status', 'uncertainty_text', 'negation',
        'quantitative_value_raw', 'effect_size', 'confidence_interval'),
    'linkages': ('relation_type',),
}
VALUE_FIELDS = ('role', 'intervention_type', 'intervention_type_raw', 'target_mention',
    'agent_mention', 'method_raw', 'dose_raw', 'duration_raw', 'route_raw', 'condition_raw', 'raw_text',
    'extracted_value', 'value', 'unit', 'lower', 'upper', 'standard_error', 'standard_deviation',
    'statistic', 'comparator', 'qualifier', 'n')


def required_field_audit(candidate):
    """Freeze actual values, including nulls, at explicit scientific positions."""
    rows = []
    def fields(value, path, names):
        if not isinstance(value, dict):
            return
        for name in names:
            if name in value:
                item = value[name]
                if isinstance(item, dict):
                    fields(item, path + '/' + name, VALUE_FIELDS)
                else:
                    rows.append({'field_path': path + '/' + name,
                                 'candidate_value': deepcopy(item)})
    native = candidate.get('ExperimentalObservationV3') or {}
    fields(native, '/ExperimentalObservationV3', ('combination_mode', 'combination_mode_raw', 'statement_role'))
    for name, names in NATIVE_FIELDS.items():
        fields(native.get(name), '/ExperimentalObservationV3/' + name, names)
    for index, intervention in enumerate(native.get('interventions') or []):
        fields(intervention, '/ExperimentalObservationV3/interventions/' + str(index), INTERVENTION_FIELDS)
    core = candidate.get('ExperimentalCore') or {}
    fields(core.get('revision'), '/ExperimentalCore/revision', ('observation_type',))
    for name, names in CORE_FIELDS.items():
        for index, value in enumerate(core.get(name) or []):
            fields(value, '/ExperimentalCore/' + name + '/' + str(index), names)
    if not rows:
        raise ValueError('machine_field_audit_candidate_fields_missing')
    if len(rows) > MAX_FIELDS or sum(len(exact_json(row['candidate_value'])) for row in rows) > MAX_VALUE_CHARACTERS:
        raise ValueError('machine_field_audit_request_size_exceeded')
    return rows


def enable_field_audit(payload, contract):
    if contract not in (None, VERSION):
        raise ValueError('unknown_machine_field_audit_contract')
    if contract is None or payload.get('kind') not in ('core', 'fact'):
        return payload
    result = deepcopy(payload)
    result['field_audit_contract'] = VERSION
    result['required_field_audit'] = required_field_audit(result['candidate'])
    return result


def audit_requested(payload):
    if not payload or 'field_audit_contract' not in payload:
        if payload and 'required_field_audit' in payload:
            raise ValueError('machine_field_audit_contract_missing')
        return False
    if payload['field_audit_contract'] != VERSION or payload.get('kind') not in ('core', 'fact'):
        raise ValueError('unknown_machine_field_audit_contract')
    if exact_json(payload.get('required_field_audit')) != exact_json(required_field_audit(payload['candidate'])):
        raise ValueError('machine_field_audit_request_inventory_mismatch')
    return True


def exact_json(value):
    # JSON spelling distinguishes true/1, integer/float, empty/null and strings.
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False)


def validate_field_audit(review, payload):
    """Reject missing/duplicate/extra fields or substituted candidate values."""
    if not audit_requested(payload):
        return
    expected = {row['field_path']: row['candidate_value'] for row in payload['required_field_audit']}
    audit = review.field_audit
    if len(audit) != len(expected) or {row.field_path for row in audit} != set(expected):
        raise ValueError('machine_field_audit_coverage_incomplete')
    allowed = {row['review_evidence_id'] for row in payload['source_evidence']}
    for row in audit:
        if exact_json(row.observed_candidate_value) != exact_json(expected[row.field_path]):
            raise ValueError('machine_field_audit_candidate_value_mismatch:' + row.field_path)
        if not set(row.evidence_refs) <= allowed:
            raise ValueError('machine_field_audit_unknown_evidence')
        if row.status in ('PASS', 'FAIL') and not row.evidence_refs:
            raise ValueError('machine_field_audit_missing_support')


def validate_field_audit_request(actual_body, expected_payload, contract):
    """Verify final transport bytes before reservation, without changing them.

    The bounded output floor is a resource preflight, not a guarantee that a
    provider finishes its response. Truncated responses still fail parsing.
    """
    expected = enable_field_audit(expected_payload, contract)
    if contract is None or expected_payload.get('kind') not in ('fact', 'core'):
        return
    actual = json.loads(actual_body['messages'][-1]['content'])
    if exact_json(actual) != exact_json(expected) or not audit_requested(actual):
        raise ValueError('machine_field_audit_actual_request_mismatch')
    from .machine_review import ReviewV2FieldAudit
    system = actual_body['messages'][0]['content']
    marker = system.rfind('{"policy":')
    if marker < 0 or INSTRUCTION not in system:
        raise ValueError('machine_field_audit_actual_schema_missing')
    schema = json.loads(system[marker:])
    if schema.get('schema') != ReviewV2FieldAudit.model_json_schema():
        raise ValueError('machine_field_audit_actual_schema_mismatch')
    if schema.get('policy_sha256') != actual['policy_sha256']:
        raise ValueError('machine_field_audit_actual_policy_mismatch')
    minimum = 512 + 48 * len(actual['required_field_audit']) + sum(
        len(exact_json(row['candidate_value'])) for row in actual['required_field_audit']) // 3
    if type(actual_body.get('max_tokens')) is not int or actual_body['max_tokens'] < minimum:
        raise ValueError('machine_field_audit_output_capacity_insufficient')


INSTRUCTION = (
    'Candidate field audit contract candidate-field-audit-v1: Return exactly one field_audit item '
    'for every required_field_audit entry, copying field_path and its candidate_value into '
    'observed_candidate_value with exactly the same JSON value and type, including null. '
    'Judge that actual asserted candidate value against the source, not a corrected value from context. '
    'A Line-U candidate cannot PASS because the containing source describes Line-V: copy Line-U '
    'and mark FAIL when contradicted. Do not silently replace, normalize, merge, omit or repair a field. '
    'Assess temporal roles: seeding, preculture, post-transfection follow-up and assay incubation '
    'are not automatically drug exposure duration. Check the actual arms, figure panels, endpoints '
    'and co-treatments; preserve the full combination scope. Unknowns may PASS only as correctly '
    'preserved unknowns, not affirmative facts. Directional increased/decreased outcomes remain '
    'comparative even when observation_type says descriptive_measurement; missing comparator '
    'relations cannot PASS type_specific_linkage merely because the type label says descriptive. '
    'No overall authorization is possible if any field is FAIL or INSUFFICIENT. '
    'Each field requires rationale and source_evidence.review_evidence_id references; unresolved '
    'INSUFFICIENT fields may use an empty evidence_refs array. Scope context IDs are not citable '
    'evidence_refs. Exact structural coverage and value echoing do not guarantee semantic correctness. '
)
