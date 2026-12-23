"""Live CLI discovery using temporary CODEX_HOME. No model inference or real user data."""
from pathlib import Path
import json,os,sys,tempfile,subprocess
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'PIR'))
from codex_cli import attach,detach,codex_command,catalog,select
from vault import Vault
with tempfile.TemporaryDirectory() as tmp:
    base=Path(tmp)
    work=base/'code';work.mkdir()
    home=base/'home'
    os.environ['CODEX_HOME']=str(home)
    cmd=codex_command()
    store=Vault(base/'临时 例子'/'pir.sqlite3')
    store.save(dict(kind='doc',title='plan',body='sample',project='demo'))
    path=home/'config.toml'
    name=attach(store,path,'demo',True)
    import automation
    automation.install_hooks()
    assert name in subprocess.check_output([*cmd,'mcp','list'],cwd=work,timeout=15).decode()
    models=catalog(cmd,work)
    print('Picker',len(models),[select(k,models) for k in ('light','standard','deep')])
    with subprocess.Popen([*cmd,'app-server'],cwd=work,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL) as p:
        def send(**d):
            p.stdin.write(json.dumps(d).encode()+b'\n')
            p.stdin.flush()
        def read(id):
            for _ in range(200):
                msg=json.loads(p.stdout.readline())
                if msg.get('id')==id and 'method' not in msg:return msg.get('result',{})
            raise ValueError
        try:
            send(id=1,method='initialize',params=dict(clientInfo=dict(name='pir_test',version='0.5.0'),capabilities=dict(experimentalApi=True)))
            assert read(1)
            send(method='initialized')
            send(id=2,method='mcpServerStatus/list',params={'serverName':name})
            r=read(2)
            ours=next(x for x in r['data'] if x['name']==name)
            print('Codex tool names',sorted(ours['tools']))
            assert len(ours['tools'])==6
            send(id=3,method='hooks/list',params={'cwds':[str(work)]})
            result=read(3)
            entry=result['data'][0]
            assert not entry['errors'],entry['errors']
            registered={h['eventName']:h['trustStatus'] for h in entry['hooks'] if h.get('command')==automation.command()}
            print('Codex discovered PIR hooks',registered)
            assert set(registered)=={'userPromptSubmit','stop'}
        finally:
            p.terminate()
    detach(store,path)
