import json
import re
import sqlite3
import time
import pytest
from moto import mock_aws
from server.app import create_app
from server.store import Catalog

AUTH = {'Authorization': 'Bearer ' + 'x'*32}
API = '/api/artifacts/sales'
PAYLOAD = {'html': '<html><head></head><body>BI</body></html>', 'queries': {'sales':'SELECT region FROM sales'}, 'refresh_minutes':1}

@pytest.fixture
def env(tmp_path, monkeypatch):
    src = tmp_path/'source.db'
    meta = 'sqlite:///' + str(tmp_path/'catalog.db')
    with sqlite3.connect(src) as c:
        c.execute('create table sales(region text)')
        c.execute('insert into sales values (?)', ('West</script>',))
    for k,v in dict(AWS_ACCESS_KEY_ID='testing', AWS_SECRET_ACCESS_KEY='testing', AWS_DEFAULT_REGION='us-east-1',
        S3_BUCKET='artifacts', CREATE_BUCKET='1', ARTIFACT_TOKEN='x'*32, PUBLIC_BASE_URL='http://localhost', DATABASE_URL=meta,
        SOURCE_DATABASE_URL=f'sqlite:///file:{src}?mode=ro&uri=true').items():
        monkeypatch.setenv(k,v)
    monkeypatch.delenv('S3_ENDPOINT_URL', raising=False)
    with mock_aws():
        app = create_app()
        yield app, app.test_client(), src, Catalog(meta)


def snap(client, link):
    res = client.get(link)
    assert res.status_code == 200 and 'sandbox allow-scripts;' in res.headers['Content-Security-Policy']
    return json.loads(re.search('id="artifact-data">(.*?)</script>', res.text)[1])


def test_workflow(env):
    app, c, src, catalog = env
    assert c.post(API, json=PAYLOAD).status_code == 401
    link = c.post(API, headers=AUTH, json=PAYLOAD).json['share_url']
    assert snap(c, link)['datasets']['sales'] == [{'region':'West</script>'}]
    with sqlite3.connect(src) as db:
        db.execute("update sales set region='East'")
    assert snap(c, link)['datasets']['sales'][0]['region'] != 'East'
    assert c.post(API+'/refresh').status_code == 401
    assert c.post(API+'/refresh', headers=AUTH).status_code == 200
    refreshed = snap(c, link)
    assert refreshed['datasets']['sales'][0]['region'] == 'East'
    with sqlite3.connect(src) as db:
        db.execute('drop table sales')
    catalog.save('sales', due=time.time()-1)
    app.extensions['refresh_due']()
    assert c.get(API, headers=AUTH).json['last_error']
    assert snap(c,link) == refreshed
    assert c.post(API+'/revoke',headers=AUTH).json['share_url'] is None
    assert c.get(link).status_code == 404
    new = c.post(API+'/share',headers=AUTH).json['share_url']
    assert new != link and snap(c,new) == refreshed


def test_schedule_and_invalid_publish(env):
    app,c,src,catalog = env
    link = c.post(API,headers=AUTH,json=PAYLOAD).json['share_url']
    initial = snap(c,link)
    catalog.save('sales', due=0.1)
    app.extensions['refresh_due']()
    assert snap(c,link)['refreshed_at'] != initial['refreshed_at']
    for sql in ('DELETE FROM sales', "ATTACH DATABASE ':memory:' AS other", 'SELECT 1; SELECT 2'):
        assert c.post(API,headers=AUTH,json={**PAYLOAD,'queries':{'bad':sql}}).status_code == 422
    assert snap(c,link)['datasets'] == initial['datasets']
    result = c.post(API,headers=AUTH,json={**PAYLOAD,'refresh_minutes':0}).json
    assert result['next_refresh_epoch'] is None and result['share_url'] == link
