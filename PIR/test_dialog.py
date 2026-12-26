"""Offline dialog, privacy, approval and protocol tests using only temporary data."""
from pathlib import Path
from unittest.mock import patch,Mock
import os,json,tempfile,unittest,queue
import automation
import codex_dialog as dlg
import dialog_rpc as rpc
from test_router_model import Sim
from vault import Vault
from dialog_input import Composer,normalize

class Fake:
    def __init__(self,work):
        self.work=work
        self.calls=[]
        self.sent=[]
        self.status='completed'
        self.threads=0
        self.all={}
    def call(self,name,args):
        self.calls.append((name,args))
        if name=='model/list':
            return dict(data=[dict(model='test-'+k,supportedReasoningEfforts=[dict(reasoningEffort=e) for e in ('low','medium','high')]) for k in ('sol','astra')])
        if name=='thread/list':
            return dict(data=list(self.all.values()),nextCursor=None)
        if name=='thread/start':
            self.threads+=1
            tid='demo-'+str(self.threads)
            self.all[tid]=dict(id=tid,cwd=str(self.work),modelProvider='fixture')
        else:tid=args['threadId']
        return dict(thread=self.all[tid],modelProvider='fixture')
    def submit(self,*args,**kwargs):
        self.sent.append(args)
        self.images=kwargs.get('images',[])
        return dict(status=self.status,model=args[1],tokens=200)

