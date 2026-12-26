"""Small synchronous Codex app-server stdio client. One in-flight user turn."""
import json
import os
import queue
import re
import subprocess
import threading
import time
from memory_changes import WRITE_TOOLS

class ProtocolError(Exception):pass

def clean(s):
    return re.sub(r'[\x00-\x08\x0b-\x1f\x7f-\x9f\u202a-\u202e\u2066-\u2069]','',str(s))

def display(s):
    print(clean(s),end='',flush=True)

def error_text(err):
    msg=err.get('message') if isinstance(err,dict) else None
    if not isinstance(msg,str):return 'Codex No details provided.'
    msg=re.sub(r'(?i)(?:bearer\s+|sk-|ghp_|PIR_GRANT[= :]+)\S+','[redacted]',msg)
    return clean(msg)[:500]


def memory_receipt(item):
    if not str(item.get('server','')).startswith('pir_') or item.get('tool') not in WRITE_TOOLS:
        return None
    result=item.get('result') or {}
    for block in result.get('content',[]):
        if not isinstance(block,dict) or block.get('type')!='text':continue
        try:
            reply=json.loads(block.get('text',''))
        except (ValueError,TypeError):
            continue
        if isinstance(reply,dict) and reply.get('status')=='applied' and all(
                k in reply for k in ('action','project','title','id','operation_id')):
            return clean('PIR memory · {action} · {project} · {title} · {id} · operation #{operation_id}'.format_map(reply))
    return None

def response(method,p,active,changes,show=display,ask=input):
    """Never approve for the session. Reject requests we cannot display safely."""
    def allow(title,details):
        text=json.dumps(details,ensure_ascii=False,indent=2)
        if not active or not details or len(text)>30000:
            show('[PIR] Denied · '+('Different thread or turn' if not active else 'Missing or oversized permission details')+'\n')
            return False
        show('\n[PIR One-time approval] '+title+'\n'+text+'\n')
        try:
            ok=ask('Review the scope above. Type yes to approve once. Any other input denies access. > ').strip().lower()=='yes'
            show('[PIR] '+('Approval submitted' if ok else 'Did not enter yes, Denied')+'\n')
            return ok
        except (EOFError,KeyboardInterrupt):
            show('[PIR] Input interrupted, Denied. \n')
            return False
    if method=='item/commandExecution/requestApproval':
        if not (p.get('command') or p.get('networkApprovalContext')):show('[PIR] Missing command or network target, Denied. \n')
        ok=bool(p.get('command') or p.get('networkApprovalContext')) and allow('Command or network request',p)
        return dict(decision='accept' if ok else 'decline')
    if method=='item/fileChange/requestApproval':
        patch=changes.get(p.get('itemId'))
        ok=bool(patch) and allow('File change',dict(request=p,changes=patch))
        if not patch:show('\n[PIR] Missing reviewable changes, Denied. \n')
        return dict(decision='accept' if ok else 'decline')
    if method=='item/permissions/requestApproval':
        if not p.get('permissions'):show('[PIR] Permission scope empty, Denied. \n')
        ok=bool(p.get('permissions')) and allow('Extra permissions this turn · Verify paths and network scope',p)
        return dict(permissions=p['permissions'] if ok else {},scope='turn')
    if method=='mcpServer/elicitation/request':
        schema=p.get('requestedSchema') or {}
        simple=(p.get('mode')=='form' and schema.get('type')=='object'
                and not schema.get('properties') and not schema.get('required'))
        ok=simple and allow('MCP Confirm',p)
        if not ok:show('\n[PIR] MCP Interaction denied. Use native client for complex prompts or login Codex. \n')
        return {'action':'accept' if ok else 'decline','content':{} if ok else None,'_meta':None}
    if method=='item/tool/requestUserInput':
        answers={}
        if active:
            for q in p.get('questions',[]):
                if q.get('isSecret'):continue
                show('\n[Codex Question] '+clean(q.get('question',''))+'\n')
                opts=q.get('options') or []
                for i,opt in enumerate(opts,1):
                    show(str(i)+'. '+clean(opt.get('label'))+' · '+clean(opt.get('description'))+'\n')
                try:value=ask('Answer or enter number, Blank to skip > ').strip()
                except (EOFError,KeyboardInterrupt):break
                if value.isdecimal() and len(value)<5 and 1<=int(value)<=len(opts):
                    value=opts[int(value)-1]['label']
                if value:answers[q['id']]={'answers':[value]}
        return dict(answers=answers)
    if method in ('execCommandApproval','applyPatchApproval'):return dict(decision='abort')
    return None

