"""Exact raw transport reuse preserves original billing and current guards."""
import copy
import json
from pathlib import Path
import sqlite3

import pytest

from code_engine.orchestration.pilot_attempt_evidence import read_verified
from code_engine.orchestration.pilot_budget import BudgetStop
from code_engine.orchestration.pilot_model_cache import SourceModelCache
from code_engine.research.machine_review import request_body as review_body
from code_engine.research.paid_io import recover_cache
from code_engine.research.reconciliation import ledger_rows
from code_engine.research.storage import atomic, digest
from tests.test_paid_io_recovery import (make_budget, no_network, request, response,
                                          settled_crash, usage, evidence_files)


def alias(identity,stage='quality_v2',key='PMC123_window_new'):
    return stage+':'+key+':'+digest(identity)


def prepared_cache(tmp_path,*,signed=True,original=True,final=True,captured=True,signed_raw=None):
    case,budget=make_budget(tmp_path)
    cache,key,identity,rid,value=settled_crash(case,budget,signed=signed,original=original,
        captured=captured,signed_raw=signed_raw,content='Source token: SRC-OPAQUE-123\nReturn JSON.')
    if final:cache.store(key,{**value,'settlement':'verified'})
    return case,budget,cache,key,identity,rid,value


def test_signed_same_body_alias_reuses_without_relabelling_origin_or_extra_charge(tmp_path):
    case,budget,cache,key,identity,rid,value=prepared_cache(tmp_path)
    before=ledger_rows(budget);traces=evidence_files(case)
    stored=(cache.root/(key+'.json')).read_bytes()
    for _ in range(2):
        recover_cache(cache,key,budget,identity,logical_id=alias(identity),request_body=value['request_body'])
    assert ledger_rows(budget)==before
    assert (cache.root/(key+'.json')).read_bytes()==stored
    assert evidence_files(case)==traces
    original=read_verified(case/'attempt_evidence',rid,expected_identity=identity)
    assert original['binding']['logical_id']==before[0]['logical_id']
    assert original['binding']['logical_id']!=alias(identity)
    assert cache.load(key)['request_id']==rid
    assert all(k not in cache.load(key) for k in ('scientific_authorization','review_authorization'))


@pytest.mark.parametrize('captured',[True,False])
def test_settled_before_final_cache_alias_recovers_original_receipt_exactly(tmp_path,captured):
    case,budget,cache,key,identity,rid,value=prepared_cache(tmp_path,final=False,captured=captured)
    before=ledger_rows(budget);traces=evidence_files(case)
    recover_cache(cache,key,budget,identity,logical_id=alias(identity),request_body=value['request_body'])
    assert cache.load(key)['request_id']==rid
    assert cache.load(key)['raw_provider_response']==value['raw_provider_response']
    assert not (cache.root/(key+'.pending')).exists()
    assert ledger_rows(budget)==before and evidence_files(case)==traces


@pytest.mark.parametrize('kind',['stage','body','identity','missing_body','logical_suffix','empty_key','planner'])
def test_alias_requires_same_raw_stage_and_exact_current_prepared_request(tmp_path,kind):
    case,budget,cache,key,identity,rid,value=prepared_cache(tmp_path)
    logical=alias(identity);body=copy.deepcopy(value['request_body'])
    if kind=='stage':logical=alias(identity,stage='experimental_v3_core')
    elif kind=='body':body['messages'][0]['content']='changed request'
    elif kind=='identity':identity={**identity,'endpoint':'https://forged.invalid'}
    elif kind=='missing_body':body=None
    elif kind=='logical_suffix':logical=logical[:-1]+'0'
    elif kind=='empty_key':logical='quality_v2::'+digest(identity)
    else:logical='planner:'+digest(identity)
    before=ledger_rows(budget)
    with pytest.raises((BudgetStop,ValueError)):
        recover_cache(cache,key,budget,identity,logical_id=logical,request_body=body)
    assert ledger_rows(budget)==before


