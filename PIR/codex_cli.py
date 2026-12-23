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
    if not base.is_absolute():raise ValueError('CODEX_HOME 需要绝对路径。')
    return base/'config.toml'

def read_config(path):
    if path.is_symlink() or (path.exists() and getattr(path.stat(),'st_file_attributes',0)&0x400):
        raise ValueError('不自动修改重定向的配置，请使用手动接入。')
    raw=path.read_bytes() if path.exists() else b''
    if len(raw)>2_000_000:raise ValueError('配置过大，请手动设置。')
    return raw

def parse(raw):
    try:
        import tomllib
    except ImportError:
        raise ValueError('自动配置需要 Python 3.11+，也可以在工作台手动生成 TOML。') from None
    try:
        return tomllib.loads(raw.decode('utf-8-sig'))
    except (ValueError,RecursionError):
        raise ValueError('现有或合并后的 TOML 无法解析，请手动检查配置。') from None

def write_config(path,old,new):
    parse(new)
    path.parent.mkdir(mode=0o700,parents=True,exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent,prefix='.pir-',delete=False) as f:
        tmp=Path(f.name)
        f.write(new)
    try:
        if read_config(path)!=old:raise ValueError('配置已变化，停止修改。')
        if old:
            with tempfile.NamedTemporaryFile(dir=path.parent,prefix='before-pir-',suffix='.bak',delete=False) as f:
                f.write(old)
                print('个人配置备份（含私密信息，请勿分享）',f.name)
        if read_config(path)!=old:raise ValueError('配置已变化，停止修改。')
        os.replace(tmp,path)
    finally:
        tmp.unlink(missing_ok=True)

def attach(store,path,project,propose=False,scope='both'):
    old=read_config(path)
    original=parse(old)
    if START.encode() in old:
        raise ValueError('已配置过 PIR。要更换项目，请先运行 Disconnect-Codex.cmd。')
    grant=access.issue(store,dict(project=project,label='Codex · 本地接入',scope=scope,propose=propose,
        expires=str(dt.date.today()+dt.timedelta(days=30))))
    try:
        block=grant['config']['codex'].encode()
        marker=grant['id']+' '+hashlib.sha256(block).hexdigest()
        new=old+b'\n'+(START+marker+'\n').encode()+block+(END+marker+'\n').encode()
        all_cfg=parse(new)
        cfg=all_cfg['mcp_servers'].pop(grant['name'])
        if not all_cfg['mcp_servers'] and 'mcp_servers' not in original:del all_cfg['mcp_servers']
        if original!=all_cfg or cfg!=parse(block)['mcp_servers'][grant['name']]:
            raise ValueError('已有配置冲突，已取消。')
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
        raise ValueError('未检测到完整的自动写入块。请从工作台撤销授权，再检查个人配置。')
    key=m[1].decode()
    cfg=parse(m[3])['mcp_servers']['pir_'+key[:8]]
    if Path(cfg['args'][-1]).resolve()!=store.path.resolve():
        raise ValueError('配置来自另一个数据库，请在原工作台撤销。')
    # Reconstruct the original byte offsets, preserving every unrelated setting.
    a=len(b''.join(old.splitlines(keepends=True)[:raw[:m.start()+1].count(b'\n')]))
    b=len(b''.join(old.splitlines(keepends=True)[:raw[:m.end()].count(b'\n')]))
    new=old[:a-1]+old[b:]
    expected=parse(old)
    expected['mcp_servers'].pop('pir_'+key[:8])
    after=parse(new)
    if not expected['mcp_servers'] and 'mcp_servers' not in after:del expected['mcp_servers']
    if expected!=after:raise ValueError('配置块有其他依赖，请手动检查。')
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
            rpc(1,'initialize',dict(clientInfo=dict(name='pir_local',title='PIR',version='0.8.7')))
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
    if SENSITIVE.search(q) or classify(q)[0]=='local':raise ValueError('仅允许普通任务。')
    out=list(cmd)
    if model:
        if not MODEL.fullmatch(model):raise ValueError('模型名异常。')
        out.extend(['--model',model])
    if effort:
        if effort not in EFFORTS:raise ValueError('推理档位异常。')
        out.extend(['-c','model_reasoning_effort="'+effort+'"'])
    return [*out,'--',q]

def pick(options,caption):
    for i,x in enumerate(options,1):print(f'  {i}. {x}')
    s=input(caption+'（输入编号，回车取消） ').strip()
    if not s:return
    if not s.isdecimal() or not 1<=int(s)<=len(options):raise ValueError('编号无效。')
    return options[int(s)-1]

def project_menu(store):
    projects=sorted({x['project'] for x in store.list()})
    if not projects:print('还没有项目。请用 Start.cmd 新增一篇文档或记忆。')
    else:return pick(projects,'选择 PIR 项目')

