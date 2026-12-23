"""Offline regression tests. No external credentials, data, or paid requests."""
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
import app,cloud,deepseek,keyring_win,mcp_bridge
from vault import Vault

DUMMY='offline-test-credential'
OK=dict(choices=[dict(message=dict(content='回答 [1]',reasoning_content='hidden'),finish_reason='stop')],
        usage=dict(prompt_tokens=100,completion_tokens=10))

class GatewayTests(unittest.TestCase):
    def setUp(self):
        temp=TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.v=Vault(Path(temp.name)/'temp.sqlite3')
        self.g=self.v.cloud
        fake=patch.object(deepseek,'call',return_value=OK)
        self.http=fake.start()
        self.addCleanup(fake.stop)

    def config(self,**opts):
        data=dict(storage='session',key=DUMMY,enabled=True,auto=True,limit=2048,daily='2.00',
                  monthly='30',fallback=True,confirm=True)
        return app.dispatch(self.v,'cloud-configure',{**data,**opts})

    def review(self,query='/cloud 示例',**opts):
        opts.setdefault('privacy',1)
        return self.g.run(dict(query=query,**opts))['review']

    def quote(self,r=None,**opts):
        if r is None:r=self.review()
        return self.g.quote(dict(draft=r['draft'],question=r['question'],**opts))

    def send(self,q,**args):
        return self.g.send(dict(ticket=q['ticket'],confirm=True,**args))

    def test_off_by_default(self):
        self.assertFalse(self.g.status()['enabled'])
        self.assertNotIn('review',self.g.run(dict(query='请严格证明该算法的正确性')))
        q=self.quote()
        self.assertFalse(q['ready'])
        with self.assertRaises(ValueError):self.send(q)
        self.http.assert_not_called()

    def test_auto_is_advisory(self):
        self.config()
        for text,expected in [('严格证明这个定理','deep'),('设计系统架构','flash'),('你好','local'),
                              ('/recall 架构','local'),('/find 架构','local'),('/draft 架构','local'),
                              ('/cloud /recall 架构','local'),('/local /chat 严格证明','local'),
                              ('/deep 仅本地，审稿','local'),('/cloud sk-xxxxxxxxxxxxxxxx','local')]:
            r=self.g.run(dict(query=text))
            self.assertEqual(r['execution']['engine'],expected,text)
        self.assertNotIn('review',self.g.run(dict(query='/deep hello',privacy=3)))
        self.assertNotIn('review',self.g.run(dict(query='/deep hello',engine='local')))
        self.http.assert_not_called()

    def test_key_validation_and_config(self):
        for args in [dict(limit=True),dict(key='bad key'),dict(daily='-1'),dict(monthly='NaN'),dict(confirm=False)]:
            with self.assertRaises(ValueError):self.config(**args)
        self.assertTrue(self.config()['ready'])
        self.assertFalse(Vault(self.v.path).cloud.status()['ready'])
        self.assertFalse(self.g.configure({'forget':True})['ready'])
        self.assertNotIn(DUMMY.encode(),self.v.path.read_bytes())

    @patch.object(keyring_win,'manage')
    def test_credentials(self,manage):
        manage.return_value=DUMMY
        result=self.config(storage='windows')
        self.assertNotIn(DUMMY,str(result))
        manage.assert_any_call(self.v.path,'write',DUMMY)
        self.assertTrue(Vault(self.v.path).cloud.status()['ready'])
        self.g.configure(dict(forget=True))
        manage.assert_any_call(self.v.path,'delete')

    def test_body_and_accounting(self):
        self.config()
        r=self.review('/deep synthetic-marker alice@example.org 13800138000')
        q=self.quote(r)
        self.assertNotIn('13800138000',str(q))
        self.assertNotIn('alice',str(q))
        self.assertEqual(q['body']['reasoning_effort'],'high')
        with self.assertRaises(ValueError):self.g.send(dict(ticket=q['ticket']))
        out=self.send(q,body={'model':'malicious'})
        self.http.assert_called_once_with(DUMMY,q['body'])
        self.assertEqual(out['amount'],1170)
        self.assertNotIn('hidden',str(out))
        self.assertEqual(self.g.status()['spent'],dict(day=1170,month=1170))
        with self.assertRaises(ValueError):self.send(q)
        self.assertEqual(self.http.call_count,1)
        for s in [DUMMY,'synthetic-marker','回答 [1]']:
            self.assertNotIn(s.encode(),self.v.path.read_bytes())
            self.assertNotIn(s,str(app.dispatch(self.v,'state',{})))

    def test_experiments_and_short_questions(self):
        self.assertEqual(cloud.choose('请设计一个消融实验','chat')[0],'deep')
        self.assertEqual(cloud.choose('什么是实验设计','chat')[0],'local')
        self.assertEqual(cloud.choose('不要外发，帮我设计一项对照实验','chat')[0],'local')

    def test_private(self):
        self.config()
        r=self.review(privacy=2)
        with self.assertRaises(ValueError):self.send(self.quote(r))
        self.http.assert_not_called()
        self.send(self.quote(self.review(privacy=2)),private=True)
        self.http.assert_called_once()

    def test_selected_only(self):
        self.config()
        for level,body in [(0,'unselected'),(1,'密码 test'),(2,'approved'),(3,'forbidden')]:
            self.v.save(dict(kind='doc',title='title-'+str(level),project='label',body='apple '+body,privacy=level))
        r=self.review('/deep /ask apple')
        self.assertEqual(len(r['refs']),2)
        self.assertEqual(r['excluded'],2)
        i=next(i for i,h in enumerate(r['refs']) if h['level']==2)
        for selected in ([],[dict(index=12,text='x')],[dict(index=i,text='私钥')]):
            with self.assertRaises(ValueError):self.quote(r,selected=selected)
        q=self.quote(r,selected=[dict(index=i,text='edited')])
        self.assertEqual(q['level'],2)
        self.send(q,private=True)
        data=str(self.http.call_args.args[1])
        self.assertIn('edited',data)
        for s in ['title-','approved','forbidden','unselected','label']:self.assertNotIn(s,data)

    def test_record_revoked(self):
        self.config()
        key=self.v.save(dict(kind='doc',title='doc',body='apple'))
        q=self.quote(self.review('/cloud /ask apple'),selected=[dict(index=0,text='apple')])
        self.v.save(dict(self.v.get(key),privacy=3))
        with self.assertRaises(ValueError):self.send(q,private=True)
        self.assertNotIn('review',self.g.run(dict(query='/cloud /ask apple')))
        self.http.assert_not_called()

    def test_settings_and_expiry(self):
        self.config()
        old=self.quote()
        self.config(limit=4096)
        with self.assertRaises(ValueError):self.send(old)
        q=self.quote()
        with patch.object(cloud.time,'monotonic',return_value=10**15):
            with self.assertRaises(ValueError):self.send(q)
        self.http.assert_not_called()

    def test_new_preview_replaces_old(self):
        self.config()
        r=self.review()
        q=self.quote(r)
        q2=self.quote(dict(r,question='edited'))
        with self.assertRaises(ValueError):self.send(q)
        self.send(q2)
        self.http.assert_called_once()

    def test_zero_budgets(self):
        for k in ['daily','monthly']:
            self.config(**{k:'0'})
            q=self.quote()
            self.assertFalse(q['allowed'])
            with self.assertRaises(ValueError):self.send(q)
        self.http.assert_not_called()

    def test_concurrent_reservations(self):
        self.config(daily='0.03')
        jobs=[self.quote(),self.quote()]
        self.assertTrue(all(j['allowed'] and j['amount']>15000 for j in jobs))
        self.http.side_effect=deepseek.Failure('超时')
        def submit(j):
            try:return self.send(j)['status']
            except ValueError:return 'blocked'
        with ThreadPoolExecutor(max_workers=2) as t:
            self.assertCountEqual(list(t.map(submit,jobs)),['blocked','Usage unknown'])
        self.http.assert_called_once()
        self.assertEqual(self.g.status()['spent']['day'],jobs[0]['amount'])

    def test_fallback_on_401(self):
        self.config()
        self.v.settings(dict(answer='local-fixture'))
        self.http.side_effect=deepseek.Failure('401',False)
        with patch('router.generate',return_value='本机答案') as generate:
            q=self.quote()
            y=self.send(q)
            generate.assert_called_once_with('local-fixture',*[m['content'] for m in q['body']['messages']])
            self.assertTrue(y['fallback'])
            self.assertEqual(y['amount'],0)
            self.assertEqual(y['model'],'local-fixture')
        self.http.assert_called_once()

    def test_usage_missing(self):
        self.config()
        self.http.return_value=dict(OK,usage=dict(prompt_tokens=True))
        q=self.quote()
        self.assertEqual(self.send(q)['amount'],q['amount'])

    def test_export_mcp_and_candidates(self):
        k=self.v.save(dict(kind='doc',title='note',body='apple。我喜欢用中文回答。',privacy=3))
        self.assertEqual(app.dispatch(self.v,'extract',dict(id=k))['candidates'][0]['privacy'],3)
        self.assertTrue(self.v.search('apple'))
        with self.v.connect() as db:
            grant=dict(project='个人',scope='both')
            self.assertFalse(mcp_bridge.execute(db,grant,'pir_search',dict(query='apple'))['hits'])
            with self.assertRaises(PermissionError):mcp_bridge.execute(db,grant,'pir_read',dict(id=k,rev=1))
        backup=app.dispatch(self.v,'export',{})
        new=Vault(self.v.path.parent/'output.sqlite3')
        new.restore(backup)
        self.assertEqual(new.list()[0]['privacy'],3)
        with self.assertRaises(ValueError):self.v.save(dict(kind='doc',title='x',body='bad',privacy=True))

    def test_pro_limit_no_answer(self):
        self.config()
        self.v.settings(dict(answer='qwen2.5:1.5b'))
        self.http.return_value=dict(choices=[dict(finish_reason='length',message=dict(content=None,reasoning_content='internal-marker'))],
            usage=dict(prompt_tokens=121,completion_tokens=2048,completion_tokens_details=dict(reasoning_tokens=2048)))
        with patch('router.generate',return_value='local-answer') as local:
            y=self.send(self.quote(self.review('/deep 归并排序')))
        self.assertEqual(y['status'],'Limit reached without an answer')
        self.assertEqual(y['amount'],56385)
        self.assertEqual(y['reasoning'],2048)
        self.assertEqual(y['answer'],'local-answer')
        self.assertEqual(y['cloud_model'],'deepseek-v4-pro')
        self.assertTrue(y['fallback'])
        self.assertIn('All output tokens went to reasoning',y['warning'])
        self.assertNotIn('internal-marker',str(y)+str(local.call_args)+str(self.g.status()))
        self.assertNotIn(b'internal-marker',self.v.path.read_bytes())
        self.http.assert_called_once()

    def test_partial_preserved(self):
        self.config()
        self.v.settings(dict(answer='local'))
        self.http.return_value=dict(OK,choices=[dict(finish_reason='length',message=dict(content='有效片段'))])
        with patch('router.generate',side_effect=AssertionError):
            y=self.send(self.quote())
        self.assertEqual(y['status'],'Truncated')
        self.assertFalse(y['fallback'])
        self.assertEqual(y['answer'],'有效片段')
        self.assertIsNone(y['reasoning'])
        row=self.g.status()['recent'][0]
        self.assertEqual(row['ended'],'length')
        self.assertEqual(row['cap'],2048)
        self.http.assert_called_once()

    def test_diagnostic_redaction(self):
        self.config()
        self.http.return_value=dict(OK,choices=[dict(finish_reason='untrusted-string',message=dict(content='x'))],
            usage=dict(prompt_tokens=20,completion_tokens=5,completion_tokens_details=dict(reasoning_tokens=90)))
        y=self.send(self.quote())
        self.assertEqual(y['ended'],'unknown')
        self.assertIsNone(y['reasoning'])
        self.assertNotIn('untrusted-string',str(y)+str(self.g.status()))

    def test_empty_non_length(self):
        self.config(fallback=False)
        for code in ('stop','aborted','insufficient_system_resource','content_filter'):
            self.http.return_value=dict(OK,choices=[dict(finish_reason=code,message=dict(content=''))])
            y=self.send(self.quote())
            self.assertEqual(y['ended'],code)
            self.assertEqual(y['status'],'No answer')
            self.assertNotIn('上限',y['warning'])

    def test_override_bound_to_preview(self):
        self.config()
        r=self.review('/deep 证明')
        low=self.quote(r)
        high=self.quote(r,limit=8192,effort='none')
        self.assertGreater(high['amount'],low['amount'])
        with self.assertRaises(ValueError):self.send(low)
        y=self.send(high,effort='high',limit=512)
        self.assertEqual(y['cap'],8192)
        self.assertEqual(y['effort'],'none')
        self.http.assert_called_once_with(DUMMY,high['body'])
        self.assertEqual(self.g.status()['limit'],2048)
        self.assertEqual(self.quote(self.review('/deep 证明'))['body']['reasoning_effort'],'high')

    def test_override_validation(self):
        self.config()
        for opt in [dict(limit=-1),dict(limit=99999),dict(limit=True),dict(effort='high'),dict(effort='auto')]:
            with self.assertRaises(ValueError):self.quote(**opt)
        self.http.assert_not_called()

    def test_override_budget(self):
        self.config(daily='0.15')
        r=self.review('/deep 合并')
        self.assertTrue(self.quote(r)['allowed'])
        large=self.quote(r,limit=16384)
        self.assertFalse(large['allowed'])
        with self.assertRaises(ValueError):self.send(large)
        self.http.assert_not_called()

    def test_legacy_usage_remains_readable(self):
        with self.v.connect(True) as db:
            db.execute("INSERT INTO pir_usage(day,model,amount,status) VALUES (?, 'deepseek-flash', 246, '完成')",(cloud.today(),))
        status=self.g.status()
        self.assertEqual(status['spent']['day'],246)
        self.assertIsNone(status['recent'][0]['cap'])
        self.assertIsNone(status['recent'][0]['ended'])