@pytest.mark.parametrize('final',[True,False])
def test_unsigned_historical_response_does_not_gain_cross_logical_reuse(tmp_path,final):
    case,budget,cache,key,identity,rid,value=prepared_cache(tmp_path,signed=False,final=final)
    before=ledger_rows(budget)
    with pytest.raises(BudgetStop,match='original_signed_transport_required'):
        recover_cache(cache,key,budget,identity,logical_id=alias(identity),request_body=value['request_body'])
    assert ledger_rows(budget)==before


@pytest.mark.parametrize('final',[True,False])
def test_reconstructed_signed_response_cannot_authorize_cross_logical_reuse(tmp_path,final):
    case,budget,cache,key,identity,rid,value=prepared_cache(tmp_path,original=False,final=final)
    before=ledger_rows(budget)
    with pytest.raises(BudgetStop):
        recover_cache(cache,key,budget,identity,logical_id=alias(identity),request_body=value['request_body'])
    assert ledger_rows(budget)==before


@pytest.mark.parametrize('target',['origin','current'])
def test_alias_checks_quarantine_for_original_and_current_logical_work(tmp_path,monkeypatch,target):
    case,budget,cache,key,identity,rid,value=prepared_cache(tmp_path)
    before=ledger_rows(budget);seen=[]
    origin=before[0]['logical_id'];current=alias(identity)
    def guard(logical):
        seen.append(logical)
        if logical=={'origin':origin,'current':current}[target]:raise BudgetStop('publication_lineage_quarantined')
    monkeypatch.setattr(budget.isolation,'assert_logical_allowed',guard)
    with pytest.raises(BudgetStop,match='quarantined'):
        recover_cache(cache,key,budget,identity,logical_id=current,request_body=value['request_body'])
    assert {'origin':origin,'current':current}[target] in seen
    assert ledger_rows(budget)==before


@pytest.mark.parametrize('state',['RESERVED','DISPATCHED'])
def test_cross_logical_pending_reservation_and_unknown_are_never_reassigned(tmp_path,state):
    case,budget=make_budget(tmp_path);body,identity,logical,key=request(budget)
    rid=budget.reserve('CASE',logical,1,'quality_v2',131072,32768)
    cache=SourceModelCache(case/'shared_model_cache');cache.intent(key,'CASE',rid)
    if state=='DISPATCHED':budget.dispatch(rid)
    before=ledger_rows(budget);pending=(cache.root/(key+'.pending')).read_bytes()
    if state=='RESERVED':
        with pytest.raises(BudgetStop):recover_cache(cache,key,budget,identity,logical_id=alias(identity),request_body=body)
    else:
        assert recover_cache(cache,key,budget,identity,logical_id=alias(identity),request_body=body) is None
        with pytest.raises(BudgetStop):cache.load(key)
    assert ledger_rows(budget)==before
    assert (cache.root/(key+'.pending')).read_bytes()==pending
    assert not (cache.root/(key+'.json')).exists()


@pytest.mark.parametrize('tamper',['cache_response','signed_response','model_key','origin_logical'])
def test_origin_signed_response_receipt_and_stage_cannot_be_forged(tmp_path,tamper):
    case,budget,cache,key,identity,rid,value=prepared_cache(tmp_path)
    if tamper=='cache_response':
        value['raw_provider_response']['choices'][0]['message']['content']='{"result":"forged"}'
        cache.store(key,{**value,'settlement':'verified'})
    elif tamper=='signed_response':
        original=read_verified(case/'attempt_evidence',rid,expected_identity=identity)
        Path(original['response']['body']['path']).write_text('{"forged":true}')
    else:
        with sqlite3.connect(budget.path) as db:
            if tamper=='model_key':db.execute("UPDATE requests SET model_key='experimental_v3_core' WHERE request_id=?",(rid,))
            else:db.execute("UPDATE requests SET logical_id=? WHERE request_id=?",(alias(identity),rid))
    before=ledger_rows(budget)
    with pytest.raises((BudgetStop,ValueError)):
        recover_cache(cache,key,budget,identity,logical_id=alias(identity),request_body=value['request_body'])
    assert ledger_rows(budget)==before


