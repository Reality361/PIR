"""Bounded workbench history. Never part of retrieval, MCP or a model prompt."""
import datetime
import json
import secrets
import unicodedata
import policy
from vault import field

LIMIT=100


def options(db):
    row=db.execute("SELECT v FROM config WHERE k='answer_options'").fetchone()
    return json.loads(row[0]) if row else dict(save=True,selectAll=False,epoch='initial')


def read(v):
    with v.connect() as db:
        return options(db)


def valid_id(data):
    n=data.get('id')
    if type(n)!=int or not 0<n<2**63:
        raise ValueError('Invalid history ID.')
    return n


def dispatch(v,action,data):
    if action=='answers-list':
        q=field(data.get('query',''),200,False).casefold()
        project=field(data.get('project',''),50,False)
        with v.connect() as db:
            records=[]
            for row in db.execute('SELECT * FROM pir_answers ORDER BY id DESC'):
                if project and project!=row['project']:continue
                if q and not any(q in row[k].casefold() for k in ('question','answer','model','project')):continue
                records.append({k:row[k] for k in ('id','stamp','question','model','project','route','engine','level','status')})
            return dict(rows=records,options=options(db))
    if action=='answers-get':
        with v.connect() as db:
            row=db.execute('SELECT * FROM pir_answers WHERE id=?',(valid_id(data),)).fetchone()
            if not row:raise ValueError('Record removed, Refresh the list.')
            return dict(dict(row),refs=json.loads(row['refs']))
    if data.get('confirm') is not True:raise ValueError('Confirmation required.')
    with v.connect(True) as db:
        cfg=options(db)
        if action=='answers-delete':
            db.execute('DELETE FROM pir_answers WHERE id=?',(valid_id(data),))
            return {}
        if action=='answers-clear':
            db.execute('DELETE FROM pir_answers')
            cfg['epoch']=secrets.token_hex(12)
        elif action=='answers-options':
            name=data.get('name')
            if name not in ('save','selectAll') or type(data.get('value'))!=bool:
                raise ValueError('Invalid history or selection option.')
            if name=='save':cfg['epoch']=secrets.token_hex(12)
            cfg[name]=data['value']
        else:
            raise ValueError('Unknown action.')
        db.execute("INSERT OR REPLACE INTO config VALUES('answer_options',?)",(json.dumps(cfg),))
        return cfg


def no_save(q):
    return bool(policy.NO_SAVE.search(policy.norm(q)))


def capture(gateway,result,epoch,q,project,route,engine,level,refs):
    """The client can request recording but cannot supply answers or source metadata."""
    if not result.get('answer') or epoch is None or route not in ('chat','ask'):return
    try:
        from cloud import SECRET,config,level_of
        answer=result['answer']
        result['logNote']='History disabled for this answer'
        if level==3 or len(answer)>500000 or no_save(q):return
        texts=[q,answer,project,result.get('model','')]+[h['title'] for h in refs]
        if any(SECRET.search(unicodedata.normalize('NFKC',s)) for s in texts):return
        with gateway.v.connect(True) as db:
            opt=options(db)
            if not opt['save'] or epoch!=opt['epoch']:return
            key=gateway.key(config(db))
            if key and any(key in s for s in texts):return
            for h in refs:
                level=max(level,level_of(db,h))
                if level>=3:return
            links=[{k:r[k] for k in ('id','rev','pos','title')} for r in refs]
            status=result.get('status','Done')
            if result.get('fallback'):status='Local fallback'
            db.execute("""INSERT INTO pir_answers(stamp,project,question,answer,model,engine,route,level,status,refs)
                          VALUES(?,?,?,?,?,?,?,?,?,?)""",
                       (datetime.datetime.now().astimezone().isoformat(timespec='seconds'),project,q,answer,
                        result.get('model',''),engine,route,level,status,json.dumps(links,ensure_ascii=False)))
            db.execute('DELETE FROM pir_answers WHERE id IN (SELECT id FROM pir_answers ORDER BY id DESC LIMIT -1 OFFSET ?)',(LIMIT,))
        result['logNote']='Saved locally'
    except Exception:
        # An optional local write must never turn a paid response into a retry.
        result['logNote']='Could not save history, You can still read this answer'
