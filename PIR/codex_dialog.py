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

from dialog_center import Center,TIERS,check,wizard
from console_ui import Screen
LABELS=dict(LABELS,ultra='极深')
SAME=re.compile(r'(?i)^(?:请|好的?[，, ]*)?(?:继续(?:吧|上次的工作|刚才的任务|下去|实现|执行|开发|做下去)?|接着(?:做|来|说)?|按(?:照)?(?:你说的|刚才的方案|上面的方案|这个方案)(?:做|继续|执行|实现)?|然后呢|下一步|再试一次|为什么|展开说说|continue|go on|next|why|do it|proceed|try again)[.。!！?？ ]*$')
FOLLOW=re.compile(r'(?i)^(?:请)?(?:继续|刚才|接着|这个|这段|上面|那就|把它|按刚才|上一轮|再把|再试|go on|continue|that |it )')
HELP="""/permissions 查看权限    /workspace 新建当前目录可写会话（先确认）\n/config 配置中心    /provider 切换服务    /ultra 极深    /color 颜色开关
默认多行 · 直接粘贴或输入，回车换行。另起一行输入 /send 并回车，整段只提交一次。
/cancel 丢弃草稿     /single 切为回车即发     /multi 恢复多行
空草稿可直接运行下列管理命令。任务和预览都要用 /send 结束。
/preview 任务    只看分配             /models    刷新四档映射
/light 任务      单次轻量             /standard 任务    单次常规
/deep 任务       单次深入             /status    当前会话与最近选档
/map light 模型名  当前窗口指定模型     /map light auto  清除临时指定
/new             下轮开新会话         /resume    恢复本目录最近对话
/exit            退出                 /help      查看说明
生成中按 Ctrl+C 请求中断。命令或工具审批按当前 Codex 策略执行。
"""

