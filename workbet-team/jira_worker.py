"""Opt-in worker for one explicitly configured Jira project and Workbet workspace."""
import os, time, json, urllib.request, urllib.error, re
from datetime import datetime, timezone, timedelta
from http.cookiejar import CookieJar
from app import jira_get
base=os.environ.get('WORKBET_URL','http://127.0.0.1:8000')
project=os.environ['JIRA_PROJECT_KEY']
if not re.fullmatch(r'[A-Z][A-Z0-9_]*',project): raise ValueError('Invalid Jira project key')
client=urllib.request.build_opener(urllib.request.HTTPCookieProcessor(CookieJar()))
def call(path,data=None):
    req=urllib.request.Request(base+'/api'+path,data=json.dumps(data).encode() if data is not None else None,headers={'Content-Type':'application/json','X-Workbet-Request':'1'})
    with client.open(req,timeout=30) as r: return json.load(r)
def login(): call('/login',{'email':os.environ['WORKBET_ADMIN_EMAIL'],'password':os.environ['WORKBET_ADMIN_PASSWORD']})
login()
while True:
    try:
        w=call('/workspace'); assert w['jira_enabled'],'Jira is not enabled for this workspace'
        existing={t['external'] for t in w['tasks'] if t['source']=='jira'}; page_token=None
        while True:
            params={'jql':f'project = {project} AND created >= -1d AND statusCategory != Done ORDER BY created DESC','fields':'summary,status','maxResults':50}
            if page_token: params['nextPageToken']=page_token
            page=jira_get('search/jql',params)
            for i in page.get('issues',[]):
                if i['key'] not in existing:
                    deadline=(datetime.now(timezone.utc)+timedelta(minutes=int(os.environ.get('WORKBET_DEADLINE_MINUTES','60')))).isoformat()
                    try: call('/jira/import',{'key':i['key'],'deadline':deadline,'policy':'early_done'}); existing.add(i['key']); print('Imported',i['key'],flush=True)
                    except urllib.error.HTTPError as e: print('Import failed:',i['key'],e.code,flush=True)
            page_token=page.get('nextPageToken')
            if not page_token: break
        for t in call('/workspace')['tasks']:
            if t['source']=='jira' and t['market_status']=='OPEN':
                try: call('/jira/'+t['id']+'/sync',{})
                except urllib.error.HTTPError as e: print('Sync failed:',t['external'],e.code,flush=True)
    except urllib.error.HTTPError as e:
        if e.code==401: login()
        else: print('Worker HTTP error',e.code,flush=True)
    except Exception as e: print('Worker error',type(e).__name__,flush=True)
    time.sleep(max(5,int(os.environ.get('WORKBET_POLL_SECONDS','5'))))