def route(store):
    q=input('输入任务，或 /find 关键词、/recall 关键词、/local 关键词\n> ').strip()
    import codex_ollama
    result=codex_ollama.decide(store,q,progress=lambda m:print(m,flush=True))
    tier=result['tier']
    print('本机路由 ·',LABELS[tier],'·',codex_ollama.describe(result))
    if SENSITIVE.search(q):
        print('已拦截疑似凭据，请脱敏。')
        return
    if tier=='local':
        project=project_menu(store)
        if project:
            data=preview(store,dict(query=q,project=project))
            for hit in data['hits']:
                print(hit['title'],'·',hit['offset'],re.sub(r'[\x00-\x1f\x7f-\x9f]',' ',hit['text']))
            print('共',len(data['hits']),'条。未启动 Codex。')
        return
    cmd=codex_command()
    if not cmd:raise ValueError('未检测到 Codex CLI。请按 CODEX.md 安装，运行 codex 登录后重开。')
    path=input('目标代码目录（完整路径，仅选择可信工作区，回车取消） ').strip().strip('"')
    if not path:return
    work=Path(path).expanduser()
    if not work.is_absolute() or not work.is_dir():raise ValueError('请填写已有目录的绝对路径。')
    work=work.resolve()
    private=store.path.resolve().parent
    if work==private or private in work.parents or work in private.parents:
        raise ValueError('工作目录与 PIR 私有数据重叠。请使用独立的代码目录。')
    print('使用',cmd[0])
    print('读取 Codex 可见模型，可能联网。此步骤不提交任务。')
    models=catalog(cmd,work)
    pins_path=store.path.parent/'codex-tiers.json'
    pins=json.loads(pins_path.read_text(encoding='utf-8-sig')) if pins_path.exists() else {}
    if not isinstance(pins,dict):raise ValueError('请检查 codex-tiers.json。')
    if not models:print('模型列表不可用，仅可选 CLI 默认设置。请核对登录与版本。')
    while True:
        for k,key in enumerate(('light','standard','deep'),1):
            m,e=select(key,models,pins)
            print(k,LABELS[key],m or 'CLI 默认',e or '默认推理', '←' if key==tier else '')
        change=input('回车采用当前档，输入 1/2/3 改档，M 绑定模型，Q 退出 ').lower().strip()
        if not change:break
        if change in ('1','2','3'):tier=('light','standard','deep')[int(change)-1]
        elif change=='m' and models:
            name=pick([m['name'] for m in models],'为「'+LABELS[tier]+'」选择模型')
            if name:
                pins[tier]=name
                if input('将该档的模型名称存为本机偏好？[y/N] ').lower()=='y':
                    pins_path.write_text(json.dumps(pins,ensure_ascii=False,indent=2),encoding='utf8')
        else:return
    model,effort=select(tier,models,pins)
    args=launch_args(cmd,model,effort,q)
    print('新会话 ·',model or 'CLI 默认','·',effort or '默认推理','·',work)
    print('任务正文（可见于本机进程参数）\n'+q)
    print('CLI 沿用已有登录、提供商、项目规则及工具权限，可能使用云端额度。已启用的 Codex 钩子可能自动附加项目资料。')
    if input('启动 Codex 并提交此任务？[y/N] ').lower()!='y':return
    rc=subprocess.call(args,cwd=work)
    if rc:print('Codex 已退出，返回码',rc,'。未自动重发。')

def main(store,action):
    try:
        if action=='route':return route(store)
        path=config_file()
        print('个人配置',path)
        if action=='remove':
            if input('撤销该授权、清除其待审候选并移除 PIR 自动配置？[y/N] ').lower()=='y':
                detach(store,path)
                print('已断开。请重启客户端。')
            return
        parse(read_config(path))
        demo=not store.list()
        if demo:
            if input('空库。创建 Codex 演示项目和两条虚构资料？[y/N] ').lower()!='y':return
            project='Codex 演示'
            store.save(dict(kind='doc',project=project,title='山海计划',body='山海计划复盘定在星期四 16:30。',privacy=1))
            store.save(dict(kind='memory',project=project,title='山海计划代号',body='山海计划的内部代号为 K902。',privacy=1))
        else:project=project_menu(store)
        if not project:return
        choice=pick(['仅文档','文档与有效记忆','文档与有效记忆，可投递待审候选'],'授权范围')
        if not choice:return
        print('授权项目',project,'·',choice,'· 30 天。包含未来新增 L0–L2，排除 L3。')
        print('所有使用该个人配置的项目均可发现此工具。读取结果可能送云端。令牌以明文保存在个人配置。')
        if input('备份个人配置并添加此授权？[y/N] ').lower()!='y':return
        name=attach(store,path,project,choice.startswith('文档与有效记忆，可'),'doc' if choice=='仅文档' else 'both')
        print('已写入',name,'。重启本机 Codex，执行 /mcp，先调用 pir_status。')
        if demo:print('测试提问：用 PIR 查找山海计划的复盘时间和代号。')
    except (KeyboardInterrupt,EOFError):print('已中止。')
    except (ValueError,OSError,KeyError,subprocess.SubprocessError) as ex:
        print('PIR |',str(ex) if type(ex) is ValueError else '操作未完成，请检查 CLI、配置和文件权限。')
        raise SystemExit(1)
