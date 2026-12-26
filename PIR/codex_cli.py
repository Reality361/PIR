"""Interactive Windows integration. No keys on argv and no task sent during planning."""
import datetime as dt
import hashlib
import json
import os
from pathlib import Path
import queue
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import access
from codex_local import classify, LABELS, SENSITIVE, preview

START='# BEGIN PIR CODEX '
END='# END PIR CODEX '
MODEL=re.compile(r'[A-Za-z0-9][A-Za-z0-9._:/-]{0,127}')
EFFORTS=('none','minimal','low','medium','high','xhigh')

def config_file():
    base=Path(os.environ.get('CODEX_HOME') or Path.home()/'.codex').expanduser()
    if not base.is_absolute():raise ValueError('CODEX_HOME Absolute path required.')
    return base/'config.toml'

def read_config(path):
    if path.is_symlink() or (path.exists() and getattr(path.stat(),'st_file_attributes',0)&0x400):
        raise ValueError('Redirected configuration left unchanged, Connect manually.')
    raw=path.read_bytes() if path.exists() else b''
    if len(raw)>2_000_000:raise ValueError('Config too large, Configure manually.')
    return raw

def parse(raw):
    try:
        import tomllib
    except ImportError:
        raise ValueError('Automatic setup requires Python 3.11+, or generate manually in workspace TOML.') from None
    try:
        return tomllib.loads(raw.decode('utf-8-sig'))
    except (ValueError,RecursionError):
        raise ValueError('Existing or merged TOML invalid, Check configuration manually.') from None

def write_config(path,old,new):
    parse(new)
    path.parent.mkdir(mode=0o700,parents=True,exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent,prefix='.pir-',delete=False) as f:
        tmp=Path(f.name)
        f.write(new)
    try:
        if read_config(path)!=old:raise ValueError('Configuration changed, Update stopped.')
        if old:
            with tempfile.NamedTemporaryFile(dir=path.parent,prefix='before-pir-',suffix='.bak',delete=False) as f:
                f.write(old)
                print('Personal configuration backup(Private information, Do not share)',f.name)
        if read_config(path)!=old:raise ValueError('Configuration changed, Update stopped.')
        os.replace(tmp,path)
    finally:
        tmp.unlink(missing_ok=True)

def attach(store,path,project,propose=False,scope='both'):
    old=read_config(path)
    original=parse(old)
    if START.encode() in old:
        raise ValueError('Already configured PIR. To switch project, First run Disconnect-Codex.cmd.')
    grant=access.issue(store,dict(project=project,label='Codex · Local connection',scope=scope,propose=propose,
        expires=str(dt.date.today()+dt.timedelta(days=30))))
    try:
        block=grant['config']['codex'].encode()
        marker=grant['id']+' '+hashlib.sha256(block).hexdigest()
        new=old+b'\n'+(START+marker+'\n').encode()+block+(END+marker+'\n').encode()
        all_cfg=parse(new)
        cfg=all_cfg['mcp_servers'].pop(grant['name'])
        if not all_cfg['mcp_servers'] and 'mcp_servers' not in original:del all_cfg['mcp_servers']
        if original!=all_cfg or cfg!=parse(block)['mcp_servers'][grant['name']]:
            raise ValueError('Config conflict, Cancelled.')
        write_config(path,old,new)
    except BaseException:
        access.revoke(store,grant['id'])
        raise
    return grant['name']

