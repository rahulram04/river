import os, sqlite3, secrets, hashlib, hmac, math, json, time, urllib.request, urllib.parse, base64
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from fastapi import FastAPI, Request, HTTPException
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, Field

app = FastAPI(title='Workbet Team')
DB = os.environ.get('WORKBET_DB', str(Path(__file__).with_name('workbet.db')))
@contextmanager
def db():
    c = sqlite3.connect(DB, timeout=15); c.row_factory = sqlite3.Row
    c.execute('PRAGMA foreign_keys=ON'); c.execute('BEGIN IMMEDIATE')
    try: yield c; c.commit()
    except: c.rollback(); raise
    finally: c.close()

def initialize():
    with db() as c:
        c.executescript('''
        CREATE TABLE IF NOT EXISTS orgs(id TEXT PRIMARY KEY,name TEXT NOT NULL,invite TEXT UNIQUE NOT NULL);
        CREATE TABLE IF NOT EXISTS users(id TEXT PRIMARY KEY,org TEXT NOT NULL REFERENCES orgs(id),name TEXT NOT NULL,email TEXT NOT NULL UNIQUE,pw TEXT NOT NULL,role TEXT NOT NULL,kind TEXT NOT NULL,balance INTEGER NOT NULL DEFAULT 100000,created REAL NOT NULL);
        CREATE TABLE IF NOT EXISTS sessions(token TEXT PRIMARY KEY,uid TEXT NOT NULL REFERENCES users(id),expires REAL NOT NULL);
        CREATE TABLE IF NOT EXISTS tasks(id TEXT PRIMARY KEY,org TEXT NOT NULL REFERENCES orgs(id),title TEXT NOT NULL,team TEXT NOT NULL,owner TEXT REFERENCES users(id),source TEXT NOT NULL,external TEXT,deadline REAL NOT NULL,status TEXT NOT NULL DEFAULT 'OPEN',done_at REAL,created REAL NOT NULL,policy TEXT NOT NULL DEFAULT 'cutoff',UNIQUE(org,source,external));
        CREATE TABLE IF NOT EXISTS markets(task TEXT PRIMARY KEY REFERENCES tasks(id),y INTEGER NOT NULL DEFAULT 0,n INTEGER NOT NULL DEFAULT 0,b REAL NOT NULL DEFAULT 10,status TEXT NOT NULL DEFAULT 'OPEN',winner TEXT,settled REAL);
        CREATE TABLE IF NOT EXISTS trades(id TEXT PRIMARY KEY,task TEXT REFERENCES tasks(id),uid TEXT REFERENCES users(id),side TEXT,outcome TEXT,shares INTEGER,cents INTEGER,p REAL,at REAL NOT NULL, UNIQUE(uid,id));
        CREATE TABLE IF NOT EXISTS holdings(task TEXT REFERENCES tasks(id),uid TEXT REFERENCES users(id),outcome TEXT,shares INTEGER NOT NULL,PRIMARY KEY(task,uid,outcome));
        CREATE TABLE IF NOT EXISTS ledger(id TEXT PRIMARY KEY,uid TEXT REFERENCES users(id),task TEXT,kind TEXT,cents INTEGER,at REAL);
        CREATE TABLE IF NOT EXISTS events(id TEXT PRIMARY KEY,task TEXT REFERENCES tasks(id),actor TEXT REFERENCES users(id),status TEXT,evidence TEXT,at REAL);
        CREATE TABLE IF NOT EXISTS forecasts(id TEXT PRIMARY KEY,task TEXT REFERENCES tasks(id),uid TEXT REFERENCES users(id),p REAL NOT NULL,evidence TEXT,at REAL,UNIQUE(task,uid));
        CREATE TABLE IF NOT EXISTS agent_keys(token TEXT PRIMARY KEY,uid TEXT REFERENCES users(id),created REAL);
        CREATE TABLE IF NOT EXISTS agent_profiles(uid TEXT PRIMARY KEY REFERENCES users(id),model TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS contract_specs(task TEXT PRIMARY KEY REFERENCES tasks(id),criteria TEXT NOT NULL,evidence_source TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS event_checks(event TEXT PRIMARY KEY REFERENCES events(id),checks TEXT NOT NULL);
        ''')
