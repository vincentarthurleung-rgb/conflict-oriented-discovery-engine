"""Actual verified adapters recover existing slots; forbidden journals stay shut."""
import json
from pathlib import Path
import pytest
from code_engine.acquisition.pilot_corpus import PilotCorpus
from code_engine.research.adapters import DevelopmentSources
from code_engine.research.storage import DownloadLedger
from code_engine.research.acquisition_coordinator import recover_sources,source_support_inventory
from code_engine.research.blind_source_projection import recover_verified_handoff
from tests.test_acquisition_recovery_targeted import actual_config
from tests.test_public_oa import META,Transport,no_real_network


def corpus(tmp_path,metadata,error,artifact=None):
    c=PilotCorpus(tmp_path/'corpus.sqlite',seen=DevelopmentSources(),client=None,
        relevance=lambda *_:{'eligible':None,'reason':'Retain unknown'},acquire=lambda *_:pytest.fail('not normal download'),include_uncertain=True)
    c.freeze_case({'case_id':'CASE','queries':[{'query_id':'q'}],'inclusion_criteria':['source review'],'exclusion_criteria':['source gates']})
    key='metadata:'+str(metadata['pmid'])
    with c.tx() as db:
        db.execute('INSERT INTO papers VALUES(?,?,?,?,?)',(key,json.dumps(metadata),'failed' if error else 'unavailable',json.dumps(artifact) if artifact else None,error))
        db.execute('INSERT INTO membership VALUES(?,?,?,?,?)',('CASE',key,'uncertain','Unknown endpoint','["q"]'))
        db.execute('INSERT INTO resolution VALUES(?,?,?,?,?,?,?)',('CASE','q',0,0,key,'uncertain','original'))
    return c


@pytest.mark.parametrize('pmid',['29163752','26419945'])
def test_existing_unknown_slot_recovers_from_actual_handoff_once(tmp_path,pmid):
    cfg,token,pilot=actual_config(pmid)
    metadata=json.loads((pilot/'source_identity.json').read_text())
    c=corpus(tmp_path,metadata,'ValueError:source identifier in model-visible construction evidence')
    ledger=DownloadLedger(tmp_path/'downloads.sqlite',None)
    key,_=ledger.reserve(metadata);ledger.unknown(key)
    calls=[]
    class Acquirer:
        root=pilot.parent
        def recover_local(self,meta):
            calls.append(meta)
            return recover_verified_handoff(cfg,token,tmp_path/'derived')
        def __call__(self,*_):pytest.fail('Original journal must not be resent')
    result=recover_sources(c,ledger,'CASE',tmp_path,Acquirer())
    assert result['rows'][0]['status']=='RECOVERED_AVAILABLE'
    assert ledger.snapshot()['counts']=={'AVAILABLE':1}
    selected=list(c.selected('CASE'));assert len(selected)==1
    assert selected[0]['identity']['pmid']==pmid
    assert selected[0]['binding']['blinding_character_map']
    assert recover_sources(c,ledger,'CASE',tmp_path,Acquirer())['rows']==[]
    assert len(calls)==1
    with c.tx() as db:
        assert db.execute('SELECT decision,reason FROM resolution').fetchone()[:]==('uncertain','original')


def test_unsupported_current_adapter_recovers_verified_public_jats_without_fake_pmc(tmp_path):
    old={'status':'unavailable','reason':'Current verified OA/JATS adapter requires PMID, PMCID and DOI; publisher-only access not implemented'}
    c=corpus(tmp_path,META,None,old)
    ledger=DownloadLedger(tmp_path/'downloads.sqlite',None)
    key,_=ledger.reserve(META);ledger.settle(key,old)
    class Acquirer:
        root=tmp_path/'sources'
        def __call__(self,*_):pytest.fail('No invented PMCID/PMC journal')
    result=recover_sources(c,ledger,'CASE',tmp_path,Acquirer(),fetch=Transport())
    assert result['rows'][0]['status']=='RECOVERED_AVAILABLE'
    source=next(c.selected('CASE'))
    assert source['identity']['pmcid'] is None
    assert source['binding']['verification_basis']=='public_oa_primary_identity_license_body_and_source_pins_v1'
    assert ledger.snapshot()['success_count']==1
    with c.tx() as db:assert json.loads(db.execute('SELECT metadata FROM papers').fetchone()[0])==META


