"""Linux QA only. Isolated temporary Codex config, mock HTTP model provider and fake Ollama."""
import sys,os,tempfile,json,http.server,threading,time,re,pexpect,shutil
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'PIR'))
from test_router_model import Sim
from test_v2 import local_server
import codex_auto as a,codex_ollama as llm
from vault import Vault
data=[]
class Handler(http.server.BaseHTTPRequestHandler):
    def log_message(self,*a):pass
    def do_GET(self):self.send_error(404)
    def do_POST(self):
        raw=self.rfile.read(int(self.headers.get('Content-Length',0)))
        print('POST',self.path,len(raw),flush=True)
        data.append(json.loads(raw))
        self.send_response(200)
        self.send_header('Content-Type','text/event-stream')
        self.end_headers()
        self.wfile.write(b'event: response.completed\ndata: {"type":"response.completed","response":{"id":"demo_response","status":"completed","output":[]}}\n\n')
with tempfile.TemporaryDirectory() as td,http.server.ThreadingHTTPServer(('127.0.0.1',0),Handler) as srv:
    base=Path(td)
    work=base/'test project';work.mkdir()
    home=base/'codex';home.mkdir()
    threading.Thread(target=srv.serve_forever,daemon=True).start()
    (home/'config.toml').write_text(f"""model_provider = "fixture"
check_for_update_on_startup = false
project_doc_max_bytes = 0
[model_providers.fixture]
name = "LocalFixture"
base_url = "http://127.0.0.1:{srv.server_port}/v1"
wire_api = "responses"
[projects."{work}"]
trust_level="trusted"
""")
    path=os.environ['PATH']
    os.environ.clear()
    os.environ.update(PATH=path,TERM='xterm-256color',HOME=td,CODEX_HOME=str(home),LANG='C.UTF-8')
    v=Vault(base/'data'/'pir.sqlite3')
    fake=Sim()
    q='PIR fixture 417 中文任务'
    for tier in ['light','standard','deep']:
        data.clear()
        fake.tier=tier
        with local_server(fake):
            llm.configure(v,'hybrid','gen')
            directory,args=a.plan(v,work,q)
        print(args,flush=True)
        p=pexpect.spawn(args[0],args[1:],cwd=str(work),env=dict(os.environ),timeout=1,dimensions=(45,120))
        out=b''
        end=time.time()+9
        try:
            while not data and time.time()<end:
                try:
                    buf=p.read_nonblocking(size=16384,timeout=.15)
                    out+=buf
                    if b'\x1b[6n' in buf:p.send(b'\x1b[1;1R')
                    if b'\x1b[c' in buf:p.send(b'\x1b[?1;2c')
                except pexpect.TIMEOUT:pass
                except pexpect.EOF:break
        finally:
            p.close(force=True)
        if not data:print(re.sub(rb'\x1b\[[0-9:;?]*[a-zA-Z]',b'',out)[-1200:].decode('utf-8','ignore'))
        assert len(data)==1
        obj=data[0]
        print(obj.get('model'),obj.get('reasoning'),q in json.dumps(obj.get('input'),ensure_ascii=False))
        assert obj['model']==args[2] and q in json.dumps(obj['input'],ensure_ascii=False)
        assert obj['reasoning']['effort']==args[4].split('"')[1]
    srv.shutdown()
