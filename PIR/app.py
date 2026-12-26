"""PIR 0.8.9. Local process, browser console, session-scoped API."""
import argparse
import http.server
import json
import os
import pathlib
import re
import secrets
import sqlite3
import sys
import threading
import webbrowser

ROOT = pathlib.Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT))
from vault import Vault, today
import router
import semantic
import memories
import access
import answer_log
import workbench_settings as worksettings


def dispatch(store, action, data):
    if not isinstance(data,dict):
        raise ValueError('Invalid request.')
    if action in ('doc-preview','doc-import'):
        import documents
        if action=='doc-import' and 'privacy' not in data:
            data=dict(data,privacy=worksettings.privacy(store)['importLevel'])
        return documents.preview(data) if action=='doc-preview' else documents.commit(store,data)
    if action=='privacy-defaults':return worksettings.privacy(store,data)
    if action=='ollama-catalog':return worksettings.catalog()
    if action=='local-roles':
        return worksettings.configure(store,data) if data else worksettings.current(store)
    if action.startswith('answers-'):return answer_log.dispatch(store,action,data)
    if action == 'state':
        return dict(defaults=worksettings.privacy(store),roles=worksettings.current(store),answers=answer_log.read(store),items=store.list(),config=store.settings(),day=today(),path=str(store.path),index=semantic.status(store),cloud=store.cloud.status())
    if action=='cloud-status':return store.cloud.status()
    if action=='cloud-configure' and data.get('confirm') is True:return store.cloud.configure(data)
    if action=='cloud-quote':return store.cloud.quote(data)
    if action=='cloud-send':return store.cloud.send(data)
    if action=='extract':
        if data.get('model') and data.get('confirm') is not True:
            raise ValueError('Confirm local model use.')
        if data.get('id'):
            doc=store.get(data['id'])
            if doc['kind']!='doc':raise ValueError('Choose a document.')
            return memories.extract(store,doc['body'],doc['project'],'Document · '+doc['title'],data.get('model') is True,privacy=doc['privacy'],locations=True)
        return memories.extract(store,data.get('text'),data.get('project','个人'),'Manual extraction',data.get('model') is True)
    if action=='timeline':
        return memories.as_of(store,data.get('day'),data.get('project',''),data.get('query',''))
    if action=='history':
        return store.history(data.get('id'))
    if action=='audit':
        return memories.audit(store,data.get('project',''))
    if action in ('agent-state','agent-control','agent-preview'):
        import automation
        if action=='agent-state':return automation.state(store)
        if action=='agent-control':return automation.control(store,data)
        return automation.simulate(store,data)
    if action=='cx-models':
        import codex_workbench
        return codex_workbench.catalog_view(store)
    if action=='cx-router':
        import codex_ollama
        if data.get('confirm') is True:
            return codex_ollama.configure(store,data.get('mode'),data.get('model'))
        return codex_ollama.settings(store)
    if action=='cx-preview':
        from codex_local import preview
        return preview(store,data)
    if action=='cx-inbox':
        import inbox
        return inbox.pending(store)
    if action=='cx-discard' and data.get('confirm') is True:
        import inbox
        return inbox.discard(store,data.get('id'))
    if action=='cx-save-draft' and data.get('confirm') is True:
        import inbox
        return inbox.save(store,data.get('item'))
    if action=='cx-memory-log':
        import memory_changes
        return memory_changes.history(store,data.get('before'))
    if action=='cx-undo-memory' and data.get('confirm') is True:
        import memory_changes
        return memory_changes.undo(store,data.get('id'))
    if action=='grants':
        return access.grants(store)
    if action=='issue' and data.get('confirm') is True:
        return access.issue(store,data)
    if action=='grant-memory-write' and data.get('confirm') is True:
        return access.set_memory_write(store,data.get('id'),data.get('enabled'))
    if action=='revoke' and data.get('confirm') is True:
        access.revoke(store,data.get('id'))
        return {}
    if action == 'choices':
        return store.choices()
    if action == 'correct' and data.get('confirm') is True:
        router.remember(store,data)
        return {}
    if action == 'forget' and data.get('confirm') is True:
        store.forget(data.get('id'))
        return {}
    if action == 'index':
        return semantic.status(store)
    if action == 'build' and data.get('confirm') is True:
        return semantic.build(store)
    if action == 'clear-index' and data.get('confirm') is True:
        semantic.clear(store)
        return semantic.status(store)
    if action == 'item':
        return store.get(data.get('id'))
    if action == 'route':
        return router.route_only(store,data.get('query'),data.get('mode','auto'),data.get('project',''))
    if action == 'query':
        return store.cloud.run(data)
    if action == 'save' and data.get('confirm') is True:
        item=data.get('item')
        if isinstance(item,dict) and 'privacy' not in item and item.get('kind') in ('doc','memory'):
            value=store.get(item['id'])['privacy'] if item.get('id') else worksettings.privacy(store)[item['kind']]
            item=dict(item,privacy=value)
        return memories.commit(store,item,data.get('resolution',''),data.get('expected'))
    if action == 'delete' and data.get('confirm') is True:
        store.delete(data.get('id'),data.get('rev'))
        return {}
    if action == 'export':
        return dict(format='pir-4',items=store.list(True))
    if action == 'restore' and data.get('confirm') is True:
        store.restore(data.get('backup'))
        return {}
    if action == 'models':
        return {'models':router.models()}
    if action == 'configure' and data.get('confirm') is True:
        return router.configure(store,data)
    raise ValueError('Confirmation required or unsupported action.')