def detach(store,path):
    old=read_config(path)
    # Refuse to remove an edited block or one pointing to another database.
    raw=old.replace(b'\r\n',b'\n')
    m=re.search(rb'\n# BEGIN PIR CODEX ([0-9a-f]{24}) ([0-9a-f]{64})\n(.*?)# END PIR CODEX \1 \2\n',raw,re.S)
    if not m or hashlib.sha256(m[3]).hexdigest()!=m[2].decode():
        raise ValueError('Managed section incomplete. Revoke access in workspace, then inspect personal config.')
    key=m[1].decode()
    cfg=parse(m[3])['mcp_servers']['pir_'+key[:8]]
    if Path(cfg['args'][-1]).resolve()!=store.path.resolve():
        raise ValueError('Config belongs to another database, Revoke in original workspace.')
    # Reconstruct the original byte offsets, preserving every unrelated setting.
    a=len(b''.join(old.splitlines(keepends=True)[:raw[:m.start()+1].count(b'\n')]))
    b=len(b''.join(old.splitlines(keepends=True)[:raw[:m.end()].count(b'\n')]))
    new=old[:a-1]+old[b:]
    expected=parse(old)
    expected['mcp_servers'].pop('pir_'+key[:8])
    after=parse(new)
    if not expected['mcp_servers'] and 'mcp_servers' not in after:del expected['mcp_servers']
    if expected!=after:raise ValueError('Other settings depend on this section, Review manually.')
    access.revoke(store,key)
    write_config(path,old,new)

def codex_command():
    if os.name!='nt':
        exe=shutil.which('codex')
        return [exe] if exe else []
    # Avoid cmd.exe or a .cmd shim ever parsing a task as shell syntax.
    env=os.environ.get('PATH','').split(os.pathsep)
    roots=[Path(d.strip('"')) for d in env]
    local=os.environ.get('LOCALAPPDATA')
    if local:roots.append(Path(local)/'Programs/OpenAI/Codex/bin')
    return windows_command([p for p in roots if p.is_absolute()])

def windows_command(roots):
    # Preserve PATH order across npm and standalone installs without executing shims.
    node=next((p/'node.exe' for p in roots if (p/'node.exe').is_file()),None)
    for p in roots:
        if (p/'codex.exe').is_file():return [str(p/'codex.exe')]
        js=p/'node_modules/@openai/codex/bin/codex.js'
        if node and js.is_file() and any((p/f'codex.{ext}').is_file() for ext in ('cmd','ps1')):
            return [str(p/'node.exe' if (p/'node.exe').is_file() else node),str(js)]
    return []

def catalog(cmd,work,timeout=15,*,env=None):
    import picker
    rpc=rpc_catalog(cmd,work,timeout,env=env)
    return picker.discover(cmd,work,rpc,env,workbench='forced_login_method="chatgpt"' in cmd)

def rpc_catalog(cmd,work,timeout=15,*,env=None):
    """Ask only for picker-visible models. No turn/start, prompt or auth/token read."""
    proc=subprocess.Popen([*cmd,'app-server'],cwd=work,env=env,stdin=subprocess.PIPE,stdout=subprocess.PIPE,
                          stderr=subprocess.DEVNULL)
    box=queue.Queue(1)
    def talk():
        def send(obj):
            proc.stdin.write(json.dumps(obj).encode()+b'\n')
            proc.stdin.flush()
        def rpc(ident,method,params):
            send(dict(id=ident,method=method,params=params))
            for _ in range(200):
                msg=json.loads(proc.stdout.readline(2_000_000))
                if msg.get('id')==ident and 'method' not in msg:return msg['result']
            raise ValueError
        try:
            rpc(1,'initialize',dict(clientInfo=dict(name='pir_local',title='PIR',version='0.8.9')))
            send(dict(method='initialized'))
            data=[]
            cursor=None
            for n in range(2,8):
                result=rpc(n,'model/list',dict(limit=60,includeHidden=False,**({'cursor':cursor} if cursor else {})))
                data.extend(result['data'])
                cursor=result.get('nextCursor')
                if not cursor:break
            box.put(normalize(data))
        except Exception:box.put([])
    t=threading.Thread(target=talk,daemon=True)
    t.start()
    try:
        try:return box.get(timeout=timeout)
        except queue.Empty:return []
    finally:
        proc.stdin.close()
        try:proc.wait(timeout=1)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()
        t.join(timeout=.5)
        if not t.is_alive():proc.stdout.close()

