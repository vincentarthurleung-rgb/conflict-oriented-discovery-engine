"""Authentic evidence + SOFTWARE_FIXTURE native Atlas integration, no live reviews."""
from pathlib import Path
from copy import deepcopy
import json

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import select, func

from code_engine.system_b.annotation_schemas import get_schema, schema_for_item_type
from code_engine.system_b.explorer.auth import hash_password
from code_engine.system_b.explorer.explorer_server import create_app
from code_engine.system_b.persistence.database import create_atlas_engine, session_factory
from code_engine.system_b.persistence.models import (
    User, ReviewItem, Assignment, Annotation, AnnotationEvent, AuditEvent, Adjudication,
    GoldRecord, UserOnboardingAcknowledgement, EvaluationProject,
)
from code_engine.system_b.persistence.services.auth_service import load_identity
from code_engine.system_b.persistence.services.review_service import import_review_items, save_annotation, review_item_to_dict, StaleAnnotationRevision
from code_engine.system_b.persistence.services.assignment_service import create_project_with_assignments
from code_engine.system_b.persistence.services.agreement_service import compare_annotations
from code_engine.system_b.persistence.services.adjudication_service import submit_adjudication
from code_engine.system_b.persistence.services.gold_service import gold_readiness
from code_engine.system_b.persistence.services.candidate_review_staging import (
    VERSION, ITEM_TYPE, SCHEMA_ID, SESSION_KEY, MARKER, AUTHORITY,
    build_review_rows, validate_package, policy_identity, digest,
)

ROOT=Path(__file__).resolve().parents[1]
PASSWORD='SOFTWARE_FIXTURE_only_2026!'

def initialize_staging(directory):
    """Real existing services, file SQLite only inside marked fixture directory."""
    directory=Path(directory).resolve();directory.mkdir(parents=True,exist_ok=True)
    (directory/MARKER).write_text(VERSION+'\n')
    url='sqlite:///'+str(directory/'atlas_staging.sqlite')
    cfg=Config(str(ROOT/'alembic.ini'));cfg.set_main_option('sqlalchemy.url',url)
    # env.py prefers this environment value; it remains only in the child process.
    import os
    old=os.environ.get('ATLAS_DATABASE_URL');os.environ['ATLAS_DATABASE_URL']=url
    try:command.upgrade(cfg,'head')
    finally:
        if old is None:os.environ.pop('ATLAS_DATABASE_URL',None)
        else:os.environ['ATLAS_DATABASE_URL']=old
    factory=session_factory(create_atlas_engine(url));factory.configure(info={SESSION_KEY:True})
    rows=build_review_rows(
        ROOT/'runs/20261109_code_atlas_candidate_scientific_review_intake_offline/CANDIDATE_INTAKE_PREVIEW.json',
        ROOT/'runs/20261108_code_scientific_grounding_review_handoff_offline/REVIEW_RECORDS_PENDING.json',
        ROOT/'runs/20261108_code_owner_authorized_fmnt_genuine_v3_only_live_extraction/attempt/experimental_v3_core_http_body.bin')
    queue=directory/'fixture_import';queue.mkdir()
    (queue/'manual_review_queue.jsonl').write_text(''.join(json.dumps(r,ensure_ascii=False)+'\n' for r in rows))
    with factory.begin() as db:
        result=import_review_items(db,queue,namespace='pilot',import_run_id='SOFTWARE_FIXTURE_NATIVE_CANDIDATE_STAGING')
        users={}
        credential=hash_password(PASSWORD)
        for name,role in [('owner','owner'),('primary','reviewer'),('secondary','reviewer'),('adjudicator','adjudicator'),('outsider','reviewer')]:
            user=User(username='sfx_'+name,display_name='SOFTWARE_FIXTURE '+name,password_hash=credential,role=role,enabled=True)
            db.add(user);db.flush();users[name]=user.user_id
        owner=load_identity(db,users['owner'])
        project=create_project_with_assignments(db,owner=owner,name='SOFTWARE_FIXTURE candidate policy not approved',namespace='pilot',
            annotation_schema_version=SCHEMA_ID,primary_reviewer_user_id=users['primary'],secondary_reviewer_user_id=users['secondary'],
            adjudicator_user_id=users['adjudicator'],item_ids=[r['review_item_id'] for r in rows])
        schema=get_schema(SCHEMA_ID)
        for name in ['primary','secondary','adjudicator']:
            db.add(UserOnboardingAcknowledgement(user_id=users[name],project_id=project['project_id'],schema_id=schema.schema_id,
                instructions_version=schema.instructions_version,instructions_hash=schema.instructions_hash))
    return {'factory':factory,'url':url,'directory':directory,'rows':rows,'users':users,'project_id':project['project_id'],'queue':queue,'import_result':result}

