"""Per-turn local routing in a single persistent Codex app-server thread."""
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import sys
import automation
import codex_auto as handoff
import codex_cli as cli
import codex_ollama as llm
from codex_local import LABELS, SENSITIVE, classify_detail
from dialog_rpc import Server, ProtocolError, clean, display
from vault import field
from dialog_input import Composer,normalize,parse_message
from dialog_attachments import Attachments

from dialog_center import Center,TIERS,check,wizard
from console_ui import Screen
LABELS=dict(LABELS,ultra='Ultra')
SAME=re.compile(r'(?i)^(?:请|好的?[，, ]*)?(?:继续(?:吧|上次的工作|刚才的任务|下去|实现|执行|开发|做下去)?|接着(?:做|来|说)?|按(?:照)?(?:你说的|刚才的方案|上面的方案|这个方案)(?:做|继续|执行|实现)?|然后呢|下一步|再试一次|为什么|展开说说|continue|go on|next|why|do it|proceed|try again)[.。!！?？ ]*$')
FOLLOW=re.compile(r'(?i)^(?:请)?(?:继续|刚才|接着|这个|这段|上面|那就|把它|按刚才|上一轮|再把|再试|go on|continue|that |it )')
HELP="""Compose a task, then type /send on its own line. Ctrl+C interrupts generation.
Use management commands with an empty draft.

  /single   Send with Enter        /multi     Compose multiple lines
  /cancel   Discard draft          /preview   Preview routing for a task
  /light    Use Light once         /standard  Use Standard once
  /deep     Use Deep once          /ultra     Use Ultra once
  /config   Configuration center   /provider  Switch provider
  /models   Refresh catalog        /save      Save provider mappings
  /map light MODEL                 Override Light for this window
  /map light auto                  Clear the Light override
  /permissions  Inspect access     /workspace Start a writable session after confirmation
  /status   Inspect session        /resume    Resume latest session here
  /threads [next|archived]          List Codex threads and their IDs
  /switch ID                        Resume a listed or known thread
  /attach PATHS | /paste            Queue files, copied files or a screenshot
  /attachments | /detach            Show or clear queued attachments
  /new      Start fresh next turn  /color     Toggle colors
  /help     Show commands          /exit      Quit
Tool approvals follow the active Codex policy.
"""

def choose_tier(store,q,last=None,manual=None,progress=display):
    if SENSITIVE.search(q) or handoff.SECRET.search(q.replace('\n',' ').replace('\t',' ')):raise ValueError('Possible credentials or control characters, Redact first.')
    if not q.strip() or q.lstrip().startswith('/'):raise ValueError('Unknown command or missing prompt, See /help.')
    if manual:
        if manual not in TIERS:raise ValueError('Invalid tier.')
        return manual,'This turn only'
    if last in TIERS and SAME.fullmatch(q):return last,'Follow-up to last turn'
    if len(q.encode('utf8'))>3000:raise ValueError('Local input limit exceeded, Shorten prompt or specify tier.')
    cfg=llm.settings(store)
    if cfg['mode']=='off' or not cfg['model']:
        if getattr(store,'standalone',False):
            tier,reason,_=classify_detail(q)
            if tier in TIERS:return tier,'Offline · '+reason
        raise ValueError('Local router off. Run Router-Model.cmd, or use /standard for this task.')
    result=llm.decide(store,q,dict(cfg,mode='model'),progress=lambda s:progress(clean(s)+'\n'))
    guess=result['guess']
    if result['source'] in ('guard','ollama') and guess in TIERS and result['tier'] in TIERS:
        return result['tier'],llm.describe(result)
    if guess=='unsure' and last in TIERS and FOLLOW.search(q):
        baseline,_,rule=classify_detail(q)
        if baseline=='deep':return 'deep','Local router unsure, Keep deep tier'
        if rule=='code' and last=='light':return 'standard','Implementation or testing required'
        return last,'Follow-up, Local router unsure, Keep last tier'
    if getattr(store,'standalone',False) and result['tier'] in TIERS:
        return result['tier'],llm.describe(result)
    raise ValueError('Not sent · '+llm.describe(result)+'. Rephrase or use /light, /standard, /deep explicitly.')

def catalog(rpc):
    rows=[]
    cursor=None
    for _ in range(6):
        r=rpc.call('model/list',dict(limit=60,includeHidden=False,**({'cursor':cursor} if cursor else {})))
        rows.extend(r['data'])
        cursor=r.get('nextCursor')
        if not cursor:break
    models=cli.normalize(rows)
    if not getattr(rpc,'cmd',None):return models
    import picker
    return picker.discover(rpc.cmd,rpc.work,models,env=getattr(rpc,"env",None))

