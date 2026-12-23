"""Tests only use temporary folders, loopback and simulated Ollama responses."""
import contextlib
import http.client
import json
import pathlib
import tempfile
import threading
import unittest
from unittest.mock import patch
import app
import router
from vault import Vault


class Cases(unittest.TestCase):
    def setUp(self):
        folder=tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path=pathlib.Path(folder.name)/'个人资料'/'pir.sqlite3'
        self.v=Vault(self.path)

    def add(self,title='编程偏好',body='我喜欢用 Python 学习算法',kind='memory',**kw):
        return self.v.save(dict(title=title,body=body,kind=kind,**kw))

    def test_no_implicit_memory(self):
        r=router.run(self.v,'记住：我喜欢用中文')
        self.assertEqual((r['route'],r['draft']),('draft','我喜欢用中文'))
        self.assertEqual(self.v.list(),[])
        with self.assertRaises(ValueError):
            app.dispatch(self.v,'save',{'item':{'kind':'doc','title':'x','body':'y'}})

    def test_general_knowledge_skips_both_search_and_classification(self):
        self.v.settings({'router':'small','answer':'answer'})
        self.add(body='PRIVATE-NOTE 动态规划')
        with patch.object(self.v,'search',side_effect=AssertionError), \
             patch('router.llm_route',side_effect=AssertionError), \
             patch('router.generate',return_value='讲解内容') as generate:
            for q in ('请介绍一下什么是动态规划','请问什么是文件系统','用通俗的语言解释一下递归',
                      '什么叫分治算法？','如何理解进程调度？','What is a priority queue?',
                      'Please explain dynamic programming','介绍一下动态规划，不要查知识库'):
                r=router.run(self.v,q)
                self.assertEqual((r['route'],r['answer'],r['hits']),('chat','讲解内容',[]),q)
                self.assertEqual(generate.call_args.args[0],'answer')
                self.assertNotIn('PRIVATE-NOTE',str(generate.call_args))

    def test_five_auto_routes(self):
        with patch('router.llm_route',side_effect=AssertionError):
            for q,target in [('请介绍一下什么是动态规划','chat'),
                             ('我喜欢什么样的回答方式？','recall'),
                             ('帮我找一下双周复盘的笔记','find'),
                             ('根据我的笔记，双周复盘需要准备什么材料？','ask'),
                             ('记住：我的专业是计算机科学。','draft'),
                             ('根据笔记总结实验结果','ask'),
                             ('根据我的笔记介绍动态规划','ask'),
                             ('请找出关于动态规划的原文','find'),
                             ('What is dynamic programming according to my notes?','ask'),
                             ('Find my notes on dynamic programming','find')]:
                self.assertEqual(router.decide(q,'auto','qwen')[0],target,q)

    def test_explicit_overrides_and_missing_context(self):
        self.v.settings({'router':'small','answer':'answer'})
        with patch('router.generate',side_effect=AssertionError):
            for mode,query,target in [('auto','/find 什么是动态规划','find'),
                                      ('recall','什么是动态规划','recall'),
                                      ('auto','根据我的笔记介绍动态规划','ask'),
                                      ('auto','/ask 请介绍一下什么是动态规划','ask')]:
                r=router.run(self.v,query,mode)
                self.assertEqual(r['route'],target)
                self.assertFalse(r['answer'])
                if target=='ask':
                    self.assertTrue(r['warning'])

    def test_ask_reads_only_project_and_has_evidence(self):
        self.add(kind='doc',body='动态规划利用重复子问题',project='算法')
        self.add(kind='doc',body='动态规划 PRIVATE-OTHER',project='其他')
        self.v.settings({'router':'small','answer':'answer'})
        with patch('router.generate',return_value='[1]') as gen:
            r=router.run(self.v,'根据我的笔记介绍动态规划',project='算法')
            self.assertEqual(r['route'],'ask')
            self.assertEqual(r['answer'],'[1]')
            self.assertIn('重复子问题',gen.call_args.args[2])
            self.assertNotIn('PRIVATE-OTHER',gen.call_args.args[2])
            self.assertEqual(gen.call_count,1)

    def test_unconfigured_answer_model(self):
        self.v.settings({'router':'small','answer':''})
        with patch('router.generate',side_effect=AssertionError):
            r=router.run(self.v,'请介绍一下什么是动态规划')
            self.assertEqual(r['route'],'chat')
            self.assertIn('No answer model configured',r['warning'])

    def test_examples(self):
        for q,r in [('我喜欢什么回答风格','recall'),('找一下我的课程资料','find'),
                    ('把这件事记下来','draft'),('总结一下我的笔记','ask'),
                    ('帮我翻译一句话','chat'),('zz0123456','clarify')]:
            self.assertEqual(router.classify(q)[0],r)

    def test_no_http_by_default(self):
        self.add()
        with patch('router.request',side_effect=AssertionError):
            for m in ('auto',)+router.ROUTES:
                router.run(self.v,'我喜欢什么',m)

    def test_project_and_kind(self):
        a=self.add(project='工作')
        self.add(project='私人')
        self.add(project='工作',kind='doc')
        hits=router.run(self.v,'/recall Python',project='工作')['hits']
        self.assertEqual([h['id'] for h in hits],[a])
        self.assertEqual(len(self.v.search('python')),3)

    def test_route_only(self):
        with patch.object(self.v,'search',side_effect=AssertionError):
            result=app.dispatch(self.v,'route',{'query':'/ask 测试'})
            self.assertEqual(set(result),{'route','reason'})
            self.assertEqual(result['route'],'ask')
            self.assertEqual(router.route_only(self.v,'什么是动态规划')['route'],'chat')

    def test_non_ascii_and_persistence(self):
        key=self.add(body='优先使用 C++ 和 Markdown，主笔记在数据库里。')
        for word in ['C++','数据库','MARKDOWN','编程偏好']:
            self.assertEqual(Vault(self.path).search(word)[0]['id'],key)

    def test_expiration(self):
        self.add(expires='2000-02-01')
        self.assertFalse(self.v.search('python'))
        self.assertEqual(len(self.v.list()),1)

    def test_revision_conflict_and_removal(self):
        k=self.add()
        old=self.v.get(k)
        self.v.save(dict(old,body='Go 语言'))
        with self.assertRaises(ValueError):
            self.v.save(old)
        with self.assertRaises(ValueError):
            self.v.delete(k,1)
        self.assertEqual(self.v.search('python'),[])
        self.assertEqual(len(self.v.search('Go')),1)
        self.v.delete(k,2)
        self.assertFalse(self.v.search('Go'))
        self.assertFalse(self.v.list())

    def test_duplicate_rolls_back(self):
        self.add()
        k=self.add(title='备用',body='备份副本')
        with self.assertRaises(ValueError):
            self.v.save(dict(self.v.get(k),title='编程偏好'))
        self.assertEqual(k,self.v.search('副本')[0]['id'])

    def test_restore_atomic(self):
        self.add()
        b=app.dispatch(self.v,'export',{})
        v2=Vault(self.path.with_name('new.db'))
        with self.assertRaises(ValueError):
            v2.restore(dict(b,items=b['items']*2))
        self.assertEqual(v2.list(),[])
        v2.restore(b)
        self.assertEqual(v2.search('python')[0]['project'],'个人')
        with self.assertRaises(ValueError):
            v2.restore(b)

    def test_large_document(self):
        self.add(kind='doc',body='甲乙丙丁'*800+'中心词条'+'好'*1000)
        h=self.v.search('中心词条')[0]
        self.assertGreater(h['pos'],0)
        self.assertIn('中心词条',h['snippet'])

    def test_no_evidence_no_generation(self):
        self.v.settings({'router':'','answer':'x'})
        with patch('router.generate',side_effect=AssertionError):
            r=router.run(self.v,'/ask 不存在的概念')
            self.assertTrue(r['warning'])
            self.assertFalse(r['answer'])

    def test_invalid_route(self):
        self.add(body='我偏爱 Python')
        self.v.settings({'router':'x','answer':''})
        with patch('router.generate',return_value='{"route":"delete"}'):
            r=router.run(self.v,'我偏爱什么')
            with self.assertRaises(router.ModelError):
                router.llm_route('x','我偏爱什么')
            self.assertIn('Local rule',r['reason'])
            self.assertEqual(r['route'],'recall')
            self.assertTrue(r['hits'])
        self.assertEqual(len(self.v.list()),1)

    def test_model_down(self):
        self.add()
        self.v.settings({'router':'x','answer':'x'})
        with patch('router.request',side_effect=router.ModelError('模型离线')):
            self.assertEqual(router.run(self.v,'查阅资料')['route'],'find')
            r=router.run(self.v,'/ask Python')
            self.assertTrue(r['hits'])
            self.assertIn('离线',r['warning'])

    def test_fake_model_protocol(self):
        self.add(body='项目文件写入 SEALED-TEXT')
        messages=[]
        def fake(path,data=None,*a):
            if path=='tags':
                return {'models':[{'name':x,'size':10**9} for x in ('small','large','fake:cloud')]}
            if path=='show':
                return {'model_info':{'size':100},'capabilities':['completion']}
            self.assertEqual(path,'chat')
            messages.append(data)
            return {'message':{'content':'{"route":"ask"}' if 'format' in data else '答案 [1]'},'done':True}
        with patch('router.request',side_effect=fake):
            self.assertNotIn('fake:cloud',router.models())
            with self.assertRaises(ValueError):
                router.configure(self.v,{'router':'small','answer':'large'})
            router.configure(self.v,{'answer':'large'})
            self.assertEqual(router.llm_route('small','请帮忙回顾项目文件'),'ask')
            r=router.run(self.v,'/ask 请帮忙回顾项目文件')
            self.assertEqual(r['answer'],'答案 [1]')
            self.assertEqual([x['model'] for x in messages],['small','large'])
            self.assertNotIn('SEALED',str(messages[0]))
            self.assertIn('SEALED',str(messages[1]))
            c=router.run(self.v,'/chat 项目文件')
            self.assertEqual(c['hits'],[])
            self.assertNotIn('SEALED',str(messages[-1]))

    def test_reject_remote(self):
        with patch('router.models',return_value=['fake']),patch('router.request',return_value={'remote_host':'remote'}):
            with self.assertRaises(router.ModelError):
                router.verify('fake')

    def test_session_browser(self):
        with app.server(self.v,0) as srv:
            worker=threading.Thread(target=srv.serve_forever,daemon=True)
            worker.start()
            try:
                host='127.0.0.1:'+str(srv.server_port)
                def request(method,path,headers):
                    with contextlib.closing(http.client.HTTPConnection(host,timeout=3)) as c:
                        c.request(method,path,'{}' if method=='POST' else None,headers)
                        r=c.getresponse()
                        raw=r.read()
                        return r,(json.loads(raw) if method=='POST' else raw)
                r,raw=request('GET','/?run='+srv.launch,{})
                self.assertEqual(r.status,200)
                self.assertIn(b'sessionInput', raw)
                self.assertNotIn(srv.key.encode(),raw)
                self.assertEqual(r.getheader('Referrer-Policy'),'same-origin')
                headers={'Content-Type':'application/json','Origin':'http://'+host,'X-PIR-Key':srv.key}
                r,doc=request('POST','/api/state',headers)
                self.assertEqual(r.status,200)
                self.assertIn('items',doc)
                for h,expected in [({'Origin':'null'},'PIR-ORIGIN'),
                        ({'Origin':'http://localhost:9876'},'PIR-ORIGIN'),
                        ({'Host':'invalid.example'},'PIR-HOST'),
                        ({'X-PIR-Key':''},'PIR-NOKEY'),
                        ({'X-PIR-Key':'a'*43},'PIR-KEY')]:
                    with patch('builtins.print') as log:
                        r,obj=request('POST','/api/models',{**headers,**h})
                        self.assertEqual(r.status,403)
                        self.assertEqual(obj.get('code'),expected)
                        self.assertNotIn(srv.key,str(obj)+str(log.call_args_list))
                with patch('router.models',side_effect=router.ModelError('unavailable')):
                    r,obj=request('POST','/api/models',headers)
                    self.assertEqual(r.status,400)
                    self.assertEqual(obj['code'],'PIR-MODEL')
            finally:
                srv.shutdown()
                worker.join(timeout=3)

    def test_hardened_api(self):
        srv=app.server(self.v,0)
        self.addCleanup(srv.server_close)
        t=threading.Thread(target=srv.serve_forever,daemon=True)
        t.start()
        self.addCleanup(srv.shutdown)
        def send(path='/api/state',data=None,**h):
            with contextlib.closing(http.client.HTTPConnection('127.0.0.1',srv.server_port,timeout=3)) as c:
                c.request('POST',path,json.dumps(data or {}),{'Content-Type':'application/json','X-PIR-Key':srv.key,**h})
                r=c.getresponse()
                return r.status,json.loads(r.read())
        self.assertEqual(send()[0],200)
        self.assertEqual(send(Origin='https://invalid.example')[0],403)
        self.assertEqual(send(Host='invalid.example')[0],403)
        self.assertEqual(send(**{'X-PIR-Key':'invalid'})[0],403)
        self.assertEqual(send('/api/delete',{'id':'xx'})[0],400)
        self.assertEqual(send('/api/query',{'query':'/find 资料'})[1]['route'],'find')
        self.assertEqual(send('/api/save',{'item':dict(kind='memory',title='a',body='水果'),'confirm':True})[0],200)
        self.assertEqual(send('/api/query',{'query':'/recall 水果'})[1]['hits'][0]['title'],'a')


if __name__=='__main__':
    unittest.main()