def choose_tier(store,q,last=None,manual=None,progress=display):
    if SENSITIVE.search(q) or handoff.SECRET.search(q.replace('\n',' ').replace('\t',' ')):raise ValueError('疑似含凭据或控制字符，请先脱敏。')
    if not q.strip() or q.lstrip().startswith('/'):raise ValueError('命令未知或缺少正文，请查看 /help。')
    if manual:
        if manual not in TIERS:raise ValueError('档位无效。')
        return manual,'只对本轮指定'
    if last in TIERS and SAME.fullmatch(q):return last,'接续上个成功轮次'
    if len(q.encode('utf8'))>3000:raise ValueError('超过本机分类上限，请缩短或显式指定档位。')
    cfg=llm.settings(store)
    if cfg['mode']=='off' or not cfg['model']:
        raise ValueError('未启用本机路由。请运行 Router-Model.cmd，或用 /standard 等指定本轮档位。')
    result=llm.decide(store,q,dict(cfg,mode='model'),progress=lambda s:progress(clean(s)+'\n'))
    guess=result['guess']
    if result['source'] in ('guard','ollama') and guess in TIERS and result['tier'] in TIERS:
        return result['tier'],llm.describe(result)
    if guess=='unsure' and last in TIERS and FOLLOW.search(q):
        baseline,_,rule=classify_detail(q)
        if baseline=='deep':return 'deep','本机不确定，保留深入任务保护'
        if rule=='code' and last=='light':return 'standard','接续任务需要实现或测试'
        return last,'关联追问，本机不确定，沿用上一档'
    raise ValueError('本轮未发送 · '+llm.describe(result)+'。请改写或用 /light、/standard、/deep 明确指定。')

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
        raise ProtocolError('会话编号不匹配，已停止。')
    if not t.get('cwd') or not Path(automation.canonical(t['cwd'])).samefile(work):
        raise ProtocolError('会话目录不匹配，已停止。')
    if (t.get('status') or {}).get('type')=='active':raise ProtocolError('此会话仍在执行。')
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
        except sqlite3.Error:self.show('本地会话书签未保存，请记下会话编号。\n')
    def attach(self,r,expected=None):
        tid=check_thread(r['thread'],self.work,expected)
        if r.get('cwd') and not Path(automation.canonical(r['cwd'])).samefile(self.work):raise ProtocolError('工作目录已变化。')
        self.policy=(r.get('sandbox') or {},r.get('approvalPolicy','按配置'))
        self.tid=tid
        self.provider=r.get('modelProvider') or r['thread'].get('modelProvider')
        self.show('会话 '+tid+' · 提供商 '+clean(self.provider or '默认')+
                  ' · 沙箱 '+clean((r.get('sandbox') or {}).get('type','按配置'))+
                  ' · 审批 '+clean(r.get('approvalPolicy','按配置'))+'\n')
    def resume(self):
        if self.tid:raise ValueError('请先 /new 离开当前对话，再恢复最近的书签。')
        d=self.saved()
        if not d:raise ValueError('本目录没有已保存的动态会话。')
        ref=self.rpc.call('thread/read',dict(threadId=d['tid'],includeTurns=False))['thread']
        check_thread(ref,self.work,d['tid'])
        if d.get('provider') and ref.get('modelProvider')!=d['provider']:raise ProtocolError('记录的模型提供商不匹配。')
        if hasattr(self,'center') and self.center.expected and ref.get('modelProvider')!=self.center.expected:raise ValueError('书签提供商不一致')
        r=self.rpc.call('thread/resume',dict(threadId=d['tid']))
        if d.get('provider') and r.get('modelProvider')!=d['provider']:raise ProtocolError('当前提供商发生变化，恢复已停止。')
        self.attach(r,d['tid'])
        self.last=d['last']
        self.number=d['n']
        self.show('已恢复原会话 · '+str(self.number)+' 个已完成轮次。未提交新消息。\n')
    def resolve(self,tier):
        if hasattr(self,'center'):return self.center.resolve(self,tier)
        if tier not in self.overrides:return handoff.choose(self.store,self.models,'deep' if tier=='ultra' else tier)
        name=self.overrides[tier]
        if name in MANUAL_IDS and not any(m['name']==name for m in self.models):
            return name,{'light':'low','standard':'medium','deep':'high'}[tier]
        if not any(m['name']==name for m in self.models):raise ValueError('临时指定的模型已不可见，请用 /models 刷新后重新绑定。')
        return cli.select(tier,self.models,self.overrides)
    def mapping(self):
        meta=getattr(self.models,'info',{})
        if meta:
            self.show(clean(f"Codex {meta['version']} · {meta['executable']}")+'\n')
            self.show(clean(f"{meta['source']} · {len(self.models)} 个候选 · model/list {meta['rpcCount']} 个。{meta['note']}")+'\n')
        for tier in TIERS:
            try:
                name,effort=self.resolve(tier)
                desc=name+' / '+(effort or '按服务端配置')+(' · 窗口指定' if tier in self.overrides else (' · 已绑定' if getattr(getattr(self,'center',None),'name','default')=='default' and handoff.pinned(self.store,tier) else ' · 自动'))
            except ValueError as e:desc=str(e)
            self.show('  '+LABELS[tier]+'  '+clean(desc)+'\n')
        if len({m['name'] for m in self.models})==1:self.show('当前仅发现一个模型，档位变化可能只影响推理强度。\n')
    def status(self):
        self.show('目录 '+clean(self.work)+'\n会话 '+(self.tid or '尚未开始')+' · 已完成 '+str(self.number)+' 轮 · 最近成功档位 '+LABELS.get(self.last,'无')+'\n')
        if self.target:self.show('上轮请求 '+clean(self.target)+'\n')
        if self.reported:self.show('Codex 改派到 '+clean(self.reported)+'\n')
    def dispatch(self,line):
        line=normalize(line)
        if not line.strip():return
        if '\n' not in line and line.lstrip().startswith('/'):line=line.strip()
        if line=='/permissions':
            self.show('当前目录 '+clean(self.work)+'\n')
            if not self.policy:self.show('尚无活动会话。/workspace 可申请当前目录可写的新会话。\n')
            else:
                self.show('实际沙箱与审批 '+clean(json.dumps(self.policy,ensure_ascii=False))+'\n')
                self.show('最近一轮 PIR 收到审批 '+str(getattr(self.rpc,'approval_count',0))+' 次。0 表示没有收到对应请求。\n')
            return
        if line=='/workspace':
            self.show('将离开当前对话，新建工作区可写会话。项目内写入可能无需逐次询问，额外权限按需审批。目录 '+clean(self.work)+'\n')
            if input('确认目标目录后输入 WRITE，其他输入取消 › ').strip()!='WRITE':return
            r=self.rpc.call('thread/start',dict(cwd=str(self.work),sandbox='workspace-write',approvalPolicy='on-request'))
            sandbox=r.get('sandbox') or {}
            if sandbox.get('type')!='workspaceWrite' or r.get('approvalPolicy')!='on-request':
                self.show('请求未获预期权限，保留原会话。实际设置 '+clean(str(sandbox))+' · '+clean(str(r.get('approvalPolicy')))+'\n')
                return
            if hasattr(self,'center') and self.center.expected and (r.get('modelProvider') or r['thread'].get('modelProvider'))!=self.center.expected:raise ValueError('提供商不匹配，保留原会话。')
            check_thread(r['thread'],self.work)
            self.clear()
            self.attach(r)
            self.dispatch('/permissions')
            return
        if line=='/new':
            self.clear()
            self.show('已离开原会话。下条任务新建会话，旧记录仍由 Codex 保存。\n')
            return
        if line=='/resume':return self.resume()
        if line=='/status':return self.status()
        if line=='/help':return self.show(HELP)
        if line=='/models':
            self.models=catalog(self.rpc)
            self.show('CLI 目录 · '+', '.join(m['name'] for m in self.models)+'\n')
            extra=[n for n in MANUAL_IDS if not any(m['name']==n for m in self.models)]
            if extra:self.show('手动候选（目录外，权限取决于提供商） · '+', '.join(extra)+'\n')
            return self.mapping()
        if '\n' not in line and line.startswith('/map '):
            parts=line.split()
            if len(parts)!=3 or parts[1] not in TIERS:raise ValueError('用法 /map light|standard|deep 模型名，指定 auto 清除。')
            tier,name=parts[1:]
            if name=='auto':self.overrides.pop(tier,None)
            elif cli.MODEL.fullmatch(name) and (name in MANUAL_IDS or any(m['name']==name for m in self.models)):self.overrides[tier]=name
            else:raise ValueError('未找到该模型，请先用 /models 查看列表。')
            return self.mapping()
        q,preview,manual=parse_message(line)
        field(q,6000)  # validate without stripping code indentation or trailing blank lines
        if Path(automation.canonical(self.work))!=self.work:raise ProtocolError('工作目录发生变化。')
        tier,reason=choose_tier(self.store,q,self.last,manual,self.show)
        name,effort=self.resolve(tier)
        target=name+' / '+(effort or '按服务端配置')
        self.show(('预览' if preview else '第 '+str(self.number+1)+' 轮')+' · '+clean(reason)+' → '+LABELS[tier]+' · '+target+'\n')
        if preview:return
        if not self.tid:
            r=self.rpc.call('thread/start',dict(cwd=str(self.work),model=name))
            self.attach(r)
        center=getattr(self,'center',None)
        if center and center.expected and self.provider!=center.expected:
            self.clear()
            raise ValueError('会话提供商与设置不一致，已停止发送。请检查项目级配置。')
        self.target=target
        if '\n' in q:self.show('整段提交 · '+str(q.count('\n')+1)+' 行 · '+str(len(q))+' 字\n')
        self.show('等待 Codex…\n')
        import time
        started=time.monotonic()
        result=self.rpc.submit(self.tid,name,effort,q)
        if hasattr(self.show,'finish'):
            self.show.finish()
            self.show('· 本轮 %.1f 秒 · %s · %s\n'%(time.monotonic()-started,name,effort or '默认'))
        self.reported=result['model'] if result.get('model') and result['model']!=name else None
        if result['status']=='completed':
            self.last=tier
            self.number+=1
            self.save()
            total=result.get('tokens')
            usage=(' · 会话累计 '+str(total)+' tokens') if type(total)==int else ''
            self.show('✓ 已完成 '+str(self.number)+' 轮'+usage+'\n')
        else:
            self.show('本轮未完成 · '+clean(result['status'])+' · 未重发，保留上次成功档位。\n')
        return result

