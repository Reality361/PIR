"""Real Codex app-server, temporary home, deterministic loopback Ollama and Responses fixtures."""
from pathlib import Path
import sys, os, tempfile, http.server, threading, json
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'PIR'))
from test_router_model import Sim
from test_v2 import local_server
from vault import Vault
import codex_ollama as llm, codex_cli as cli
from codex_dialog import Dialog,Server

calls=[]
class Handler(http.server.BaseHTTPRequestHandler):
    def log_message(self,*a):pass
    def do_GET(self):self.send_error(404)
    def do_POST(self):
        data=json.loads(self.rfile.read(int(self.headers['Content-Length'])))
        calls.append(data)
        n=len(calls)
        print('Captured',n,data.get('model'),data.get('reasoning'),flush=True)
        msg=dict(type='message',id='msg_'+str(n),role='assistant',status='completed',
                 content=[dict(type='output_text',text='reply_'+str(n)+'_fixture',annotations=[])])
        resp=dict(id='resp_'+str(n),object='response',model=data['model'],output=[msg],
            usage=dict(input_tokens=30,output_tokens=10,total_tokens=40))
        self.send_response(200)
        self.send_header('Content-Type','text/event-stream')
        self.end_headers()
        def emit(kind,**kv):
            self.wfile.write(('event: '+kind+'\ndata: '+json.dumps(dict(type=kind,**kv))+'\n\n').encode())
        emit('response.created',response=dict(resp,status='in_progress',output=[]))
        emit('response.output_item.added',item=dict(msg,content=[],status='in_progress'),output_index=0)
        emit('response.output_text.delta',item_id=msg['id'],output_index=0,content_index=0,delta=msg['content'][0]['text'])
        emit('response.output_item.done',item=msg,output_index=0)
        emit('response.completed',response=dict(resp,status='completed'))

def check(v,work,fake):
    def start():
        srv=Server(cli.codex_command(),work)
        try:return srv,Dialog(v,work,srv)
        except BaseException:srv.close();raise
    srv,d=start()
    try:
        d.mapping()
        tid=None
        inputs=['润色一句话 fixture_alpha','分析分布式架构 fixture_beta','为接口编写单元测试 fixture_gamma','继续','翻译注释 fixture_delta']
        for n,(q,tier,effort) in enumerate(zip(inputs,['light','deep','standard','standard','light'],['low','high','medium','medium','low'])):
            if n==3:
                srv.close()
                srv,d=start()
                d.dispatch('/resume')
                assert d.tid==tid and d.number==3 and d.last=='standard'
            fake.tier=tier
            if n==1:
                d.dispatch('/preview '+q)
                assert d.number==1 and d.last=='light' and len(calls)==1
            result=d.dispatch(q)
            assert result['status']=='completed',result
            if tid is None:tid=d.tid
            assert tid==d.tid and len(calls)==n+1
            raw=calls[-1]
            history=json.dumps(raw['input'],ensure_ascii=False)
            assert raw['model']==result['model'] and raw['reasoning']['effort']==effort
            assert all(history.count(x)==1 for x in inputs[:n+1]),history[-1200:]
            for i in range(n):
                assert history.count('reply_'+str(i+1)+'_fixture')==1,history[-1200:]
        assert calls[0]['model']!=calls[1]['model']
        print('PASS one thread, model switches, complete prior user/assistant messages and restart')
        d.dispatch('/new')
        assert d.dispatch('/light New-Topic')['status']=='completed'
        assert tid!=d.tid and len(calls)==6
        txt=json.dumps(calls[-1]['input'],ensure_ascii=False)
        assert 'fixture_alpha' not in txt and 'reply_1_fixture' not in txt
        print('PASS explicit new thread without previous history')
    finally:srv.close()

def check_paste(work,base):
    if os.name=='nt':return
    import pexpect,time
    msg='我们正在开发的项目代号是 Atlas-419，\n数据库使用 SQLite，最大重试次数为 3。\n请只回复收到。'
    n=len(calls)
    program=str(Path(__file__).resolve().parents[1]/'PIR'/'app.py')
    env=dict(os.environ,PIR_CALLER=str(work))
    child=pexpect.spawn(sys.executable,['-I','-B',program,'--codex','dialog','--data',str(base/'data')],cwd=str(work),env=env,encoding='utf8',timeout=20)
    try:
        child.expect_exact('PIR › ')
        child.send('/light '+msg+'\n')
        child.expect_exact('… /send 提交')
        time.sleep(.35)
        assert len(calls)==n
        child.sendline('/send')
        child.expect_exact('整段提交 · 3 行')
        child.expect_exact('已完成 1 轮')
        child.expect_exact('PIR › ')
        child.sendline('/status')
        child.expect_exact('已完成 1 轮')
        child.expect_exact('PIR › ')
        child.sendline('/exit')
        child.expect(pexpect.EOF)
        assert len(calls)==n+1
        assert calls[-1]['reasoning']['effort']=='low'
        incoming=[part.get('text') for item in calls[-1]['input'] if item.get('role')=='user' for part in item.get('content',[]) if isinstance(part,dict)]
        assert incoming.count(msg)==1,incoming
        print('PASS real terminal paste, no early POST, one intact 3-line user message, one turn')
    finally:child.close(force=True)

with tempfile.TemporaryDirectory() as td,http.server.ThreadingHTTPServer(('127.0.0.1',0),Handler) as srv:
    base=Path(td).resolve()
    work=base/'work space';work.mkdir()
    home=base/'codex';home.mkdir()
    threading.Thread(target=srv.serve_forever,daemon=True).start()
    (home/'config.toml').write_text(f"""model_provider = "fixture"
check_for_update_on_startup = false
project_doc_max_bytes = 0
[model_providers.fixture]
name = "LocalFixture"
base_url = "http://127.0.0.1:{srv.server_port}/v1"
wire_api = "responses"
[projects.{json.dumps(str(work))}]
trust_level="trusted"
""",encoding='utf8')
    env={k:v for k,v in os.environ.items() if k.upper() in ('PATH','SYSTEMROOT','PATHEXT','WINDIR','COMSPEC')}
    env.update(HOME=td,USERPROFILE=td,CODEX_HOME=str(home),LANG='C.UTF-8')
    fake=Sim()
    with patch.dict(os.environ,env,clear=True),local_server(fake):
        v=Vault(base/'data'/'pir.sqlite3')
        llm.configure(v,'hybrid','gen')
        check(v,work,fake)
        check_paste(work,base)
    srv.shutdown()