initialize()

def uid(): return secrets.token_hex(16)
def now(): return time.time()
def fail(code,detail): raise HTTPException(code,detail)
def row(x): return dict(x) if x else None
def hashpw(pw,salt=None):
    salt=salt or secrets.token_hex(16); return salt+':'+hashlib.scrypt(pw.encode(),salt=bytes.fromhex(salt),n=16384,r=8,p=1).hex()
def tokenhash(v): return hashlib.sha256(v.encode()).hexdigest()
def issue_session(c,u):
    t=secrets.token_urlsafe(32); c.execute('INSERT INTO sessions VALUES(?,?,?)',(tokenhash(t),u,now()+86400*7)); return t

def auth(c,r):
    header=r.headers.get('authorization',''); token=header[7:] if header.startswith('Bearer ') else r.cookies.get('session','')
    if not token: fail(401,'Sign in first')
    u=c.execute('SELECT u.* FROM users u JOIN sessions s ON s.uid=u.id WHERE s.token=? AND s.expires>?',(tokenhash(token),now())).fetchone()
    if not u and header.startswith('Bearer '): u=c.execute('SELECT u.* FROM users u JOIN agent_keys k ON k.uid=u.id WHERE k.token=?',(tokenhash(token),)).fetchone()
    if not u: fail(401,'Invalid session')
    if r.method not in ('GET','HEAD','OPTIONS') and not header.startswith('Bearer ') and r.headers.get('x-workbet-request')!='1': fail(403,'Missing request header')
    return u

def admin(u):
    if u['role']!='admin': fail(403,'Admin permission required')
def public_user(u): return {k:u[k] for k in ['id','org','name','email','role','kind','balance','created']}
def session_response(c,u):
    resp=JSONResponse(public_user(u)); resp.set_cookie('session',issue_session(c,u['id']),httponly=True,samesite='strict',secure=os.environ.get('WORKBET_SECURE_COOKIE')=='1',max_age=86400*7); return resp

def create_user(c,org,name,email,pw,role,kind='human'):
    ident=uid()
    try: c.execute('INSERT INTO users VALUES(?,?,?,?,?,?,?,?,?)',(ident,org,name,email.lower().strip(),hashpw(pw),role,kind,100000,now()))
    except sqlite3.IntegrityError: fail(409,'Account already exists')
    c.execute('INSERT INTO ledger VALUES(?,?,?,?,?,?)',(uid(),ident,None,'initial credits',100000,now())); return c.execute('SELECT * FROM users WHERE id=?',(ident,)).fetchone()

class Register(BaseModel):
    name:str=Field(min_length=1,max_length=80); email:str=Field(min_length=3,max_length=200); password:str=Field(min_length=12,max_length=200); company:str=Field(default='',max_length=100); invite:str=Field(default='',max_length=100)
class Login(BaseModel): email:str; password:str
@app.get('/')
def home(): return FileResponse(Path(__file__).with_name('index.html'))
@app.post('/api/register')
def register(p:Register):
    if '@' not in p.email: fail(400,'Enter a valid email')
    with db() as c:
        if p.invite:
            o=c.execute('SELECT * FROM orgs WHERE invite=?',(p.invite,)).fetchone()
            if not o: fail(400,'Invalid team invite')
            org=o['id']; role='member'
        else:
            if not p.company.strip(): fail(400,'Company name required')
            org=uid(); role='admin'; c.execute('INSERT INTO orgs VALUES(?,?,?)',(org,p.company.strip(),secrets.token_urlsafe(20)))
        return session_response(c,create_user(c,org,p.name,p.email,p.password,role))