def main(store):
    rpc=None
    try:
        if not sys.stdin.isatty() or not sys.stdout.isatty():raise ValueError('请在交互式终端运行。')
        work=handoff.workdir(store)
        if not work:return
        cmd=cli.codex_command()
        if not cmd:raise ValueError('请检查 codex --version 是否可用。')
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
        screen('◆ PIR   0.8.7    /config 配置中心    /help 帮助    /send 提交\n')
        screen('  '+clean(work)+'  ·  '+(c.expected or 'CLI 配置')+'\n')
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
            screen('  PIR 绑定 '+clean(binding['project'])+' · 最高 L'+str(binding['level'])+' · 钩子是否受信任需在对应配置中核对。\n')
        screen('  /send 会提交任务，可能消耗额度并附加已授权资料。\n')
        if d.saved():screen('  /resume 恢复当前目录上次会话\n')
        composer=Composer()
        while True:
            line=composer.read(ask=screen.prompt)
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
                            screen('✓ 配置已写入。用 /provider '+a[2]+' 切换\n')
                        elif len(a)==2:
                            old=rpc
                            rpc,d,c=connect(a[1])
                            old.close()
                            screen('✓ 切换成功，已离开旧会话。未保存的临时分档已清除。\n')
                            c.list()
                            d.mapping()
                        else:screen('/provider add 代号 HTTPS基址 环境变量名\n')
                        continue
                    if line=='/login':
                        check(c.name=='official','请先切换 /provider official')
                        subprocess.run([*cmd,'login'],env=c.env,cwd=work)
                        screen('登录后请重新执行 /provider official\n')
                        continue
                    if c.manage(d,line):continue
                d.dispatch(line)
            except ValueError as e:
                screen('错误 · '+clean(e)+'\n')
    except (KeyboardInterrupt,EOFError):print('\n已退出。若中断发生在提交阶段，请先核对 Codex 会话。')
    except (OSError,ProtocolError,ValueError,TypeError,AttributeError,KeyError,sqlite3.Error) as e:
        msg=clean(e) if type(e) in (ProtocolError,ValueError) else type(e).__name__
        print('PIR | '+msg+' 未自动重发或另建对话。若已提交，请先核对原会话。')
        raise SystemExit(1)
    finally:
        if rpc:rpc.close()