def payload(row,label='ACCEPT',revision=0,disposition='submitted'):
    package=row['candidate_review'];i=package['preview_item'];anchors=[e['anchor']['anchor_id'] for e in i['evidence'].values()]
    fields={'final_label':label,'justification':'SOFTWARE_FIXTURE bounded evidence-review test; not a human scientific judgment.',
        'scientific_scope':'SOFTWARE_FIXTURE this exact candidate, parent and source only.',
        'evidence_anchor_ids':anchors if label!='ABSTAIN' else []}
    if label in {'ABSTAIN','UNCERTAIN'}:fields['abstention_or_uncertainty_reason']='SOFTWARE_FIXTURE '+('declines judgment' if label=='ABSTAIN' else 'engaged but unresolved evidence')
    return {'final_label':label,'structured_fields':fields,'response_origin':'SOFTWARE_FIXTURE','expected_revision':revision,'review_disposition':disposition}

def assignment(db,stage,index,name='primary'):
    return db.execute(select(Assignment).where(Assignment.project_id==stage['project_id'],
        Assignment.review_item_id==stage['rows'][index]['review_item_id'],Assignment.reviewer_user_id==stage['users'][name])).scalar_one()

def submit(db,stage,index,label='ACCEPT',name='primary',revision=0,disposition='submitted'):
    body=payload(stage['rows'][index],label,revision,disposition)
    body['assignment_id']=assignment(db,stage,index,name).assignment_id
    return save_annotation(db,review_item_id=stage['rows'][index]['review_item_id'],payload=body,
        identity=load_identity(db,stage['users'][name]),namespace='pilot')

@pytest.fixture
def stage(tmp_path):
    stage=initialize_staging(tmp_path/'SOFTWARE_FIXTURE_STAGE')
    yield stage
    stage['factory'].kw['bind'].dispose()

def test_draft_schema_and_policy_have_distinct_four_states():
    schema=schema_for_item_type(ITEM_TYPE)
    assert schema.schema_id==SCHEMA_ID and schema.definition['status']=='DRAFT_NOT_APPROVED'
    labels=next(f for f in schema.definition['fields'] if f['field_id']=='final_label')
    assert labels['allowed_values']==['ACCEPT','REJECT','ABSTAIN','UNCERTAIN']
    assert all(not f.get('gold_field') for f in schema.definition['fields'])
    assert schema.instructions_hash==policy_identity()['sha256']

def test_real_eight_import_assignment_and_form(stage):
    with stage['factory'].begin() as db:
        assert stage['import_result']['review_items_inserted']==8
        assert db.scalar(select(func.count()).select_from(ReviewItem))==8
        assert db.scalar(select(func.count()).select_from(Assignment))==24
        again=import_review_items(db,stage['queue'],namespace='pilot')
        assert again['review_items_unchanged']==8 and not again['warnings']
        for index,row in enumerate(stage['rows']):
            item=db.get(ReviewItem,row['review_item_id']);a=assignment(db,stage,index)
            rendered=review_item_to_dict(item,assignment=a,project=db.get(EvaluationProject,stage['project_id']))
            assert rendered['form_definition']['configured']
            refs=next(f['allowed_values'] for f in rendered['form_definition']['fields'] if f['field_id']=='evidence_anchor_ids')
            assert refs==[e['anchor']['anchor_id'] for e in row['candidate_review']['preview_item']['evidence'].values()]
            assert rendered['candidate_review']['preview_item']['candidate']['review_status']=='PENDING_REVIEW'

def test_all_eight_outcomes_persist_without_authority(stage):
    labels=['ACCEPT','REJECT','ABSTAIN','UNCERTAIN']*2
    with stage['factory'].begin() as db:
        for i,label in enumerate(labels):
            result=submit(db,stage,i,label)
            assert result['final_label']==label and result['status']=='submitted'
            assert result['structured_fields']['response_origin']=='SOFTWARE_FIXTURE'
            assert all(result['structured_fields'][key] is False for key in AUTHORITY)
        assert db.scalar(select(func.count()).select_from(AnnotationEvent))==8
        assert db.scalar(select(func.count()).select_from(GoldRecord))==0
        events=db.scalars(select(AuditEvent).where(AuditEvent.object_type=='annotation')).all()
        assert len(events)==8 and all(json.loads(e.metadata_json)['response_origin']=='SOFTWARE_FIXTURE' for e in events)

def test_native_revision_history_and_conflict(stage):
    with stage['factory'].begin() as db:
        a=submit(db,stage,0,disposition='draft')
        b=submit(db,stage,0,'REJECT',revision=1,disposition='draft')
        with pytest.raises(StaleAnnotationRevision):submit(db,stage,0,'ABSTAIN',revision=1,disposition='draft')
        c=submit(db,stage,0,'UNCERTAIN',revision=2)
        assert [a['revision'],b['revision'],c['revision']]==[1,2,3]
        events=db.scalars(select(AnnotationEvent).order_by(AnnotationEvent.new_revision)).all()
        assert [json.loads(e.full_snapshot_json)['final_label'] for e in events]==['ACCEPT','REJECT','UNCERTAIN']