class Server:
    def __init__(self,cmd,work,show=display,ask=input,env=None):
        self.env=env
        self.cmd,self.work=list(cmd),work
        self.show,self.ask=show,ask
        self.seq=0
        self.events=queue.Queue(512)
        self.closed=threading.Event()
        self.proc=subprocess.Popen([*cmd,'app-server'],cwd=work,shell=False,env=env,
            stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,
            start_new_session=(os.name!='nt'),
            creationflags=subprocess.CREATE_NEW_PROCESS_GROUP if os.name=='nt' else 0)
        self.reader=threading.Thread(target=self._read,daemon=True)
        self.reader.start()
        self.reset()
        try:
            self.call('initialize',dict(clientInfo=dict(name='pir_dialog',title='PIR Dialog',version='0.8.9')))
            self.send(dict(method='initialized'))
        except BaseException:
            self.close()
            raise

    def reset(self):
        self.approval_count=0
        self.thread=None
        self.turn=None
        self.changes={}
        self.seen=set()
        self.partial={}
        self.done=None
        self.buffer=[]
        self.token_total=None
        self.actual=None
        self.problem=None
        self.printing=False

    def _read(self):
        def put(x):
            while not self.closed.is_set():
                try:self.events.put(x,timeout=.25);return
                except queue.Full:pass
        try:
            while not self.closed.is_set():
                line=self.proc.stdout.readline(64*1024*1024)
                if not line or not line.endswith(b'\n'):break
                msg=json.loads(line)
                if not isinstance(msg,dict):break
                put(msg)
        except (ValueError,OSError,RecursionError):pass
        finally:put(None)

    def close(self):
        self.closed.set()
        try:self.proc.stdin.close()
        except OSError:pass
        try:self.proc.wait(timeout=3)
        except subprocess.TimeoutExpired:
            self.proc.terminate()
            try:self.proc.wait(timeout=2)
            except subprocess.TimeoutExpired:self.proc.kill();self.proc.wait()
        self.reader.join(timeout=1)
        if not self.reader.is_alive():self.proc.stdout.close()

    def send(self,d):
        try:
            self.proc.stdin.write(json.dumps(d,ensure_ascii=False).encode()+b'\n')
            self.proc.stdin.flush()
        except (ValueError,OSError) as e:raise ProtocolError('Codex Disconnected.') from e

    def receive(self,end):
        while True:
            if time.monotonic()>=end:raise ProtocolError('Waiting Codex Timeout.')
            try:msg=self.events.get(timeout=.2)
            except queue.Empty:continue
            if msg is None:raise ProtocolError('Codex Disconnected, Check CLI Version, login and project settings.')
            return msg

    def matches(self,p):
        return bool(self.thread and p.get('threadId')==self.thread and self.turn and
                    (p.get('turnId') or (p.get('turn') or {}).get('id'))==self.turn)

    def route(self,msg):
        m=msg.get('method')
        if not m:return
        p=msg.get('params') or {}
        if 'id' in msg:
            if m in ('item/permissions/requestApproval','item/fileChange/requestApproval','item/commandExecution/requestApproval'):
                if self.thread and not self.turn and p.get('threadId')==self.thread and p.get('turnId'):
                    self.buffer.append(msg)
                    self.show('[PIR] Waiting for turn ID before asking for approval. \n')
                    return
                self.approval_count+=1
                self.show('[PIR] approval requests · '+clean(m)+'\n')
            r=response(m,p,self.matches(p),self.changes,self.show,self.ask)
            if r is None:
                self.show('\n[PIR] Unsupported client request, Denied · '+clean(m)+'\n')
                self.send(dict(id=msg['id'],error=dict(code=-32601,message='Unsupported client request')))
            else:self.send(dict(id=msg['id'],result=r))
            return
        if self.thread and not self.turn and p.get('threadId')==self.thread:
            self.buffer.append(msg)
        elif self.matches(p):self.event(m,p)

    def call(self,method,params,timeout=45):
        self.seq+=1
        ident=self.seq
        self.send(dict(id=ident,method=method,params=params))
        end=time.monotonic()+timeout
        while True:
            msg=self.receive(end)
            if msg.get('id')==ident and 'method' not in msg:
                if 'error' in msg:raise ProtocolError(method+' · '+error_text(msg['error']))
                if not isinstance(msg.get('result'),dict):raise ProtocolError(method+' Invalid response.')
                return msg['result']
            self.route(msg)

    def output(self,s):
        getattr(self.show,'delta',self.show)(clean(s))
    def event(self,m,p):
        if m=='item/agentMessage/delta' and p.get('delta'):
            self.partial[p.get('itemId')]=self.partial.get(p.get('itemId'),'')+p['delta']
            self.output(p['delta'])
            self.seen.add(p.get('itemId'))
            self.printing=True
        elif m=='item/completed':
            item=p['item']
            if item['type']=='agentMessage':
                text=item.get('text','')
                emitted=self.partial.pop(item['id'],'')
                if emitted and text.startswith(emitted):self.output(text[len(emitted):])
                elif item['id'] not in self.seen:self.output(text)
                elif text and text!=emitted:self.show('\n[Final answer]\n'+clean(text))
                self.seen.add(item['id'])
                if hasattr(self.show,'finish'):self.show.finish()
                self.show('\n')
                self.printing=False
            elif item['type']=='mcpToolCall':
                receipt=memory_receipt(item)
                if receipt:self.show('\n'+receipt+'\n')
            self.changes.pop(item['id'],None)
        elif m=='item/started':
            item=p['item']
            kind=item['type']
            if kind=='fileChange':self.changes[item['id']]=item.get('changes')
            if kind in ('commandExecution','fileChange','mcpToolCall','webSearch','contextCompaction'):
                label={'commandExecution':'Command','fileChange':'File change','mcpToolCall':'MCP',
                       'webSearch':'Search','contextCompaction':'Compact context'}[kind]
                tool=clean(item.get('tool',''))[:90] if kind=='mcpToolCall' else ''
                self.show('\n· '+label+' '+tool+'\n')
        elif m=='item/fileChange/patchUpdated':self.changes[p['itemId']]=p.get('changes')
        elif m=='thread/tokenUsage/updated':
            self.token_total=((p.get('tokenUsage') or {}).get('total') or {}).get('totalTokens')
        elif m=='hook/completed':
            run=p.get('run',{})
            if run.get('status') in ('blocked','stopped','failed'):
                self.show('\n[Hook] '+clean(run.get('eventName'))+' · '+clean(run['status'])+'\n')
        elif m=='model/rerouted':
            self.actual=clean(p.get('toModel',''))
            self.show('\n[Codex Rerouted] '+self.actual+'\n')
        elif m=='error':
            self.problem=error_text(p.get('error'))
            if p.get('willRetry'):self.show('\n[Codex Retrying] '+self.problem+'\n')
        elif m=='turn/completed':
            self.done=p['turn']

    def submit(self,thread,model,effort,text,images=()):
        self.reset()
        self.thread=thread
        self.actual=model
        params=dict(threadId=thread,model=model,input=[dict(type='text',text=text,text_elements=[])])
        params['input'].extend(dict(type='localImage',path=path) for path in images)
        if effort:params['effort']=effort
        start=self.call('turn/start',params,90)['turn']
        self.turn=start.get('id')
        if not self.turn:raise ProtocolError('Missing turn ID.')
        for msg in self.buffer:self.route(msg)
        self.buffer.clear()
        if start.get('status') in ('completed','failed','interrupted') and not self.done:self.done=start
        wait=time.monotonic()+25
        deadline=float('inf')
        interrupted=False
        while not self.done:
            try:
                now=time.monotonic()
                if now>=deadline:raise ProtocolError('Turn status unknown.')
                if now>=wait and not self.printing:
                    self.show('\n· Waiting for Codex, Ctrl+C to interrupt\n')
                    wait=now+45
                try:msg=self.events.get(timeout=.25)
                except queue.Empty:continue
                if msg is None:raise ProtocolError('Connection lost.')
                self.route(msg)
            except KeyboardInterrupt:
                if interrupted:raise
                interrupted=True
                self.show('\n Interrupt requested…\n')
                self.call('turn/interrupt',dict(threadId=thread,turnId=self.turn),15)
                deadline=time.monotonic()+20
        if self.printing:self.show('\n')
        for it in self.done.get('items',[]):
            if it.get('type')=='agentMessage' and it.get('id') not in self.seen:
                self.show(clean(it.get('text',''))+'\n')
        status=self.done['status']
        if status=='failed':self.show('Turn failed · '+(error_text(self.done['error']) if self.done.get('error') else self.problem or 'Unknown error')+'\n')
        self.thread=self.turn=None
        return dict(status=status,model=self.actual,tokens=self.token_total)
