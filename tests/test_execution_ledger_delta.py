from code_engine.research.execution_accounting import ledger_delta, pin_start, for_run


def row(key,state='SETTLED',charged=20):
    return {'request_id':key,'state':state,'charged':charged,'model_key':'quality_v2','reserved':80}


def test_cumulative_historical_receipts_are_not_new_responses():
    before=[row('old'),row('unknown','DISPATCHED',None),row('reserved','RESERVED',None)]
    after=[row('old'),row('unknown','SETTLED',10),row('reserved'),row('new')]
    delta=ledger_delta(before,after)
    assert delta['new_dispatches']==2 and delta['new_reservations']==1
    assert delta['confirmed_new_model_responses']==2 and delta['prior_send_settlements']==1
    assert delta['new_charge_nusd']==50
    assert delta['dispatches_by_model_key']=={'quality_v2':2}
    assert not delta['financial_authority']


def test_execution_recovery_keeps_baseline_and_zero_replay_charge(tmp_path):
    before=[row('old')];pin_start(tmp_path,before)
    assert pin_start(tmp_path,[*before,row('new')])==before
    assert for_run(tmp_path,before)['new_charge_nusd']==0
    assert for_run(tmp_path,[*before,row('new')])['new_dispatches']==1
    assert for_run(tmp_path/'unrecorded',before)['status']=='UNKNOWN_HISTORICAL_BASELINE_NOT_RECORDED'