class TransportTests(unittest.TestCase):
    @patch('deepseek.http.client.HTTPSConnection')
    def test_https_no_redirect(self,https):
        conn=https.return_value
        response=conn.getresponse.return_value
        response.status=302
        body=deepseek.payload('flash','test',[],512)
        with self.assertRaises(deepseek.Failure):deepseek.call(DUMMY,body)
        self.assertEqual(https.call_args.args,('api.deepseek.com',443))
        self.assertTrue(https.call_args.kwargs['context'].check_hostname)
        conn.request.assert_called_once()
        self.assertEqual(conn.request.call_args.args[:3],('POST','/chat/completions',deepseek.encode(body)))
        self.assertEqual(conn.request.call_args.args[3]['Authorization'],'Bearer '+DUMMY)
        response.read.assert_not_called()

    @patch('deepseek.http.client.HTTPSConnection')
    def test_http_failure_sanitized(self,https):
        response=https.return_value.getresponse.return_value
        for status in [401,429,503]:
            response.status=status
            with self.assertRaises(deepseek.Failure) as err:deepseek.call(DUMMY,deepseek.payload('deep','hi',[],512))
            self.assertNotIn(DUMMY,str(err.exception))
            self.assertEqual(err.exception.uncertain,status==503)
        response.status=200
        response.read.return_value=json.dumps(OK).encode()
        self.assertEqual(deepseek.call(DUMMY,deepseek.payload('flash','hi',[],512)),OK)