def normalize(data):
    out={}
    for x in data:
        if not isinstance(x,dict):continue
        name=x.get('model') or x.get('id')
        if x.get('hidden') or not isinstance(name,str) or not MODEL.fullmatch(name):continue
        supported=[e.get('reasoningEffort') for e in (x.get('supportedReasoningEfforts') or []) if isinstance(e,dict)]
        out[name]=dict(name=name,default=bool(x.get('isDefault')),efforts=[e for e in EFFORTS if e in supported])
    return list(out.values())

FAMILIES={'light':('mini','luna','sol'),'standard':('sol',),'deep':('astra',)}
def generation(m):
    # Compare major/minor numerically. Ties retain the provider's picker order.
    v=re.search(r'(?:^|[/:-])gpt-(\d{1,5})(?:\.(\d{1,5}))?(?=-|$)',m['name'].lower())
    return (int(v[1]),int(v[2] or 0)) if v else (-1,-1)

def select(tier,models,pins=None):
    if tier not in ('light','standard','deep') or not models:return '',''
    pinned=(pins or {}).get(tier)
    chosen=next((m for m in models if m['name']==pinned),None)
    tags=FAMILIES[tier]
    for tag in tags:
        if chosen:break
        chosen=max((m for m in models if tag in re.split(r'[-./:]',m['name'].lower())),key=generation,default=None)
    chosen=chosen or next((m for m in models if m['default']),models[0])
    preferred={'light':['low','minimal','medium'],'standard':['medium','low','high'],'deep':['high','medium','xhigh']}[tier]
    return chosen['name'],next((e for e in preferred if e in chosen['efforts']),'')

def launch_args(cmd,model,effort,q):
    if SENSITIVE.search(q) or classify(q)[0]=='local':raise ValueError('Ordinary tasks only.')
    out=list(cmd)
    if model:
        if not MODEL.fullmatch(model):raise ValueError('Invalid model ID.')
        out.extend(['--model',model])
    if effort:
        if effort not in EFFORTS:raise ValueError('Invalid effort.')
        out.extend(['-c','model_reasoning_effort="'+effort+'"'])
    return [*out,'--',q]

def pick(options,caption):
    for i,x in enumerate(options,1):print(f'  {i}. {x}')
    s=input(caption+' (type a number or press Enter to cancel) ').strip()
    if not s:return
    if not s.isdecimal() or not 1<=int(s)<=len(options):raise ValueError('Invalid number.')
    return options[int(s)-1]

def project_menu(store):
    projects=sorted({x['project'] for x in store.list()})
    if not projects:print('No projects. Use Start.cmd Add a document or memory.')
    else:return pick(projects,'settings PIR Project')