def test_double_review_and_adjudication_not_gold(stage):
    with stage['factory'].begin() as db:
        row=stage['rows'][1];submit(db,stage,1,'ACCEPT')
        assert compare_annotations(db,project_id=stage['project_id'],review_item_id=row['review_item_id'])['status']=='waiting_for_second_annotation'
        body=payload(row,'UNCERTAIN');body['structured_gold']=body.pop('structured_fields')
        with pytest.raises(ValueError):submit_adjudication(db,identity=load_identity(db,stage['users']['adjudicator']),project_id=stage['project_id'],review_item_id=row['review_item_id'],payload=body)
        submit(db,stage,1,'ABSTAIN',name='secondary')
        assert compare_annotations(db,project_id=stage['project_id'],review_item_id=row['review_item_id'])['status']=='needs_adjudication'
        result=submit_adjudication(db,identity=load_identity(db,stage['users']['adjudicator']),project_id=stage['project_id'],review_item_id=row['review_item_id'],payload=body)
        adjudication=db.get(Adjudication,result['adjudication_id'])
        assert adjudication.final_label=='UNCERTAIN'
        assert json.loads(adjudication.structured_gold_json)['human_gold'] is False
        assert db.scalar(select(func.count()).select_from(GoldRecord))==0
        assert 'candidate_linkage_review_is_not_gold_eligible' in gold_readiness(db,project_id=stage['project_id'])['blocked_reasons']
        with pytest.raises(StaleAnnotationRevision):submit_adjudication(db,identity=load_identity(db,stage['users']['adjudicator']),project_id=stage['project_id'],review_item_id=row['review_item_id'],payload=body)

@pytest.mark.parametrize('fault',['unauthenticated','wrong_assignment','owner_role','closed_assignment','inactive_project','no_ack','wrong_instruction_ack','missing_revision','skip_instead_of_abstain','real_human_origin'])
def test_native_unauthorized_and_incomplete_attempts_fail_closed(stage,fault):
    with stage['factory'].begin() as db:
        row=stage['rows'][0];a=assignment(db,stage,0);identity=load_identity(db,stage['users']['primary']);body=payload(row);body['assignment_id']=a.assignment_id
        if fault=='unauthenticated':identity['authenticated']=False
        elif fault=='wrong_assignment':identity=load_identity(db,stage['users']['outsider'])
        elif fault=='owner_role':identity=load_identity(db,stage['users']['owner'])
        elif fault=='closed_assignment':a.status='submitted';db.flush()
        elif fault=='inactive_project':db.get(EvaluationProject,stage['project_id']).status='draft';db.flush()
        elif fault in ('no_ack','wrong_instruction_ack'):
            ack=db.execute(select(UserOnboardingAcknowledgement).where(UserOnboardingAcknowledgement.user_id==stage['users']['primary'])).scalar_one()
            if fault=='no_ack':db.delete(ack)
            else:ack.instructions_hash='stale'
            db.flush()
        elif fault=='missing_revision':body.pop('expected_revision')
        elif fault=='skip_instead_of_abstain':body['review_disposition']='skipped'
        elif fault=='real_human_origin':body['response_origin']='HUMAN'
        with pytest.raises((PermissionError,ValueError,StaleAnnotationRevision)):
            save_annotation(db,review_item_id=row['review_item_id'],payload=body,identity=identity,namespace='pilot')
        assert db.scalar(select(func.count()).select_from(Annotation))==0

@pytest.mark.parametrize('fault',['source','parent','endpoint','dose_scope','policy','HTTP_binding_omitted'])
def test_source_and_policy_tampering_rejected(stage,fault):
    p=deepcopy(stage['rows'][2]['candidate_review'])
    if fault=='source':p['preview_item']['source_identity']['pmcid']='SFX_WRONG'
    elif fault=='parent':p['preview_item']['candidate']['parent_native_V3_identity']='SFX_WRONG'
    elif fault=='endpoint':p['preview_item']['candidate']['target_endpoint_identity']='SFX_WRONG'
    elif fault=='dose_scope':p['preview_item']['candidate']['derived_scope']['effect_size_percent_raw']='45.00'
    elif fault=='HTTP_binding_omitted':p['inputs']={k:v for k,v in p['inputs'].items() if v!=p['preview_item']['source_identity']['genuine_V3_HTTP_sha256']}
    else:p['policy_identity']['sha256']='0'*64
    p['package_sha256']=digest({k:v for k,v in p.items() if k!='package_sha256'})
    with pytest.raises(ValueError):validate_package(p)