def key_for(work):
    paths=[os.path.normcase(str(x.resolve())) for x in (work,cli.config_file())]
    return 'dialog:'+hashlib.sha256(json.dumps(paths).encode()).hexdigest()

def check_thread(t,work,expected=None):
    tid=t.get('id')
    if not isinstance(tid,str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,150}',tid) or (expected and tid!=expected):
        raise ProtocolError('Session ID mismatch, Stopped.')
    if not t.get('cwd') or Path(automation.canonical(t['cwd']))!=work:
        raise ProtocolError('Session directory mismatch, Stopped.')
    if (t.get('status') or {}).get('type')=='active':raise ProtocolError('Session busy.')
    return tid

MANUAL_IDS = ('gpt-6.2-sol',)

class Dialog:
    def __init__(self,store,work,rpc,show=display):
        self.store=store
        self.work=Path(automation.canonical(work))
        self.key=key_for(self.work)
        self.rpc=rpc
        self.show=show
        self.overrides={}
        self.attachments=Attachments(store.path.parent)
        self.thread_cursor=None
        self.thread_archived=False
        self.models=catalog(rpc)
        self.clear()
    def clear(self):
        self.tid=None
        self.last=None
        self.number=0
        self.target=None
        self.reported=None
        self.provider=None
        self.policy=None
    def saved(self):
        with self.store.connect() as db:
            row=db.execute('SELECT v FROM config WHERE k=?',(self.key,)).fetchone()
        if not row:return None
        try:
            d=json.loads(row[0])
            if not isinstance(d,dict) or not re.fullmatch(r'[A-Za-z0-9_-]{1,150}',d.get('tid','')):return None
            if d.get('last') not in (*TIERS,None) or type(d.get('n'))!=int:return None
            return d
        except (ValueError,TypeError):return None
    def save(self):
        # Never store prompt, model answer, commands or a transcript in this bookmark.
        s=json.dumps(dict(tid=self.tid,last=self.last,n=self.number,provider=self.provider))
        try:
            with self.store.connect(True) as db:
                db.execute('INSERT OR REPLACE INTO config(k,v) VALUES(?,?)',(self.key,s))
        except sqlite3.Error:self.show('Bookmark not saved, Keep your session ID. \n')
    def attach(self,r,expected=None):
        tid=check_thread(r['thread'],self.work,expected)
        if r.get('cwd') and not Path(automation.canonical(r['cwd'])).samefile(self.work):raise ProtocolError('Working directory changed.')
        self.policy=(r.get('sandbox') or {},r.get('approvalPolicy','configured'))
        self.tid=tid
        self.provider=r.get('modelProvider') or r['thread'].get('modelProvider')
        self.show('Session '+tid+' · Provider '+clean(self.provider or 'Default')+
                  ' · Sandbox '+clean((r.get('sandbox') or {}).get('type','configured'))+
                  ' · Approval '+clean(r.get('approvalPolicy','configured'))+'\n')
    def resume(self):
        if self.tid:raise ValueError('Use /new before resuming a saved session.')
        d=self.saved()
        if not d:raise ValueError('No bookmark for this directory.')
        ref=self.rpc.call('thread/read',dict(threadId=d['tid'],includeTurns=False))['thread']
        check_thread(ref,self.work,d['tid'])
        if d.get('provider') and ref.get('modelProvider')!=d['provider']:raise ProtocolError('Saved provider mismatch.')
        if hasattr(self,'center') and self.center.expected and ref.get('modelProvider')!=self.center.expected:raise ValueError('Bookmark provider mismatch')
        r=self.rpc.call('thread/resume',dict(threadId=d['tid']))
        if d.get('provider') and r.get('modelProvider')!=d['provider']:raise ProtocolError('Provider changed, Resume stopped.')
        self.attach(r,d['tid'])
        self.last=d['last']
        self.number=d['n']
        self.show('Session restored · '+str(self.number)+' completed turns. No new message. \n')
    def threads(self,mode=''):
        params=dict(limit=20)
        if mode=='next':
            if not self.thread_cursor:raise ValueError('No more conversations.')
            params['cursor']=self.thread_cursor
        else:
            if mode not in ('','archived'):raise ValueError('Usage /threads [next|archived]')
            self.thread_archived=mode=='archived'
        params['archived']=self.thread_archived
        expected=getattr(getattr(self,'center',None),'expected','')
        params['modelProviders']=[expected] if expected else []
        page=self.rpc.call('thread/list',params)
        self.thread_cursor=page.get('nextCursor')
        for thread in page['data']:
            label=thread.get('name') or thread.get('preview') or 'Untitled'
            self.show((' * ' if thread['id']==self.tid else '   ')+clean(
                f"{thread['id']} · {label[:100]} · {thread.get('cwd','')}")+'\n')
        if not page['data']:self.show('No conversations in this view.\n')
        if self.thread_cursor:self.show('Use /threads next for more conversations.\n')
    def switch(self,tid):
        if not re.fullmatch(r'[A-Za-z0-9_-]{1,150}',tid):raise ValueError('Usage /switch ID')
        if tid==self.tid:return self.status()
        if self.attachments.paths:raise ValueError('Send or clear queued attachments before switching.')
        ref=self.rpc.call('thread/read',dict(threadId=tid,includeTurns=False))['thread']
        work=Path(automation.canonical(ref.get('cwd') or ''))
        check_thread(ref,work,tid)
        expected=getattr(getattr(self,'center',None),'expected','')
        if expected and ref.get('modelProvider')!=expected:
            raise ValueError('Conversation uses another provider. Select it with /provider first.')
        r=self.rpc.call('thread/resume',dict(threadId=tid,cwd=str(work)))
        check_thread(r['thread'],work,tid)
        if r.get('cwd') and Path(automation.canonical(r['cwd']))!=work:
            raise ValueError('Session working directory changed.')
        if (r.get('modelProvider') or r['thread'].get('modelProvider'))!=ref.get('modelProvider'):
            raise ValueError('Session provider changed.')
        base_key=key_for(self.work)
        self.key=key_for(work)+self.key[len(base_key):]
        self.work=work
        self.clear()
        self.attach(r,tid)
        self.save()
        self.show('Working directory · '+clean(work)+'\n')
    def resolve(self,tier):
        if hasattr(self,'center'):return self.center.resolve(self,tier)
        if tier not in self.overrides:return handoff.choose(self.store,self.models,'deep' if tier=='ultra' else tier)
        name=self.overrides[tier]
        if name in MANUAL_IDS and not any(m['name']==name for m in self.models):
            return name,{'light':'low','standard':'medium','deep':'high'}[tier]
        if not any(m['name']==name for m in self.models):raise ValueError('Override unavailable, Use /models Refresh and rebind.')
        return cli.select(tier,self.models,self.overrides)
    def mapping(self):
        meta=getattr(self.models,'info',{})
        if meta:
            self.show(clean(f"Codex {meta['version']} · {meta['executable']}")+'\n')
            self.show(clean(f"{meta['source']} · {len(self.models)} candidates · model/list {meta['rpcCount']} items. {meta['note']}")+'\n')
        for tier in TIERS:
            try:
                name,effort=self.resolve(tier)
                desc=name+' / '+(effort or 'provider default')+(' · Session override' if tier in self.overrides else (' · Pinned' if getattr(getattr(self,'center',None),'name','default')=='default' and handoff.pinned(self.store,tier) else ' · Auto'))
            except ValueError as e:desc=str(e)
            self.show('  '+LABELS[tier]+'  '+clean(desc)+'\n')
        if len({m['name'] for m in self.models})==1:self.show('Just one model found, Only reasoning effort may change. \n')
    def status(self):
        self.show('Folder · '+clean(self.work)+'\n Session '+(self.tid or 'Not started')+' · Completed '+str(self.number)+' turns · Last tier '+LABELS.get(self.last,'None')+'\n')
        if self.target:self.show('Last request '+clean(self.target)+'\n')
        if self.reported:self.show('Codex rerouted to '+clean(self.reported)+'\n')
    def dispatch(self,line):
        line=normalize(line)
        if not line.strip():return
        if '\n' not in line and line.lstrip().startswith('/'):line=line.strip()
        if line=='/permissions':
            self.show('Current directory '+clean(self.work)+'\n')
            if not self.policy:self.show('No active thread. /workspace requests a writable session. \n')
            else:
                self.show('Sandbox and approvals '+clean(json.dumps(self.policy,ensure_ascii=False))+'\n')
                self.show('Approval requests received last turn · '+str(getattr(self.rpc,'approval_count',0))+'. \n')
            return
        if line=='/workspace':
            if self.attachments.paths:raise ValueError('Send or clear queued attachments before changing sessions.')
            self.show('Start a new session with write access in this folder. Changes inside it may proceed without confirmation. Extra permissions require approval. Folder · '+clean(self.work)+'\n')
            if input('Check the folder and type WRITE to continue. Anything else cancels. › ').strip()!='WRITE':return
            r=self.rpc.call('thread/start',dict(cwd=str(self.work),sandbox='workspace-write',approvalPolicy='on-request'))
            sandbox=r.get('sandbox') or {}
            if sandbox.get('type')!='workspaceWrite' or r.get('approvalPolicy')!='on-request':
                self.show('Requested permissions unavailable, Keeping current thread. Actual settings '+clean(str(sandbox))+' · '+clean(str(r.get('approvalPolicy')))+'\n')
                return
            if hasattr(self,'center') and self.center.expected and (r.get('modelProvider') or r['thread'].get('modelProvider'))!=self.center.expected:raise ValueError('Provider mismatch, Keeping current thread.')
            check_thread(r['thread'],self.work)
            self.clear()
            self.attach(r)
            self.dispatch('/permissions')
            return
        if line=='/new':
            if self.attachments.paths:raise ValueError('Send or clear queued attachments before changing sessions.')
            self.clear()
            self.show('Left session. New thread next turn, History retained by Codex Save. \n')
            return
        if line=='/resume':return self.resume()
        if line=='/threads' or line.startswith('/threads '):return self.threads(line[8:].strip())
        if line=='/switch' or line.startswith('/switch '):return self.switch(line[8:].strip())
        if line=='/attachments':
            return self.show('Attachments · '+(', '.join(clean(p) for p in self.attachments.paths) or 'None')+'\n')
        if line=='/detach':
            self.attachments.clear()
            return self.show('Attachments cleared.\n')
        if line=='/status':return self.status()
        if line=='/help':return self.show(HELP)
        if line=='/models':
            self.models=catalog(self.rpc)
            self.show('CLI catalog · '+', '.join(m['name'] for m in self.models)+'\n')
            extra=[n for n in MANUAL_IDS if not any(m['name']==n for m in self.models)]
            if extra:self.show('Manual candidates (outside catalog, subject to provider access) · '+', '.join(extra)+'\n')
            return self.mapping()
        if '\n' not in line and line.startswith('/map '):
            parts=line.split()
            if len(parts)!=3 or parts[1] not in TIERS:raise ValueError('Usage /map light|standard|deep MODEL, set auto clear.')
            tier,name=parts[1:]
            if name=='auto':self.overrides.pop(tier,None)
            elif cli.MODEL.fullmatch(name) and (name in MANUAL_IDS or any(m['name']==name for m in self.models)):self.overrides[tier]=name
            else:raise ValueError('Model missing, Use /models to list models.')
            return self.mapping()
        q,preview,manual=parse_message(line)
        field(q,6000)  # validate without stripping code indentation or trailing blank lines
        if Path(automation.canonical(self.work))!=self.work:raise ProtocolError('Working directory changed.')
        tier,reason=choose_tier(self.store,q,self.last,manual,self.show)
        name,effort=self.resolve(tier)
        target=name+' / '+(effort or 'provider default')
        self.show(('Preview' if preview else 'Turn '+str(self.number+1))+' · '+clean(reason)+' → '+LABELS[tier]+' · '+target+'\n')
        if preview:return
        files,images=self.attachments.prepare()
        if not self.tid:
            r=self.rpc.call('thread/start',dict(cwd=str(self.work),model=name))
            self.attach(r)
        center=getattr(self,'center',None)
        if center and center.expected and self.provider!=center.expected:
            self.clear()
            raise ValueError('Session provider mismatch, Send stopped. Check project settings.')
        self.target=target
        if '\n' in q:self.show('Multiline prompt · '+str(q.count('\n')+1)+' lines · '+str(len(q))+' chars\n')
        self.show('Waiting Codex…\n')
        import time
        started=time.monotonic()
        if files:
            q+='\n\nUser-selected local files (paths):\n'+json.dumps(files,ensure_ascii=False)
        result=self.rpc.submit(self.tid,name,effort,q,images=images) if images else self.rpc.submit(self.tid,name,effort,q)
        self.attachments.clear()
        if hasattr(self.show,'finish'):
            self.show.finish()
            self.show('· This turn %.1f s · %s · %s\n'%(time.monotonic()-started,name,effort or 'Default'))
        self.reported=result['model'] if result.get('model') and result['model']!=name else None
        if result['status']=='completed':
            self.last=tier
            self.number+=1
            self.save()
            total=result.get('tokens')
            usage=(' · Total usage '+str(total)+' tokens') if type(total)==int else ''
            self.show('✓ Turn '+str(self.number)+' complete'+usage+'\n')
        else:
            self.show('Incomplete turn · '+clean(result['status'])+' · Not retried, Last successful tier retained. \n')
        return result

