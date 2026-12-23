"""Unindexed, bounded inbox. Only the interactive PIR editor can accept a proposal."""
import secrets
from vault import field
from codex_local import SENSITIVE

def offer(db,grant,args):
    if not grant.get('propose') or grant['scope']=='doc':raise PermissionError
    title=field(args['title'],80)
    body=field(args['body'],500)
    if SENSITIVE.search(title+' '+body):raise ValueError
    project=grant['project']
    if db.execute('SELECT 1 FROM pir_inbox WHERE project=? AND body=?',(project,body)).fetchone():
        return dict(status='pending')
    if db.execute('SELECT count(*) FROM pir_inbox WHERE project=?',(project,)).fetchone()[0]>=30:
        raise ValueError
    db.execute('INSERT INTO pir_inbox VALUES(?,?,?,?,?,datetime("now","localtime"))',
               (secrets.token_hex(16),grant['grant_id'],project,title,body))
    return dict(status='pending')

def pending(store):
    with store.connect() as db:
        return [dict(x) for x in db.execute('SELECT * FROM pir_inbox ORDER BY rowid DESC')]

def discard(store,key):
    with store.connect(True) as db:
        db.execute('DELETE FROM pir_inbox WHERE id=?',(field(key,32),))
    return {}
