"""Read-only, organization-scoped exchange terminal on the existing Workbet backend."""
from pathlib import Path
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
        for m in c.execute('SELECT t.*,m.y,m.n,m.b,m.status AS market_status,m.winner FROM tasks t JOIN markets m ON m.task=t.id WHERE t.org=? ORDER BY t.created DESC',(org,)):
            v=dict(m); v['p']=prob(m['y'],m['n'],m['b']); v['history']=[dict(x) for x in c.execute('SELECT p,at,shares FROM trades WHERE task=? ORDER BY at',(m['id'],))]; v['volume']=sum(x['shares'] for x in v['history']); v['forecasts']=c.execute('SELECT count(*) FROM forecasts WHERE task=?',(m['id'],)).fetchone()[0]; markets.append(v)
        trades=[dict(x) for x in c.execute('SELECT tr.at,tr.side,tr.outcome,tr.shares,tr.cents,tr.p,tr.task,u.name,u.kind,t.title FROM trades tr JOIN users u ON u.id=tr.uid JOIN tasks t ON t.id=tr.task WHERE t.org=? ORDER BY tr.at DESC LIMIT 80',(org,))]
        events=[dict(x) for x in c.execute('SELECT e.at,e.status,e.evidence,e.task,u.name,t.title FROM events e JOIN users u ON u.id=e.actor JOIN tasks t ON t.id=e.task WHERE t.org=? ORDER BY e.at DESC LIMIT 60',(org,))]
        forecasts=[dict(x) for x in c.execute('SELECT f.at,f.p,f.evidence,f.task,u.name,u.kind,t.title FROM forecasts f JOIN users u ON u.id=f.uid JOIN tasks t ON t.id=f.task WHERE t.org=? ORDER BY f.at DESC LIMIT 80',(org,))]
        agents=[]
        for a in c.execute("SELECT u.id,u.name,u.balance,COALESCE(p.model,'Unspecified') model FROM users u LEFT JOIN agent_profiles p ON p.uid=u.id WHERE u.org=? AND u.kind='agent' ORDER BY u.name",(org,)):
            v=dict(a); scores=c.execute("SELECT f.p,m.winner FROM forecasts f JOIN markets m ON m.task=f.task WHERE f.uid=? AND m.status='RESOLVED'",(a['id'],)).fetchall(); v['brier']=sum((x['p']-(x['winner']=='YES'))**2 for x in scores)/len(scores) if scores else None; v['scored']=len(scores); v['positions']=[dict(x) for x in c.execute('SELECT h.task,h.outcome,h.shares,t.title FROM holdings h JOIN tasks t ON t.id=h.task WHERE h.uid=? AND h.shares>0',(a['id'],))]; v['orders']=c.execute('SELECT count(*) FROM trades WHERE uid=?',(a['id'],)).fetchone()[0]; agents.append(v)
        return {'org':name,'now':now(),'markets':markets,'trades':trades,'events':events,'forecasts':forecasts,'agents':agents,'demo':name.startswith('DEMO / ')}
