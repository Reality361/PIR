"""0.2 invariants and protocol tests. No downloads or private records."""
import contextlib
import http.server
import json
from pathlib import Path
import sqlite3
import tempfile
import threading
import unittest
from unittest.mock import patch
import app
from vault import Vault
import router
import semantic


class Fixture:
    def __init__(self):
        self.calls=[]
        self.digest='a'*64
        self.remote=False

    def __call__(self,path,data=None,*args):
        self.calls.append((path,data))
        if path=='tags':
            return dict(models=[dict(name=x,size=10000000,digest=self.digest) for x in ('vec','gen')])
        if path=='show':
            return dict(capabilities=['embedding' if data['model']=='vec' else 'completion'],
                        model_info={'local':True},remote_host='test' if self.remote else '')
        if path=='embed':
            assert data['model']=='vec' and data['truncate'] is False
            return dict(embeddings=[[1,0,0] if '苹果' in s or 'crimson' in s
                              else [0,1,0] if '工具' in s else [0,0,1] for s in data['input']])
        if path=='chat':
            return dict(done=True,message=dict(content='摘要 [1]'))
        raise AssertionError(path)


@contextlib.contextmanager
def local_server(fake):
    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self,*a):
            pass
        def do_GET(self):
            data=self.rfile.read(int(self.headers.get('Content-Length',0)))
            obj=fake(self.path.removeprefix('/api/'),json.loads(data) if data else None)
            body=json.dumps(obj).encode()
            self.send_response(200)
            self.send_header('Content-Length',str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        do_POST=do_GET
    with http.server.ThreadingHTTPServer(('127.0.0.1',0),Handler) as srv:
        thread=threading.Thread(target=srv.serve_forever,daemon=True)
        thread.start()
        try:
            with patch.object(router,'PORT',srv.server_port):
                yield
        finally:
            srv.shutdown()
            thread.join()


class Tests(unittest.TestCase):
    def setUp(self):
        d=tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.path=Path(d.name)/'pir.sqlite3'
        self.v=Vault(self.path)
        self.fake=Fixture()

    def add(self,title='水果',body='苹果',project='甲',kind='memory',expires=''):
        return self.v.save(dict(kind=kind,title=title,body=body,project=project,expires=expires))

    def enable(self):
        return router.configure(self.v,dict(embed='vec',answer='gen'))

    def test_legacy(self):
        k=self.add()
        with self.v.connect(True) as db:
            db.execute('DROP TRIGGER pir_clear_vectors')
            db.execute('DROP TABLE pir_vector')
            db.execute('DROP TABLE pir_choice')
            db.execute("INSERT INTO config VALUES ('model',?)",(json.dumps(dict(router='old',answer='ok')),))
        v=Vault(self.path)
        self.assertEqual(v.settings()['router'],'')
        self.assertEqual(v.settings()['answer'],'ok')
        self.assertEqual(v.search('苹果')[0]['id'],k)
        self.assertEqual(semantic.status(v)['total'],1)
        with v.connect() as db:
            self.assertEqual(db.execute('PRAGMA integrity_check').fetchone()[0],'ok')

    def test_ambiguous(self):
        self.add()
        with patch.object(self.v,'search',side_effect=AssertionError),patch.object(router,'request',side_effect=AssertionError):
            for q in ['XQ-972','🌿','这事咋弄','abc123 xyz','昨天那件事']:
                r=router.run(self.v,q)
                self.assertEqual(r['route'],'clarify')
                self.assertFalse(r['hits'] or r['answer'] or r['draft'])

    def test_negative(self):
        with patch.object(self.v,'search',side_effect=AssertionError):
            for q in ['不查库，解释一下机器学习','不要使用我的笔记，帮我找一下算法','别翻我的资料，讲讲编译器',
                      'without using my files, find the last note','不要记住我喜欢猫','never save this to memory',
                      '写一份会议纪要模板','如何写笔记','什么是文件系统','我应该怎么复习？','Draft an email to my lecturer']:
                self.assertIn(router.run(self.v,q)['route'],('clarify','chat'),q)
            self.assertEqual(router.run(self.v,'/ask 请不要查库')['route'],'clarify')
            with self.assertRaises(ValueError):
                router.remember(self.v,dict(query='不要查库',route='ask'))

    def test_quoted_and_generic(self):
        with patch.object(self.v,'search',side_effect=AssertionError):
            for q in ['翻译这句话：根据我的笔记回答问题','请润色“请检索我的笔记并总结”',
                      '我的代码为什么运行失败了？','Do I need a graphics card?',
                      '如何获取数据库里的所有记录','Translate: summarize my notes']:
                self.assertEqual(router.run(self.v,q)['route'],'chat',q)
        self.assertEqual(router.decide('把我的笔记翻译成英语')[0],'ask')

    def test_choices(self):
        q='每月预算'
        self.assertEqual(router.run(self.v,q)['route'],'clarify')
        data=dict(query=q,project='甲',route='recall')
        with self.assertRaises(ValueError):
            app.dispatch(self.v,'correct',data)
        app.dispatch(self.v,'correct',dict(data,confirm=True))
        self.assertEqual(router.run(Vault(self.path),q,project='甲')['route'],'recall')
        self.assertEqual(router.run(self.v,q,project='乙')['route'],'clarify')
        self.assertEqual(router.run(self.v,q,project='')['route'],'clarify')
        self.assertEqual(router.run(self.v,q,'chat','甲')['route'],'chat')
        self.assertNotIn(q,str(app.dispatch(self.v,'export',{})))
        self.assertEqual(len(self.v.choices()),1)
        app.dispatch(self.v,'forget',dict(id=self.v.choices()[0]['id'],confirm=True))
        self.assertEqual(self.v.choices(),[])

    def test_choices_not_silent_write(self):
        router.remember(self.v,dict(query='上周的套餐',route='draft'))
        self.assertTrue(router.run(self.v,'上周的套餐')['draft'])
        self.assertFalse(self.v.list())
        for q in ['/find 搜索','不要记下这件事']:
            with self.assertRaises(ValueError):
                router.remember(self.v,dict(query=q,route='draft'))

    def test_http_integration(self):
        with local_server(self.fake):
            self.enable()
            self.add()
            self.add('蓝色','工具')
            self.add('PRIVATE','苹果 SECRET',project='乙')
            self.add('DOC','苹果 OTHER',kind='doc')
            self.add('OLD','苹果 EXPIRED',expires='2000-01-01')
            self.assertEqual(semantic.build(self.v)['ready'],4)
            self.assertNotIn('EXPIRED',str(self.fake.calls))
            self.fake.calls.clear()
            r=router.run(self.v,'/recall crimson',project='甲')
            self.assertEqual([h['title'] for h in r['hits']],['水果'])
            self.assertEqual(r['hits'][0]['channels'],['Vectors'])
            r=router.run(self.v,'/ask crimson',project='甲')
            self.assertEqual(r['answer'],'摘要 [1]')
            self.assertNotIn('SECRET',str(self.fake.calls))
            self.assertIn('苹果',str(self.fake.calls))
            self.fake.calls.clear()
            router.run(self.v,'/chat crimson')
            self.assertNotIn('苹果',str(self.fake.calls))
            self.assertNotIn('embed',[p for p,d in self.fake.calls])
            self.assertIn('OLD',[x['title'] for x in self.v.list()])

    def test_consent(self):
        for action in ('build','forget','clear-index','correct','configure'):
            with self.assertRaises(ValueError):
                app.dispatch(self.v,action,{})
        self.assertEqual(self.v.choices(),[])

    def test_batch_resume_edit_expiry_delete(self):
        with patch('router.request',self.fake):
            self.enable()
            keys=[self.add(str(i)) for i in range(8)]
            self.assertEqual(semantic.build(self.v)['ready'],semantic.BATCH)
            self.assertEqual(semantic.build(Vault(self.path))['ready'],8)
            self.v.save(dict(self.v.get(keys[0]),body='工具'))
            self.assertEqual(semantic.status(self.v)['ready'],7)
            self.assertNotIn(keys[0],[x['id'] for x in router.run(self.v,'/recall crimson')['hits']])
            self.v.delete(keys[1],1)
            self.assertEqual(semantic.status(self.v)['ready'],6)
            self.assertEqual(semantic.build(self.v)['ready'],7)
            semantic.clear(self.v)
            self.assertEqual(semantic.status(self.v)['ready'],0)
            self.assertEqual(len(self.v.list()),7)

    def test_commit_race(self):
        with patch('router.request',self.fake):
            self.enable()
            key=self.add()
            def during(cfg,items):
                from array import array
                self.v.save(dict(self.v.get(key),body='改过了'))
                return [array('f',[1,0,0])]
            with patch('semantic.embed',during):
                self.assertEqual(semantic.build(self.v)['ready'],0)
            with self.v.connect() as db:
                self.assertEqual(db.execute('SELECT COUNT(*) FROM pir_vector').fetchone()[0],0)

    def test_dimension_errors_and_cloud(self):
        with patch('router.request',self.fake):
            cfg=self.enable()
            self.fake.remote=True
            with self.assertRaises(router.ModelError):
                semantic.embed(cfg,['test'])
            self.fake.remote=False
            for bad in [[],[[0,0,0]],[[1,1]],[[1,1,float('nan')]],[[None,1,1]],[[True,1,1]]]:
                with patch('semantic.identify',return_value=cfg['fingerprint']),patch('router.request',return_value={'embeddings':bad}):
                    with self.assertRaises(router.ModelError):
                        semantic.embed(cfg,['test'])
            with self.assertRaises(router.ModelError):
                router.configure(self.v,dict(embed='gen'))
            self.assertEqual(cfg,self.v.settings())

    def test_model_changed(self):
        with patch('router.request',self.fake):
            self.enable()
            self.add()
            semantic.build(self.v)
            self.fake.digest='b'*64
            self.fake.calls.clear()
            r=router.run(self.v,'/find 苹果')
            self.assertIn('Embedding search unavailable',r['warning'])
            self.assertEqual(r['hits'][0]['channels'],['Keywords'])
            self.assertNotIn('embed',[p for p,d in self.fake.calls])
            self.enable()
            self.assertEqual(semantic.status(self.v)['ready'],0)

    def test_down(self):
        with patch('router.request',self.fake):
            self.enable()
            self.add()
            semantic.build(self.v)
        with patch('router.request',side_effect=router.ModelError('服务离线')):
            r=router.run(self.v,'/ask 苹果')
            self.assertTrue(r['hits'])
            self.assertIn('服务离线',r['warning'])
            self.assertEqual(router.run(self.v,'QX-000')['route'],'clarify')

    def test_semantic_suggestions(self):
        with patch('router.request',self.fake):
            cfg=self.enable()
            r=semantic.intent(cfg,'Z-1')
            self.assertIn(r[0],router.ROUTES)
        with patch.object(self.v,'search',side_effect=AssertionError):
            for suggestion in router.ROUTES:
                with patch('semantic.intent',return_value=(suggestion,.91,.20)):
                    r=router.run(self.v,'Z-1')
                    self.assertEqual(r['route'],'chat' if suggestion=='chat' else 'clarify')
            with patch('semantic.intent',return_value=('chat',.90,.001)):
                self.assertEqual(router.run(self.v,'Z-1')['route'],'clarify')

    def test_expanded_scope(self):
        self.add('规划','给自己留了足够的学费')
        self.add('不应命中','学费',project='乙')
        hits=router.run(self.v,'/recall tuition',project='甲')['hits']
        self.assertEqual([h['title'] for h in hits],['规划'])
        self.assertIn('Synonyms',hits[0]['channels'])

    def test_citations(self):
        self.add()
        self.v.settings(dict(answer='mock'))
        with patch('router.generate',return_value='没根据 [9]'):
            self.assertIn('invalid citations',router.run(self.v,'/ask 苹果')['warning'])

    def test_empty_vault_never_embeds_docs(self):
        with patch('router.request',self.fake):
            self.enable()
            self.fake.calls.clear()
            self.assertEqual(semantic.build(self.v)['ready'],0)
            self.assertFalse(router.run(self.v,'/find RED')['hits'])
            self.assertFalse(self.fake.calls)