@app.post('/api/login')
def login(p:Login):
    with db() as c:
        u=c.execute('SELECT * FROM users WHERE email=? AND kind=\'human\'',(p.email.lower().strip(),)).fetchone()
        if not u or not hmac.compare_digest(hashpw(p.password,u['pw'].split(':')[0]),u['pw']): fail(401,'Incorrect email or password')
        return session_response(c,u)
@app.post('/api/logout')
def logout(r:Request):
    with db() as c: c.execute('DELETE FROM sessions WHERE token=?',(tokenhash(r.cookies.get('session','')),))
    resp=JSONResponse({'ok':True}); resp.delete_cookie('session'); return resp

class Agent(BaseModel):
    name:str=Field(min_length=1,max_length=80); model:str=Field(default='Unspecified',min_length=1,max_length=120)
@app.post('/api/agents')
def create_agent(p:Agent,r:Request):
    with db() as c:
        u=auth(c,r); admin(u); a=create_user(c,u['org'],p.name,uid()+'@agent.invalid',secrets.token_urlsafe(32),'member','agent'); key=secrets.token_urlsafe(32); c.execute('INSERT INTO agent_keys VALUES(?,?,?)',(tokenhash(key),a['id'],now())); c.execute('INSERT INTO agent_profiles VALUES(?,?)',(a['id'],p.model)); return {'agent':public_user(a),'api_key':key}

class Task(BaseModel):
    title:str=Field(min_length=1,max_length=180); team:str=Field(default='Engineering',min_length=1,max_length=80); owner:str|None=None; deadline:datetime; policy:str='cutoff'; criteria:list[str]=Field(default_factory=list,max_length=12); evidence_source:str=Field(default='Administrator status attestation',max_length=200)
def create_task(c,u,p,source='manual',external=None):
    admin(u)
    if p.deadline.tzinfo is None: fail(400,'Deadline requires timezone')
    end=p.deadline.timestamp()
    if end<=now(): fail(400,'Deadline must be in the future')
    if p.policy not in ('cutoff','early_done'): fail(400,'Invalid policy')
    if p.owner and not c.execute('SELECT 1 FROM users WHERE id=? AND org=?',(p.owner,u['org'])).fetchone(): fail(400,'Owner not in workspace')
    t=uid()
    try: c.execute('INSERT INTO tasks VALUES(?,?,?,?,?,?,?,?,?,?,?,?)',(t,u['org'],p.title,p.team,p.owner,source,external,end,'OPEN',None,now(),p.policy))
    except sqlite3.IntegrityError: fail(409,'Issue already imported')
    criteria=[x.strip() for x in p.criteria]
    if any(not x or len(x)>300 for x in criteria) or len(set(criteria))!=len(criteria): fail(400,'Acceptance checks must be distinct, nonempty and at most 300 characters')
    c.execute('INSERT INTO contract_specs VALUES(?,?,?)',(t,json.dumps(criteria),'Jira status-category changelog' if source=='jira' else p.evidence_source)); c.execute('INSERT INTO markets(task) VALUES(?)',(t,)); return t
@app.post('/api/tasks')
def new_task(p:Task,r:Request):
    with db() as c: return {'id':create_task(c,auth(c,r),p)}
def get_task(c,u,t):
    a=c.execute('SELECT t.*,m.y,m.n,m.b,m.status AS market_status,m.winner,m.settled FROM tasks t JOIN markets m ON m.task=t.id WHERE t.org=? AND t.id=?',(u['org'],t)).fetchone()
    if not a: fail(404,'Task not found')
    return a

def prob(y,n,b): return 1/(1+math.exp(max(-700,min(700,(n-y)/b))))
def cost(y,n,b):
    m=max(y,n); return m+b*math.log(math.exp((y-m)/b)+math.exp((n-m)/b))
def credit(c,u,t,kind,cents):
    c.execute('UPDATE users SET balance=balance+? WHERE id=?',(cents,u)); c.execute('INSERT INTO ledger VALUES(?,?,?,?,?,?)',(uid(),u,t,kind,cents,now()))
