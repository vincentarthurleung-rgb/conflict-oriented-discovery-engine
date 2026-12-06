"""Natural-language runner, actual acquisition and gates, fake external bytes."""
import copy
import json
import urllib.parse
import pytest

from code_engine.research.runner import ResearchRunner
from code_engine.research.machine_policy import POLICY_V2
from code_engine.research.storage import atomic,digest
from tests.test_research_exhaustive import exhaustive_controls,no_real_network
from tests.test_unified_research_cli import ExternalTransport,config
from tests.test_prospective_acquisition_integration_offline import SyntheticTransport


class SixSources(ExternalTransport):
    def __init__(self):self.sends=[];self.metadata_calls=0;self.http_calls=0
    def search_page(self,query,*,cursor,page_size):
        end=min(6,cursor+page_size)
        return {'records':[{'pmid':str(880000000+i)} for i in range(cursor,end)],'total':6,'next_cursor':end if end<6 else None}
    def metadata(self,record):
        self.metadata_calls+=1;p=record['pmid']
        return {'pmid':p,'pmcid':'PMC'+p,'doi':'10.9999/answer-test-'+p,
            'title':'SYNTHETIC androgen receptor skeletal muscle regeneration fixture',
            'publication_types':['Journal Article'],'correction_relationships':[]}
    def open(self,url,*,timeout):
        self.http_calls+=1;params=urllib.parse.parse_qs(urllib.parse.urlparse(url).query)
        if 'esearch' in url:
            import re
            key=re.search(r'\d+',params['term'][0])[0]
            data=json.dumps({'esearchresult':{'count':'1','retstart':'0','retmax':'1','idlist':[key]}}).encode()
        else:
            key=params['id'][0].removeprefix('PMC')
            data=f'''<article article-type="research-article" xmlns:xlink="http://www.w3.org/1999/xlink"><front><article-meta><article-id pub-id-type="pmc">PMC{key}</article-id><article-id pub-id-type="pmid">{key}</article-id><article-id pub-id-type="doi">10.9999/answer-test-{key}</article-id><title-group><article-title>Hidden engineering title</article-title></title-group><permissions><license xlink:href="https://creativecommons.org/licenses/by/4.0/"/></permissions></article-meta></front><body><sec><title>Methods</title><p>Androgen receptor was studied in skeletal muscle regeneration using an explicit synthetic engineering fixture.</p></sec><sec><title>Results</title><p>The source reports a synthetic engineering result for validating processing without inventing scientific authorization.</p></sec></body></article>'''.encode()
        return SyntheticTransport([data]).open(url,timeout=timeout)


def test_real_v2_first_five_stop_and_resume_preserve_remaining_queue_and_budget(tmp_path,monkeypatch):
    cfg,values=config(tmp_path)
    values['models']['machine_scientific_review']=copy.deepcopy(values['models']['experimental_v3_core'])
    values['scientific_policy']={'id':POLICY_V2['id'],'sha256':digest(POLICY_V2)};atomic(cfg,values)
    transport=SixSources();monkeypatch.setattr('code_engine.research.runner.get_transport',lambda *a,**kw:transport)
    runner=ResearchRunner(tmp_path/'research','CASE')
    run=runner.store.create('androgen receptor affects skeletal muscle regeneration',exhaustive_controls(
        execution_profile='machine-reviewed-v2',execution_config=str(cfg),offline_recording=str(tmp_path/'recording.json')))
    report=runner.execute(run);summary=report['exhaustive']
    assert summary,report
    assert summary['counts']['download_success']==6
    assert summary['queue']['paper']=={'DONE':5,'PENDING':1},summary
    assert summary['answer_pilot']['status']=='BLOCKED'
    assert 'no_current_A_reviewed_experimental_facts' in summary['answer_pilot']['blockers']
    assert not report['question_evidence_answer']['evidence_rows']
    assert report['question_evidence_answer']['answer_status']=='INSUFFICIENT_EVIDENCE'
    assert report['question_evidence_answer']['coverage']['status']=='PARTIAL_OR_BLOCKED'
    assert (run/'question_evidence_answer.json').is_file() and (run/'question_evidence_answer.md').is_file()
    sends=len(transport.sends);cost=report['costs']['settled_nusd']
    _,resumed=runner.resume(run)
    assert len(transport.sends)==sends and resumed['costs']['settled_nusd']==cost
    assert resumed['exhaustive']['queue']['paper']=={'DONE':5,'PENDING':1}
    assert resumed['exhaustive']['work_directory']==summary['work_directory']
    answer_path=run/'question_evidence_answer.md'
    answer_path.write_text(answer_path.read_text()+'\nFORGED UNSUPPORTED CLAIM\n')
    with pytest.raises(ValueError,match='sealed_question_answer_artifact_drift'):
        runner.report(run)