def test_actual_a_and_b_review_renderers_have_distinct_exact_cache_identities(tmp_path):
    case,budget,cache,key,identity,rid,value=prepared_cache(tmp_path)
    model=budget.models['quality_v2']
    a=review_body({'review_lane':'A','kind':'core','source_evidence':[]},model=model['model'],max_output_tokens=model['max_output_tokens'])
    b=review_body({'review_lane':'B','kind':'core','source_evidence':[]},model=model['model'],max_output_tokens=model['max_output_tokens'])
    assert a!=b and digest(a)!=digest(b)
    # Even a renderer supplying a different lane under the old cache identity
    # is rejected before any reuse or ledger change.
    before=ledger_rows(budget)
    with pytest.raises(BudgetStop,match='current_request_body_identity_mismatch'):
        recover_cache(cache,key,budget,identity,logical_id=alias(identity),request_body=b)
    assert ledger_rows(budget)==before


def acceptance_cache(tmp_path):
    from code_engine.research.paid_io import trace_attempt
    case,budget=make_budget(tmp_path)
    body,identity,ordinary,key=request(budget,content='Source token: SRC-OPAQUE-ACCEPTANCE\nReturn JSON.')
    logical='acceptance:'+ordinary
    rid,trace=trace_attempt(budget,'CASE',logical,1,'quality_v2',identity,body)
    assert budget.reserve('CASE',logical,1,'quality_v2',131072,32768)==rid
    budget.dispatch(rid)
    cache=SourceModelCache(case/'shared_model_cache');cache.intent(key,'CASE',rid)
    raw=response();trace.received_http(200,{},json.dumps(raw).encode(),original_provider_bytes=True)
    value={'origin_case_id':'CASE','request_id':rid,'request_body':body,'raw_request_identity':identity,
           'raw_provider_response':raw,'usage':usage(budget,raw),'settlement':'verified'}
    budget.settle(rid,value['usage']);cache.store(key,value)
    return case,budget,cache,key,identity,rid,value


def test_same_acceptance_stage_alias_preserves_original_lane_and_receipt(tmp_path):
    case,budget,cache,key,identity,rid,value=acceptance_cache(tmp_path)
    before=ledger_rows(budget);traces=evidence_files(case)
    recover_cache(cache,key,budget,identity,logical_id='acceptance:'+alias(identity),request_body=value['request_body'])
    assert cache.load(key)['request_id']==rid
    assert ledger_rows(budget)==before and evidence_files(case)==traces


@pytest.mark.parametrize('origin_lane',['ordinary','acceptance'])
def test_ordinary_and_acceptance_execution_lanes_do_not_alias(tmp_path,origin_lane):
    factory=prepared_cache if origin_lane=='ordinary' else acceptance_cache
    case,budget,cache,key,identity,rid,value=factory(tmp_path)
    logical=('acceptance:' if origin_lane=='ordinary' else '')+alias(identity)
    before=ledger_rows(budget)
    with pytest.raises(BudgetStop,match='verified_settled_receipt_required'):
        recover_cache(cache,key,budget,identity,logical_id=logical,request_body=value['request_body'])
    assert ledger_rows(budget)==before


def test_acceptance_alias_cannot_hide_a_different_model_key_stage(tmp_path):
    case,budget,cache,key,identity,rid,value=acceptance_cache(tmp_path)
    before=ledger_rows(budget)
    with pytest.raises(BudgetStop,match='verified_settled_receipt_required'):
        recover_cache(cache,key,budget,identity,logical_id='acceptance:'+alias(identity,stage='builder_v4'),request_body=value['request_body'])
    assert ledger_rows(budget)==before