def settle(c,t,winner):
    if not c.execute('UPDATE markets SET status=\'RESOLVED\',winner=?,settled=? WHERE task=? AND status=\'OPEN\'',(winner,now(),t)).rowcount: return
    for h in c.execute('SELECT * FROM holdings WHERE task=? AND outcome=?',(t,winner)).fetchall(): credit(c,h['uid'],t,'settlement '+winner,h['shares']*100)
    c.execute('UPDATE holdings SET shares=0 WHERE task=?',(t,))
def sweep(c,org):
    for t in c.execute('SELECT t.* FROM tasks t JOIN markets m ON m.task=t.id WHERE t.org=? AND m.status=\'OPEN\' AND t.deadline<=?',(org,now())).fetchall():
        if t['source']=='jira': continue # no guessed resolution; requires live history sync
        last=c.execute('SELECT status FROM events WHERE task=? AND at<=? ORDER BY at DESC LIMIT 1',(t['id'],t['deadline'])).fetchone()
        settle(c,t['id'],'YES' if t['policy']=='cutoff' and last and last['status']=='DONE' else 'NO')
class Event(BaseModel): status:str; evidence:str=Field(min_length=3,max_length=1000); checks:list[str]=Field(default_factory=list,max_length=12)
@app.post('/api/tasks/{t}/status')
def status(t:str,p:Event,r:Request):
    with db() as c:
        u=auth(c,r); a=get_task(c,u,t); admin(u)
        if a['source']!='manual': fail(400,'Jira-linked work must be synced from Jira')
        if p.status not in ('OPEN','IN_PROGRESS','DONE'): fail(400,'Invalid status')
        spec=c.execute('SELECT criteria FROM contract_specs WHERE task=?',(t,)).fetchone(); required=json.loads(spec['criteria']) if spec else []
        if p.status=='DONE' and set(p.checks)!=set(required): fail(400,'Attest every acceptance check before recording Done')
        sweep(c,u['org']); at=now(); event_id=uid(); c.execute('UPDATE tasks SET status=?,done_at=? WHERE id=?',(p.status,at if p.status=='DONE' else None,t)); c.execute('INSERT INTO events VALUES(?,?,?,?,?,?)',(event_id,t,u['id'],p.status,p.evidence,at)); c.execute('INSERT INTO event_checks VALUES(?,?)',(event_id,json.dumps(p.checks)))
        if p.status=='DONE' and at<=a['deadline'] and a['policy']=='early_done': settle(c,t,'YES')
        return {'ok':True}
class Trade(BaseModel): outcome:str; side:str='BUY'; shares:int=Field(ge=1,le=1000); limit_cents:int|None=Field(default=None,ge=0); order_id:str|None=None

def quote(c,u,t,p):
    a=get_task(c,u,t)
    if a['market_status']!='OPEN' or now()>=a['deadline']: fail(409,'Market closed')
    if a['owner']==u['id']: fail(403,'Cannot trade on your own deliverable')
    if p.outcome not in ('YES','NO') or p.side not in ('BUY','SELL'): fail(400,'Invalid order')
    change=p.shares*(1 if p.side=='BUY' else -1); y=a['y']+(change if p.outcome=='YES' else 0); n=a['n']+(change if p.outcome=='NO' else 0)
    h=c.execute('SELECT shares FROM holdings WHERE task=? AND uid=? AND outcome=?',(t,u['id'],p.outcome)).fetchone()
    if p.side=='SELL' and (not h or h['shares']<p.shares): fail(400,'Insufficient shares')
    delta=(cost(y,n,a['b'])-cost(a['y'],a['n'],a['b']))*100; cents=math.ceil(delta-1e-9) if p.side=='BUY' else math.floor(-delta+1e-9)
    if p.side=='BUY' and cents>u['balance']: fail(400,'Insufficient credits')
    return a,y,n,cents,change
