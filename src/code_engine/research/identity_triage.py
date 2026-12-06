"""Bounded identity repair tasks; triage never edits or authorizes a record."""
from copy import deepcopy
from .storage import digest

VERSION = 'identity_source_triage_v1'


def triage_tasks(tasks, *, max_attempts=2):
    if max_attempts != 2:
        raise ValueError('identity_triage_preserves_existing_two_attempt_ceiling')
    rows = []
    for original in tasks:
        task = deepcopy(original)
        raw = task.get('raw_mention')
        if raw is None or not isinstance(raw, str) or not raw.strip():
            category, action = 'NAME_MISSING', 'check_type_requiredness_and_explicit_experiment_evidence'
        elif task.get('kind')=='endpoint' and raw in ('IC50','IC₅₀','EC50','EC₅₀','MTT','MTT assay','CCK-8','MTS'):
            category, action = 'ENDPOINT_ROLE_UNRESOLVED', 'verify_endpoint_vs_effect_metric_or_assay_before_any_identity_mapping'
        elif task.get('reason') in ('identity_resource_not_configured', 'exact_identity_not_mapped'):
            category, action = 'MAPPING_MISSING', 'supply_verified_frozen_authority_mapping'
        elif task.get('reason') == 'endpoint_dimension_mismatch':
            category, action = 'ENDPOINT_DIMENSION_MISMATCH', 'resolve_endpoint_without_merging_assay_or_other_dimensions'
        else:
            category, action = 'SOURCE_SCOPE_INSUFFICIENT', 'verify_explicit_component_source_link_or_bounded_reextract'
        item = {'task_identity': original.get('identity') or digest(original), 'category': category,
                'action': action, 'raw_mention': raw, 'kind': task.get('kind'), 'role': task.get('role'),
                'measurement_dimension': task.get('measurement_dimension'), 'source_binding': task.get('source_binding'),
                'new_revision_and_A_review_required': category != 'MAPPING_MISSING',
                'missing_name_is_not_automatically_extraction_error': True,
                'retry_contract': {'use_original_case_budget': True, 'max_logical_attempts': max_attempts,
                                   'unknown_send_blocks_retry': True, 'reset_attempts_allowed': False},
                'scientific_authorization': False, 'automatic_promotion_allowed': False}
        item['identity'] = digest(item)
        rows.append(item)
    from collections import Counter
    return {'schema_version': VERSION, 'tasks': rows,
            'counts': dict(Counter(r['category'] for r in rows)), 'scientific_authorization': False,
            'historical_records_modified': False}