@pytest.mark.parametrize('key',list(AUTHORITY))
def test_authority_injection_rejected(stage,key):
    with stage['factory'].begin() as db:
        body=payload(stage['rows'][0]);body['assignment_id']=assignment(db,stage,0).assignment_id
        body['structured_fields'][key]=True
        with pytest.raises(ValueError):save_annotation(db,review_item_id=stage['rows'][0]['review_item_id'],payload=body,identity=load_identity(db,stage['users']['primary']),namespace='pilot')
        assert db.scalar(select(func.count()).select_from(Annotation))==0

def test_default_sessions_and_production_import_disabled(stage):
    factory=session_factory(stage['factory'].kw['bind'])
    with factory.begin() as db:
        with pytest.raises(PermissionError):import_review_items(db,stage['queue'],namespace='pilot')
    with stage['factory'].begin() as db:
        with pytest.raises(PermissionError):import_review_items(db,stage['queue'],namespace='production')

def test_agreement_does_not_require_or_generate_adjudication(stage):
    with stage['factory'].begin() as db:
        row=stage['rows'][0];submit(db,stage,0,'REJECT');submit(db,stage,0,'REJECT',name='secondary')
        assert compare_annotations(db,project_id=stage['project_id'],review_item_id=row['review_item_id'])['status']=='agreement'
        body=payload(row,'REJECT');body['structured_gold']=body.pop('structured_fields')
        with pytest.raises(ValueError):submit_adjudication(db,identity=load_identity(db,stage['users']['adjudicator']),project_id=stage['project_id'],review_item_id=row['review_item_id'],payload=body)

def make_test_app(stage):
    from code_engine.system_b.explorer.explorer_api import REQUIRED
    display=stage['directory']/'empty_display';display.mkdir(exist_ok=True)
    for name in REQUIRED:(display/name).write_text('')
    return create_app(stage['directory']/'empty_display',require_auth=True,testing=True,database_url=stage['url'],require_database=True,
        secret_key='SOFTWARE_FIXTURE_COOKIE_SECRET',candidate_review_fixture_staging=True)

def login(client,name='primary'):
    page=client.get('/login').get_data(as_text=True)
    token=page.split('name="csrf_token" value="',1)[1].split('"',1)[0]
    result=client.post('/login',data={'username':'sfx_'+name,'password':PASSWORD,'csrf_token':token})
    assert result.status_code==302
    with client.session_transaction() as session:token=session['csrf_token']
    return {'X-CSRF-Token':token}

def test_actual_authenticated_HTTP_save_and_409(stage):
    app=make_test_app(stage);client=app.test_client();headers=login(client)
    row=stage['rows'][0];rid=row['review_item_id']
    item=client.get('/api/review-item/'+rid).get_json()
    assert item['form_definition']['schema_id']==SCHEMA_ID
    body=payload(row,'ABSTAIN',disposition='draft');body['assignment_id']=item['assignment_id']
    first=client.post('/api/annotation/'+rid,json=body,headers=headers)
    assert first.status_code==200 and first.get_json()['final_label']=='ABSTAIN'
    second=client.post('/api/annotation/'+rid,json=body,headers=headers)
    assert second.status_code==409
    body['expected_revision']=1;body['review_disposition']='submitted'
    final=client.post('/api/annotation/'+rid,json=body,headers=headers)
    assert final.status_code==200 and final.get_json()['structured_fields']['human_gold'] is False
    other=app.test_client();login(other,'outsider')
    assert other.get('/api/review-item/'+rid).status_code==404

def test_staging_flag_cannot_enable_a_normal_app(stage):
    with pytest.raises(ValueError):create_app(stage['directory']/'empty',require_auth=True,testing=False,database_url=stage['url'],candidate_review_fixture_staging=True)

@pytest.mark.parametrize('fault',['blank_justification','unknown_anchor','uncertain_without_reason','blank_scientific_scope'])
def test_candidate_field_scientific_binding_controls(stage,fault):
    with stage['factory'].begin() as db:
        body=payload(stage['rows'][0],'UNCERTAIN');body['assignment_id']=assignment(db,stage,0).assignment_id
        if fault=='blank_justification':body['structured_fields']['justification']='   '
        elif fault=='unknown_anchor':body['structured_fields']['evidence_anchor_ids']=['SFX_WRONG_SOURCE_ANCHOR']
        elif fault=='uncertain_without_reason':body['structured_fields'].pop('abstention_or_uncertainty_reason')
        else:body['structured_fields']['scientific_scope']='   '
        with pytest.raises(ValueError):save_annotation(db,review_item_id=stage['rows'][0]['review_item_id'],payload=body,identity=load_identity(db,stage['users']['primary']),namespace='pilot')
        assert db.scalar(select(func.count()).select_from(Annotation))==0