@app.post('/api/tasks/{t}/quote')
def get_quote(t:str,p:Trade,r:Request):
    with db() as c:
        u=auth(c,r); a,y,n,cents,change=quote(c,u,t,p); return {'cents':cents,'probability':prob(y,n,a['b'])}
@app.post('/api/tasks/{t}/trade')
def trade(t:str,p:Trade,r:Request):
    with db() as c:
        u=auth(c,r); get_task(c,u,t)
        if not p.order_id or len(p.order_id)>100 or p.limit_cents is None: fail(400,'Order ID and limit required')
        key=u['id']+':'+p.order_id
        old=c.execute('SELECT * FROM trades WHERE id=?',(key,)).fetchone()
        if old:
            if (old['task'],old['side'],old['outcome'],old['shares'])!=(t,p.side,p.outcome,p.shares): fail(409,'Order ID reused')
            return {'cents':old['cents'],'probability':old['p']}
        a,y,n,cents,change=quote(c,u,t,p)
        if (p.side=='BUY' and cents>p.limit_cents) or (p.side=='SELL' and cents<p.limit_cents): fail(409,'Quote changed; requote')
        c.execute('UPDATE markets SET y=?,n=? WHERE task=?',(y,n,t)); c.execute('INSERT INTO holdings VALUES(?,?,?,?) ON CONFLICT(task,uid,outcome) DO UPDATE SET shares=shares+excluded.shares',(t,u['id'],p.outcome,change)); credit(c,u['id'],t,p.side+' '+p.outcome,-cents if p.side=='BUY' else cents); v=prob(y,n,a['b']); c.execute('INSERT INTO trades VALUES(?,?,?,?,?,?,?,?,?)',(key,t,u['id'],p.side,p.outcome,p.shares,cents,v,now())); return {'cents':cents,'probability':v}
class Forecast(BaseModel): probability:float=Field(ge=0,le=1); evidence:str=Field(min_length=3,max_length=1000)
@app.post('/api/tasks/{t}/forecast')
def forecast(t:str,p:Forecast,r:Request):
    with db() as c:
        u=auth(c,r); a=get_task(c,u,t)
        if a['owner']==u['id']: fail(403,'Cannot benchmark a forecast on your own deliverable')
        if a['market_status']!='OPEN' or now()>=a['deadline']: fail(409,'Market closed')
        c.execute('INSERT INTO forecasts VALUES(?,?,?,?,?,?) ON CONFLICT(task,uid) DO NOTHING',(uid(),t,u['id'],p.probability,p.evidence,now()))
        if not c.execute('SELECT changes()').fetchone()[0]: fail(409,'First forecast is already recorded')
        return {'ok':True}

def jira_get(path,params=None):
    base=os.environ.get('JIRA_URL','').rstrip('/'); email=os.environ.get('JIRA_EMAIL',''); token=os.environ.get('JIRA_API_TOKEN','')
    if not base.startswith('https://') or not email or not token: fail(503,'Configure JIRA_URL, JIRA_EMAIL and JIRA_API_TOKEN on the server')
    url=base+'/rest/api/3/'+path+('?' + urllib.parse.urlencode(params) if params else '')
    req=urllib.request.Request(url,headers={'Authorization':'Basic '+base64.b64encode((email+':'+token).encode()).decode(),'Accept':'application/json'})
    try:
        with urllib.request.urlopen(req,timeout=10) as res: return json.load(res)
    except Exception: fail(502,'Jira read failed; no settlement was guessed')
def issue(key): return jira_get('issue/'+urllib.parse.quote(key,safe=''),{'fields':'summary,status,project,created'})
def jira_history(key):
    vals=[]; start=0
    while True:
        page=jira_get('issue/'+urllib.parse.quote(key,safe='')+'/changelog',{'startAt':start,'maxResults':100}); items=page.get('values',[]); vals.extend(items); start+=len(items)
        if page.get('isLast') is True or start>=page.get('total',10**9): return vals
        if not items or start>20000: fail(502,'Jira changelog incomplete')
