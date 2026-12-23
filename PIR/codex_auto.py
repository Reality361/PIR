"""Interactive, one-prompt handoff to a fresh Codex CLI session."""
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import automation
import codex_cli as cli
import codex_ollama as llm
from codex_local import LABELS, SENSITIVE
from vault import field

TIERS=('light','standard','deep')
LOCAL=re.compile(r'(?i)^/(?:local|recall|find)(?:\s|$)')
SECRET=re.compile(r'(?i)(?:\bsk-[\w-]+|ghp_|github_pat_|PIR_GRANT|-----BEGIN [^\n]*PRIVATE KEY|(?:密码|令牌|密钥|验证码|口令|api[-_ ]?key|access[-_ ]?token|password|secret|cookie|authorization|bearer)\s*[:=：\s]\s*\S+|https?://[^/\s]+:[^\s@]+@|[\x00-\x1f\x7f\u202a-\u202e\u2066-\u2069])')

def workdir(store):
    # Both batch launchers capture the caller's directory before Run.cmd changes cwd.
    requested=os.environ.get('PIR_CALLER') or str(Path.cwd())
    if Path(requested).resolve()==automation.ROOT:
        paths=[x['path'] for x in automation.state(store) if x['enabled'] and x['valid'] and Path(x['path']).is_dir()]
        if paths:
            requested=cli.pick(paths,'选择工作目录')
        else:
            requested=input('输入可信代码目录的绝对路径，回车退出\n> ').strip().strip('"')
    if not requested:return None
    return Path(automation.canonical(requested))

def read_pins(store):
    path=store.path.parent/'codex-tiers.json'
    try:
        pins=json.loads(path.read_text(encoding='utf-8-sig')) if path.exists() else {}
    except (ValueError,OSError):raise ValueError('请检查 data/codex-tiers.json。') from None
    if not isinstance(pins,dict):raise ValueError('档位配置应为 JSON 对象。')
    return pins

def pinned(store,tier):
    return tier in read_pins(store)

def choose(store,models,tier):
    if not models:raise ValueError('无法读取 Codex 模型列表。请在目标目录检查 codex 登录和 /model。')
    pins=read_pins(store)
    if tier in pins and not any(x['name']==pins[tier] for x in models):
        raise ValueError('该档已绑定的模型不在当前可见列表中，请用 Codex.cmd 的 M 菜单重新绑定。')
    name,effort=cli.select(tier,models,pins)
    if not name:raise ValueError('当前档位未找到可用模型。')
    # A missing family must not silently route to an unrelated and possibly costly default.
    families={k:set(v) for k,v in cli.FAMILIES.items()}
    if tier not in pins and not families[tier].intersection(re.split('[-./:]',name.lower())):
        raise ValueError('没有自动匹配到此档的模型。请用 Codex.cmd 的 M 菜单绑定当前可见模型。')
    return name,effort

def plan(store,work,task,progress=print):
    q=field(task,6000)
    if SENSITIVE.search(q) or SECRET.search(q):raise ValueError('疑似含凭据或控制字符，请先脱敏。')
    if LOCAL.match(q) or q.startswith('/'):raise ValueError('本入口只发送普通任务。本地查询请用 Codex.cmd。')
    if len(q.encode('utf8'))>3000:raise ValueError('超过本机分类的 3000 字节上限，请缩短任务或使用 Codex.cmd。')
    work=Path(automation.canonical(work))
    cfg=llm.settings(store)
    if cfg['mode']=='off' or not cfg['model']:
        raise ValueError('本机路由模型未启用。请运行 Router-Model.cmd 并启用混合或小模型优先。')
    # The dedicated shortcut always asks the configured local model, even for easy tasks.
    r=llm.decide(store,q,dict(cfg,mode='model'),progress=progress)
    if r['source'] not in ('ollama','guard') or r['guess'] not in TIERS or r['tier'] not in TIERS:
        raise ValueError('本机分类未确定。'+llm.describe(r)+'。请检查 Router-Model.cmd 或改用 Codex.cmd。')
    progress(llm.describe(r)+' → '+LABELS[r['tier']])
    cmd=cli.codex_command()
    if not cmd:raise ValueError('未找到 Codex CLI。请检查 codex --version。')
    progress('正在读取 Codex 可见模型，不提交任务…')
    name,effort=choose(store,cli.catalog(cmd,work),r['tier'])
    argv=cli.launch_args(cmd,name,effort,q)
    progress('目标 · '+name+' · '+(effort or '模型默认推理')+' · '+str(work))
    return work,argv

def run(store,work,task,preview=False):
    where,argv=plan(store,work,task,lambda msg:print(msg,flush=True))
    if preview:
        print('预览结束，未提交任务。')
        return 0
    if Path(automation.canonical(where))!=where:raise ValueError('工作目录已变化。')
    print('启动 Codex 新会话，提交首条任务…',flush=True)
    result=subprocess.call(argv,cwd=where,shell=False)
    if result:print('Codex 已退出，返回码',result,'。请检查会话状态，PIR 不重发。')
    return result

def main(store,preview=False):
    try:
        work=workdir(store)
        if work is None:return
        print('当前项目 ·',work)
        if preview:print('只预览 · 本机分类并读取 Codex 模型目录，可能联网。任务不会提交给 Codex。')
        else:print('自动发送 · 输入任务并回车即提交给 Codex，可能消耗额度并附加已授权记忆。任务可见于本机进程参数。')
        if not sys.stdin.isatty() or (not preview and not sys.stdout.isatty()):
            raise ValueError('请在交互式终端中运行。')
        q=input('单行任务，留空取消\n> ').strip()
        if q:raise SystemExit(run(store,work,q,preview))
    except (KeyboardInterrupt,EOFError):
        print('已中断，已交给 Codex 的任务请在客户端核对。')
        raise SystemExit(130)
    except (ValueError,OSError,KeyError,TypeError,subprocess.SubprocessError) as ex:
        print('PIR |',str(ex) if type(ex) is ValueError else '操作未完成，请核对 Codex、目录与配置。','未自动重试。')
        raise SystemExit(1)
