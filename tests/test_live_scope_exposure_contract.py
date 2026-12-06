"""Versioned future prompt guidance, not raw repair or a third-send permission.

These tests are software/source-binding checks. They grant no fact, causal or
publication authority and never reset financial or logical-request attempts.
"""
from copy import deepcopy
import hashlib
import inspect
import json
import socket

import pytest

from code_engine.fulltext.fulltext_l1_v2 import (
    build_prompt, build_live_draft_prompt, validate_live_scope_contract,
    LIVE_SCOPE_CONTRACT_V1, LIVE_SCOPE_CONTRACT_V2, LIVE_SCOPE_CONTRACTS,
    FulltextTokenBudget, validate_live_draft_request,
)
from code_engine.domain.extraction_routing import prepare_v3_prompt, routed_v3_preflight
from code_engine.schemas.fulltext_observation_draft import FulltextL1DraftResponseV4


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    def deny(*args, **kwargs): raise AssertionError('No network in scope/exposure contract tests')
    monkeypatch.setattr(socket.socket, 'connect', deny)
    monkeypatch.setattr(socket, 'getaddrinfo', deny)


def materials():
    return ({'pmcid': 'SOFTWARE_SOURCE', 'pmid': 'SOFTWARE_ONLY'},
            {'block_id': 'scope_fixture', 'text': 'CURRENT_RESULTS: Drug Q decreased cell viability.',
             'section': {'section_title': 'Results'},
             'paper_metadata': {'pmcid': 'SOFTWARE_SOURCE', 'pmid': 'SOFTWARE_ONLY'}})


def example(prompt, marker):
    return json.JSONDecoder().raw_decode(prompt.split(marker + ':\n', 1)[1])[0]


def test_default_v1_preserves_exact_already_dispatched_prompt_and_routed_body():
    article, block = materials()
    implicit = build_live_draft_prompt(article, block)
    explicit = build_live_draft_prompt(article, block, scope_contract=LIVE_SCOPE_CONTRACT_V1)
    assert implicit == explicit
    # Captured before the V2 instruction edit, so cache recovery can reuse the
    # exact already-paid provider body rather than silently spending again.
    assert hashlib.sha256(implicit.encode()).hexdigest() == 'f11b1af580f69fdc874146557ea4a542316a162a791b423e26bdf7901fe846e7'
    routed, route = prepare_v3_prompt(article, block, live_contract=True)
    assert hashlib.sha256(routed.encode()).hexdigest() == 'fcc3496e215eeb2588bf55e7e200bd0451f9353706a9a1bd96de0b220a62b4d7'
    assert 'literal_scope_contract' not in route


def test_v2_is_explicit_changes_request_and_keeps_source_and_legacy_renderer_unchanged():
    article, block = materials()
    before = deepcopy((article, block))
    old = build_prompt(article, block)
    implicit = build_live_draft_prompt(article, block)
    enhanced = build_live_draft_prompt(article, block, scope_contract=LIVE_SCOPE_CONTRACT_V2)
    assert enhanced != implicit and 'literal-experiment-scope-v2' in enhanced
    assert 'EXPERIMENT_SCOPE_AND_EXPOSURE_CONTRACT' not in implicit
    assert 'FICTIONAL_SCOPE_EXAMPLE_SOURCE_JSON' not in implicit
    assert build_prompt(article, block) == old
    assert (article, block) == before
    assert implicit.split('FULLTEXT_BLOCK:\n', 1)[1] == enhanced.split('FULLTEXT_BLOCK:\n', 1)[1]
    _, route = prepare_v3_prompt(article, block, live_contract=True, scope_contract=LIVE_SCOPE_CONTRACT_V2)
    assert route['literal_scope_contract'] == LIVE_SCOPE_CONTRACT_V2


@pytest.mark.parametrize('selector', ['literal-experiment-scope-v3', '', None, ['literal-experiment-scope-v2']])
def test_unknown_scope_contract_fails_before_request_construction(selector):
    article, block = materials()
    with pytest.raises(ValueError, match='unknown_live_experiment_scope_contract'):
        build_live_draft_prompt(article, block, scope_contract=selector)
    with pytest.raises(ValueError, match='unknown_live_experiment_scope_contract'):
        prepare_v3_prompt(article, block, live_contract=True, scope_contract=selector)
    with pytest.raises(ValueError, match='unknown_live_experiment_scope_contract'):
        routed_v3_preflight(article, block, live_contract=True, scope_contract=selector)