def main(store):
    rpc=None
    try:
        if not sys.stdin.isatty() or not sys.stdout.isatty():raise ValueError('Interactive terminal required.')
        work=handoff.workdir(store)
        if not work:return
        cmd=cli.codex_command()
        if not cmd:raise ValueError('Check codex --version availability.')
        import subprocess
        screen=Screen()
        def connect(name):
            c=Center(store,screen)
            c.activate(name)
            server=Server(cmd,work,show=screen,env=c.env)
            try:
                obj=Dialog(store,work,server,screen)
                obj.center=c
                obj.overrides=dict(c.data.get('pins',{}))
                if name!='default':obj.key+=':'+str(c.path.stem)
                return server,obj,c
            except BaseException:
                server.close()
                raise
        rpc,d,c=connect('default')
        screen('◆ PIR   0.8.8    /config Settings    /help Help    /send Submit\n')
        screen('  '+clean(work)+'  ·  '+(c.expected or 'CLI Configuration')+'\n')
        if getattr(store,'standalone',False):screen('  Standalone mode · PIR memory disconnected\n')
        d.mapping()
        if os.getenv('PIR_CENTER')=='1':
            c.manage(d,'/config')
            choice=wizard(c,d)
            if choice:
                old=rpc
                rpc,d,c=connect(choice)
                old.close()
                c.list()
                d.mapping()
        binding=next((b for b in automation.state(store) if b['path']==str(work)),None)
        if binding and binding['valid'] and binding['enabled']:
            screen('  PIR Binding '+clean(binding['project'])+' · Maximum L'+str(binding['level'])+' · Verify hook trust in the active profile. \n')
        screen('  /send submits your task and may use credits or attach approved context. \n')
        if d.saved():screen('  /resume Resume last thread\n')
        composer=Composer()
        def prompt(label):
            line=screen.prompt(label)
            try:
                if line=='/send' and d.attachments.paths and not composer.busy:
                    if composer.single:return 'Review the attached files.'
                    composer.feed('Review the attached files.')
                    return '/send'
                if line=='/paste':
                    d.attachments.paste(d.work)
                elif line.startswith('/attach '):
                    d.attachments.add(line[8:],d.work)
                elif line.strip()=='/attach':
                    raise ValueError('Usage /attach PATHS. Drag files after the command, or use /paste.')
                elif line.strip()=='/cancel':
                    d.attachments.clear()
                    return line
                elif line.strip() in ('/attachments','/detach'):
                    d.dispatch(line.strip())
                    return None
                elif not d.attachments.try_drop(line,d.work):
                    return line
                screen('Queued '+str(len(d.attachments.paths))+' attachment(s) · /send Submit\n')
            except (OSError,ValueError) as e:
                screen('Attachment · '+clean(e)+'\n')
            return None
        while True:
            line=composer.read(ask=prompt)
            if line in ('/exit','/quit'):break
            try:
                if '\n' not in line:
                    a=line.split()
                    if line=='/config':
                        c.manage(d,line)
                        choice=wizard(c,d)
                        if not choice:continue
                        a=['/provider',choice]
                    if a and a[0]=='/provider':
                        if len(a)==1:c.list()
                        elif len(a)==5 and a[1]=='add':
                            c.add(*a[2:])
                            screen('✓ Configuration saved. Use /provider '+a[2]+' Switch\n')
                        elif len(a)==2:
                            if d.attachments.paths:raise ValueError('Send or clear queued attachments before switching provider.')
                            old=rpc
                            work=d.work
                            rpc,d,c=connect(a[1])
                            old.close()
                            screen('✓ Provider switched, Left previous session. Unsaved overrides cleared. \n')
                            c.list()
                            d.mapping()
                        else:screen('/provider add ID HTTPS Base URL ENV_VAR\n')
                        continue
                    if line=='/login':
                        check(c.name=='official','Switch first /provider official')
                        subprocess.run([*cmd,'login'],env=c.env,cwd=work)
                        screen('After login run /provider official\n')
                        continue
                    if c.manage(d,line):continue
                d.dispatch(line)
            except (ValueError,ProtocolError) as e:
                if isinstance(e,ProtocolError) and not line.startswith(('/threads','/switch','/resume')):raise
                screen('Error · '+clean(e)+'\n')
    except (KeyboardInterrupt,EOFError):print('\n Exited. If interrupted during submission, Check Codex Session.')
    except (OSError,ProtocolError,ValueError,TypeError,AttributeError,KeyError,sqlite3.Error) as e:
        msg=clean(e) if type(e) in (ProtocolError,ValueError) else type(e).__name__
        print('PIR | '+msg+' No retry or new session. If submitted, check original thread.')
        raise SystemExit(1)
    finally:
        if 'd' in locals():d.attachments.clear()
        if rpc:rpc.close()
