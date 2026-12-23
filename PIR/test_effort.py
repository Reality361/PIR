"""Reasoning settings and per-turn approval, with local fixtures."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import codex_workbench as cx
from vault import Vault

MODELS=[
    dict(name='sample-mini',default=False,efforts=['minimal','low']),
    dict(name='sample-sol',default=True,efforts=['low','medium','high','xhigh']),
    dict(name='sample-astra',default=False,efforts=['medium','high']),
    dict(name='sample-plain',default=False,efforts=[]),
]


class Tests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.v=Vault(Path(tmp.name)/'test.sqlite3')
        catalog=patch.object(cx,'catalog',return_value=MODELS)
        self.catalog=catalog.start()
        self.addCleanup(catalog.stop)

    def test_auto(self):
        for q,model,effort in [('翻译一句话','sample-mini','low'),('修复单元测试','sample-sol','medium'),('严格证明归并排序的时间复杂度','sample-astra','high')]:
            plan=cx.plan(self.v,q,'')
            self.assertEqual((plan['model'],plan['effort']),(model,effort))

    def test_pinned(self):
        for q,effort in [('润色这句话','low'),('实现一个接口并测试','medium'),('严格证明此算法','high')]:
            plan=cx.plan(self.v,q,'sample-sol','auto')
            self.assertEqual((plan['model'],plan['effort']),('sample-sol',effort))

    def test_fixed(self):
        with patch.object(cx.codex_ollama,'decide',side_effect=AssertionError):
            self.assertEqual(cx.plan(self.v,'润色这句话','sample-sol','xhigh')['effort'],'xhigh')
            self.assertEqual(cx.plan(self.v,'严格证明此算法','sample-sol','default')['effort'],'')
            self.assertRaises(ValueError,cx.plan,self.v,'test','sample-mini','high')

    def test_no_efforts(self):
        r=cx.plan(self.v,'严格证明此算法','sample-plain')
        self.assertEqual(r['effort'],'')
        self.assertRaises(ValueError,cx.resolve,r,'high')
        self.assertEqual(cx.resolve(r,'default'),'')

    def test_auto_model_fixed_effort(self):
        p=cx.plan(self.v,'润色文字','','xhigh')
        self.assertEqual((p['model'],p['effort']),('sample-sol','xhigh'))
        self.assertRaises(ValueError,cx.plan,self.v,'test','','none')

    def test_ticket(self):
        g=self.v.cloud
        r=g.run(dict(engine='codex',mode='chat',codexModel='sample-sol',query='翻译一句话',privacy=1))['review']
        self.assertEqual(r['reasoning']['suggested'],'low')
        args=dict(draft=r['draft'],question=r['question'])
        old=g.quote(args)
        self.assertEqual(old['body']['effort'],'low')
        new=g.quote(dict(args,codexEffort='high'))
        self.assertEqual(new['body']['effort'],'high')
        self.assertRaises(ValueError,g.quote,dict(args,codexEffort='unsupported'))
        with patch.object(cx,'invoke',return_value=dict(answer='ok')) as invoke:
            self.assertRaises(ValueError,g.send,dict(ticket=old['ticket'],confirm=True))
            result=g.send(dict(ticket=new['ticket'],confirm=True,codexEffort='xhigh'))
            self.assertEqual(result['effort'],'high')
            self.assertEqual(invoke.call_args.args[0]['effort'],'high')
            self.assertEqual(invoke.call_count,1)

    def test_ollama_auto(self):
        with patch.object(cx.codex_ollama,'settings',return_value=dict(model='demo',mode='model')),patch.object(cx.codex_ollama,'predict',return_value='deep') as predict:
            p=cx.plan(self.v,'分析这段数据','sample-sol')
            self.assertEqual(p['effort'],'high')
            predict.assert_called_once_with('demo','分析这段数据')

    def test_local(self):
        for q in ('记住我喜欢 Python','/recall 编程','/find 编程'):
            result=self.v.cloud.run(dict(query=q,engine='codex',codexEffort='high'))
            self.assertNotIn('review',result)
            self.assertEqual(result['execution']['engine'],'local')
        self.catalog.assert_not_called()
