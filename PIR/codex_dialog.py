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

TIERS=handoff.TIERS
SAME=re.compile(r'(?i)^(?:请|好的?[，, ]*)?(?:继续(?:吧|上次的工作|刚才的任务|下去|实现|执行|开发|做下去)?|接着(?:做|来|说)?|按(?:照)?(?:你说的|刚才的方案|上面的方案|这个方案)(?:做|继续|执行|实现)?|然后呢|下一步|再试一次|为什么|展开说说|continue|go on|next|why|do it|proceed|try again)[.。!！?？ ]*$')
FOLLOW=re.compile(r'(?i)^(?:请)?(?:继续|刚才|接着|这个|这段|上面|那就|把它|按刚才|上一轮|再把|再试|go on|continue|that |it )')
HELP="""默认多行 · 直接粘贴或输入，回车换行。另起一行输入 /send 并回车，整段只提交一次。
/cancel 丢弃草稿     /single 切为回车即发     /multi 恢复多行
空草稿可直接运行下列管理命令。任务和预览都要用 /send 结束。
/preview 任务    只看分配             /models    刷新三档映射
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
    return cli.normalize(rows)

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
        self.tid=tid
        self.provider=r.get('modelProvider')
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
        r=self.rpc.call('thread/resume',dict(threadId=d['tid']))
        if d.get('provider') and r.get('modelProvider')!=d['provider']:raise ProtocolError('当前提供商发生变化，恢复已停止。')
        self.attach(r,d['tid'])
        self.last=d['last']
        self.number=d['n']
        self.show('已恢复原会话 · '+str(self.number)+' 个已完成轮次。未提交新消息。\n')
    def resolve(self,tier):
        if tier not in self.overrides:return handoff.choose(self.store,self.models,tier)
        name=self.overrides[tier]
        if not any(m['name']==name for m in self.models):raise ValueError('临时指定的模型已不可见，请用 /models 刷新后重新绑定。')
        return cli.select(tier,self.models,self.overrides)
    def mapping(self):
        for tier in TIERS:
            try:
                name,effort=self.resolve(tier)
                desc=name+' / '+(effort or '按服务端配置')+(' · 窗口指定' if tier in self.overrides else '')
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
        if line=='/new':
            self.clear()
            self.show('已离开原会话。下条任务新建会话，旧记录仍由 Codex 保存。\n')
            return
        if line=='/resume':return self.resume()
        if line=='/status':return self.status()
        if line=='/help':return self.show(HELP)
        if line=='/models':
            self.models=catalog(self.rpc)
            self.show('可用模型 · '+', '.join(m['name'] for m in self.models)+'\n')
            return self.mapping()
        if '\n' not in line and line.startswith('/map '):
            parts=line.split()
            if len(parts)!=3 or parts[1] not in TIERS:raise ValueError('用法 /map light|standard|deep 模型名，指定 auto 清除。')
            tier,name=parts[1:]
            if name=='auto':self.overrides.pop(tier,None)
            elif any(m['name']==name for m in self.models):self.overrides[tier]=name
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
        self.target=target
        if '\n' in q:self.show('整段提交 · '+str(q.count('\n')+1)+' 行 · '+str(len(q))+' 字\n')
        self.show('等待 Codex…\n')
        result=self.rpc.submit(self.tid,name,effort,q)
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
        print('PIR 0.8.1 | 动态对话 ·',clean(work))
        print('整段任务用 /send 提交，可能使用云端额度并附加已授权的 PIR 资料。')
        print('读取当前提供商的模型目录…')
        rpc=Server(cmd,work)
        d=Dialog(store,work,rpc)
        d.mapping()
        binding=next((b for b in automation.state(store) if b['path']==str(work)),None)
        if binding and binding['enabled'] and binding['valid']:
            print('PIR 目录绑定 ·',clean(binding['project']),'· 最高 L'+str(binding['level']),'· 钩子是否受信任请用原生 /hooks 核对。')
        else:print('本目录无有效主动记忆绑定。Codex 对话仍可连续。')
        print(HELP)
        if d.saved():print('发现本目录的历史书签。输入 /resume 恢复，直接提问则开始新会话。')
        composer=Composer()
        while True:
            line=composer.read()
            if line in ('/exit','/quit'):break
            try:d.dispatch(line)
            except ValueError as e:
                if type(e)!=ValueError:raise
                print(clean(e))
    except (KeyboardInterrupt,EOFError):print('\n已退出。若中断发生在提交阶段，请先核对 Codex 会话。')
    except (OSError,ProtocolError,ValueError,TypeError,AttributeError,KeyError,sqlite3.Error) as e:
        msg=clean(e) if type(e) in (ProtocolError,ValueError) else type(e).__name__
        print('PIR | '+msg+' 未自动重发或另建对话。若已提交，请先核对原会话。')
        raise SystemExit(1)
    finally:
        if rpc:rpc.close()