def route(store):
    q=input('Enter task, or /find Keywords, /recall Keywords, /local Keywords\n> ').strip()
    import codex_ollama
    result=codex_ollama.decide(store,q,progress=lambda m:print(m,flush=True))
    tier=result['tier']
    print('Local routing ·',LABELS[tier],'·',codex_ollama.describe(result))
    if SENSITIVE.search(q):
        print('Potential credentials blocked, Redact sensitive information.')
        return
    if tier=='local':
        project=project_menu(store)
        if project:
            data=preview(store,dict(query=q,project=project))
            for hit in data['hits']:
                print(hit['title'],'·',hit['offset'],re.sub(r'[\x00-\x1f\x7f-\x9f]',' ',hit['text']))
            print('Total',len(data['hits']),'records. Not started Codex.')
        return
    cmd=codex_command()
    if not cmd:raise ValueError('Not detected Codex CLI. Press CODEX.md Install, Run codex Restart after login.')
    path=input('Project directory(Full path, Trusted folders only, Enter to cancel) ').strip().strip('"')
    if not path:return
    work=Path(path).expanduser()
    if not work.is_absolute() or not work.is_dir():raise ValueError('Enter an existing absolute directory.')
    work=work.resolve()
    private=store.path.resolve().parent
    if work==private or private in work.parents or work in private.parents:
        raise ValueError('Workspace overlaps PIR private data. Use a separate project directory.')
    print('Use',cmd[0])
    print('read access Codex visible models, may connect online. No task will be sent.')
    models=catalog(cmd,work)
    pins_path=store.path.parent/'codex-tiers.json'
    pins=json.loads(pins_path.read_text(encoding='utf-8-sig')) if pins_path.exists() else {}
    if not isinstance(pins,dict):raise ValueError('Check codex-tiers.json.')
    if not models:print('Catalog unavailable, Only available option CLI default settings. Check login and version.')
    while True:
        for k,key in enumerate(('light','standard','deep'),1):
            m,e=select(key,models,pins)
            print(k,LABELS[key],m or 'CLI Default',e or 'default effort', '←' if key==tier else '')
        change=input('Enter to keep this tier · 1/2/3 change tier · M pin model · Q exit ').lower().strip()
        if not change:break
        if change in ('1','2','3'):tier=('light','standard','deep')[int(change)-1]
        elif change=='m' and models:
            name=pick([m['name'] for m in models],'for‘'+LABELS[tier]+'’Select model')
            if name:
                pins[tier]=name
                if input('Save model for this tier locally? [y/N] ').lower()=='y':
                    pins_path.write_text(json.dumps(pins,ensure_ascii=False,indent=2),encoding='utf8')
        else:return
    model,effort=select(tier,models,pins)
    args=launch_args(cmd,model,effort,q)
    print('new session ·',model or 'CLI Default','·',effort or 'default effort','·',work)
    print('Task text(visible in local process arguments)\n'+q)
    print('Codex uses your current login, provider, project rules and permissions. Charges may apply. Enabled Codex hooks may attach project data.')
    if input('Start Codex and submit this task? [y/N] ').lower()!='y':return
    rc=subprocess.call(args,cwd=work)
    if rc:print('Codex exit code',rc,'. Not retried.')

def main(store,action):
    try:
        if action=='route':return route(store)
        path=config_file()
        print('Personal config',path)
        if action=='remove':
            if input('Revoke access, Clear proposals and remove PIR automatic config? [y/N] ').lower()=='y':
                detach(store,path)
                print('Disconnected. Restart client.')
            return
        parse(read_config(path))
        demo=not store.list()
        if demo:
            if input('Empty database. Create Codex demo project with two sample records? [y/N] ').lower()!='y':return
            project='Codex Demo'
            store.save(dict(kind='doc',project=project,title='Project Shanhai',body='Project Shanhai review is on Thursday 16:30.',privacy=1))
            store.save(dict(kind='memory',project=project,title='Project Shanhai code',body='Project Shanhai uses code K902.',privacy=1))
        else:project=project_menu(store)
        if not project:return
        choice=pick(['Documents only','Documents and memories','Documents and memories, can submit proposals'],'Access scope')
        if not choice:return
        print('Project access',project,'·',choice,'· 30 days. including future records L0–L2, excluding L3.')
        print('All projects using this config can discover the tool. Results may reach cloud. Token stored in plain text in personal config.')
        if input('Back up configuration and add grant? [y/N] ').lower()!='y':return
        name=attach(store,path,project,choice.startswith('Documents and memories, can'),'doc' if choice=='Documents only' else 'both')
        print('Written',name,'. Restart Codex, check /mcp and call pir_status first.')
        if demo:print('Test question: Use PIR Find the Shanhai review time and code.')
    except (KeyboardInterrupt,EOFError):print('Stopped.')
    except (ValueError,OSError,KeyError,subprocess.SubprocessError) as ex:
        print('PIR |',str(ex) if type(ex) is ValueError else 'Incomplete, Check CLI, configuration and file permissions.')
        raise SystemExit(1)
