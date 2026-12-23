"""Local answer log regression tests. Synthetic data only."""
import tempfile
from pathlib import Path
import unittest
from unittest.mock import patch
import app
import answer_log
import codex_workbench
import deepseek
import router
from test_v4 import OK,DUMMY
from test_effort import MODELS
from vault import Vault


class Tests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.v=Vault(Path(tmp.name)/'vault.sqlite3')
        self.v.settings(dict(answer='demo-local'))
        self.v.cloud.configure(dict(enabled=True,auto=False,storage='session',limit=2048,
                               daily=2,monthly=30,key=DUMMY,fallback=True))
        self.epoch=answer_log.read(self.v)['epoch']

    def call(self,action,**kw):
        return app.dispatch(self.v,action,kw)

    def query(self,q,**kw):
        return self.call('query',query=q,historyEpoch=self.epoch,**kw)

    def rows(self,**kw):
        return self.call('answers-list',**kw)['rows']

    def first(self):
        return self.call('answers-get',id=self.rows()[0]['id'])

    def choose(self,name,value):
        return self.call('answers-options',name=name,value=value,confirm=True)

    def test_local(self):
        with patch.object(router,'generate',return_value='唯一答复 ABCXYZ'):
            self.query('/chat 测试本机',project='范围一')
        self.v=Vault(self.v.path)
        self.assertEqual(self.first()['answer'],'唯一答复 ABCXYZ')
        self.assertEqual(self.first()['question'],'测试本机')
        self.assertNotIn('answer',self.rows()[0])
        self.assertEqual(len(self.rows(query='abcxyz',project='范围一')),1)
        self.assertEqual(self.rows(project='范围二'),[])
        self.assertEqual(self.v.search('ABCXYZ'),[])
        self.assertNotIn('ABCXYZ',str(self.call('state')))
        self.assertNotIn('ABCXYZ',str(self.call('export')))

    def test_privacy(self):
        with patch.object(router,'generate',return_value='普通回答') as generate:
            self.query('/chat 测试',privacy=3)
            self.query('/chat 这一条不要保存')
            self.query('/chat sk-abcdefghijklm')
            self.query('/chat '+DUMMY)
            self.call('query',query='/chat no browser intent')
            generate.return_value='sk-abcdefghijklmn'
            self.query('/chat 示例')
            self.v.save(dict(project='A',kind='doc',title='蓝图',body='蓝图数据',privacy=3))
            generate.return_value='本机资料 [1]'
            self.assertTrue(self.query('/ask 蓝图')['answer'])
        self.assertFalse(self.rows())

    def test_options(self):
        self.assertFalse(answer_log.read(self.v)['selectAll'])
        self.choose('selectAll',True)
        self.assertTrue(answer_log.read(Vault(self.v.path))['selectAll'])
        self.assertRaises(ValueError,self.choose,'save',1)
        self.assertRaises(ValueError,self.call,'answers-options',name='save',value=True)
        self.choose('save',False)
        with patch.object(router,'generate',return_value='demo'):
            self.query('/chat a')
            cfg=self.choose('save',True)
            self.query('/chat b')
            self.assertFalse(self.rows())
            self.epoch=cfg['epoch']
            self.query('/chat c')
            self.assertEqual(self.first()['question'],'c')

    def test_clear_inflight(self):
        r=self.query('/cloud 示例')['review']
        q=self.call('cloud-quote',draft=r['draft'],question='稍后回复')
        self.assertEqual(self.rows(),[])
        self.call('answers-clear',confirm=True)
        with patch.object(deepseek,'call',return_value=OK):
            y=self.call('cloud-send',ticket=q['ticket'],confirm=True,private=True)
        self.assertTrue(y['answer'])
        self.assertEqual(self.rows(),[])

    def test_selected(self):
        for n in [1,2,3]:
            self.v.save(dict(project='A',kind='doc',title='方案'+str(n),body='蓝图内部原文'+str(n),privacy=n))
        r=self.query('/cloud /ask 蓝图',project='A')['review']
        self.assertEqual(len(r['refs']),2)
        idx=next(i for i,h in enumerate(r['refs']) if h['level']==2)
        quote=self.call('cloud-quote',draft=r['draft'],question='审核后的问题',selected=[dict(index=idx,text='改写后的参考片段')])
        with patch.object(deepseek,'call',return_value=OK) as send:
            self.call('cloud-send',ticket=quote['ticket'],confirm=True,private=True)
            self.assertRaises(ValueError,self.call,'cloud-send',ticket=quote['ticket'],confirm=True,private=True)
            send.assert_called_once()
        item=self.first()
        self.assertEqual(item['question'],'审核后的问题')
        self.assertEqual(item['level'],2)
        self.assertEqual([h['title'] for h in item['refs']],['方案2'])
        for fragment in ['改写后的参考片段','蓝图内部原文','hidden',DUMMY,'ticket']:
            self.assertNotIn(fragment,str(item))
        self.assertEqual(len(self.rows()),1)

    def test_codex(self):
        with patch.object(codex_workbench,'catalog',return_value=MODELS):
            r=self.query('/codex hi',codexModel='sample-sol')['review']
        q=self.call('cloud-quote',draft=r['draft'],question='hello')
        y=dict(answer='local fixture',status='完成',codex=True,model='sample-sol')
        with patch.object(codex_workbench,'invoke',return_value=y):
            self.v.cloud.send(dict(ticket=q['ticket'],confirm=True,private=True),lambda *a,**kw:None)
        self.assertEqual(self.first()['engine'],'codex')
        self.assertEqual(self.first()['question'],'hello')

    def test_limit_and_delete(self):
        with patch.object(answer_log,'LIMIT',3),patch.object(router,'generate',return_value='hello'):
            for n in range(5):self.query('/chat test'+str(n))
        self.assertEqual([h['question'] for h in self.rows()],['test4','test3','test2'])
        ident=self.first()['id']
        self.assertRaises(ValueError,self.call,'answers-delete',id=ident)
        self.assertRaises(ValueError,self.call,'answers-clear',confirm=1)
        self.call('answers-delete',id=ident,confirm=True)
        self.assertRaises(ValueError,self.call,'answers-get',id=ident)
        self.assertEqual(len(self.rows()),2)
        self.call('answers-clear',confirm=True)
        self.assertFalse(self.rows())

    def test_fallback(self):
        r=self.query('/cloud demo')['review']
        q=self.call('cloud-quote',draft=r['draft'],question='demo')
        with patch.object(deepseek,'call',side_effect=deepseek.Failure('offline',False)),patch.object(router,'generate',return_value='本机'):
            self.call('cloud-send',ticket=q['ticket'],confirm=True,private=True)
        self.assertEqual(self.first()['status'],'Local fallback')
        self.assertEqual(self.first()['model'],'demo-local')

    def test_history_error(self):
        with patch.object(answer_log,'options',side_effect=OSError),patch.object(router,'generate',return_value='完成'):
            r=self.query('/chat hello')
        self.assertEqual(r['answer'],'完成')
        self.assertIn('Could not save history',r['logNote'])
        self.assertEqual(self.rows(),[])
