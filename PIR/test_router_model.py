import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from contextlib import redirect_stdout
import app,router,codex_local,codex_cli,codex_ollama as llm
from test_v2 import Fixture,local_server
from vault import Vault

class Sim(Fixture):
    def __init__(self):
        super().__init__()
        self.tier='standard'
    def __call__(self,path,data=None,*args):
        if path=='chat':
            self.calls.append((path,data))
            return dict(done=True,done_reason='stop',message=dict(content='{"tier":"'+self.tier+'"}'))
        return super().__call__(path,data,*args)

class TestModel(unittest.TestCase):
    def setUp(self):
        d=tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.root=Path(d.name)
        self.v=Vault(self.root/'pir'/'data'/'test.db')
        self.cfg=dict(mode='model',model='gen')
    def run_task(self,q,mode='model'):
        return llm.decide(self.v,q,dict(self.cfg,mode=mode))
    def test_off_by_default(self):
        with patch('router.request',side_effect=AssertionError):
            r=llm.decide(self.v,'某个功能')
            self.assertEqual(r['source'],'offline')
            for q in ['/recall xyz','/local abc','/find xxx','password=123','abc'*1010]:
                self.assertEqual(self.run_task(q)['source'],'offline')
    def test_hybrid(self):
        with patch('codex_ollama.predict',return_value='deep') as model:
            for q in ['润色这句话','严格证明归并排序']:
                self.assertEqual(self.run_task(q,'hybrid')['source'],'offline')
            model.assert_not_called()
            self.assertEqual(self.run_task('排查日志中偶尔消失的记录','hybrid')['tier'],'deep')
            model.assert_called_once()
    def test_guard(self):
        with patch('codex_ollama.predict',return_value='light'):
            self.assertEqual(self.run_task('严格证明代码是正确的')['tier'],'deep')
            self.assertEqual(self.run_task('实现搜索并测试')['tier'],'standard')
            self.assertEqual(self.run_task('改一下这个小标题')['tier'],'light')
    def test_timeout(self):
        for result in [router.ModelError('超时'),'unsure']:
            with patch('codex_ollama.predict',side_effect=[result]):
                r=self.run_task('请实现登陆界面')
                self.assertEqual((r['tier'],r['source']),('standard','fallback'))
    def test_schema(self):
        fake=Sim()
        with patch('router.request',fake):
            for t in ['bad','deep","model":"fake','deep","command":"run']:
                fake.tier=t
                self.assertEqual(self.run_task('任意任务')['source'],'fallback')
        with patch('router.verify'),patch('router.request',return_value=dict(done=True,done_reason='length',message=dict(content='{"tier":"light"}'))):
            self.assertEqual(self.run_task('任意任务')['source'],'fallback')
    def test_remote(self):
        fake=Sim()
        fake.remote=True
        with patch('router.request',fake):
            self.assertRaises(router.ModelError,llm.configure,self.v,'model','gen')
            self.assertEqual(llm.settings(self.v)['mode'],'off')
            self.assertFalse(any(p=='chat' for p,d in fake.calls))
    def test_qwen(self):
        with patch('router.verify'),patch('router.request',return_value=dict(done=True,message=dict(content='{"tier":"deep"}'))) as post:
            self.assertEqual(llm.predict(llm.DEFAULT,'分析这个报错'),'deep')
            req=post.call_args.args[1]
            self.assertEqual(req['format'],llm.SCHEMA)
            self.assertFalse(req['think'])
            self.assertFalse(req['stream'])
    def test_loopback(self):
        fake=Sim()
        self.v.save(dict(project='test',kind='memory',title='栗子',body='栗子 secret_example'))
        with local_server(fake):
            self.assertEqual(app.dispatch(self.v,'cx-router',self.cfg)['mode'],'off')
            app.dispatch(self.v,'cx-router',dict(self.cfg,confirm=True))
            self.assertEqual(llm.settings(self.v),self.cfg)
            fake.tier='deep'
            out=codex_local.preview(self.v,dict(query='栗子',project='test'))
            self.assertEqual(out['tier'],'deep')
            self.assertIn('secret_example',str(out))
            self.assertNotIn('secret_example',str(fake.calls))
            llm.configure(self.v,'off','')
            self.assertEqual(llm.settings(self.v)['mode'],'off')
    def test_cli(self):
        work=self.root/'work'
        work.mkdir()
        fake=Sim()
        fake.tier='deep'
        m=codex_cli.normalize([dict(model='cloud-sol'),dict(model='cloud-astra',supportedReasoningEfforts=[dict(reasoningEffort='high')])])
        with patch('router.request',fake),patch('builtins.input',side_effect=['定位应用异常',str(work),'','y']),patch('codex_cli.codex_command',return_value=['codex']),patch('codex_cli.catalog',return_value=m),patch('subprocess.call',return_value=0) as launch,redirect_stdout(io.StringIO()):
            llm.configure(self.v,'hybrid','gen')
            codex_cli.route(self.v)
            self.assertEqual(launch.call_args.args[0],['codex','--model','cloud-astra','-c','model_reasoning_effort="high"','--','定位应用异常'])
    def test_benchmark(self):
        with patch('router.request',Sim()),patch('subprocess.call',side_effect=AssertionError),redirect_stdout(io.StringIO()) as out:
            llm.configure(self.v,'hybrid','gen')
            llm.benchmark(self.v)
        self.assertIn('P50',out.getvalue())
