"""MCP compatibility checks. Temporary fixtures only. No live grant, Codex, model or network."""
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
import access
from vault import Vault
from mcp_bridge import Server,INFO

class Arguments(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.v=Vault(Path(tmp.name)/'测试'/'pir.sqlite3')
        self.mid=self.v.save(dict(kind='memory',title='偏好示例',body='内部项目标识 Quartz-417'))
        self.did=self.v.save(dict(kind='doc',title='演示文档',body='会议 Quartz-417'))
        self.v.save(dict(kind='memory',title='私密',body='内部项目标识 Quartz-417 hidden',privacy=3))
        self.v.save(dict(kind='memory',title='隔离',body='内部项目标识 Quartz-417 hidden',project='B'))
        grant=access.issue(self.v,dict(label='unittest',scope='both',project='个人',expires='2099-12-31'))
        self.grant=grant['id']
        self.cfg=json.loads(grant['config']['standard'])['mcpServers'][grant['name']]
        self.server=Server(self.v.path,self.cfg['env']['PIR_GRANT'])

    def call(self,name,err=False,**args):
        r=self.server.tools('tools/call',dict(name=name,arguments=args))
        self.assertEqual(r['isError'],err,r)
        return json.loads(r['content'][0]['text'])

    def test_recall(self):
        q='内部项目标识'
        r=self.call('pir_recall',query=q)
        self.assertEqual([x['id'] for x in r['hits']],[self.mid])
        for n in [None,1,3,3.0,5]:
            self.assertEqual(self.call('pir_recall',query=q,limit=n),r)
    def test_empty(self):
        self.assertEqual(self.call('pir_recall',query='nohits12581',limit=None),{'hits':[]})
    def test_context(self):
        q='Quartz'
        r=self.call('pir_context',query=q,budget=None)
        self.assertEqual({h['id'] for h in r['hits']},{self.did,self.mid})
        self.assertEqual(self.call('pir_context',query=q,budget=480),r)
        self.assertEqual(self.call('pir_context',query=q),r)
    def test_search_read(self):
        hits=self.call('pir_search',query='Quartz',limit=None)['hits']
        self.assertEqual([x['id'] for x in hits],[self.did])
        r=self.call('pir_read',id=self.did,rev=1,offset=None)
        self.assertEqual(r['offset'],0)
        self.assertEqual(self.call('pir_read',id=self.did,rev=1.0),r)
    def test_ranges(self):
        for n in (True,False,0,6,'3',[],{},1.2):
            d=self.call('pir_recall',True,query='private_string',limit=n)
            self.assertEqual(d['field'],'limit')
            self.assertNotIn('private_string',str(d))
        for n in (1,99,1201):
            self.assertEqual(self.call('pir_context',True,query='Quartz',budget=n)['field'],'budget')
        self.assertEqual(self.call('pir_read',True,id=self.did,rev=1,offset=-1)['field'],'offset')
    def test_required(self):
        for args in ({},{'query':None},{'query':'  '},{'query':['Quartz']},{'query':'A'*501}):
            self.assertEqual(self.call('pir_recall',True,**args)['field'],'query')
        self.assertEqual(self.call('pir_read',True,id=self.did,rev=None)['field'],'rev')
        self.assertEqual(self.call('pir_recall',True,query='Quartz',project=None)['field'],'arguments')
    def test_schema(self):
        self.assertEqual(self.call('pir_status')['version'],INFO['version'])
        schemas={t['name']:t['inputSchema'] for t in self.server.tools('tools/list',{})['tools']}
        for name,key,default in [('pir_recall','limit',3),('pir_search','limit',3),('pir_context','budget',480),('pir_read','offset',0)]:
            self.assertNotIn(key,schemas[name]['required'])
            self.assertEqual(schemas[name]['properties'][key]['type'],['integer','null'])
            self.assertEqual(schemas[name]['properties'][key]['default'],default)
        access.revoke(self.v,self.grant)
        self.assertNotIn('hits',self.call('pir_recall',True,query='Quartz',limit=None))
    def test_stdio(self):
        calls=[('initialize',dict(protocolVersion='2025-11-25')),('notifications/initialized',{})]
        calls.extend(('tools/call',dict(name='pir_recall',arguments=dict(query='Quartz',limit=n))) for n in (None,3,10))
        msgs=[dict(jsonrpc='2.0',method=m,params=p,**({} if i==1 else {'id':i})) for i,(m,p) in enumerate(calls)]
        cmd=[self.cfg['command'],*self.cfg['args']]
        raw=subprocess.run(cmd,input=''.join(json.dumps(o)+'\n' for o in msgs).encode(),capture_output=True,
                           env=dict(os.environ,**self.cfg['env']),timeout=20,check=True)
        res=[json.loads(x)['result'] for x in raw.stdout.splitlines()]
        self.assertEqual(len(res),4)
        self.assertEqual(res[1],res[2])
        self.assertIn(self.mid,str(res[1]))
        self.assertTrue(res[3]['isError'])
        self.assertIn('limit',str(res[3]))