class Handler(http.server.BaseHTTPRequestHandler):
    def log_message(self,*args):
        pass

    def setup(self):
        super().setup()
        self.connection.settimeout(20)

    def reply(self,status,obj,typ='application/json'):
        raw = obj if isinstance(obj, bytes) else json.dumps(obj,ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header('Content-Length',str(len(raw)))
        self.send_header('Content-Type',typ+'; charset=utf-8')
        self.send_header('Cache-Control','no-store')
        self.send_header('X-Content-Type-Options','nosniff')
        self.send_header('Referrer-Policy','same-origin')
        self.send_header('Content-Security-Policy',"default-src 'self'; frame-ancestors 'none'; object-src 'none'; base-uri 'none'; form-action 'none'")
        self.end_headers()
        self.wfile.write(raw)

    def check_site(self):
        host = '127.0.0.1:'+str(self.server.server_port)
        if self.headers.get_all('Host') != [host]:
            return 'PIR-HOST'
        origins = self.headers.get_all('Origin', [])
        if origins and origins != ['http://'+host]:
            return 'PIR-ORIGIN'
        return None

    def denied(self,code):
        messages = {
            'PIR-HOST': 'Workspace address mismatch, Open the current 127.0.0.1 address.',
            'PIR-ORIGIN': 'Origin check failed. Open the new launch link in a fresh browser window.',
            'PIR-NOKEY': 'Missing session key, Reconnect.',
            'PIR-KEY': 'Key mismatch, Use latest launch URL.',
        }
        print('[PIR] '+code,flush=True)
        self.reply(403,{'code':code,'error':messages[code]})

    def do_GET(self):
        files = {'/':('index.html','text/html'),'/app.js':('app.js','text/javascript'),'/style.css':('style.css','text/css')}
        for asset in ('markdown-it.min.js','katex.min.js','highlight.min.js','render.js'):
            files['/'+asset]=(asset,'text/javascript')
        for asset in ('katex.min.css','code.min.css'):
            files['/'+asset]=(asset,'text/css')
        if re.fullmatch(r'/fonts/KaTeX_[A-Za-z0-9-]+[.]woff2',self.path) and (ROOT/'web'/self.path[1:]).is_file():
            files[self.path]=(self.path[1:],'font/woff2')
        path = '/' if re.fullmatch(r'/[?]run=[a-f0-9]{10}', self.path) else self.path
        if self.check_site() or path not in files:
            return self.reply(404,{})
        name,typ=files[path]
        self.reply(200,(ROOT/'web'/name).read_bytes(),typ)

    def live(self,data):
        """Authenticated one-shot POST, one NDJSON response, no browser reconnection."""
        opened=False
        gone=False
        def emit(stage,**details):
            nonlocal opened,gone
            if gone:return
            try:
                if not opened:
                    self.close_connection=True
                    self.send_response(200)
                    self.send_header('Content-Type','application/x-ndjson; charset=utf-8')
                    self.send_header('Cache-Control','no-store, no-transform')
                    self.send_header('Connection','close')
                    self.send_header('X-Content-Type-Options','nosniff')
                    self.end_headers()
                    opened=True
                raw=json.dumps(dict(stage=stage,**details),ensure_ascii=False).encode('utf8')
                self.wfile.write(raw+b'\n')
                self.wfile.flush()
            except OSError:
                # A tab closing must not cause a second request or interrupt settlement.
                gone=True
        try:
            result=self.server.store.cloud.send(data,emit)
            emit('final',result=result)
        except ValueError as e:
            if not opened and not gone:raise
            emit('error',error=str(e))
        except Exception:
            if not opened and not gone:raise
            emit('error',error='Request failed, Check usage first, Avoid duplicate requests.')

    def do_POST(self):
        problem = self.check_site()
        if problem:
            return self.denied(problem)
        if not self.path.startswith('/api/'):
            return self.reply(404,{})
        keys = self.headers.get_all('X-PIR-Key',[])
        if not keys or not keys[0]:
            return self.denied('PIR-NOKEY')
        if len(keys)!=1 or not keys[0].isascii() or not secrets.compare_digest(self.server.key,keys[0]):
            return self.denied('PIR-KEY')
        try:
            size = int(self.headers.get('Content-Length','0'))
            if not 0<size<=64*1024*1024 or self.headers.get_content_type()!='application/json':
                return self.reply(413,{'error':'Request must be 64 MiB within JSON.'})
            args=json.loads(self.rfile.read(size))
            if self.path=='/api/cloud-live':
                if not isinstance(args,dict):raise ValueError('Invalid request.')
                return self.live(args)
            result = dispatch(self.server.store,self.path[5:],args)
        except (TypeError,OverflowError,UnicodeError,json.JSONDecodeError,RecursionError):
            return self.reply(400,{'error':'Invalid data, Check input format.'})
        except router.ModelError as e:
            return self.reply(400,{'error':str(e),'code':'PIR-MODEL'})
        except ValueError as e:
            return self.reply(400,{'error':str(e)})
        except (sqlite3.Error,OSError):
            return self.reply(500,{'error':'Local I/O failed, Check storage, write permissions and database.'})
        self.reply(200,result)


def server(store,port=17861):
    srv = http.server.ThreadingHTTPServer(('127.0.0.1',port),Handler)
    srv.key = secrets.token_urlsafe(32)
    srv.launch = secrets.token_hex(5)
    srv.store = store
    return srv


def main():
    p=argparse.ArgumentParser()
    p.add_argument('--data',type=pathlib.Path,default=ROOT/'data')
    p.add_argument('--port',type=int,default=17861)
    p.add_argument('--no-browser',action='store_true')
    p.add_argument('--serve-model',action='store_true')
    p.add_argument('--semantic-service',action='store_true')
    p.add_argument('--benchmark',action='store_true',help='evaluate synthetic intent and retrieval cases only')
    p.add_argument('--with-vectors',action='store_true',help='include a local embedding model in benchmark')
    p.add_argument('--build-index',action='store_true')
    p.add_argument('--router-model',action='store_true')
    p.add_argument('--automation',action='store_true')
    p.add_argument('--standalone',action='store_true',help='run Router and Codex without the PIR memory database')
    p.add_argument('--check-dialog',action='store_true')
    p.add_argument('--check-automation',action='store_true')
    p.add_argument('--router-test',action='store_true')
    p.add_argument('--codex',choices=['connect','route','remove','auto','preview','dialog'])
    p.add_argument('--check-mcp',action='store_true')
    p.add_argument('--test',action='store_true')
    p.add_argument('--check-model',action='store_true')
    p.add_argument('--use-model',metavar='NAME',help='set local answer model only')
    p.add_argument('--evaluate',action='store_true')
    p.add_argument('--hybrid',action='store_true',help='use real automatic routing in evaluation')
    p.add_argument('--eval-model', default='')
    p.add_argument('--route-only',action='store_true')
    p.add_argument('--query')
    p.add_argument('--mode',default='auto')
    p.add_argument('--project',default='')
    args=p.parse_args()
    if args.evaluate:
        import evaluate_router
        print('Development set')
        evaluate_router.report(args.eval_model,hybrid=args.hybrid)
        print('Separate check set')
        evaluate_router.report(args.eval_model,evaluate_router.CHECK,hybrid=args.hybrid)
        return
    if args.benchmark:
        import benchmark
        try:
            benchmark.run(args.with_vectors)
        except router.ModelError as e:
            raise SystemExit(str(e)) from None
        return
    if args.serve_model or args.semantic_service:
        import model_service
        model_service.serve(ROOT,args.semantic_service)
        return
    if args.check_dialog:
        import unittest
        suite=unittest.defaultTestLoader.loadTestsFromName('test_dialog')
        ok=unittest.TextTestRunner(verbosity=2).run(suite).wasSuccessful()
        print('PIR 0.8.9 | DIALOG OFFLINE', 'OK' if ok else 'FAILED')
        raise SystemExit(not ok)
    if args.check_automation:
        import unittest
        suite=unittest.defaultTestLoader.loadTestsFromName('test_auto')
        ok=unittest.TextTestRunner(verbosity=2).run(suite).wasSuccessful()
        print('PIR 0.8.9 | AUTOMATION OFFLINE', 'OK' if ok else 'FAILED')
        raise SystemExit(not ok)
    if args.check_mcp:
        import unittest
        suite=unittest.defaultTestLoader.loadTestsFromName('test_mcp_args')
        ok=unittest.TextTestRunner(verbosity=2).run(suite).wasSuccessful()
        print('PIR 0.8.9 | MCP OFFLINE', 'OK' if ok else 'FAILED')
        raise SystemExit(not ok)
    if args.test:
        import unittest, test_pir, test_v2, test_v3, test_v4, test_live
        suite=unittest.defaultTestLoader.loadTestsFromNames(['test_pir','test_v2','test_v3','test_v4','test_live','test_codex','test_router_model','test_mcp_args','test_auto','test_codex_auto','test_dialog','test_documents','test_workbench','test_effort','test_http_relay','test_answers','test_settings','test_picker','test_center','test_permissions'])
        raise SystemExit(not unittest.TextTestRunner(verbosity=2).run(suite).wasSuccessful())
        return
    if args.check_model:
        names=router.models()
        name=next((x for x in names if x=='qwen2.5:1.5b'),None)
        if not name:
            raise SystemExit('Model not found on port 11439.')
        print('Raw model route:',router.llm_route(name,'根据笔记总结实验结果'))
        print('Auto route:',router.decide('根据笔记总结实验结果','auto',name)[0])
        print('Chat:',router.generate(name,'Answer briefly','What is 2 + 3?'))
        return
    os.umask(0o077)
    path=args.data.resolve()/'pir.sqlite3'
    command=args.router_model or args.router_test or args.automation or args.codex in ('dialog','auto','preview')
    if args.standalone and not command:p.error('--standalone requires a Router or Codex command')
    if command:
        from launcher_store import open_store
        store=open_store(path,args.standalone)
    else:
        store=Vault(path)
    if args.router_model:
        import model_service
        return model_service.serve(ROOT,route_store=store)
    if args.automation:
        if store.standalone:
            import codex_auto
            return codex_auto.main(store)
        import automation
        return automation.main(store)
    if args.router_test:
        import codex_ollama
        return codex_ollama.benchmark(store)
    if args.codex=='dialog':
        import codex_dialog
        return codex_dialog.main(store)
    if args.codex in ('auto','preview'):
        import codex_auto
        return codex_auto.main(store,preview=args.codex=='preview')
    if args.codex:
        import codex_cli
        return codex_cli.main(store,args.codex)
    if args.build_index:
        try:
            while True:
                status=semantic.build(store)
                print(status,flush=True)
                if status['ready']==status['total']:
                    return
        except (router.ModelError,ValueError) as e:
            raise SystemExit(str(e)) from None
    if args.use_model:
        try:
            print(router.configure(store,dict(embed=store.settings()['embed'],answer=args.use_model)))
        except (router.ModelError,ValueError) as e:
            raise SystemExit(str(e)) from None
        return
    if args.query:
        result = router.route_only(store,args.query,args.mode,args.project) if args.route_only else store.cloud.run(dict(query=args.query,mode=args.mode,project=args.project))
        print(json.dumps(result,ensure_ascii=False,indent=2))
        return
    with server(store,args.port) as srv:
        url=f'http://127.0.0.1:{srv.server_port}/?run={srv.launch}#{srv.key}'
        print('PIR 0.8.9 | Press Ctrl+C to stop. Keep this session link private.\n'+url,flush=True)
        if not args.no_browser:
            threading.Timer(.3,webbrowser.open,args=(url,)).start()
        try:
            srv.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__=='__main__':
    main()
