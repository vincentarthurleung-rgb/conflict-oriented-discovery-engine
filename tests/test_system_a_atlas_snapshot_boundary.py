"""Atlas may read A snapshots; blind reviewers cannot access that endpoint."""
from code_engine.system_b.explorer.explorer_server import create_app
from code_engine.system_b.explorer.auth import hash_password
from code_engine.system_b.persistence.models import User
from tests.atlas_db_test_utils import atlas_fixture,migrate,session_for


def test_snapshot_read_auth_and_blind_review_boundary(tmp_path,monkeypatch):
    monkeypatch.setenv('SYSTEM_A_RESEARCH_ROOT',str(tmp_path/'research'))
    url='sqlite:///'+str(tmp_path/'atlas.db');migrate(url)
    Session=session_for(url)
    with Session.begin() as session:
        for role in ('researcher','reviewer','adjudicator'):
            session.add(User(username=role,display_name=role,password_hash=hash_password('correct horse battery staple'),role=role,enabled=True))
    kg=tmp_path/'kg';review=tmp_path/'review';atlas_fixture(kg,review)
    app=create_app(kg,review,require_auth=True,database_url=url,require_database=True,testing=True,secret_key='TEST_ONLY')
    assert app.test_client().get('/api/system-a-machine-results').status_code==401
    for role in ('researcher','reviewer','adjudicator'):
        client=app.test_client();page=client.get('/login').get_data(as_text=True)
        token=page.split('name="csrf_token" value="',1)[1].split('"',1)[0]
        assert client.post('/login',data={'username':role,'password':'correct horse battery staple','csrf_token':token}).status_code==302
        response=client.get('/api/system-a-machine-results')
        assert response.status_code==(200 if role=='researcher' else 403)
        if role=='researcher':
            assert response.json['system_b_decision_inputs'] is False
            assert client.post('/api/system-a-machine-results').status_code==405
