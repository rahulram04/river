"""Read-only, organization-scoped exchange terminal on the existing Workbet backend."""
from pathlib import Path
import json
from datetime import datetime, timezone
from fastapi import HTTPException
from fastapi.responses import PlainTextResponse
from fastapi import Request
from fastapi.responses import FileResponse
from app import app, db, auth, sweep, now, prob

@app.get('/terminal')
def terminal():
    return FileResponse(Path(__file__).with_name('terminal.html'))

@app.get('/api/terminal')
def snapshot(r:Request):
    with db() as c:
        u=auth(c,r); org=u['org']; sweep(c,org)
        name=c.execute('SELECT name FROM orgs WHERE id=?',(org,)).fetchone()[0]
        markets=[]
        for m in c.execute('SELECT t.*,m.y,m.n,m.b,m.status AS market_status,m.winner,m.settled FROM tasks t JOIN markets m ON m.task=t.id WHERE t.org=? ORDER BY t.created DESC',(org,)):
            v=dict(m); spec=c.execute('SELECT * FROM contract_specs WHERE task=?',(m['id'],)).fetchone(); v['criteria']=json.loads(spec['criteria']) if spec else []; v['evidence_source']=spec['evidence_source'] if spec else 'Legacy status record'; v['owner_name']=c.execute('SELECT name FROM users WHERE id=?',(m['owner'],)).fetchone()[0] if m['owner'] else 'Unassigned'; v['p']=prob(m['y'],m['n'],m['b']); v['history']=[dict(x) for x in c.execute('SELECT p,at,shares FROM trades WHERE task=? ORDER BY at',(m['id'],))]; v['volume']=sum(x['shares'] for x in v['history']); v['forecasts']=c.execute('SELECT count(*) FROM forecasts WHERE task=?',(m['id'],)).fetchone()[0]; markets.append(v)
        trades=[dict(x) for x in c.execute('SELECT tr.at,tr.side,tr.outcome,tr.shares,tr.cents,tr.p,tr.task,u.name,u.kind,t.title FROM trades tr JOIN users u ON u.id=tr.uid JOIN tasks t ON t.id=tr.task WHERE t.org=? ORDER BY tr.at DESC LIMIT 80',(org,))]
        events=[dict(x) for x in c.execute('SELECT e.at,e.status,e.evidence,e.task,u.name,t.title FROM events e JOIN users u ON u.id=e.actor JOIN tasks t ON t.id=e.task WHERE t.org=? ORDER BY e.at DESC LIMIT 60',(org,))]
        forecasts=[dict(x) for x in c.execute('SELECT f.at,f.p,f.evidence,f.task,u.name,u.kind,t.title FROM forecasts f JOIN users u ON u.id=f.uid JOIN tasks t ON t.id=f.task WHERE t.org=? ORDER BY f.at DESC LIMIT 80',(org,))]
        agents=[]
        for a in c.execute("SELECT u.id,u.name,u.balance,COALESCE(p.model,'Unspecified') model FROM users u LEFT JOIN agent_profiles p ON p.uid=u.id WHERE u.org=? AND u.kind='agent' ORDER BY u.name",(org,)):
            v=dict(a); scores=c.execute("SELECT f.p,m.winner FROM forecasts f JOIN markets m ON m.task=f.task WHERE f.uid=? AND m.status='RESOLVED'",(a['id'],)).fetchall(); v['brier']=sum((x['p']-(x['winner']=='YES'))**2 for x in scores)/len(scores) if scores else None; v['scored']=len(scores); v['positions']=[dict(x) for x in c.execute('SELECT h.task,h.outcome,h.shares,t.title FROM holdings h JOIN tasks t ON t.id=h.task WHERE h.uid=? AND h.shares>0',(a['id'],))]; v['orders']=c.execute('SELECT count(*) FROM trades WHERE uid=?',(a['id'],)).fetchone()[0]; agents.append(v)
        return {'participants':[dict(x) for x in c.execute('SELECT id,name,kind FROM users WHERE org=? ORDER BY name',(org,))], 'org':name,'now':now(),'markets':markets,'trades':trades,'events':events,'forecasts':forecasts,'agents':agents,'demo':name.startswith('DEMO / ')}


def iso(t): return datetime.fromtimestamp(t,timezone.utc).isoformat(timespec='seconds').replace('+00:00','Z')

@app.get('/api/review/{person}')
def review(person:str,r:Request, start:float=0, end:float|None=None):
    with db() as c:
        u=auth(c,r); org=u['org']; sweep(c,org); end=now() if end is None else end
        if start<0 or end<=start or end>now()+1: raise HTTPException(400,'Invalid review window')
        who=c.execute('SELECT id,name,kind FROM users WHERE id=? AND org=?',(person,org)).fetchone()
        if not who or (u['role']!='admin' and u['id']!=person): raise HTTPException(404,'Review not available')
        tasks=[]
        for t in c.execute('SELECT t.*,m.winner,m.settled FROM tasks t JOIN markets m ON m.task=t.id WHERE t.org=? AND t.owner=? AND t.created<=? AND (m.settled IS NULL OR m.settled>=?) ORDER BY t.deadline',(org,person,end,start)):
            v=dict(t); spec=c.execute('SELECT * FROM contract_specs WHERE task=?',(t['id'],)).fetchone(); v['criteria']=json.loads(spec['criteria']) if spec else []; v['evidence_source']=spec['evidence_source'] if spec else 'Legacy status record'; v['events']=[dict(e) for e in c.execute("SELECT e.status,e.at,e.evidence,COALESCE(k.checks,'[]') AS checks FROM events e LEFT JOIN event_checks k ON k.event=e.id WHERE e.task=? AND e.at<=? ORDER BY e.at",(t['id'],end))];
            if v['settled'] and v['settled']>end: v['settled']=None; v['winner']=None
            tasks.append(v)
        forecasts=[dict(f) for f in c.execute('SELECT t.title,f.p,f.evidence,f.at,m.winner,m.settled FROM forecasts f JOIN tasks t ON t.id=f.task JOIN markets m ON m.task=t.id WHERE f.uid=? AND t.org=? AND f.at<=? AND f.at>=? ORDER BY f.at',(person,org,end,start))]
        for f in forecasts:
            if f['settled'] and f['settled']>end: f['winner']=None; f['settled']=None
        resolved=[f for f in forecasts if f['winner']]; brier=sum((f['p']-(f['winner']=='YES'))**2 for f in resolved)/len(resolved) if resolved else None
        return {'person':dict(who),'start':start,'end':end,'tasks':tasks,'forecasts':forecasts,'brier':brier,'scored':len(resolved),'note':'Draft evidence record, not an automated performance rating. Administrator attestations are not independently verified. Forecasting accuracy is not individual productivity.'}
