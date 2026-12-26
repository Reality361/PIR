"""Unindexed, bounded inbox. Only the interactive PIR editor can accept a proposal."""
import json
import secrets
from vault import field,validate
from codex_local import SENSITIVE

def offer(db,grant,args):
    if not grant.get('propose') or grant['scope']=='doc':raise PermissionError
    title=field(args['title'],80)
    body=field(args['body'],500)
    if SENSITIVE.search(title+' '+body):raise ValueError
    project=field(args.get('project') or grant['project'],50)
    existing=db.execute('SELECT id FROM pir_inbox WHERE grant_id=? AND project=? AND body=?',
                        (grant['grant_id'],project,body)).fetchone()
    if existing:return dict(status='pending',id=existing['id'],project=project)
    if db.execute('SELECT count(*) FROM pir_inbox WHERE grant_id=?',(grant['grant_id'],)).fetchone()[0]>=30:
        raise ValueError('This grant already has 30 pending proposals.')
    key=secrets.token_hex(16)
    db.execute('INSERT INTO pir_inbox VALUES(?,?,?,?,?,datetime("now","localtime"))',
               (key,grant['grant_id'],project,title,body))
    return dict(status='pending',id=key,project=project)

def check_revision(db,key,rev):
    row=db.execute("""SELECT coalesce(e.rev,0) rev FROM pir_inbox i
        LEFT JOIN pir_inbox_edits e ON i.id=e.id WHERE i.id=?""",(field(key,32),)).fetchone()
    if not row or type(rev) is not int or row['rev']!=rev:
        raise ValueError('Proposal changed or was removed. Refresh the inbox.')

def save(store,item):
    d=validate(item)
    if d['kind']!='memory' or item.get('id'):raise ValueError('Select a pending proposal.')
    key,rev=item.get('proposal'),item.get('proposalRev',0)
    with store.connect(True) as db:
        check_revision(db,key,rev)
        db.execute('INSERT OR REPLACE INTO pir_inbox_edits VALUES(?,?,?)',
                   (key,rev+1,json.dumps(d,ensure_ascii=False)))
    return dict(id=key,rev=rev+1)

def pending(store):
    with store.connect() as db:
        out=[]
        for row in db.execute("""SELECT i.*,coalesce(e.rev,0) proposalRev,e.item FROM pir_inbox i
            LEFT JOIN pir_inbox_edits e ON i.id=e.id ORDER BY i.rowid DESC"""):
            item=dict(row)
            edited=item.pop('item')
            if edited:item.update(json.loads(edited))
            out.append(item)
        return out

def discard(store,key):
    with store.connect(True) as db:
        db.execute('DELETE FROM pir_inbox WHERE id=?',(field(key,32),))
    return {}