def test_generic_drug_example_binds_each_component_without_importing_another_panel():
    article, block = materials()
    prompt = build_live_draft_prompt(article, block, scope_contract=LIVE_SCOPE_CONTRACT_V2)
    spans = {row['anchor_id']: row['text'] for row in example(prompt, 'FICTIONAL_SCOPE_EXAMPLE_SOURCE_JSON')}
    response = example(prompt, 'FICTIONAL_SCOPE_EXAMPLE_OUTPUT_JSON')
    validated = FulltextL1DraftResponseV4.model_validate(response)
    first, second = response['experimental_observations']
    assert first['experiment']['cell_line_or_type_raw'] == 'Line-U'
    assert second['experiment']['cell_line_or_type_raw'] == 'Line-V'
    assert first['experiment']['experiment_label_raw'] != second['experiment']['experiment_label_raw']
    assert second['measurement']['outcome_mention'] == 'marker staining'
    assert second['experiment']['control_arm_raw'] is None
    assert second['interventions'][0]['dose_raw'] is None
    assert second['interventions'][0]['duration_raw'] is None
    assert [i['agent_or_drug_mention'] for i in first['interventions']] == ['Compound R', 'lipoplex']
    assert len(second['interventions']) == 1
    assert first['interventions'][0]['duration_raw'] == '7 h'
    assert first['interventions'][1]['duration_raw'] is None
    assert not any(i['duration_raw'] in ('11 h', '3 h') for row in response['experimental_observations'] for i in row['interventions'])
    for row in response['experimental_observations']:
        for component in [*row['interventions'], row['measurement']]:
            refs = component['evidence']['evidence_anchor_ids']
            fields = ('agent_or_drug_mention', 'dose_raw', 'duration_raw') if 'role_raw' in component else ('outcome_mention', 'assay_or_readout_raw', 'endpoint_raw')
            for key in fields:
                value = component.get(key)
                if value is not None:
                    assert any(value in spans[ref] for ref in refs), (key, value, refs)
        result = row['observation']['observed_result']
        assert any(result in spans[ref] for ref in row['observation']['evidence']['evidence_anchor_ids'])
    assert len(validated.experimental_observations) == 2
    assert not any(token in json.dumps(response).casefold() for token in ['quercetin', 'hepg2', 'pmc9231055'])


def test_v2_compiled_body_is_bound_and_removed_scope_rules_fail_actual_request_preflight():
    article, block = materials()
    prompt, _ = prepare_v3_prompt(article, block, live_contract=True, scope_contract=LIVE_SCOPE_CONTRACT_V2)
    body = {'messages': [{'role': 'system', 'content': prompt}], 'response_format': {'type': 'json_object'}}
    assert validate_live_draft_request(body, expected_prompt=prompt)
    corrupted = deepcopy(body)
    corrupted['messages'][0]['content'] = build_live_draft_prompt(article, block)
    with pytest.raises(ValueError, match='actual_request_contract_mismatch'):
        validate_live_draft_request(corrupted, expected_prompt=prompt)


def test_scope_guidance_overhead_keeps_source_allowance_but_cannot_bypass_context_limit():
    article, block = materials()
    budget = FulltextTokenBudget(max_tokens=8192, model_context_limit=100000)
    old = routed_v3_preflight(article, block, live_contract=True, scope_contract=LIVE_SCOPE_CONTRACT_V1, budget=budget)
    new = routed_v3_preflight(article, block, live_contract=True, scope_contract=LIVE_SCOPE_CONTRACT_V2, budget=budget)
    assert old['preflight_decision'] == new['preflight_decision'] == 'execute_as_is'
    extra = new['input_token_estimate'] - old['input_token_estimate']
    assert extra > 0
    assert new['total_context_budget'] - old['total_context_budget'] == extra
    assert new['effective_safe_input_tokens'] - old['effective_safe_input_tokens'] == extra
    assert new['requested_output_token_budget'] == old['requested_output_token_budget'] == budget.max_tokens
    constrained = FulltextTokenBudget(max_tokens=8192, model_context_limit=new['total_context_budget'] - 1)
    rejected = routed_v3_preflight(article, block, live_contract=True, scope_contract=LIVE_SCOPE_CONTRACT_V2, budget=constrained)
    assert rejected['preflight_decision'] == 'reject_invalid_configuration'
    assert 'routed_context_budget_exceeded' in rejected['preflight_reasons']


def test_selector_is_documented_as_future_guidance_without_retry_or_permission_authority():
    assert LIVE_SCOPE_CONTRACTS == (LIVE_SCOPE_CONTRACT_V1, LIVE_SCOPE_CONTRACT_V2)
    assert validate_live_scope_contract(LIVE_SCOPE_CONTRACT_V2) == LIVE_SCOPE_CONTRACT_V2
    docs = inspect.getdoc(build_live_draft_prompt)
    assert 'byte-identical' in docs
    assert 'third attempt' in docs
    assert 'neither rewrites retained raw responses nor grants fact' in docs
