"""Cross-page privacy, model sharing and transactional changes, with no live models."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import app
import codex_ollama
import model_service
import router
import semantic
import workbench_settings as cfg
from test_router_model import Sim
from vault import Vault


class Models(Sim):
    def __call__(self,path,data=None,*args):
        out=super().__call__(path,data,*args)
        if path=='tags':out['models'].append(dict(name='alt',size=2000000))
        return out


class Tests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.v=Vault(Path(temp.name)/'test.db')
        self.fixture=Models()
        mock=patch.object(router,'request',self.fixture)
        mock.start()
        self.addCleanup(mock.stop)

    def call(self,action,**kw):
        return app.dispatch(self.v,action,kw)

    def privacy(self,**changes):
        return self.call('privacy-defaults',confirm=True,previous=cfg.privacy(self.v),values=changes)

    def apply(self,**changes):
        old=cfg.current(self.v)
        return self.call('local-roles',previous=old,confirm=True,**{**old,**changes})

    def test_private(self):
        self.assertEqual(self.call('state')['defaults'],dict(question=2,memory=2,doc=2,importLevel=3,agent=2))
        q=self.call('query',query='/cloud hello')['review']
        self.assertEqual(q['level'],2)
        self.assertEqual(self.call('query',query='/cloud hello',privacy=0)['review']['level'],0)
        self.assertEqual(self.v.cloud.run(dict(query='/cloud hello'))['privacy'],2)
        self.privacy(question=3)
        self.assertNotIn('review',self.call('query',query='/cloud hello'))
        self.assertEqual(cfg.privacy(Vault(self.v.path))['question'],3)

    def test_records(self):
        key=self.v.save(dict(kind='memory',title='旧记录',body='保留',privacy=3))
        self.privacy(memory=1,doc=0,importLevel=2)
        for kind,level in [('memory',1),('doc',0)]:
            x=self.call('save',item=dict(kind=kind,title=kind,body='示例'),confirm=True)
            self.assertEqual(self.v.get(x['id'])['privacy'],level)
        old=self.v.get(key)
        self.assertEqual(old.pop('privacy'),3)
        self.call('save',item=dict(old,body='修改'),confirm=True)
        self.assertEqual(self.v.get(key)['privacy'],3)
        self.call('doc-import',project='演示',docs=[dict(title='批量',body='演示',source='demo')],confirm=True)
        self.assertEqual(next(x for x in self.v.list() if x['title']=='批量')['privacy'],2)

    def test_validation(self):
        original=cfg.privacy(self.v)
        for bad in [None,True,False,-1,4,'2',2.0]:
            self.assertRaises(ValueError,self.privacy,question=bad)
        self.assertRaises(ValueError,self.privacy,agent=3)
        self.assertRaises(ValueError,self.privacy,answer=2)
        self.assertRaises(ValueError,self.call,'privacy-defaults',previous=original,values=dict(doc=0))
        self.assertEqual(cfg.privacy(self.v),original)
        self.privacy(memory=0)
        self.assertRaises(ValueError,self.call,'privacy-defaults',confirm=True,previous=original,values=dict(doc=1))
        self.assertEqual(cfg.privacy(self.v)['doc'],2)

    def test_catalog(self):
        self.assertEqual(self.call('ollama-catalog'),dict(chat=['alt','gen'],vector=['vec'],skipped=0))
        self.assertEqual([p for p,_ in self.fixture.calls].count('tags'),1)
        self.assertFalse(any(p in ('embed','chat') for p,_ in self.fixture.calls))
        self.fixture.remote=True
        self.assertEqual(self.call('ollama-catalog'),dict(chat=[],vector=[],skipped=3))

    def test_link(self):
        self.apply(answer='gen',mode='hybrid',follow=True)
        self.assertEqual(codex_ollama.settings(self.v),dict(mode='hybrid',model='gen',follow=True))
        self.apply(answer='alt')
        self.assertEqual(codex_ollama.settings(Vault(self.v.path))['model'],'alt')
        self.assertRaises(ValueError,self.apply,answer='')
        router.configure(self.v,dict(answer='gen'))
        self.assertEqual(codex_ollama.settings(self.v)['model'],'gen')
        self.assertRaises(ValueError,router.configure,self.v,dict(answer=''))
        self.assertEqual(cfg.current(self.v)['answer'],'gen')

    def test_independent(self):
        codex_ollama.configure(self.v,'hybrid','gen')
        self.assertFalse(self.call('state')['roles']['follow'])
        self.apply(answer='alt',embed='vec')
        self.assertEqual(codex_ollama.settings(self.v)['model'],'gen')
        self.apply(mode='off')
        self.assertEqual(self.v.settings()['answer'],'alt')
        self.assertEqual(self.v.settings()['embed'],'vec')
        self.assertEqual(codex_ollama.settings(self.v)['model'],'')

    def test_atomic(self):
        self.apply(answer='gen',embed='vec')
        self.v.save(dict(title='test',kind='doc',body='文本'))
        semantic.build(self.v)
        self.assertEqual(semantic.status(self.v)['ready'],1)
        before=cfg.current(self.v)
        with patch.object(codex_ollama,'predict',side_effect=router.ModelError('格式无效')):
            self.assertRaises(router.ModelError,self.apply,answer='alt',mode='model',follow=True,embed='',resetIndex=True)
        self.assertEqual(before,cfg.current(self.v))
        self.assertEqual(semantic.status(self.v)['ready'],1)
        self.assertRaises(ValueError,self.apply,embed='')
        self.apply(mode='model',model='gen')
        self.assertEqual(semantic.status(self.v)['ready'],1)
        self.apply(answer='',embed='',mode='off',resetIndex=True)
        self.assertEqual(self.v.list()[0]['title'],'test')
        self.assertFalse(semantic.status(self.v)['enabled'])

    def test_version(self):
        self.apply(embed='vec')
        before=cfg.current(self.v)
        self.fixture.digest='b'*64
        self.assertRaises(ValueError,self.apply,checkSame=True)
        self.assertEqual(before,cfg.current(self.v))
        self.apply(checkSame=True,resetIndex=True)
        self.assertNotEqual(before['fingerprint'],cfg.current(self.v)['fingerprint'])

    def test_concurrent(self):
        old=cfg.current(self.v)
        def change(*args,**kwargs):
            self.v.settings(dict(answer='alt'))
        with patch.object(codex_ollama,'predict',side_effect=change):
            self.assertRaises(ValueError,self.apply,mode='hybrid',model='gen')
        self.assertEqual(self.v.settings()['answer'],'alt')
        self.assertRaises(ValueError,self.call,'local-roles',previous=old,confirm=True,**old)
        self.assertEqual(codex_ollama.settings(self.v)['mode'],'off')

    def test_reuse(self):
        with patch.object(model_service.shutil,'which',return_value='ollama'),patch.object(model_service.socket,'socket') as sock,patch.object(model_service.subprocess,'Popen') as pop,patch('builtins.print'):
            sock.return_value.__enter__.return_value.connect_ex.return_value=0
            model_service.serve(self.v.path.parent,route_store=self.v)
            pop.assert_not_called()
            self.assertEqual(codex_ollama.settings(self.v)['mode'],'off')
            with patch.object(router,'models',side_effect=router.ModelError('other')):
                self.assertRaises(SystemExit,model_service.serve,self.v.path.parent)
            pop.assert_not_called()
