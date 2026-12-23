"""Run from the extracted release. Dev-only Node 20+, Python 3.10+."""
import os,sys,threading,tempfile,subprocess
from pathlib import Path
base=Path(__file__).resolve().parent
sys.path.insert(0,str(base.parent/'PIR'))
import app,deepseek,base64,test_documents,codex_workbench
from unittest.mock import patch
answer=dict(choices=[dict(message=dict(content='模拟回答 [1]'),finish_reason='stop')],usage=dict(prompt_tokens=50,completion_tokens=10))
from test_v2 import Fixture,local_server
from vault import Vault
class WithTier(Fixture):
    def __call__(self,path,data=None,*args):
        if path=='chat' and data.get('format',{}).get('required')==['tier']:
            return dict(done=True,message=dict(content='{"tier":"deep"}'))
        return super().__call__(path,data,*args)
with tempfile.TemporaryDirectory() as td,local_server(WithTier()):
    v=Vault(Path(td)/'ui.sqlite3')
    v.save(dict(kind='memory',title='果蔬',body='苹果'))
    import access,mcp_bridge,json
    g=access.issue(v,dict(label='UI',project='个人',scope='both',propose=True,expires='2099-01-01'))
    m=mcp_bridge.Server(v.path,json.loads(g['config']['standard'])['mcpServers'][g['name']]['env']['PIR_GRANT'])
    assert not m.tools('tools/call',dict(name='pir_propose_memory',arguments=dict(title='待审核',body='喜欢青苹果')))['isError']
    import automation as auto
    os.environ['CODEX_HOME']=str(Path(td)/'home')
    cfg=auto.cli.config_file()
    cfg.parent.mkdir()
    cfg.write_bytes(g['config']['codex'].encode())
    work=Path(td)/'repo'
    work.mkdir()
    with v.connect(True) as db:auto.bind(db,work,g['id'],True,2)
    fake_models=[dict(name='example-sol',default=True,efforts=['low','medium','high'])]
    def reply(body,report):
        assert body['effort']=='high'
        assert '苹果' in body['input'] and 'example-sol'==body['model']
        if report:report('codex',model='example-sol')
        return dict(codex=True,model=body['model'],cloud_model=body['model'],answer='苹果 [1]',status='完成',ms=123,warning='',fallback=False)
    with patch.object(codex_workbench,'catalog',return_value=fake_models),patch.object(codex_workbench,'invoke',side_effect=reply) as codex,patch.object(deepseek,'call',return_value=answer) as fake,app.server(v,0) as srv:
        t=threading.Thread(target=srv.serve_forever,daemon=True)
        t.start()
        try:
            env=dict(os.environ,TEST_BOOK=base64.b64encode(test_documents.book()).decode(),TEST_URL=f'http://127.0.0.1:{srv.server_port}/?run={srv.launch}#{srv.key}')
            subprocess.run(['node',str(base/'client.cjs')],cwd=base.parent/'PIR',env=env,check=True)
            assert codex.call_count==2
            assert fake.call_count==2
            assert fake.call_args.kwargs['allow_http'] and '苹果' in str(fake.call_args.args[1])
            assert fake.call_args_list[0].args[1]['model']=='deepseek-v4-pro'
            assert fake.call_args_list[0].args[1]['max_tokens']==8192
            assert '苹果' in str(fake.call_args.args[1])
            assert v.cloud.status()['spent']['day']==900
            assert not v.choices()
            assert v.settings()['embed']=='vec'
            assert len(v.list())==5
            imported,=[x for x in v.list() if x['project']=='新项目']
            assert imported['kind']=='doc' and imported['privacy']==3 and imported['title']=='计划.xlsx · 研发'
            assert len(app.access.grants(v))==1
        finally:
            srv.shutdown()