def jira_time(s): return datetime.fromisoformat(s.replace('Z','+00:00')).timestamp()
class Import(BaseModel): key:str=Field(min_length=2,max_length=80); team:str='Engineering'; owner:str|None=None; deadline:datetime; policy:str='cutoff'
@app.post('/api/jira/import')
def import_jira(p:Import,r:Request):
    with db() as c:
        u=auth(c,r); admin(u)
        # Single configured Jira workspace. Bind to one Workbet org by explicit server configuration.
        if os.environ.get('WORKBET_JIRA_ORG')!=u['org']: fail(403,'Jira integration not enabled for this workspace')
    i=issue(p.key)
    with db() as c:
        u=auth(c,r); return {'id':create_task(c,u,Task(title=i['fields']['summary'],team=p.team,owner=p.owner,deadline=p.deadline,policy=p.policy),'jira',i['key'])}
@app.post('/api/jira/{t}/sync')
def sync_jira(t:str,r:Request):
    with db() as c:
        u=auth(c,r); admin(u); a=dict(get_task(c,u,t))
        if a['source']!='jira' or os.environ.get('WORKBET_JIRA_ORG')!=u['org']: fail(403,'Jira sync not enabled')
    i=issue(a['external']); hist=jira_history(a['external']); fields=i['fields']; current=str(fields['status']['id']); project=fields['project']['key']; categories={str(s['id']):s['statusCategory']['key'] for it in jira_get('project/'+urllib.parse.quote(project,safe='')+'/statuses') for s in it.get('statuses',[]) if 'statusCategory' in s}; categories[current]=fields['status']['statusCategory']['key']
    changes=sorted([(jira_time(h['created']),str(x.get('from')),str(x.get('to'))) for h in hist for x in h.get('items',[]) if x.get('field')=='status'],key=lambda v:v[0]); initial=changes[0][1] if changes else current; state=initial
    for at,src,dest in changes:
        if src!=state: fail(502,'Status history inconsistent')
        state=dest
    if state!=current: fail(502,'Status history does not match current Jira state')
    if initial not in categories or any(src not in categories or dest not in categories for _,src,dest in changes): fail(502,'Unknown historical status category')
    at_cutoff=initial
    for at,src,dest in changes:
        if at<=a['deadline']: at_cutoff=dest
    early=any(a['created']<=at<=a['deadline'] and categories[dest]=='done' and categories[src]!='done' for at,src,dest in changes)
    with db() as c:
        u=auth(c,r); admin(u); get_task(c,u,t); at=now(); status='DONE' if categories[current]=='done' else 'IN_PROGRESS'; c.execute('UPDATE tasks SET status=? WHERE id=?',(status,t)); c.execute('INSERT INTO events VALUES(?,?,?,?,?,?)',(uid(),t,u['id'],status,'Jira changelog read; '+str(len(changes))+' status transitions',at))
        if a['policy']=='early_done' and early: settle(c,t,'YES')
        elif at>=a['deadline']: settle(c,t,'YES' if (early if a['policy']=='early_done' else categories[at_cutoff]=='done') else 'NO')
        return {'ok':True}

