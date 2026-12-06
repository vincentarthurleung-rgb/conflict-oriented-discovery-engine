"""A reported contrast must not acquire the weaker descriptive type.

Only local assembly/preflight runs here: no model, receipt or fact permission.
"""
import json

import pytest

from code_engine.extraction_assets.experimental_core.factors import explicit_factor_candidates
from code_engine.research.machine_facts import preflight_experimental_fact
from code_engine.research.storage import atomic
from tests.test_component_source_recovery import assemble
from tests.test_machine_facts_v2 import edit
from tests.test_system_a_machine_pipeline import synthetic_record


def unknown_intervention(formal, core):
    formal['interventions'][0].update(intervention_type='unknown', normalization_status='reviewable_unknown')


def test_machine_tested_arm_projection_does_not_relabel_it_as_reference(tmp_path):
    record = synthetic_record(tmp_path / 'record', 0, 'decreased')
    def arms(formal, core):
        formal['experiment']['comparison_arm_raw'] = 'AKT1 knockout'
    edit(record, arms)
    formal = json.loads(record['core'].read_text())['ExperimentalObservationV3']
    historical = explicit_factor_candidates(formal)
    assert any(f['role'] == 'comparator' and f['raw_text'] == 'AKT1 knockout' for f in historical)
    rebuilt = assemble(record)
    factors = rebuilt['ExperimentalCore']['factors']
    assert any(f['role'] == 'experimental_group' and f['raw_text'] == 'AKT1 knockout' for f in factors)
    assert not any(f['role'] == 'comparator' and f['raw_text'] == 'AKT1 knockout' for f in factors)
    assert not rebuilt['scientific_authorization']
    assert not rebuilt['ExperimentalCore']['results'][0]['comparison_factor_refs']


@pytest.mark.parametrize('direction', ['positive', 'negative', 'neutral', 'mixed', 'unclear'])
def test_unknown_intervention_and_one_arm_cannot_fall_back_to_descriptive(tmp_path, direction):
    record = synthetic_record(tmp_path / 'record', 0, 'decreased')
    def one_arm(formal, core):
        unknown_intervention(formal, core)
        formal['experiment'].update(control_arm_raw=None, comparison_arm_raw='AKT1 knockout')
        formal['candidate_relation']['lexical_direction'] = direction
    edit(record, one_arm)
    rebuilt = assemble(record)
    assert rebuilt['ExperimentalCore']['revision']['observation_type'] == 'unresolved'
    atomic(record['core'], rebuilt)
    before = preflight_experimental_fact(record)
    assert not before['eligible_for_review']
    assert 'fact_observation_type_not_experimental' in before['blockers']
    assert not before['scientific_authorization']


def test_explicit_comparison_with_unclear_direction_is_also_not_descriptive(tmp_path):
    record = synthetic_record(tmp_path / 'record', 0, 'decreased')
    def contrast(formal, core):
        unknown_intervention(formal, core)
        formal['experiment'].update(control_arm_raw=None, comparison_arm_raw=None)
        formal['candidate_relation']['lexical_direction'] = 'unclear'
        formal['observation']['comparison_raw'] = 'versus vehicle'
    edit(record, contrast)
    assert assemble(record)['ExperimentalCore']['revision']['observation_type'] == 'unresolved'


def test_unknown_intervention_two_explicit_arms_remain_noncausal_comparison_candidate(tmp_path):
    record = synthetic_record(tmp_path / 'record', 0, 'decreased')
    def two_arms(formal, core):
        unknown_intervention(formal, core)
        formal['experiment'].update(control_arm_raw='vehicle', comparison_arm_raw='AKT1 knockout')
    edit(record, two_arms)
    rebuilt = assemble(record)
    assert rebuilt['ExperimentalCore']['revision']['observation_type'] == 'observational_comparison'
    atomic(record['core'], rebuilt)
    preflight = preflight_experimental_fact(record)
    assert preflight['eligible_for_review'], preflight
    assert 'fact_comparative_result_comparator_missing' in preflight['review_requirements']
    assert not preflight['fact_eligible'] and not preflight['causal_eligible']


def test_true_descriptive_measurement_remains_a_valid_type_without_dose_time(tmp_path):
    record = synthetic_record(tmp_path / 'record', 0, 'decreased')
    def descriptive(formal, core):
        formal['interventions'] = []
        formal['experiment'].update(control_arm_raw=None, comparison_arm_raw=None)
        formal['candidate_relation']['lexical_direction'] = 'unclear'
        formal['observation']['comparison_raw'] = None
    edit(record, descriptive)
    assert assemble(record)['ExperimentalCore']['revision']['observation_type'] == 'descriptive_measurement'
