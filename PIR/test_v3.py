"""Temporal memory, conflict review, MCP boundaries and real stdio (temporary data only)."""
import datetime as dt
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import app,access,memories,router,semantic
from mcp_bridge import META,MODERN,Server
from vault import Vault,today
from test_v2 import Fixture

class TestV3(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path=Path(tmp.name)/'MCP 测试'/'pir.sqlite3'
        self.v=Vault(self.path)
        self.a=dict(kind='memory',title='旧回答',body='我喜欢用中文回答。',project='甲',starts='2024-01-01')
        self.b=dict(self.a,title='新回答',body='我希望用英文回答。',starts='2025-04-01')
        self.until=(dt.date.today()+dt.timedelta(days=45)).isoformat()
        self.past=(dt.date.today()-dt.timedelta(days=1)).isoformat()

    def post(self,action,**payload):
        return app.dispatch(self.v,action,payload)

    def issue(self,scope='doc'):
        r=self.post('issue',confirm=True,project='甲',label='测试',scope=scope,expires=self.until)
        params=json.loads(r['config']['standard'])['mcpServers'][r['name']]
        return r,params

    def test_auto(self):
        r=self.post('query',query='我喜欢用中文回答。我决定使用 Linux。',project='甲')
        self.assertEqual(len(r['candidates']),2)
        self.assertEqual(r['candidates'][0]['slot'],'回答语言')
        self.assertFalse(self.v.list())
        for s in ['我喜欢什么？','我的密码是 abcdef','不要记录。我喜欢喝茶。','/chat 我喜欢喝茶']:
            self.assertFalse(self.post('query',query=s)['candidates'])

    def test_extract_document(self):
        k=self.v.save(dict(self.a,kind='doc',body='我的计划是复习算法。\n我的计划是复习算法。\n我希望用英文回答。'))
        r=self.post('extract',id=k,project='乙')
        self.assertEqual(len(r['candidates']),2)
        self.assertEqual(r['candidates'][0]['project'],'甲')
        self.assertEqual(len(self.v.list()),1)

    def test_model_only_selects(self):
        self.v.settings({'answer':'fake'})
        q='暑假在港口实习。我的密钥是 SECRET。'
        with self.assertRaises(ValueError):self.post('extract',text=q,model=True)
        with patch('router.generate',return_value='{"ids":[0]}') as g:
            r=self.post('extract',text=q,model=True,confirm=True)
            self.assertEqual(r['candidates'][0]['body'],'暑假在港口实习。')
            self.assertNotIn('SECRET',str(g.call_args))
        with patch('router.generate',return_value='{"ids":[9]}'):
            r=self.post('extract',text=q,model=True,confirm=True)
            self.assertTrue(r['warning'])
            self.assertFalse(r['candidates'])

    def test_opposing_preferences(self):
        self.v.save(dict(self.a,body='我喜欢骑车。'))
        r=memories.commit(self.v,dict(self.b,body='我不喜欢骑车。'))
        self.assertIn('opposite',r['conflicts'][0]['reason'])
        self.assertIn('opposite',self.post('save',confirm=True,item=dict(self.b,body='我不喜欢骑车。'))['conflicts'][0]['reason'])

    def test_custom_property(self):
        self.v.save(dict(self.a,body='我的毕业年份是2027。'))
        r=memories.commit(self.v,dict(self.b,body='我的毕业年份是2028。'))
        self.assertIn('毕业年份',r['conflicts'][0]['reason'])

    def test_resolution(self):
        key=self.v.save(self.a)
        r=self.post('save',item=self.b,confirm=True)
        self.assertEqual(len(self.v.list()),1)
        self.assertIn('回答语言',r['conflicts'][0]['reason'])
        other=self.post('save',item=self.b,confirm=True,expected=r['expected'],resolution='replace')['id']
        self.assertEqual(self.v.get(key)['expires'],'2025-03-31')
        self.assertEqual(self.v.search('回答')[0]['id'],other)
        self.assertEqual(self.post('timeline',project='甲',day='2025-03-31')[0]['id'],key)
        self.assertEqual(self.post('timeline',project='甲',day='2025-04-01')[0]['id'],other)
        self.assertEqual(router.run(self.v,'/recall @2025-03-31 回答',project='甲')['hits'][0]['id'],key)
        self.assertFalse(self.post('timeline',day='2020-01-01'))
        self.assertFalse(self.post('timeline',project='乙',day='2025-04-01'))
        self.assertEqual(self.v.history(key)[0]['item']['expires'],'')

    def test_same_date_and_export(self):
        k=self.v.save(self.a)
        x=dict(self.b,starts=self.a['starts'],title=self.a['title'])
        r=memories.commit(self.v,x)
        memories.commit(self.v,x,'replace',r['expected'])
        self.assertTrue(self.v.get(k)['voided'])
        self.assertEqual(len(self.v.search('回答')),1)
        data=self.post('export')
        newer=Vault(self.path.with_name('restore.db'))
        newer.restore(data)
        self.assertEqual(len(newer.list()),2)
        self.assertEqual(len(newer.search('回答')),1)
        self.assertEqual(len(memories.as_of(newer,today(),'')),1)

    def test_outdated_review(self):
        k=self.v.save(self.a)
        r=memories.commit(self.v,self.b)
        self.v.save(dict(self.v.get(k),title='更改后'))
        retry=memories.commit(self.v,self.b,'replace',r['expected'])
        self.assertTrue(retry['conflicts'])
        self.assertFalse(self.v.get(k)['expires'])
        self.assertEqual(len(self.v.list()),1)

    def test_intervals_projects(self):
        self.v.save(dict(self.a,expires='2025-03-31'))
        self.assertIn('id',memories.commit(self.v,self.b))
        self.assertIn('id',memories.commit(self.v,dict(self.b,project='乙')))
        self.assertFalse(self.post('audit'))
        with self.assertRaises(ValueError):
            memories.commit(self.v,dict(self.a,starts='2026-02-30'))
        with self.assertRaises(ValueError):
            memories.commit(self.v,dict(self.b,expires='2020-01-01'))

    def test_coexist_audit(self):
        self.v.save(self.a)
        r=memories.commit(self.v,self.b)
        memories.commit(self.v,self.b,'coexist',r['expected'])
        self.assertEqual(len(self.post('audit')),1)
        self.assertFalse(self.post('audit',project='乙'))
        with self.assertRaises(ValueError):
            x=dict(self.b,title='第三条')
            memories.commit(self.v,x,'replace',memories.commit(self.v,x)['expected'])

    def test_duplicate_and_custom(self):
        self.v.save(dict(self.a,slot='文字'))
        r=memories.commit(self.v,dict(self.b,slot='文字'))
        self.assertTrue(r['conflicts'])
        r=memories.commit(self.v,dict(self.a,title='同一原句'))
        self.assertEqual(r['conflicts'][0]['reason'],'Duplicate content')

    def test_rollback_on_conflict_error(self):
        key=self.v.save(self.a)
        r=memories.commit(self.v,self.b)
        original=Vault.put
        def fail(db,x,**kw):
            if x['title']==self.b['title']:raise ValueError('interrupted')
            return original(db,x,**kw)
        with patch.object(Vault,'put',side_effect=fail):
            with self.assertRaises(ValueError):
                memories.commit(self.v,self.b,'replace',r['expected'])
        self.assertFalse(self.v.history(key))
        self.assertEqual(self.v.get(key)['rev'],1)

    def test_versions_purged(self):
        k=self.v.save(self.a)
        self.v.save(dict(self.v.get(k),body='change'))
        self.assertEqual(self.post('history',id=k)[0]['item']['body'],self.a['body'])
        self.v.delete(k,2)
        with self.v.connect() as db:
            for table in ['pir_versions','pir_span']:
                self.assertEqual(db.execute('select count(*) from '+table).fetchone()[0],0)

    def test_future_blocked(self):
        with patch('router.request',Fixture()) as f:
            router.configure(self.v,dict(embed='vec',answer='gen'))
            self.v.save(dict(self.a,starts=self.until,body='FUTURE 苹果'))
            self.assertEqual(semantic.build(self.v)['total'],0)
            self.assertFalse(router.run(self.v,'/ask 苹果')['hits'])
            self.assertFalse(self.v.search('FUTURE'))
            self.assertEqual(len(self.post('timeline',day=self.until)),1)

    def test_permission(self):
        self.v.save(self.a)
        for call in ('issue','revoke'):
            with self.assertRaises(ValueError):self.post(call)
        for changed in (dict(scope='all'),dict(project=''),dict(project='乙'),dict(expires=self.past)):
            data=dict(label='test',scope='doc',project='甲',expires=self.until,confirm=True)
            with self.assertRaises(ValueError):self.post('issue',**dict(data,**changed))
        r,cmd=self.issue()
        token=cmd['env']['PIR_GRANT']
        self.assertNotIn(token,str(self.post('state'))+str(self.post('grants'))+str(self.post('export')))
        self.assertNotIn(token.encode(),self.path.read_bytes())
        self.assertEqual(set(r['config']),{'codex','standard','vscode'})

    def test_live_revocation_and_denied_tools(self):
        key=self.v.save(self.a)
        r,params=self.issue('memory')
        s=Server(self.path,params['env']['PIR_GRANT'])
        def call(name,**args):return s.tools('tools/call',dict(name=name,arguments=args))
        self.assertFalse(call('pir_recall',query='中文')['isError'])
        self.assertTrue(call('pir_search',query='中文')['isError'])
        self.assertTrue(call('pir_recall',query='中文',project='乙')['isError'])
        self.assertTrue(call('pir_recall',query='中文',limit=40)['isError'])
        self.assertTrue(call('delete',id=key)['isError'])
        self.assertTrue(call('pir_read',id=key,rev=2)['isError'])
        self.post('revoke',id=r['id'],confirm=True)
        self.assertTrue(call('pir_status')['isError'])
        self.assertFalse(s.tools('tools/list',{})['tools'])

    def test_mcp_hidden(self):
        k=self.v.save(self.a)
        hidden=[self.v.save(dict(self.a,title=str(i),**x)) for i,x in enumerate([
            dict(project='乙'),dict(starts=self.until),dict(expires=self.past)])]
        r,params=self.issue('both')
        s=Server(self.path,params['env']['PIR_GRANT'])
        res=s.tools('tools/call',dict(name='pir_recall',arguments=dict(query='中文')))
        self.assertIn(k,str(res))
        for key in hidden:
            self.assertNotIn(key,str(res))
            self.assertTrue(s.tools('tools/call',dict(name='pir_read',arguments=dict(id=key,rev=1)))['isError'])
        with self.v.connect(True) as db:db.execute('UPDATE pir_access SET expires=?',(self.past,))
        self.assertFalse(s.tools('tools/list',{})['tools'])

    def test_modern(self):
        self.v.save(self.a)
        r,params=self.issue('memory')
        s=Server(self.path,params['env']['PIR_GRANT'])
        meta={META+'protocolVersion':MODERN,META+'clientInfo':{'name':'test','version':'1'},META+'clientCapabilities':{}}
        obj=dict(jsonrpc='2.0',method='server/discover',id='ok',params=dict(_meta=meta))
        self.assertIn(MODERN,s.handle(obj)['result']['supportedVersions'])
        self.assertEqual(s.handle(dict(obj,method='tools/list'))['result']['resultType'],'complete')
        meta[META+'protocolVersion']='9999-01-01'
        self.assertEqual(s.handle(obj)['error']['code'],-32022)

    def test_stdio(self):
        key=self.v.save(dict(self.a,body='苹果'+'丙'*1500))
        grant,cfg=self.issue('memory')
        calls=[('initialize',dict(protocolVersion='2025-11-25',capabilities={},clientInfo=dict(name='test',version='1'))),
               ('notifications/initialized',{}),('tools/list',{}),('tools/call',dict(name='pir_read',arguments=dict(id=key,rev=1))),
               ('tools/call',dict(name='pir_read',arguments=dict(id=key,rev=1,offset=1200)))]
        data='bad json\n'+''.join(json.dumps(dict(jsonrpc='2.0',method=m,params=p,**({} if i==1 else {'id':i})))+'\n'
                               for i,(m,p) in enumerate(calls))
        out=subprocess.run([cfg['command'],*cfg['args']],input=data.encode(),capture_output=True,
                           env=dict(os.environ,**cfg['env']),timeout=15,check=True)
        replies=[json.loads(x) for x in out.stdout.splitlines()]
        self.assertEqual(len(replies),5)
        self.assertEqual(replies[0]['error']['code'],-32700)
        self.assertEqual(replies[1]['result']['protocolVersion'],'2025-11-25')
        self.assertEqual(len(replies[2]['result']['tools']),3)
        self.assertIn('苹果',str(replies[3]))
        self.assertEqual(len(json.loads(replies[4]['result']['content'][0]['text'])['passage']),302)
