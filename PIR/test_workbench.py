"""Offline web-routing, login, destination and disclosure regressions."""
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import app
import codex_workbench as cx
import deepseek
import endpoint
import router
from vault import Vault

MODELS=[dict(name='test-sol',default=True,efforts=['low','medium']),dict(name='test-astra',default=False,efforts=['high'])]
RESULT=dict(choices=[dict(message=dict(content='已核对 [1]'),finish_reason='stop')],usage=dict(prompt_tokens=28,completion_tokens=19))
BASE='https://relay.example.org:8443/api/v1'
Q='我的编程偏好是什么？'


class Tests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.v=Vault(Path(temp.name)/'pir.sqlite3')
        self.g=self.v.cloud
        self.v.save(dict(kind='memory',title='个人编程与开发偏好',project='项目',body='我习惯用 Python，运行 pytest。',privacy=2))
        self.v.save(dict(kind='doc',title='开发环境',project='项目',body='我喜欢用 PowerShell。',privacy=1))
        self.v.save(dict(kind='memory',title='饮食偏好',project='项目',body='我喜欢喝茶。',privacy=1))
        self.v.save(dict(kind='doc',title='编程偏好',project='另一个',body='PRIVATE',privacy=2))

    def runq(self,text=Q,**args):
        return app.dispatch(self.v,'query',dict(query=text,project='项目',**args))

    def relay(self,**overrides):
        config=dict(enabled=True,auto=True,storage='session',fallback=False,limit=2048,daily=3,
                    monthly=30,key='dummy-relay-credential',base=BASE,acceptTarget=True,
                    models=dict(flash='vendor/example-flash',deep='vendor/example-deep'))
        return self.g.configure(dict(config,**overrides))

    def test_personal(self):
        self.v.settings(dict(answer='local'))
        with patch.object(router,'generate',return_value='使用 Python [1]') as gen:
            r=self.runq()
            self.assertEqual((r['route'],r['used']),('ask',2))
            self.assertIn('pytest',str(gen.call_args))
            self.assertIn('PowerShell',str(gen.call_args))
            self.assertNotIn('喝茶',str(gen.call_args))
            self.assertNotIn('PRIVATE',str(gen.call_args))

    def test_smart(self):
        for text in ['What are my programming preferences?', '我的开发环境是什么？','我喜欢哪种回答方式？','上次我决定了什么？','项目代号是什么？','本周会议结论是什么？']:
            self.assertEqual(self.runq(text)['route'],'ask',text)

    def test_first(self):
        for q,expected in [('什么是动态规划','ask'),('不查库，什么是动态规划','chat'),('你好','chat'),
                           ('/chat 我的编程偏好是什么','chat'),('/recall 编程','recall'),('/find 编程','find'),
                           ('请记住我喜欢用 Python','draft'),('翻译这句话：“我的编程偏好是什么？”','chat')]:
            self.assertEqual(self.runq(q,knowledge='first')['route'],expected,q)
        self.assertEqual(self.runq('什么是动态规划')['route'],'chat')

    def test_explicit_and_correction(self):
        router.remember(self.v,dict(project='项目',query=Q,route='chat'))
        with patch.object(self.v,'search',side_effect=AssertionError):
            self.assertEqual(self.runq(knowledge='first')['route'],'chat')
        self.assertEqual(self.runq(mode='ask')['route'],'ask')
        self.assertEqual(self.runq('我喜欢哪种回答方式？',knowledge='classic')['route'],'recall')

    def test_no_evidence(self):
        self.v.settings(dict(answer='local'))
        with patch.object(router,'generate',side_effect=AssertionError):
            r=self.runq('quasar4592',knowledge='first')
            self.assertFalse(r['answer'] or r['hits'])
            self.assertIn('No citable excerpts',r['warning'])

    def test_site_normalization(self):
        for url in (BASE,BASE+'/',BASE+'/chat/completions',BASE+'/chat/completions/'):
            self.assertEqual(endpoint.base(url),BASE)
        for bad in ['http://relay.org','https://x:y@relay.org','https://localhost','https://127.0.0.1',
                    'https://a.com/?token=secret','https://a.com/#x','https://a.com/../v1','https://a.com:88888',
                    'https://a.com\\@evil.com','https://a.com/\nheader']:
            self.assertRaises(ValueError,endpoint.base,bad)

    def test_private_address(self):
        with patch('endpoint.socket.getaddrinfo',return_value=[(2,1,6,'',('192.168.0.7',443))]),patch('endpoint.socket.socket') as sock:
            self.assertRaises(OSError,endpoint.public_connect,('r.org',443),1,None)
            sock.assert_not_called()

    def test_switch(self):
        self.relay()
        d=self.runq('/cloud hi')['review']
        t=self.g.quote(dict(draft=d['draft'],question='hi'))
        for key,confirm in [('',True),('dummy-relay-credential',True),('dummy-other-credential',False)]:
            self.assertRaises(ValueError,self.relay,key=key,base=endpoint.OFFICIAL,acceptTarget=confirm)
        self.relay(base=endpoint.OFFICIAL,key='dummy-official-key')
        self.assertRaises(ValueError,self.g.send,dict(ticket=t['ticket'],confirm=True))
        self.assertNotIn('dummy-',str(self.g.status()))
        self.assertNotIn(b'dummy-',self.v.path.read_bytes())

    @patch('endpoint.http.client.HTTPSConnection')
    def test_compat(self,http):
        c=http.return_value
        c.getresponse.return_value.status=200
        c.getresponse.return_value.read.return_value=json.dumps(RESULT).encode()
        self.relay(compat=True)
        d=self.runq('/deep hello',privacy=1)['review']
        q=self.g.quote(dict(draft=d['draft'],question='hello',live=True))
        self.assertEqual(q['target'],BASE+endpoint.SUFFIX)
        self.assertFalse(q['body']['stream'])
        self.assertNotIn('reasoning_effort',q['body'])
        self.assertEqual(q['body']['model'],'vendor/example-deep')
        out=self.g.send(dict(ticket=q['ticket'],confirm=True,base='https://unexpected.org'))
        self.assertEqual(http.call_args.args,('relay.example.org',8443))
        self.assertEqual(c.request.call_args.args[1],'/api/v1/chat/completions')
        self.assertEqual(out['amount'],28*9+19*27)
        self.assertIn('已核对',out['answer'])

    def test_relay_budget(self):
        self.relay(daily=0)
        d=self.runq('/cloud hello')['review']
        q=self.g.quote(dict(draft=d['draft'],question='hello',live=True))
        self.assertTrue(q['body']['stream'])
        self.assertFalse(q['allowed'])
        self.assertRaises(ValueError,self.g.send,dict(ticket=q['ticket'],confirm=True))

    @patch('codex_workbench.catalog',return_value=MODELS)
    def test_codex_private(self,cat):
        self.v.save(dict(kind='doc',title='编程偏好',project='项目',body='L3 VALUE',privacy=3))
        with patch.object(cx,'invoke',return_value=dict(answer='Python [1]')) as invoke:
            d=self.runq(engine='codex',codexModel='test-astra')['review']
            self.assertEqual(d['excluded'],1)
            self.assertEqual(d['model'],'test-astra')
            self.assertNotIn('L3 VALUE',str(d))
            self.assertRaises(ValueError,self.g.quote,dict(draft=d['draft'],question=Q))
            index=next(i for i,x in enumerate(d['refs']) if x['level']==2)
            args=dict(draft=d['draft'],question=Q,selected=[dict(index=index,text='使用 Python')])
            q=self.g.quote(args)
            self.assertRaises(ValueError,self.g.send,dict(ticket=q['ticket'],confirm=True))
            invoke.assert_not_called()
            d=self.runq(engine='codex',codexModel='test-astra')['review']
            q=self.g.quote(dict(args,draft=d['draft']))
            job=dict(ticket=q['ticket'],confirm=True,private=True)
            self.assertEqual(self.g.send(job)['answer'],'Python [1]')
            self.assertRaises(ValueError,self.g.send,job)
            self.assertNotIn('pytest',str(invoke.call_args))
            self.assertNotIn('PowerShell',str(invoke.call_args))
            self.assertEqual(invoke.call_count,1)
            self.assertEqual(self.g.status()['spent']['day'],0)

    @patch('codex_workbench.catalog',return_value=MODELS)
    def test_codex_choice(self,cat):
        self.assertEqual(self.runq('/codex 严格证明算法复杂度')['review']['model'],'test-astra')
        self.assertRaises(ValueError,self.runq,'/codex hi',codexModel='not-visible')
        self.assertEqual(app.dispatch(self.v,'cx-models',{})['models'],MODELS)

    @patch('codex_workbench.catalog',side_effect=AssertionError)
    def test_codex_local(self,cat):
        for args in [dict(privacy=3),dict(mode='find'),dict(mode='recall'),dict(mode='draft')]:
            self.assertNotIn('review',self.runq(engine='codex',**args))
        self.assertNotIn('review',self.runq('/codex 仅本地回答问题'))

    @patch('codex_workbench.catalog',return_value=MODELS)
    def test_codex_revision(self,cat):
        d=self.runq(engine='codex')['review']
        h=d['refs'][0]
        q=self.g.quote(dict(draft=d['draft'],question=Q,selected=[dict(index=0,text='allowed')]))
        self.v.save(dict(self.v.get(h['id']),privacy=3))
        with patch.object(cx,'invoke',side_effect=AssertionError):
            self.assertRaises(ValueError,self.g.send,dict(ticket=q['ticket'],private=True,confirm=True))

    def test_cli(self):
        def fake(cmd,**opts):
            if 'login' in cmd:
                return subprocess.CompletedProcess(cmd,0,b'',b'Logged in using ChatGPT')
            if '--help' in cmd:
                return subprocess.CompletedProcess(cmd,0,b'--ephemeral --ignore-user-config --output-last-message',b'')
            self.assertNotIn('confidential',str(cmd))
            self.assertIn('read-only',cmd)
            self.assertIn('--ignore-user-config',cmd)
            self.assertIn('features.hooks=false',cmd)
            self.assertFalse(opts['shell'])
            self.assertNotIn('OPENAI_API_KEY',opts['env'])
            self.assertEqual(opts['input'],b'confidential')
            Path(cmd[cmd.index('--output-last-message')+1]).write_text('测试返回',encoding='utf8')
            return subprocess.CompletedProcess(cmd,0)
        with patch.dict(os.environ,OPENAI_API_KEY='test'),patch.object(cx.cli,'codex_command',return_value=['codex']),patch.object(subprocess,'run',side_effect=fake):
            out=cx.invoke(dict(model='test-sol',effort='low',input='confidential'))
            self.assertEqual(out['answer'],'测试返回')

    def test_no_key_login(self):
        with patch.object(subprocess,'run',return_value=subprocess.CompletedProcess([],0,b'Logged in using API key',b'')):
            self.assertRaises(ValueError,cx.checked,['codex'],'.',{})
