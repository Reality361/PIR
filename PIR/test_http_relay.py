"""Offline LAN checks. All real test traffic stays on an ephemeral loopback port."""
from http.client import HTTPConnection
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from socketserver import TCPServer
import json
import tempfile
import threading
import unittest
from unittest.mock import patch

import app
import deepseek
import endpoint
from vault import Vault

BASE='http://192.168.1.70:18080/v1'
KEY='dummy-lan-fixture'
USAGE=dict(prompt_tokens=11,completion_tokens=5)


class Tests(unittest.TestCase):
    def setUp(self):
        td=tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self.v=Vault(Path(td.name)/'test.sqlite3')
        self.g=self.v.cloud

    def configure(self,**kw):
        args=dict(base=BASE,enabled=True,auto=True,storage='session',fallback=False,limit=2048,
                  daily=3,monthly=30,key=KEY,acceptTarget=True,acceptHttp=True,compat=True,
                  models=dict(flash='relay-small',deep='relay-large'))
        return self.g.configure(dict(args,**kw))

    def quote(self):
        draft=app.dispatch(self.v,'query',dict(query='/cloud hi',privacy=1))['review']
        return self.g.quote(dict(draft=draft['draft'],question='hi',live=True))

    def test_guard(self):
        for host in ['8.8.8.8','example.org','172.15.9.1','172.32.1.1','192.169.1.2','100.64.0.1',
                     '0.0.0.0','127.1','127.0.0.2','192.168.01.1','192.168.2.999','169.254.169.254',
                     '0x7f000001','2130706433','[::1]','localhost','10.0.0.1.example.org',
                     'u@10.0.0.1','10.0.0.1:0','10.0.0.1:65536','10.0.0.1#p','10.0.0.1?x=y',
                     '10.0.0.1/../v1','10.0.0.1/v1\r\nHost:x','10.0.0.1/%2e%2e','10.0.0.1//chat/completions']:
            with self.subTest(host=host):
                self.assertRaises(ValueError,endpoint.connection,'http://'+host,allow_http=True)
        for flag in (False,None,1,'true'):
            self.assertRaises(ValueError,endpoint.connection,BASE,allow_http=flag)

    def test_url(self):
        for host in ['127.0.0.1','10.4.5.6','172.16.1.1','172.31.254.1','192.168.55.1']:
            self.assertEqual(endpoint.base('http://'+host+':80/'),'http://'+host)
        for suffix in ('','/',endpoint.SUFFIX,endpoint.SUFFIX+'/'):
            c,path=endpoint.connection(BASE+suffix,allow_http=True)
            self.assertIs(type(c),HTTPConnection)
            self.assertEqual((c.host,c.port,path),('192.168.1.70',18080,'/v1/chat/completions'))
            self.assertIsNone(c.sock)

    def test_consent(self):
        self.configure(base=endpoint.OFFICIAL,key='dummy-official-fixture')
        for kwargs in [dict(acceptHttp=1),dict(acceptHttp=False),dict(acceptTarget=False),
                       dict(key='dummy-official-fixture'),dict(key='')]:
            self.assertRaises(ValueError,self.configure,**kwargs)
        self.assertEqual(self.g.status()['base'],endpoint.OFFICIAL)
        self.assertEqual(self.configure()['approved_http'],BASE)
        self.assertEqual(self.configure(enabled=False,acceptHttp=False,key='')['approved_http'],'')
        self.assertRaises(ValueError,self.configure,key='',acceptHttp=False)
        self.assertEqual(self.g.configure(dict(forget=True))['approved_http'],'')

    @patch.object(deepseek,'call')
    def test_send_guard(self,call):
        self.configure()
        for flag in (None,False,1,'yes'):
            q=self.quote()
            self.assertTrue(q['plain_http'])
            with self.assertRaisesRegex(ValueError,'Plain HTTP'):
                self.g.send(dict(ticket=q['ticket'],confirm=True,acceptHttp=flag))
        q=self.quote()
        self.configure(base='http://10.1.1.1:8000/v1',key='dummy-second-fixture')
        self.assertRaises(ValueError,self.g.send,dict(ticket=q['ticket'],confirm=True,acceptHttp=True))
        self.assertEqual(self.g.status()['recent'],[])
        call.assert_not_called()

    @patch.object(deepseek,'call')
    def test_budget(self,call):
        self.configure(daily=0)
        q=self.quote()
        self.assertFalse(q['allowed'])
        self.assertRaises(ValueError,self.g.send,dict(ticket=q['ticket'],confirm=True,acceptHttp=True))
        call.assert_not_called()

    def server(self):
        self.received=[]
        class Relay(BaseHTTPRequestHandler):
            def log_message(handler,*args):pass
            def do_POST(handler):
                req=json.loads(handler.rfile.read(int(handler.headers['Content-Length'])))
                self.received.append((handler.path,handler.headers.get('Authorization'),req))
                if handler.path.startswith('/redirect/'):
                    handler.send_response(307)
                    handler.send_header('Location','/other')
                    handler.end_headers()
                    return
                handler.send_response(200)
                is_stream=req.get('stream')
                handler.send_header('Content-Type','text/event-stream' if is_stream else 'application/json')
                handler.end_headers()
                answer=dict(content='收到')
                item=dict(choices=[{'delta' if is_stream else 'message':answer,'finish_reason':'stop'}],usage=USAGE)
                raw=json.dumps(item,ensure_ascii=False).encode()
                handler.wfile.write(b'data: '+raw+b'\n\ndata: [DONE]\n\n' if is_stream else raw)
        srv=TCPServer(('127.0.0.1',0),Relay)
        t=threading.Thread(target=srv.serve_forever,args=(.02,),daemon=True)
        t.start()
        self.addCleanup(srv.server_close)
        self.addCleanup(t.join,2)
        self.addCleanup(srv.shutdown)
        return 'http://127.0.0.1:'+str(srv.server_address[1])

    def exchange(self,compat):
        target=self.server()+'/v1'
        self.configure(base=target+endpoint.SUFFIX,compat=compat)
        q=self.quote()
        self.assertEqual(q['target'],target+endpoint.SUFFIX)
        self.assertNotIn(KEY,str(q))
        self.assertEqual(self.received,[])
        events=[]
        data=dict(ticket=q['ticket'],confirm=True,acceptHttp=True,base=BASE)
        out=self.g.send(data,lambda name,**kw:events.append(name))
        self.assertEqual(out['answer'],'收到')
        self.assertEqual(self.received,[('/v1/chat/completions','Bearer '+KEY,q['body'])])
        self.assertEqual(q['body']['model'],'relay-small')
        self.assertEqual(q['body']['stream'],not compat)
        self.assertEqual('writing' in events,not compat)
        self.assertRaises(ValueError,self.g.send,data)
        self.assertEqual(len(self.received),1)

    def test_json(self):
        self.exchange(True)

    def test_stream(self):
        self.exchange(False)

    def test_redirect(self):
        target=self.server()+'/redirect'
        with self.assertRaisesRegex(deepseek.Failure,'307'):
            deepseek.call(KEY,dict(model='demo'),base=target,allow_http=True)
        self.assertEqual([x[0] for x in self.received],['/redirect/chat/completions'])