def test_prohibited_journal_and_correction_are_projected_without_fetch(tmp_path):
    meta={**META,'pmcid':'PMC123'}
    c=corpus(tmp_path,meta,'Source transport/technical failure')
    ledger=DownloadLedger(tmp_path/'downloads.sqlite',None)
    key,_=ledger.reserve(meta);ledger.settle(key,{'status':'failed','reason':'technical failure'})
    journal=tmp_path/'sources'/meta['pmid']/'journal';journal.mkdir(parents=True)
    (journal/'request_manifest.json').write_text('{}')
    class Acquirer:
        root=tmp_path/'sources'
        def __call__(self,*_):pytest.fail('Prohibited refetch')
    result=recover_sources(c,ledger,'CASE',tmp_path,Acquirer(),fetch=lambda *_:pytest.fail('No network'))
    assert result['rows'][0]['status']=='SOURCE_RECOVERY_AUTHORITY_REQUIRED'
    assert ledger.snapshot()['success_count']==0


def test_unconfigured_and_pdf_only_sources_remain_explicitly_incomplete():
    inventory={'dispositions':[{'provider':'unpaywall','status':'provider_not_configured'}],
               'candidates':[{'status':'format_unsupported','content_type':'application/pdf'}]}
    artifact=json.dumps({'status':'unavailable','public_oa_inventory':inventory})
    result=source_support_inventory({'papers':[{'paper_key':'a','status':'unavailable','artifact':artifact},
        {'paper_key':'b','status':'available','artifact':artifact}]})
    assert result['unsupported_or_unconfigured_papers']==1
    assert result['pending'][0]['reasons']==['format_unsupported','provider_not_configured']
    assert not result['scientific_exclusion']


def test_missing_identity_and_erratum_relation_are_pending_not_exhausted():
    result=source_support_inventory({'papers':[
        {'paper_key':'a','status':'ineligible','artifact':json.dumps({'reason':'Existing gate: CORRECTION_REFERENCE_UNRESOLVED'})},
        {'paper_key':'b','status':'unavailable','artifact':json.dumps({'public_oa_inventory':{'dispositions':[{'provider':'public_oa','status':'doi_unavailable'}]}})}]})
    assert result['unsupported_or_unconfigured_papers']==2


def test_only_pre_network_legacy_dns_failure_gets_one_version_bound_lookup_recovery(tmp_path):
    old={'status':'failed','reason':'OFFICIAL_IDENTITY_REVIEW_REQUIRED','public_oa_inventory':{
        'identifier_status':'rejected','dispositions':[{'provider':'ncbi_idconv','status':'rejected','reason':'ValueError:non_public_dns_address'}]}}
    c=corpus(tmp_path,META,'OFFICIAL_IDENTITY_REVIEW_REQUIRED',old)
    ledger=DownloadLedger(tmp_path/'downloads.sqlite',None)
    key,_=ledger.reserve(META);ledger.settle(key,old)
    from code_engine.research.storage import digest,canonical
    previous={'paper_key':'metadata:'+META['pmid'],'original_metadata_sha256':digest(META),'status':'failed','artifact':old}
    with c.tx() as db:
        db.execute('CREATE TABLE source_recovery_projection(case_id TEXT,paper_key TEXT,payload TEXT,PRIMARY KEY(case_id,paper_key))')
        db.execute('INSERT INTO source_recovery_projection VALUES(?,?,?)',('CASE',previous['paper_key'],canonical(previous)))
    class Acquirer:
        root=tmp_path/'sources'
        def __call__(self,*_):pytest.fail('No PMC journal issued')
    result=recover_sources(c,ledger,'CASE',tmp_path,Acquirer(),fetch=Transport())
    assert result['rows'][0]['status']=='RECOVERED_AVAILABLE'
    assert result['rows'][0]['previous_projection_sha256']==digest(previous)
    assert recover_sources(c,ledger,'CASE',tmp_path,Acquirer(),fetch=lambda *_:pytest.fail('No duplicate lookup'))['rows']==[]
    with c.tx() as db:
        assert db.execute('SELECT count(*) FROM source_lookup_recovery_attempts').fetchone()[0]==1
        assert json.loads(db.execute('SELECT payload FROM source_recovery_history').fetchone()[0])==previous
