import os,tempfile
from datetime import datetime,timezone,timedelta
from fastapi.testclient import TestClient
os.environ['WORKBET_DB']=tempfile.mktemp(suffix='.db')
from app import app,db

def test_team_flow():
    a,b,c=TestClient(app),TestClient(app),TestClient(app)
    headers={'X-Workbet-Request':'1'}
    def post(client,path,data,h=headers):
        r=client.post('/api'+path,json=data,headers=h); assert r.status_code==200,r.text; return r.json()
    def reg(client,name,email,company='',invite=''):
        return post(client,'/register',dict(name=name,email=email,password='example-pass-123',company=company,invite=invite))
    admin=reg(a,'QA Admin','qa-admin@example.test','QA workspace'); ws=a.get('/api/workspace').json(); assert len(ws['members'])==1
    reg(b,'QA Member','qa-member@example.test',invite=ws['org']['invite']); reg(c,'Other Admin','other@example.test','Other workspace')
    agent=post(a,'/agents',{'name':'QA Agent'}); agent_h={'Authorization':'Bearer '+agent['api_key']}
    t=post(a,'/tasks',{'title':'Test deliverable','owner':admin['id'],'deadline':(datetime.now(timezone.utc)+timedelta(hours=1)).isoformat(),'policy':'early_done'})['id']
    assert c.post('/api/tasks/'+t+'/quote',json={'outcome':'YES','shares':5},headers=headers).status_code==404
    assert a.post('/api/tasks/'+t+'/quote',json={'outcome':'YES','shares':5},headers=headers).status_code==403
    q=post(b,'/tasks/'+t+'/quote',{'outcome':'YES','shares':5}); assert 0.62<q['probability']<0.63
    order={'outcome':'YES','shares':5,'limit_cents':q['cents'],'order_id':'qa-1'}
    post(b,'/tasks/'+t+'/trade',order); post(b,'/tasks/'+t+'/trade',order)
    assert b.get('/api/workspace').json()['me']['balance']==100000-q['cents']
    post(b,'/tasks/'+t+'/forecast',{'probability':.8,'evidence':'test human evidence'}); post(c,'/tasks/'+t+'/forecast',{'probability':.7,'evidence':'test agent evidence'},agent_h)
    post(a,'/tasks/'+t+'/status',{'status':'DONE','evidence':'test verified completion'}); post(a,'/tasks/'+t+'/status',{'status':'DONE','evidence':'duplicate event'})
    ws=b.get('/api/workspace').json(); assert ws['me']['balance']==100000-q['cents']+500; assert ws['tasks'][0]['winner']=='YES'; assert abs(ws['stats'][0]['brier']-.04)<1e-9; assert abs(ws['stats'][1]['brier']-.09)<1e-9; assert ws['usage_7d']=={'human':2,'agent':1}; assert abs(ws['model_stats'][0]['brier']-.09)<1e-9
    assert c.get('/api/workspace').json()['tasks']==[]
    t2=post(a,'/tasks',{'title':'Deadline test','deadline':(datetime.now(timezone.utc)+timedelta(hours=1)).isoformat()})['id']
    with db() as conn: conn.execute('UPDATE tasks SET deadline=0 WHERE id=?',(t2,))
    assert a.get('/api/workspace').json()['tasks'][0]['winner']=='NO'
