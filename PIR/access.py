"""Issue per-client, per-project capabilities. The full key is returned only at creation."""
import hashlib
import json
import secrets
import sys
from pathlib import Path
from vault import field,day,today

SCOPES=('doc','memory','both')


def fingerprint(token):
    return hashlib.sha256(token.encode()).hexdigest()


def issue(store,data):
    project=field(data.get('project'),50)
    label=field(data.get('label'),60)
    scope=data.get('scope','doc')
    expires=day(data.get('expires'))
    if scope not in SCOPES or expires<today():
        raise ValueError('Check the grant scope and expiration date.')
    key=secrets.token_urlsafe(32)
    ident=secrets.token_hex(12)
    name='pir_'+ident[:8]
    script=Path(__file__).resolve().with_name('mcp_bridge.py')
    cmd=dict(command=sys.executable,args=['-I','-B','-X','utf8',str(script),'--db',str(store.path.resolve())],
             env={'PIR_GRANT':key})
    def js(obj):
        return json.dumps(obj,ensure_ascii=False,indent=2)
    config={'standard':js({'mcpServers':{name:cmd}}),
            'vscode':js({'servers':{name:dict(cmd,type='stdio')}}),
            'codex':f'[mcp_servers.{name}]\ncommand = {js(cmd["command"])}\nargs = {js(cmd["args"])}\ndefault_tools_approval_mode = "prompt"\n\n[mcp_servers.{name}.env]\nPIR_GRANT = "{key}"\n'}
    with store.connect(True) as db:
        if not db.execute('SELECT 1 FROM item WHERE project=?',(project,)).fetchone():
            raise ValueError('Project not found, Create a dedicated project first.')
        db.execute('INSERT INTO pir_access VALUES(?,?,?,?,?,?)',(ident,fingerprint(key),label,project,scope,expires))
        if data.get('propose') is True:
            if scope=='doc':raise ValueError('Enable memory access to submit suggestions.')
            db.execute('INSERT INTO pir_offers VALUES(?)',(ident,))
        if data.get('write') is True:
            if scope=='doc':raise ValueError('Select a scope that includes memories.')
            db.execute('INSERT INTO pir_memory_writers VALUES(?)',(ident,))
    return dict(id=ident,name=name,config=config)


def grants(store):
    with store.connect() as db:
        return [dict(r) for r in db.execute("""SELECT id,label,project,scope,expires,
            EXISTS(SELECT 1 FROM pir_offers WHERE grant_id=pir_access.id) AS propose,
            EXISTS(SELECT 1 FROM pir_memory_writers WHERE grant_id=pir_access.id) AS writable
            FROM pir_access ORDER BY rowid DESC""")]


def revoke(store,key):
    with store.connect(True) as db:
        db.execute('DELETE FROM pir_access WHERE id=?',(field(key,32),))


def set_memory_write(store,key,enabled):
    if type(enabled) is not bool:raise ValueError('Choose whether to enable permanent memory access.')
    key=field(key,32)
    with store.connect(True) as db:
        grant=db.execute('SELECT scope,expires FROM pir_access WHERE id=?',(key,)).fetchone()
        if not grant or enabled and (grant['scope']=='doc' or grant['expires']<today()):
            raise ValueError('Choose a valid grant that includes memories.')
        if enabled:db.execute('INSERT OR IGNORE INTO pir_memory_writers VALUES(?)',(key,))
        else:db.execute('DELETE FROM pir_memory_writers WHERE grant_id=?',(key,))
    return dict(writable=enabled)