@app.get('/api/workspace')
def workspace(r:Request):
    with db() as c:
        u=auth(c,r); sweep(c,u['org']); u=c.execute('SELECT * FROM users WHERE id=?',(u['id'],)).fetchone(); o=c.execute('SELECT * FROM orgs WHERE id=?',(u['org'],)).fetchone(); org=u['org']; members=[public_user(x) for x in c.execute('SELECT * FROM users WHERE org=? ORDER BY created',(org,))]; tasks=[]
        for x in c.execute('SELECT t.*,m.y,m.n,m.b,m.status AS market_status,m.winner,m.settled FROM tasks t JOIN markets m ON m.task=t.id WHERE t.org=? ORDER BY t.created DESC',(org,)):
            v=dict(x); spec=c.execute('SELECT * FROM contract_specs WHERE task=?',(x['id'],)).fetchone(); v['criteria']=json.loads(spec['criteria']) if spec else []; v['evidence_source']=spec['evidence_source'] if spec else 'Legacy status record'; v['p']=prob(x['y'],x['n'],x['b']); v['history']=[dict(z) for z in c.execute('SELECT p,at FROM trades WHERE task=? ORDER BY at',(x['id'],))]; v['holdings']=[dict(z) for z in c.execute('SELECT outcome,shares FROM holdings WHERE task=? AND uid=? AND shares>0',(x['id'],u['id']))]; v['forecast']=row(c.execute('SELECT p,evidence,at FROM forecasts WHERE task=? AND uid=?',(x['id'],u['id'])).fetchone()); v['events']=[dict(z) for z in c.execute('SELECT status,evidence,at FROM events WHERE task=? ORDER BY at DESC',(x['id'],))]; tasks.append(v)
        stats=[]
        for kind in ['human','agent']:
            fs=c.execute('SELECT f.p,m.winner FROM forecasts f JOIN users u ON u.id=f.uid JOIN markets m ON m.task=f.task WHERE u.org=? AND u.kind=? AND m.status=\'RESOLVED\'',(org,kind)).fetchall(); ts=[x for x in tasks if x['owner'] and any(z['id']==x['owner'] and z['kind']==kind for z in members) and x['market_status']=='RESOLVED']; stats.append({'kind':kind,'forecast_count':len(fs),'brier':sum((f['p']-(f['winner']=='YES'))**2 for f in fs)/len(fs) if fs else None,'deliverables':len(ts),'on_time':sum(x['winner']=='YES' for x in ts),'on_time_rate':sum(x['winner']=='YES' for x in ts)/len(ts) if ts else None})
        # Count only users with an executed trade, independent forecast, or recorded status event.
        active=c.execute('''SELECT u.kind,COUNT(DISTINCT u.id) AS count FROM users u WHERE u.org=? AND (EXISTS(SELECT 1 FROM trades t WHERE t.uid=u.id AND t.at>=?) OR EXISTS(SELECT 1 FROM forecasts f WHERE f.uid=u.id AND f.at>=?) OR EXISTS(SELECT 1 FROM events e WHERE e.actor=u.id AND e.at>=?)) GROUP BY u.kind''',(org,*([now()-7*86400]*3))).fetchall()
        usage={k:0 for k in ('human','agent')}; usage.update({x['kind']:x['count'] for x in active})
        model_stats=[]
        for group in c.execute("SELECT DISTINCT COALESCE(p.model,'Unspecified') AS model FROM users u LEFT JOIN agent_profiles p ON p.uid=u.id WHERE u.org=? AND u.kind='agent'",(org,)).fetchall():
            model=group['model']; fs=c.execute('''SELECT f.p,m.winner FROM forecasts f JOIN users u ON u.id=f.uid JOIN markets m ON m.task=f.task LEFT JOIN agent_profiles p ON p.uid=u.id WHERE u.org=? AND u.kind='agent' AND COALESCE(p.model,'Unspecified')=? AND m.status='RESOLVED' ''',(org,model)).fetchall()
            model_stats.append({'model':model,'forecast_count':len(fs),'brier':sum((f['p']-(f['winner']=='YES'))**2 for f in fs)/len(fs) if fs else None})
        ledger=[dict(z) for z in c.execute('SELECT l.kind,l.cents,l.at,t.title FROM ledger l LEFT JOIN tasks t ON t.id=l.task WHERE l.uid=? ORDER BY l.at DESC LIMIT 200',(u['id'],))]; return {'me':public_user(u),'org':{'id':org,'name':o['name'],'invite':o['invite'] if u['role']=='admin' else None},'members':members,'tasks':tasks,'stats':stats,'usage_7d':usage,'model_stats':model_stats,'ledger':ledger,'jira_enabled':os.environ.get('WORKBET_JIRA_ORG')==org}
