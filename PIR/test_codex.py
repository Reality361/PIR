import json
import tempfile
from pathlib import Path
import sys
import unittest
from unittest.mock import patch
import access,app,codex_cli as cli,codex_local as local,inbox,memories
from vault import Vault
from mcp_bridge import Server

class TestCodex(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.v=Vault(self.root/'测试 目录'/'pir.sqlite3')
        self.cfg=self.root/'home'/'config.toml'
        self.v.save(dict(kind='doc',project='A',title='复盘',body='甲'*460+'山海计划 16:30'+'乙'*170))
        self.v.save(dict(kind='memory',project='A',title='代号',body='山海计划 K902'))
    def grant(self,scope='both',propose=False):
        g=access.issue(self.v,dict(project='A',scope=scope,label='unit',propose=propose,expires='2099-12-31'))
        key=json.loads(g['config']['standard'])['mcpServers'][g['name']]['env']['PIR_GRANT']
        self.server=Server(self.v.path,key)
        self.g=g
    def call(self,name,**kw):
        r=self.server.tools('tools/call',dict(name=name,arguments=kw))
        if r['isError']:return None
        return json.loads(r['content'][0]['text'])
    def test_routes(self):
        for t,q in [('deep','架构评估'),('standard','添加功能并测试'),('light','翻译注释'),
                ('local','/find 旧笔记'),('local','/recall 偏好'),('local','/local abc'),
                ('standard','unknown'),('light','调整字体颜色'),('deep','diagnose a race condition')]:
            self.assertEqual(local.classify(q)[0],t)
    def test_model(self):
        models=cli.normalize([dict(model='x-mini',hidden=True),dict(model='x-sol',supportedReasoningEfforts=[dict(reasoningEffort='low')]),dict(model='y-astra')])
        self.assertEqual(cli.select('light',models),('x-sol','low'))
        self.assertEqual(cli.select('deep',models),('y-astra',''))
        self.assertEqual(cli.select('light',models,{'light':'y-astra'}),('y-astra',''))
        self.assertEqual(cli.select('standard',[]),('',''))
        self.assertEqual(cli.select('local',models),('',''))
    def test_no_cloud(self):
        with patch('builtins.input',side_effect=['/local 山海计划','1']),patch('codex_cli.codex_command',side_effect=AssertionError):
            cli.route(self.v)
    def test_confirmation(self):
        with patch('builtins.input',side_effect=['fix bug',str(self.root/'work'),'','n']),patch('codex_cli.codex_command',return_value=['fake']),patch('codex_cli.catalog',return_value=[]),patch('subprocess.call',side_effect=AssertionError):
            (self.root/'work').mkdir()
            cli.route(self.v)
    def test_arguments(self):
        t='--help & %USERPROFILE% | some "string"'
        args=cli.launch_args(['codex'],'x-sol','medium',t)
        self.assertEqual(args[-2:],['--',t])
        self.assertIn('--model',args)
        for q in ('/find 测试','API_KEY=xxxx','Bearer 12345678901'):
            self.assertRaises(ValueError,cli.launch_args,['codex'],'','',q)
    def test_context(self):
        self.grant()
        r=self.call('pir_context',query='山海计划',budget=240)
        self.assertLessEqual(r['chars'],240)
        self.assertIn('16:30',str(r))
        self.assertIn('K902',str(r))
        for h in r['hits']:
            self.assertTrue(self.v.get(h['id'])['body'][h['offset']:].startswith(h['text']))
        self.assertIsNone(self.call('pir_context',query='代号',budget=2000))
        self.assertIsNone(self.call('pir_context',query='代号',project='B'))
    def test_isolation(self):
        for i,extra in enumerate([dict(privacy=3),dict(project='B'),dict(starts='2099-01-01'),dict(expires='2020-01-01')]):
            self.v.save(dict(dict(kind='memory',project='A',title='test'+str(i),body='山海计划 prohibited'+str(i)),**extra))
        self.grant()
        self.assertNotIn('prohibited',str(self.call('pir_context',query='山海计划')))
        self.assertNotIn('prohibited',str(local.preview(self.v,dict(query='山海计划',project='A'))))
        self.assertEqual(local.preview(self.v,dict(query='山海计划'))['hits'],[])
        self.grant('doc')
        self.assertIsNone(self.call('pir_context',query='山海计划'))
        self.assertIsNone(self.call('pir_recall',query='山海计划'))
    def test_approval(self):
        self.grant(propose=True)
        first=self.call('pir_propose_memory',title='新事实',body='演示 cedar42',project='New Project')
        self.assertEqual(first['status'],'pending')
        self.assertEqual(first['project'],'New Project')
        self.assertEqual(self.call('pir_propose_memory',title='新事实',body='演示 cedar42',project='New Project'),first)
        self.assertFalse(self.call('pir_recall',query='cedar42')['hits'])
        x,=inbox.pending(self.v)
        data=dict(kind='memory',proposal=x['id'],title=x['title'],body=x['body'],project=x['project'])
        edit=inbox.save(self.v,dict(data,title='Edited'))
        self.assertRaises(ValueError,memories.commit,self.v,data)
        self.assertEqual(inbox.pending(self.v)[0]['title'],'Edited')
        data.update(proposalRev=edit['rev'],title='Edited')
        saved=memories.commit(self.v,data)
        self.assertEqual(inbox.pending(self.v),[])
        self.assertEqual(self.v.get(saved['id'])['project'],'New Project')
        self.assertFalse(self.call('pir_recall',query='cedar42')['hits'])
        self.assertRaises(ValueError,memories.commit,self.v,data)
    def test_revoke(self):
        self.grant(propose=True)
        self.call('pir_propose_memory',title='测试',body='候选')
        access.revoke(self.v,self.g['id'])
        self.assertFalse(inbox.pending(self.v))
        self.assertIsNone(self.call('pir_status'))
        self.assertIsNone(self.call('pir_propose_memory',title='测试',body='失效'))
    def test_permanent_memory_grant_and_undo(self):
        self.grant()
        new=dict(project='B',title='Build notes',body='Use incremental builds.')
        self.assertIsNone(self.call('pir_create_memory',**new))
        app.dispatch(self.v,'grant-memory-write',dict(id=self.g['id'],enabled=True,confirm=True))
        self.assertTrue(self.call('pir_status')['permanent_write'])
        added=self.call('pir_create_memory',**new)
        key=added['id']
        self.assertEqual(self.call('pir_list_memories',project='B')['memories'][0]['id'],key)
        self.assertEqual(self.call('pir_get_memory',id=key)['body'],new['body'])
        edited=self.call('pir_update_memory',id=key,rev=added['rev'],title='Build policy')
        self.assertIsNone(self.call('pir_delete_memory',id=key,rev=added['rev']))
        deleted=self.call('pir_delete_memory',id=key,rev=edited['rev'])
        self.assertIsNone(self.call('pir_get_memory',id=key))
        self.assertEqual(len(app.dispatch(self.v,'cx-memory-log',{})['operations']),3)
        for change in (deleted,edited,added):
            app.dispatch(self.v,'cx-undo-memory',dict(id=change['operation_id'],confirm=True))
            if change==deleted:self.assertEqual(self.v.get(key)['title'],'Build policy')
            if change==edited:self.assertEqual(self.v.get(key)['title'],new['title'])
        self.assertRaises(ValueError,self.v.get,key)
        app.dispatch(self.v,'grant-memory-write',dict(id=self.g['id'],enabled=False,confirm=True))
        self.assertIsNone(self.call('pir_list_memories'))
    def test_readonly(self):
        self.grant()
        self.assertTrue(self.call('pir_status')['read_only'])
        self.assertIsNone(self.call('pir_propose_memory',title='T',body='sample'))
        self.grant(propose=True)
        for body in ['password=foo','sk-123456789012345','甲'*501]:
            self.assertIsNone(self.call('pir_propose_memory',title='T',body=body))
        self.assertEqual(inbox.pending(self.v),[])
    def test_config(self):
        if sys.version_info<(3,11):
            self.assertRaises(ValueError,cli.attach,self.v,self.cfg,'A')
            return
        self.cfg.parent.mkdir()
        for old in (b'',b'[features]\r\nmemories=true\r\n',b'[other]\na=12'):
            self.cfg.write_bytes(old)
            name=cli.attach(self.v,self.cfg,'A')
            self.assertIn(name,cli.parse(self.cfg.read_bytes())['mcp_servers'])
            self.assertRaises(ValueError,cli.attach,self.v,self.cfg,'A')
            cli.detach(self.v,self.cfg)
            self.assertEqual(self.cfg.read_bytes(),old)
            self.assertFalse(access.grants(self.v))
    def test_config_guard(self):
        self.cfg.parent.mkdir()
        self.cfg.write_bytes(b'bad=')
        self.assertRaises(ValueError,cli.attach,self.v,self.cfg,'A')
        self.assertEqual(self.cfg.read_bytes(),b'bad=')
        if sys.version_info>=(3,11):
            self.cfg.write_bytes(b'')
            cli.attach(self.v,self.cfg,'A')
            self.cfg.write_bytes(self.cfg.read_bytes().replace(b'prompt',b'changed'))
            self.assertRaises(ValueError,cli.detach,self.v,self.cfg)
            self.assertTrue(access.grants(self.v))
