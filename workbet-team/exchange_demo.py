"""Autonomous fixture exchange. Real Workbet API/SQLite; no external users, LLM or Jira.
Run `python exchange_demo.py --serve` for a live local terminal (demo password shown).
Run `python exchange_demo.py --record /path/frames` for reproducible browser capture.
"""
import argparse, os, time, tempfile, threading, uuid, math
from pathlib import Path
from datetime import datetime, timezone, timedelta
from fastapi.testclient import TestClient

parser=argparse.ArgumentParser(); parser.add_argument('--serve',action='store_true'); parser.add_argument('--record',type=Path); parser.add_argument('--port',type=int,default=8765); args=parser.parse_args()
tmp=tempfile.TemporaryDirectory(prefix='workbet-exchange-demo-'); os.environ['WORKBET_DB']=str(Path(tmp.name)/'demo.db')
from terminal import app
admin=TestClient(app); hdr={'X-Workbet-Request':'1'}
def post(c,path,data,headers=hdr):
    r=c.post('/api'+path,json=data,headers=headers); assert r.status_code==200,(path,r.text); return r.json()
def get(c,path,headers=None):
    r=c.get('/api'+path,headers=headers or {}); assert r.status_code==200,r.text; return r.json()
EMAIL='observer@example.test'; PW='demo-observer-2027'; post(admin,'/register',dict(name='Exchange controller (fixture)',email=EMAIL,password=PW,company='DEMO / Atlas Engineering'))
# A separate organization demonstrates tenant isolation.
other=TestClient(app); post(other,'/register',dict(name='Isolation check',email='other@example.test',password=PW,company='DEMO / Other workspace'))
assert get(other,'/terminal')['markets']==[]
actors=[]
for name,model,bias in [('Axiom','Rule / base-rate',0),('Delta','Rule / deadline risk',-.13),('Sigma','Rule / progress',.12),('Vector','Rule / conservative',-.06),('Orbit','Rule / momentum',.07)]:
    a=post(admin,'/agents',{'name':name,'model':model}); actors.append((name,{'Authorization':'Bearer '+a['api_key']},bias,a['agent']['id']))
# Completion events are a separate fixture stream, not forecasts. No task-owner trades.
spec=[('Release API v2 to staging','Platform',0,.78,True),('Fix checkout double-charge regression','Commerce',1,.27,False),('Validate search ranking experiment','ML Infra',2,.68,True),('Close critical security audit findings','Security',3,.38,False),('Ship dashboard CSV export','Product',4,.74,True),('Migrate event pipeline to v2','Data',0,.42,True),('Pass inference load test','ML Infra',1,.58,False)]
checks=[['CI passes','Staging health check passes'],['Duplicate payment regression test passes','Reviewer approval'],['Offline NDCG improves ≥ 2%','Experiment report signed'],['Zero open critical findings','Security reviewer approval'],['CSV row counts reconcile','Export acceptance test passes'],['Backfill row counts reconcile','Consumer lag below 5s'],['p95 latency below 200ms','Error rate below 0.1%']]
tasks=[]
for i,(title,team,owner,base,success) in enumerate(spec):
    task=post(admin,'/tasks',{'title':title,'team':team,'owner':actors[owner][3],'deadline':(datetime.now(timezone.utc)+timedelta(seconds=9 if i==1 else 300+i*60)).isoformat(),'policy':'early_done','criteria':checks[i],'evidence_source':'Synthetic acceptance system / demo fixture'})['id']; tasks.append({'id':task,'owner':owner,'base':base,'success':success,'title':title,'criteria':checks[i]})

def order(h,t,side,outcome,shares):
    p=dict(side=side,outcome=outcome,shares=shares); q=post(admin,'/tasks/'+t+'/quote',p,h); p.update(limit_cents=q['cents'],order_id=uuid.uuid4().hex); return post(admin,'/tasks/'+t+'/trade',p,h)

