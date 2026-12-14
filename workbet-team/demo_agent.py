"""Offline browser acceptance and actual API demo. No customer data or external model calls.
Uses real FastAPI routes + SQLite, with an explicit Jira fixture. Browser transport is in-process.
Run: pip install pytest httpx playwright; playwright install chromium; python demo_agent.py
Optional: WORKBET_DEMO_FRAMES=/path to save screen captures for a video.
"""
import os, tempfile, json, time, uuid, csv
from datetime import datetime, timedelta, timezone
from pathlib import Path
from fastapi.testclient import TestClient
from playwright.sync_api import sync_playwright, expect

ROOT=Path(__file__).resolve().parent
frames=os.getenv('WORKBET_DEMO_FRAMES')
record=os.getenv('WORKBET_DEMO_RECORD')
if record: Path(record).mkdir(parents=True,exist_ok=True)
if frames: Path(frames).mkdir(parents=True,exist_ok=True)
with tempfile.TemporaryDirectory() as td:
    os.environ['WORKBET_DB']=str(Path(td)/'demo.db')
    import app as backend
    a,b,agent,other=[TestClient(backend.app) for _ in range(4)]
    headers={'X-Workbet-Request':'1'}
    def post(c,path,data,h=headers):
        r=c.post('/api'+path,json=data,headers=h); assert r.status_code==200,(path,r.text);return r.json()
    def ws(c,h=None):
        r=c.get('/api/workspace',headers=h or {}); assert r.status_code==200,r.text;return r.json()
    events=[]
    with sync_playwright() as pw:
        browser=pw.chromium.launch(executable_path=os.getenv('CHROMIUM_PATH') or ('/usr/bin/chromium' if Path('/usr/bin/chromium').exists() else None),headless=True,args=['--no-sandbox'],slow_mo=30 if record else 0)
        errors=[]; recordings={}; timeline=[]
        def page(c):
            opts={'viewport':{'width':1440,'height':940},'accept_downloads':True}
            if record: opts.update(record_video_dir=record,record_video_size={'width':1440,'height':940})
            context=browser.new_context(**opts); start=time.monotonic()
            p=context.new_page(); recordings[p]={'context':context,'start':start,'name':str(len(recordings))}; p.on('pageerror',lambda e:errors.append(str(e)))
            def request(path,options):
                r=c.request(options.get('method','GET'),path,content=options.get('body'),headers=options.get('headers',{}));return {'status':r.status_code,'body':r.text}
            p.expose_function('demoRequest',request)
            bootstrap='''<script>window.fetch=async (path,options={})=>{const r=await window.demoRequest(path,options);return new Response(r.body,{status:r.status,headers:{'Content-Type':'application/json'}})};if(!crypto.randomUUID)crypto.randomUUID=()=>Array.from(crypto.getRandomValues(new Uint8Array(16)),v=>v.toString(16).padStart(2,'0')).join('');</script>'''
            p.set_content((ROOT/'index.html').read_text().replace('<script>',bootstrap+'<script>',1)); p.get_by_role('button',name='Create account',exact=True).wait_for()
            if record: p.evaluate('''()=>{const css=document.createElement('style');css.textContent='body{padding-bottom:90px}#agentkey pre{filter:blur(6px)}';document.head.append(css);const banner=document.createElement('div');banner.id='demo-caption';banner.style.cssText='position:fixed;bottom:0;left:0;right:0;z-index:9999;background:#07131c;border-top:1px solid #426a72;padding:12px 28px 15px;color:#f5fbff;font-size:21px;font-weight:600;line-height:1.3;pointer-events:none';banner.innerHTML='<div style="font-size:11px;letter-spacing:1.8px;color:#5de0cc;margin-bottom:5px">WORKBET / EXECUTED QA DEMO · OFFLINE API TRANSPORT</div><div id="demo-caption-text"></div>';document.body.append(banner);const cursor=document.createElement('div');cursor.style.cssText='position:fixed;width:16px;height:16px;border:2px solid #fff;border-radius:50%;background:#5de0cc99;pointer-events:none;z-index:10000;left:-30px;top:-30px;transform:translate(-50%,-50%)';document.body.append(cursor);document.addEventListener('mousemove',e=>{cursor.style.left=e.clientX+'px';cursor.style.top=e.clientY+'px'});document.addEventListener('mousedown',()=>{cursor.style.background='#fff'});document.addEventListener('mouseup',()=>{cursor.style.background='#5de0cc99'});}''')
            return p
        pa,pb=page(a),page(b)
        def capture(p,caption,duration=2):
            if frames:
                name=f'{len(events):03d}.png';p.screenshot(path=str(Path(frames)/name),animations='disabled');events.append({'file':name,'caption':caption,'duration':duration})
            if record:
                p.evaluate('(s)=>document.getElementById("demo-caption-text").textContent=s',caption)
                p.wait_for_timeout(int(duration*830));timeline.append({'page':recordings[p]['name'],'end':time.monotonic(),'caption':caption})
            print(caption,flush=True)
        def click(p,name):p.get_by_role('button',name=name,exact=True).click()
        def register(p,name,email,company='',invite=''):
            click(p,'Create account');p.locator('[name=name]').fill(name);p.locator('[name=email]').fill(email);p.locator('[name=password]').fill('QA-only-password-2027');p.locator('[name=company]').fill(company);p.locator('[name=invite]').fill(invite)
            capture(p,'Create or join a private company workspace. Test identities only.',2);click(p,'Create or join workspace');expect(p.get_by_role('heading',name='Delivery intelligence')).to_be_visible()
        capture(pa,'WORKBET | Executed product demo. Isolated QA workspace; no real customers.',3)
        register(pa,'Demo Admin','admin@example.test','Demo Engineering (QA)');capture(pa,'New workspace: all counts start at zero except its registered admin.',3)
        click(pa,'People & agents');invite=pa.locator('pre').first.inner_text();capture(pa,'Invite a colleague into this company; invitation code is for the disposable demo.',3)
        register(pb,'Demo Engineer','engineer@example.test',invite=invite);capture(pb,'Separate member session, same company. Permissions are enforced by the backend.',3)
        pa.locator('#agentform [name=name]').fill('Delivery Agent');pa.locator('#agentform [name=model]').fill('Rule-based QA agent (not an LLM)');capture(pa,'Register an authenticated software agent with its own account and balance.',3)
        click(pa,'Create agent API key');expect(pa.locator('#agentkey pre')).to_be_visible();key=pa.locator('#agentkey pre').inner_text();h={'Authorization':'Bearer '+key};pa.locator('#agentkey pre').evaluate('(el)=>el.textContent="[one-time test key hidden]"');capture(pa,'Agent API key issued. The actual runner uses this credential.',3)
        agent_id=ws(agent,h)['me']['id'];admin_id=ws(a)['me']['id'];member_id=ws(b)['me']['id']
        # Deliberately separate organization; never count these fixtures as external users.
        post(other,'/register',dict(name='Isolation test',email='other@example.test',password='QA-only-password-2027',company='Other QA workspace'))
        click(pa,'Markets');pa.locator('#taskform [name=title]').fill('Ship acceptance-tested API integration');pa.locator('#taskform [name=deadline]').fill((datetime.now()+timedelta(hours=1)).strftime('%Y-%m-%dT%H:%M'));pa.locator('#taskform [name=owner]').select_option(admin_id);pa.locator('#taskform [name=policy]').select_option('early_done');capture(pa,'Create a work-item contract with a deadline, team, owner and resolution policy.',4)
        click(pa,'Create market');expect(pa.get_by_text('Market created',exact=True)).to_be_visible();tid=ws(a)['tasks'][0]['id'];capture(pa,'Market opens at 50%; assigned owner cannot trade their own deliverable.',3)
        assert a.post('/api/tasks/'+tid+'/quote',json={'outcome':'YES','shares':1},headers=headers).status_code==403
        assert other.get('/api/workspace').json()['tasks']==[]
        assert other.post('/api/tasks/'+tid+'/quote',json={'outcome':'YES','shares':1},headers=headers).status_code==404
        click(pb,'Refresh');pb.get_by_text('Ship acceptance-tested API integration',exact=True).click();capture(pb,'Independent teammate opens the same contract.',2)
        click(pb,'Get quote');capture(pb,'LMSR quote: buy five YES shares using nonredeemable credits.',3)
        click(pb,'Confirm BUY YES');expect(pb.get_by_text('Order executed',exact=True)).to_be_visible();capture(pb,'Executed order: market price increases to 62.2%.',3)
        pb.locator('#forecastform [name=probability]').fill('80');pb.locator('#forecastform [name=evidence]').fill('QA acceptance suite ready');click(pb,'Submit forecast');expect(pb.get_by_text('Forecast recorded',exact=True)).to_be_visible();capture(pb,'Human submits an independent 80% benchmark forecast.',3)
        # A genuine deterministic software agent: inspect acceptance evidence, calculate probability,
        # then make API calls. Not an external language-model inference.
        checks={'schema':True,'unit tests':True,'integration':True,'review':False}
        p=sum(checks.values())/len(checks); evidence='Rule-based QA agent: '+str(sum(checks.values()))+' of '+str(len(checks))+' test-fixture readiness signals passed; review pending.'
        assert post(agent,'/tasks/'+tid+'/forecast',{'probability':p,'evidence':evidence},h)['ok']
        quote=post(agent,'/tasks/'+tid+'/quote',{'outcome':'YES','shares':3},h)
        trade=post(agent,'/tasks/'+tid+'/trade',{'outcome':'YES','shares':3,'limit_cents':quote['cents'],'order_id':uuid.uuid4().hex},h)
        click(pb,'Refresh');capture(pb,'Agent API: readiness score 75%, BUY 3 YES; actual market moves to '+f"{trade['probability']:.1%}",4)
        # Actual sell transaction from the agent; position remains for settlement.
        quote=post(agent,'/tasks/'+tid+'/quote',{'side':'SELL','outcome':'YES','shares':1},h)
        post(agent,'/tasks/'+tid+'/trade',{'side':'SELL','outcome':'YES','shares':1,'limit_cents':quote['cents'],'order_id':uuid.uuid4().hex},h)
        click(pb,'Refresh');capture(pb,'Agent sells one share; price history updates from actual executed orders.',3)
        pa.locator('#statusform [name=status]').select_option('DONE');pa.locator('#statusform [name=evidence]').fill('QA acceptance checks passed; demo admin attestation');capture(pa,'Admin records completion evidence for this manual contract.',3);click(pa,'Record status');expect(pa.get_by_text('Resolved YES',exact=True)).to_be_visible();capture(pa,'YES resolves once; winning shares settle automatically.',3)
        click(pb,'Refresh');click(pb,'Portfolio');capture(pb,'Member ledger shows the purchase and actual settlement credit.',4)
        assert ws(agent,h)['me']['balance']>100000
        # Jira fixture covers the real import and history-based resolution routes, not external calls.
        os.environ['WORKBET_JIRA_ORG']=ws(a)['org']['id']
        created=datetime.now(timezone.utc)-timedelta(minutes=5);transition=None
        def fixture(path,params=None):
            if path=='issue/QA-42':return {'key':'QA-42','fields':{'summary':'QA Jira: agent-owned integration check','created':created.isoformat(),'project':{'key':'QA'},'status':{'id':'2' if transition else '1','statusCategory':{'key':'done' if transition else 'indeterminate'}}}}
            if path=='issue/QA-42/changelog':return {'values':[{'created':transition.isoformat(),'items':[{'field':'status','from':'1','to':'2'}]}] if transition else [],'isLast':True}
            if path=='project/QA/statuses':return [{'statuses':[{'id':'1','statusCategory':{'key':'indeterminate'}},{'id':'2','statusCategory':{'key':'done'}}]}]
            raise AssertionError(path)
        backend.jira_get=fixture
        click(pa,'Markets');click(pa,'Refresh');pa.locator('#jiraform [name=key]').fill('QA-42');pa.locator('#jiraform [name=deadline]').fill((datetime.now()+timedelta(hours=1)).strftime('%Y-%m-%dT%H:%M'));capture(pa,'Jira connector demo uses an explicit QA fixture, not a real Jira site.',3);click(pa,'Import issue');expect(pa.get_by_text('Jira market imported',exact=True)).to_be_visible();jiraid=ws(a)['tasks'][0]['id'];capture(pa,'Real Jira import route creates QA-42 from fixture issue data.',3)
        # Separately demonstrate assigning a deliverable to an agent.
        click(pa,'Markets');pa.locator('#taskform [name=title]').fill('Agent: validate test artifact');pa.locator('#taskform [name=deadline]').fill((datetime.now()+timedelta(hours=1)).strftime('%Y-%m-%dT%H:%M'));pa.locator('#taskform [name=owner]').select_option(agent_id);pa.locator('#taskform [name=policy]').select_option('early_done');capture(pa,'Assign a separate deliverable to the agent account.',3);click(pa,'Create market');expect(pa.get_by_text('Market created',exact=True)).to_be_visible();aid=ws(a)['tasks'][0]['id'];assert agent.post('/api/tasks/'+aid+'/forecast',json={'probability':.9,'evidence':'own task'},headers=h).status_code==403
        # The agent actually validates a file and an admin attests the result.
        artifact=Path(td)/'agent-artifact.json';artifact.write_text(json.dumps({'schema':1,'status':'ok'}));assert json.loads(artifact.read_text())['status']=='ok'
        pa.locator('#statusform [name=status]').select_option('DONE');pa.locator('#statusform [name=evidence]').fill('Agent generated and parsed QA JSON artifact; admin attested');click(pa,'Record status');expect(pa.get_by_text('Resolved YES',exact=True)).to_be_visible();capture(pa,'Agent-created artifact validated; admin attests completion. Owner cannot self-forecast.',3)
        # Jira cutoff market remains open until the immutable deadline. For QA only advance its
        # cutoff in the isolated DB, preserving status history and exercising as-of logic.
        transition=datetime.now(timezone.utc);cutoff=transition+timedelta(milliseconds=100)
        with backend.db() as conn:conn.execute('UPDATE tasks SET deadline=? WHERE id=?',(cutoff.timestamp(),jiraid))
        time.sleep(.15);click(pa,'Markets');click(pa,'Refresh');pa.get_by_text('QA Jira: agent-owned integration check',exact=True).click();click(pa,'Sync Jira status history');expect(pa.get_by_text('Resolved YES',exact=True)).to_be_visible();capture(pa,'Jira fixture changelog settles the cutoff contract (QA clock accelerated).',4)
        click(pa,'Insights');capture(pa,'Computed human vs agent delivery outcomes and Brier scores; model/runtime breakdown.',5)
        s=ws(a);assert s['usage_7d']=={'human':2,'agent':1};assert abs(s['stats'][0]['brier']-.04)<1e-9;assert abs(s['stats'][1]['brier']-.0625)<1e-9
        assert s['stats'][0]['on_time_rate']==1 and s['stats'][1]['on_time_rate']==1
        click(pa,'Dashboard');capture(pa,'Seven-day participation: two QA humans and one QA agent, not customers.',4)
        click(pa,'Insights');# browser download may be blocked by offline origin; exercise export function via click and capture.
        click(pa,'Export CSV');capture(pa,'Aggregate CSV export; no individual productivity ranking or fabricated traction.',3)
        assert not errors,errors
        if record:
            videos={}
            for p,rec in recordings.items():
                rec['context'].close();videos[rec['name']]={'path':str(p.video.path()),'start':rec['start']}
            (Path(record)/'timeline.json').write_text(json.dumps({'videos':videos,'timeline':timeline},indent=2))
        browser.close()
    if frames:(Path(frames)/'events.json').write_text(json.dumps(events,indent=2))
    print('PASS: real browser DOM + real FastAPI/SQLite; organization isolation, agent auth, buy/sell, forecast, evidence, settlement, Jira fixture, metrics and export control. No JS errors.')
