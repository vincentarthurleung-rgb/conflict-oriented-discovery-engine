"""Development regression from retained real responses, never fresh validation."""
from pathlib import Path

import pytest

from scripts.replay_fact_component_failures import replay_components


ARCHIVE = Path('research_runs/QUERCETIN_HEPG2_EXHAUSTIVE_20261201/exhaustive/'
    'ea4825e2a82cb409fb442af6c889495ad312d0d987b20876f1c9d8d2f6e22b76/papers')


@pytest.mark.skipif(not ARCHIVE.is_dir(), reason='retained local real-run archive unavailable')
def test_all_retained_dual_pass_fact_gate_failures_are_accounted_for(tmp_path):
    result = replay_components(ARCHIVE, tmp_path / 'replay')
    assert result['counts']['retained_dual_pass_gate_rejections'] == 44
    assert result['counts']['reassembled_candidates'] == 44
    # Four formerly reviewable records are comparative claims with only a
    # tested arm. They must not inherit the weaker descriptive type or pay for
    # a review that cannot create the missing reference component.
    assert result['counts']['ready_for_new_review'] == 4
    assert result['counts']['source_or_structure_blocked'] == 40
    records = {row['observation_id']: row for row in result['records']}
    for observation_id in ('ftl1v3_9712d3d881f4433e75376964',
            'ftl1v3_f1c9a41a5740a4435df8cdea', 'ftl1v3_d901a04c0207aae0d376262d',
            'ftl1v3_7a73aa21d234cec13ebd504c'):
        assert 'fact_observation_type_not_experimental' in records[observation_id]['preflight']['blockers']
    assert not result['scientific_authorization']
    assert result['facts_admitted_by_replay'] == result['new_model_sends'] == 0
    assert all(not row['historical_receipt_applies_to_new_candidate'] for row in result['records'])
    assert replay_components(ARCHIVE, tmp_path / 'replay') == result