def run_cycle(round_no):
    snap=get(admin,'/terminal'); current={m['id']:m for m in snap['markets']}
    # Independently estimate from fixture workload signals. Market prices guide execution, not the first prediction.
    for j,(name,h,bias,uid) in enumerate(actors):
        view=get(admin,'/workspace',h)
        for i,t in enumerate(tasks):
            m=current[t['id']]; a=next(x for x in view['tasks'] if x['id']==t['id'])
            if t['owner']==j or m['market_status']!='OPEN' or m['deadline']<=time.time()+.5: continue
            p=max(.08,min(.92,t['base']+bias+.055*math.sin(i*1.7+j+round_no*.8)))
            if not a['forecast']:
                post(admin,'/tasks/'+t['id']+'/forecast',{'probability':p,'evidence':f'Rule estimate: fixture workload base {t["base"]:.2f}; strategy adjustment {bias:+.2f}. No external model.'},h)
            if (i+j+round_no)%3: continue
            fresh=next(x for x in get(admin,'/terminal')['markets'] if x['id']==t['id']); edge=p-fresh['p']
            desired='YES' if edge>0 else 'NO'; opposite='NO' if desired=='YES' else 'YES'; held=next((x['shares'] for x in a['holdings'] if x['outcome']==opposite),0)
            if held and abs(edge)>.045: order(h,t['id'],'SELL',opposite,min(held,2))
            elif abs(edge)>.025: order(h,t['id'],'BUY',desired, max(1,min(4,round(abs(edge)*13))))
    # Independent synthetic work status events; only the controller settles them.
    if round_no in (1,3,5,7):
        k={1:0,3:2,5:4,7:5}[round_no]; t=tasks[k]
        if t['success']: post(admin,'/tasks/'+t['id']+'/status',{'status':'DONE','evidence':'DEMO fixture: synthetic CI/acceptance record '+t['title']+'; all checks attested by fixture controller.','checks':t['criteria']})
    if round_no==2 and current[tasks[1]['id']]['market_status']=='OPEN': post(admin,'/tasks/'+tasks[1]['id']+'/status',{'status':'IN_PROGRESS','evidence':'DEMO fixture: regression reproduced; fix pending.'})
    if round_no==6: post(admin,'/tasks/'+tasks[3]['id']+'/status',{'status':'IN_PROGRESS','evidence':'DEMO fixture: additional review required.'})
    assert get(other,'/terminal')['markets']==[]

def loop():
    for r in range(12): run_cycle(r); time.sleep(3)
    print('Fixture cycle complete. Terminal remains available.',flush=True)

if args.serve:
    import uvicorn
    threading.Thread(target=loop,daemon=True).start(); print(f'Open http://127.0.0.1:{args.port}/terminal | {EMAIL} / {PW} | isolated demo DB',flush=True); uvicorn.run(app,host='127.0.0.1',port=args.port)
elif args.record:
    from playwright.sync_api import sync_playwright
    args.record.mkdir(parents=True,exist_ok=True)
    with sync_playwright() as pw:
        browser=pw.chromium.launch(executable_path='/usr/bin/chromium' if Path('/usr/bin/chromium').exists() else None,args=['--no-sandbox'])
        page=browser.new_page(viewport={'width':1600,'height':960},device_scale_factor=1)
        errors=[]; page.on('pageerror',lambda e:errors.append(str(e)))
        def request(path,options):
            res=admin.request(options.get('method','GET'),path,content=options.get('body'),headers=options.get('headers',{})); return {'status':res.status_code,'body':res.text}
        page.expose_function('demoRequest',request)
        bootstrap='<script>window.fetch=async (path,options={})=>{const r=await window.demoRequest(path,options);return new Response(r.body,{status:r.status,headers:{"Content-Type":"application/json"}})};</script>'
        page.set_content(Path(__file__).with_name('terminal.html').read_text().replace('<script>',bootstrap+'<script>',1)); page.wait_for_selector('#rows tr[data-id]')
        def capture(i): page.wait_for_timeout(1100); page.screenshot(path=str(args.record/f'{i:03d}.png'))
        capture(0)
        for r in range(12):
            run_cycle(r)
            if r in (0,1,4,8):
                page.wait_for_timeout(1100); page.locator('#rows tr[data-id]').nth({0:6,1:5,4:4,8:1}[r]).click()
            capture(r+1)
        page.locator('button',has_text='REVIEW DOSSIER').click(); page.wait_for_selector('#reviewBody h1'); page.screenshot(path=str(args.record/'013.png'));
        page.locator('#reviewNotes').fill('Demo evidence only. Human reviewer must verify context and provide final assessment.');
        with page.expect_download() as dl: page.locator('#downloadReview').click()
        dl.value.save_as(str(args.record/'review-draft.md')); page.screenshot(path=str(args.record/'014.png'));
        assert 'DRAFT' in (args.record/'review-draft.md').read_text();
        s=get(admin,'/terminal'); assert len(s['agents'])==5; assert len(s['markets'])==7; assert len(s['trades'])>10; assert len(s['forecasts'])>=20; assert any(m['winner']=='YES' for m in s['markets']); assert not errors,errors
        print('Verified: agents',len(s['agents']),'orders',sum(a['orders'] for a in s['agents']),'forecasts',sum(m['forecasts'] for m in s['markets']),'settled',sum(bool(m['winner']) for m in s['markets']),'tenant isolation and browser JS passed.'); browser.close()
else: parser.error('use --serve or --record')
