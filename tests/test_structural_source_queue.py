"""Unsupported source layouts are local pending work, never permission to send."""
import copy
import json

import pytest

from code_engine.fulltext.structural_table_source import TableProjectionReviewRequired
from code_engine.orchestration.pilot_budget import BudgetStop
from code_engine.orchestration.pilot_case import CaseIntegrity
from code_engine.research.adapters import _recover_source_views
from code_engine.research.exhaustive import _perform_paper
from code_engine.research.reconciliation import ledger_rows
from code_engine.research.work_queue import WorkQueue
from tests.test_paid_io_recovery import make_budget, request, no_network
from code_engine.research.storage import file_hash


def source(pmid):
    return {'identity':{'pmid':str(pmid)},'binding':{'source_sha256':str(pmid)*64}}


def test_layout_failure_retains_original_source_and_does_not_stop_other_sources(tmp_path,monkeypatch):
    from code_engine.research import blind_source_projection
    original=[source(1),source(2)];before=copy.deepcopy(original);seen=[]
    def project(spec,output_root,*,repository_root,structural_tables):
        assert structural_tables is True
        seen.append(spec['identity']['pmid'])
        if spec['identity']['pmid']=='1':raise TableProjectionReviewRequired('unsupported rowspan')
        return {**spec,'new_view':True}
    monkeypatch.setattr(blind_source_projection,'project_own_identity_source',project)
    selected=_recover_source_views(original,tmp_path,tmp_path)
    assert seen==['1','2'] and original==before
    assert selected[0]['binding']==original[0]['binding']
    assert selected[0]['source_projection_review']['scientific_authorization'] is False
    assert selected[1]['new_view'] is True


@pytest.mark.parametrize('error',[ValueError('source hash drift'),OSError('disk failed')])
def test_integrity_and_io_errors_are_not_relabelled_as_layout_review(tmp_path,monkeypatch,error):
    from code_engine.research import blind_source_projection
    def fail(*args,**kwargs):raise error
    monkeypatch.setattr(blind_source_projection,'project_own_identity_source',fail)
    with pytest.raises(type(error),match=str(error)):
        _recover_source_views([source(1)],tmp_path,tmp_path)


@pytest.mark.parametrize('text',['Figure 110.1234/own/fig-1Figure 1','labelPMC123'])
def test_concatenated_source_identity_is_pending_without_guessing_a_mask(tmp_path,monkeypatch,text):
    from code_engine.research import blind_source_projection
    article=tmp_path/'article.json'
    article.write_text(json.dumps({'sections':[{'text':text,'section_title':'Results'}]}))
    spec={'identity':{'doi':'10.1234/own','pmcid':'PMC123'},'article_path':str(article),
          'binding':{'source_sha256':file_hash(article)}}
    before=article.read_bytes()
    monkeypatch.setattr(blind_source_projection,'project_own_identity_source',lambda *a,**k:spec)
    selected=_recover_source_views([spec],tmp_path,tmp_path)
    assert selected[0]['source_projection_review']['reason']=='source_identifier_boundary_review_required'
    assert selected[0]['source_projection_review']['scientific_authorization'] is False
    assert article.read_bytes()==before


def test_boundary_review_never_hides_drifted_selected_source_bytes(tmp_path,monkeypatch):
    from code_engine.research import blind_source_projection
    article=tmp_path/'article.json';article.write_text('{"sections":[]}')
    spec={'identity':{'doi':'10.1234/own'},'article_path':str(article),
          'binding':{'source_sha256':'forged'}}
    monkeypatch.setattr(blind_source_projection,'project_own_identity_source',lambda *a,**k:spec)
    with pytest.raises(ValueError,match='selected_source_projection_hash_drift'):
        _recover_source_views([spec],tmp_path,tmp_path)


def pending_source():
    spec=source(1)
    spec['source_projection_review']={'schema_version':'structural_source_projection_review_v1',
        'source_sha256':spec['binding']['source_sha256'],'reason':'ambiguous table layout',
        'scientific_authorization':False}
    return spec


def test_pending_projection_sends_nothing_preserves_budget_and_other_paper_work(tmp_path):
    case,budget=make_budget(tmp_path);queue=WorkQueue(case/'queue.sqlite')
    key=queue.put('paper',pending_source());other=queue.put('paper',source(2))
    queue.claim('paper',2);before=ledger_rows(budget)
    def forbidden(*args):raise AssertionError('pending source must not reach any model or gate')
    assert _perform_paper(forbidden,pending_source(),case/'pending',queue=queue,
        identity=key,budget=budget,cid='CASE') is None
    queue.settle('paper',other,'DONE')
    assert queue.snapshot()['paper']=={'PENDING_REVIEW':1,'DONE':1}
    assert ledger_rows(budget)==before
    row=next(queue.rows('paper','PENDING_REVIEW'))
    assert json.loads(row['result'])['source_projection_review']['scientific_authorization'] is False


def test_unknown_send_still_globally_blocks_even_a_pending_layout(tmp_path):
    case,budget=make_budget(tmp_path);queue=WorkQueue(case/'queue.sqlite')
    spec=pending_source();key=queue.put('paper',spec);queue.claim('paper',1)
    _,_,logical,_=request(budget)
    rid=budget.reserve('CASE',logical,1,'quality_v2',100,10);budget.dispatch(rid)
    before=ledger_rows(budget)
    with pytest.raises(BudgetStop,match='UNKNOWN_SPEND'):
        _perform_paper(lambda *a:None,spec,case/'pending',queue=queue,
            identity=key,budget=budget,cid='CASE')
    assert queue.snapshot()['paper']=={'LEASED':1} and ledger_rows(budget)==before


def test_review_marker_cannot_replace_version_bound_source_evidence(tmp_path):
    case,budget=make_budget(tmp_path);queue=WorkQueue(case/'queue.sqlite')
    spec=pending_source();spec['source_projection_review']['source_sha256']='forged'
    key=queue.put('paper',spec);queue.claim('paper',1)
    with pytest.raises(CaseIntegrity,match='source_projection_review_binding_invalid'):
        _perform_paper(lambda *a:None,spec,case/'pending',queue=queue,
            identity=key,budget=budget,cid='CASE')


def test_source_parser_and_quote_guards_are_bound_to_scientific_runtime():
    from code_engine.research.machine_authority import runtime_inputs
    from code_engine.orchestration.pilot_dependencies import DEPENDENCIES
    inputs=runtime_inputs()
    for path in ('fulltext/structural_table_source.py','construction/source_quote_localization.py',
                 'research/adapters.py'):
        assert inputs['src/code_engine/'+path]
    assert 'fulltext/structural_table_source.py' in DEPENDENCIES['intake_routing_windows']