class Tests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base=Path(tmp.name).resolve()
        self.work=self.base/'用户 空格'
        self.work.mkdir()
        self.other=self.base/'用户2'
        self.other.mkdir()
        self.store=Vault(self.base/'PIR'/'data'/'pir.sqlite3')
        self.fake=Fake(self.work)
        self.ollama=Sim()
        for p in (patch.object(automation,'ROOT',self.base/'PIR'),patch.dict(os.environ,CODEX_HOME=str(self.base/'home')),patch('router.request',self.ollama)):
            p.start()
            self.addCleanup(p.stop)
        dlg.llm.configure(self.store,'hybrid','gen')
        self.ollama.calls.clear()
        self.out=[]
        self.d=self.make()
    def make(self):return dlg.Dialog(self.store,self.work,self.fake,self.out.append)
    def test_switch_by_id_and_send_attachments(self):
        self.d.dispatch('/standard First conversation')
        self.fake.all['other-thread']=dict(id='other-thread',cwd=str(self.other),modelProvider='fixture')
        self.d.dispatch('/threads')
        self.assertIn('other-thread',''.join(self.out))
        self.d.dispatch('/switch other-thread')
        self.assertEqual(self.d.work,self.other)
        for name in ('my file.txt','photo.png'):
            (self.other/name).touch()
        self.d.attachments.add('"my file.txt" photo.png',self.d.work)
        self.d.dispatch('/standard Review my attachments')
        self.assertEqual(self.fake.sent[-1][0],'other-thread')
        self.assertIn('my file.txt',self.fake.sent[-1][-1])
        self.assertEqual(self.fake.images,[str(self.other/'photo.png')])
        self.assertFalse(self.d.attachments.paths)
    def test_paste_one_turn(self):
        c=Composer(self.out.append)
        lines=['/light 我们正在开发的项目代号是 Atlas-419，','数据库使用 SQLite，最大重试次数为 3。','请只回复收到。']
        for line in lines:self.assertIsNone(c.feed(line))
        self.assertFalse(self.fake.sent)
        self.d.dispatch(c.feed('/send'))
        self.assertEqual(self.fake.sent,[('demo-1','test-sol','low','\n'.join(lines)[7:])])
        self.assertIsNone(c.feed('/send'))
        self.assertFalse(self.ollama.calls)
    def test_auto_multiline(self):
        msg='请完善函数\n\n    def title():\n\treturn "中文"\n'
        self.d.dispatch(msg.replace('\n','\r\n'))
        self.assertEqual(len(self.fake.sent),1)
        self.assertEqual(self.fake.sent[0][-1],msg)
        calls=[x[1]['messages'][-1]['content'] for x in self.ollama.calls if x[0]=='chat']
        self.assertEqual(calls,[msg.strip()])
    def test_manual_body(self):
        for tier in ('deep','light','standard'):
            self.d.dispatch('/'+tier+'\r\n    def example():\r\n        pass')
            self.assertEqual(self.fake.sent[-1][-1],'    def example():\n        pass')
            self.assertEqual(self.d.last,tier)
    def test_preview_block(self):
        self.d.dispatch('/preview 给表单加字段\n单元测试也需要。')
        self.assertEqual(self.fake.threads,0)
        self.assertFalse(self.fake.sent)
        self.assertEqual(len([x for x in self.ollama.calls if x[0]=='chat']),1)
    def test_secret_late(self):
        for head in ['/deep ','','/preview ']:
            for tail in ['password=hidden','API_KEY:\nabc','\x1b[0m','\x00','\u202e']:
                self.assertRaises(ValueError,self.d.dispatch,head+'第一行\n\n'+tail)
        self.assertFalse(self.fake.sent)
        self.assertFalse(self.ollama.calls)
    def test_boundaries(self):
        c=Composer(self.out.append)
        entries=iter(['/light 开始','','  示例','/exit','/new','/status','/resume','/single','//send','//cancel','/send','/status'])
        ask=lambda _:next(entries)
        self.d.dispatch(c.read(ask))
        self.assertEqual(self.fake.sent[-1][-1],'开始\n\n  示例\n/exit\n/new\n/status\n/resume\n/single\n/send\n/cancel')
        self.assertEqual(c.read(ask),'/status')
        self.assertFalse(c.single)
    def test_cancel(self):
        c=Composer(self.out.append)
        for part in ('未完成的消息','第二行','/cancel','/send','   ','/send'):self.assertIsNone(c.feed(part))
        c.feed('/standard 另一个请求')
        self.d.dispatch(c.feed('/send'))
        self.assertEqual(len(self.fake.sent),1)
        self.assertEqual(self.fake.sent[0][-1],'另一个请求')
    def test_eof(self):
        c=Composer(self.out.append)
        with patch('builtins.input',side_effect=['不应提交',EOFError()]) as ask:
            self.assertRaises(EOFError,c.read,ask)
        self.assertFalse(c.busy)
        with patch('builtins.input',side_effect=['取消它',KeyboardInterrupt(),'/status']) as ask:
            self.assertEqual(c.read(ask),'/status')
        self.assertFalse(self.fake.sent)
    def test_long_paste(self):
        c=Composer(self.out.append)
        for part in ['部分内容','甲'*6200,'/new','/light 不能发送','/send']:
            self.assertIsNone(c.feed(part))
        self.assertFalse(c.busy)
        self.assertRaises(ValueError,self.d.dispatch,'/deep '+'a'*6001)
        self.assertFalse(self.fake.sent)
    def test_modes(self):
        c=Composer(self.out.append)
        self.assertIsNone(c.feed('/single'))
        self.assertEqual(c.feed('hello'),'hello')
        self.assertIsNone(c.feed('/multi'))
        self.assertIsNone(c.feed('hello'))
        self.assertEqual(c.feed('/send'),'hello')
        self.assertEqual(normalize('a\rb\r\nc\n'),'a\nb\nc\n')
    def test_switch(self):
        for tier in ('light','deep','standard'):
            self.ollama.tier=tier
            self.d.dispatch('任务 '+tier)
        self.assertEqual(self.fake.threads,1)
        self.assertEqual(self.fake.sent,[('demo-1','test-sol','low','任务 light'),('demo-1','test-astra','high','任务 deep'),('demo-1','test-sol','medium','任务 standard')])
        msgs=[x[1]['messages'][-1]['content'] for x in self.ollama.calls if x[0]=='chat']
        self.assertEqual(msgs,['任务 light','任务 deep','任务 standard'])
    def test_mapping(self):
        self.d.dispatch('/map light test-astra')
        self.d.dispatch('/light 本轮文本')
        self.assertEqual(self.fake.sent[-1][1:3],('test-astra','low'))
        self.assertEqual(self.make().resolve('light'),('test-sol','low'))
        self.d.dispatch('/map light auto')
        self.d.dispatch('/light 下轮文本')
        self.assertEqual(self.fake.sent[-1][1:3],('test-sol','low'))
        self.assertEqual(self.fake.threads,1)
    def test_mapping_invalid(self):
        self.assertRaises(ValueError,self.d.dispatch,'/map light invented')
        self.assertRaises(ValueError,self.d.dispatch,'/map other test-sol')
        self.assertFalse(self.fake.sent)
    def test_follow(self):
        self.d.dispatch('/deep 解决并发问题')
        self.d.dispatch('继续')
        self.assertEqual(self.fake.sent[-1][1:3],('test-astra','high'))
        self.assertFalse(self.ollama.calls)
        self.ollama.tier='light'
        self.d.dispatch('翻译一行注释')
        self.assertEqual(self.d.last,'light')
    def test_unsure(self):
        self.ollama.tier='unsure'
        self.assertRaises(ValueError,self.d.dispatch,'任务不明确')
        self.assertFalse(self.fake.sent)
        self.d.dispatch('/light 调整字体')
        self.d.dispatch('再把这个接口实现完整')
        self.assertEqual(self.d.last,'standard')
    def test_resume(self):
        self.d.dispatch('/deep 只属于本轮的私有内容')
        self.assertNotIn('私有内容',str(self.d.saved()))
        d2=self.make()
        d2.dispatch('/resume')
        self.assertEqual(len(self.fake.sent),1)
        d2.dispatch('下一步')
        self.assertEqual(d2.tid,self.d.tid)
        self.assertEqual(d2.number,2)
        self.assertEqual(self.fake.threads,1)
        self.assertRaises(ValueError,d2.dispatch,'/resume')
    def test_cross_project(self):
        self.d.dispatch('工作记录')
        other=dlg.Dialog(self.store,self.other,self.fake,self.out.append)
        self.assertRaises(ValueError,other.dispatch,'/resume')
        self.fake.all[self.d.tid]['cwd']=str(self.other)
        self.assertRaises(rpc.ProtocolError,self.make().dispatch,'/resume')
        self.assertFalse(any(name=='thread/resume' for name,_ in self.fake.calls))
    def test_active_thread(self):
        self.d.dispatch('/standard 开始')
        self.fake.all[self.d.tid]['status']=dict(type='active')
        self.assertRaises(rpc.ProtocolError,self.make().dispatch,'/resume')
    def test_changed_provider(self):
        self.d.dispatch('/standard 开始')
        self.fake.all[self.d.tid]['modelProvider']='changed'
        self.assertRaises(rpc.ProtocolError,self.make().dispatch,'/resume')
    def test_new(self):
        self.d.dispatch('第一条')
        self.d.dispatch('/new')
        self.assertIsNone(self.d.last)
        self.d.dispatch('第二条')
        self.assertEqual(self.fake.threads,2)
        self.assertEqual(self.d.number,1)
    def test_preview(self):
        self.d.dispatch('/preview 给我一个按钮')
        self.d.dispatch('/models')
        self.d.dispatch('/status')
        self.assertFalse(self.d.saved())
        self.assertEqual(self.fake.threads,0)
        self.assertFalse(self.fake.sent)
    def test_private(self):
        for q in ['/local 记忆','/light /recall hello','password=xxx','/deep api_key=test','/unknown hello','/standard','key\x07control','甲'*1001]:
            self.assertRaises(ValueError,self.d.dispatch,q)
        self.assertFalse(self.fake.sent)
        self.assertFalse(self.ollama.calls)
    def test_ollama_down(self):
        dlg.llm.configure(self.store,'off','')
        self.assertRaises(ValueError,self.d.dispatch,'实现表格')
        self.d.dispatch('/standard 实现表格')
        self.assertEqual(len(self.fake.sent),1)
    def test_failure_no_replay(self):
        self.d.dispatch('/deep 布局设计')
        self.fake.status='failed'
        self.d.dispatch('/light 第二条')
        self.assertEqual(self.d.saved()['last'],'deep')
        self.assertEqual(self.d.number,1)
        self.assertEqual(len(self.fake.sent),2)
        self.fake.status='interrupted'
        self.d.dispatch('/standard 第三条')
        self.assertEqual(len(self.fake.sent),3)
        self.assertEqual(self.d.last,'deep')
    def test_pin_missing(self):
        (self.store.path.parent/'codex-tiers.json').write_text('{"light":"unknown"}',encoding='utf8')
        self.assertRaises(ValueError,self.d.dispatch,'/light 整理项目')
        self.assertFalse(self.fake.sent)

