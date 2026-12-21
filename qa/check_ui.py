"""Run from the extracted release. Dev-only Node 20+, Python 3.10+."""
import os,sys,threading,tempfile,subprocess
from pathlib import Path
base=Path(__file__).resolve().parent
sys.path.insert(0,str(base.parent/'PIR'))
import app,deepseek
from unittest.mock import patch
answer=dict(choices=[dict(message=dict(content='模拟回答 [1]'),finish_reason='stop')],usage=dict(prompt_tokens=50,completion_tokens=10))
from test_v2 import Fixture,local_server
from vault import Vault
with tempfile.TemporaryDirectory() as td,local_server(Fixture()):
    v=Vault(Path(td)/'ui.sqlite3')
    v.save(dict(kind='memory',title='果蔬',body='苹果'))
    with patch.object(deepseek,'call',return_value=answer) as fake,app.server(v,0) as srv:
        t=threading.Thread(target=srv.serve_forever,daemon=True)
        t.start()
        try:
            env=dict(os.environ,TEST_URL=f'http://127.0.0.1:{srv.server_port}/?run={srv.launch}#{srv.key}')
            subprocess.run(['node',str(base/'client.cjs')],cwd=base.parent/'PIR',env=env,check=True)
            fake.assert_called_once()
            assert fake.call_args.args[1]['model']=='deepseek-v4-pro'
            assert fake.call_args.args[1]['max_tokens']==8192
            assert '苹果' in str(fake.call_args.args[1])
            assert v.cloud.status()['spent']['day']==720
            assert not v.choices()
            assert v.settings()['embed']=='vec'
            assert len(v.list())==3
            assert not app.access.grants(v)
        finally:
            srv.shutdown()