class Protocol(unittest.TestCase):
    def setUp(self):
        self.out=[]
        self.s=rpc.Server.__new__(rpc.Server)
        self.s.reset()
        self.s.events=queue.Queue()
        self.s.seq=0
        self.s.show=self.out.append
        self.s.ask=Mock(return_value='no')
        self.s.send=Mock()
    def put(self,m,**kwargs):
        self.s.events.put(dict(method=m,params=dict(threadId='a',turnId='one',**kwargs)))
    def start(self):
        self.s.events.put(dict(id=1,result=dict(turn=dict(id='one',status='inProgress'))))
    def end(self):
        self.put('turn/completed',turn=dict(status='completed',id='one'))
    def run_turn(self):return self.s.submit('a','unit-sol','medium','中文问题')
    def test_events(self):
        self.put('item/agentMessage/delta',itemId='a1',delta='测试')
        self.start()
        self.s.events.put(dict(method='item/agentMessage/delta',params=dict(threadId='b',turnId='one',delta='跨项目')))
        self.s.events.put(dict(method='item/agentMessage/delta',params=dict(threadId='a',turnId='other',delta='过期')))
        self.put('item/completed',item=dict(type='agentMessage',id='a1',text='测试通过'))
        self.put('thread/tokenUsage/updated',tokenUsage=dict(total=dict(totalTokens=100)))
        self.end()
        result=self.run_turn()
        self.assertEqual(result['tokens'],100)
        self.assertEqual(''.join(self.out),'测试通过\n')
        obj=self.s.send.call_args.args[0]
        self.assertEqual(obj['method'],'turn/start')
        self.assertEqual(set(obj['params']),{'model','effort','threadId','input'})
        self.assertEqual(obj['params']['input'][0]['text'],'中文问题')
    def test_interrupt(self):
        self.start()
        seq=[KeyboardInterrupt(),dict(id=2,result={}),dict(method='turn/completed',params=dict(threadId='a',turn=dict(id='one',status='interrupted')))]
        with patch.object(self.s.events,'get',side_effect=[dict(id=1,result=dict(turn=dict(id='one'))),*seq]):
            self.assertEqual(self.run_turn()['status'],'interrupted')
        self.assertEqual(self.s.send.call_args.args[0]['method'],'turn/interrupt')
    def test_disconnect(self):
        self.start()
        self.s.events.put(None)
        self.assertRaises(rpc.ProtocolError,self.run_turn)
        self.s.send.assert_called_once()
    def test_permission(self):
        p=dict(command='echo safe',threadId='a',turnId='one')
        for match,answer,expected in [(False,'yes','decline'),(True,'','decline'),(True,'yes','accept')]:
            r=rpc.response('item/commandExecution/requestApproval',p,match,{},self.out.append,lambda _:answer)
            self.assertEqual(r['decision'],expected)
        self.assertEqual(rpc.response('item/fileChange/requestApproval',p,True,{},self.out.append,lambda _:'yes')['decision'],'decline')
        self.assertIsNone(rpc.response('new/unsupported',{},True,{}))
    def test_extra_grant(self):
        request=dict(permissions=dict(network=dict(enabled=True)))
        for val in ('','yes'):
            res=rpc.response('item/permissions/requestApproval',request,True,{},self.out.append,lambda _:val)
            self.assertEqual(res['scope'],'turn')
            self.assertEqual(bool(res['permissions']),bool(val))
    def test_rejection(self):
        self.s.events.put(dict(id=1,error=dict(message='invalid model sk-example-secret')))
        with self.assertRaises(rpc.ProtocolError) as e:self.run_turn()
        self.assertNotIn('example-secret',str(e.exception))
        self.s.send.assert_called_once()
    def test_reroute(self):
        self.start()
        self.put('model/rerouted',toModel='provider-model')
        self.end()
        self.assertEqual(self.run_turn()['model'],'provider-model')
        self.assertIn('Rerouted',''.join(self.out))
