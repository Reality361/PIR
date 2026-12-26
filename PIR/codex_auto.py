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
            requested=cli.pick(paths,'Select working directory')
        else:
            requested=input('Absolute path of trusted project, Enter to exit\n> ').strip().strip('"')
    if not requested:return None
    return Path(automation.canonical(requested))

def read_pins(store):
    path=store.path.parent/'codex-tiers.json'
    try:
        pins=json.loads(path.read_text(encoding='utf-8-sig')) if path.exists() else {}
    except (ValueError,OSError):raise ValueError('Check data/codex-tiers.json.') from None
    if not isinstance(pins,dict):raise ValueError('Tier configuration must be a JSON object.')
    return pins

def pinned(store,tier):
    return tier in read_pins(store)

def choose(store,models,tier):
    if not models:raise ValueError('Cannot read Codex model list. Check in target folder codex login and /model.')
    pins=read_pins(store)
    if tier in pins and not any(x['name']==pins[tier] for x in models):
        raise ValueError('Pinned model not visible, Use Codex.cmd in M menu to rebind.')
    name,effort=cli.select(tier,models,pins)
    if not name:raise ValueError('No model for this tier.')
    # A missing family must not silently route to an unrelated and possibly costly default.
    families={k:set(v) for k,v in cli.FAMILIES.items()}
    if tier not in pins and not getattr(store,'standalone',False) and not families[tier].intersection(re.split('[-./:]',name.lower())):
        raise ValueError('No automatic match. Use Codex.cmd in M menu to bind a visible model.')
    return name,effort

def plan(store,work,task,progress=print):
    q=field(task,6000)
    if SENSITIVE.search(q) or SECRET.search(q):raise ValueError('Possible credentials or control characters, Redact first.')
    if LOCAL.match(q) or q.startswith('/'):raise ValueError('Only ordinary tasks accepted. For local queries use Codex.cmd.')
    if len(q.encode('utf8'))>3000:raise ValueError('Local classification exceeds 3000 byte limit, Shorten task or use Codex.cmd.')
    work=Path(automation.canonical(work))
    cfg=llm.settings(store)
    standalone=getattr(store,'standalone',False)
    if not standalone and (cfg['mode']=='off' or not cfg['model']):
        raise ValueError('Local router disabled. Run Router-Model.cmd and enable hybrid or model-first mode.')
    # The dedicated shortcut always asks the configured local model, even for easy tasks.
    r=llm.decide(store,q,dict(cfg,mode='model'),progress=progress)
    if r['tier'] not in TIERS or not standalone and (r['source'] not in ('ollama','guard') or r['guess'] not in TIERS):
        raise ValueError('Local classification uncertain.'+llm.describe(r)+'. Check Router-Model.cmd or use Codex.cmd.')
    progress(llm.describe(r)+' → '+LABELS[r['tier']])
    cmd=cli.codex_command()
    if not cmd:raise ValueError('Missing Codex CLI. Check codex --version.')
    progress('Loading Codex visible models, No task sent…')
    name,effort=choose(store,cli.catalog(cmd,work),r['tier'])
    argv=cli.launch_args(cmd,name,effort,q)
    progress('Destination · '+name+' · '+(effort or 'Model default effort')+' · '+str(work))
    return work,argv

def run(store,work,task,preview=False):
    where,argv=plan(store,work,task,lambda msg:print(msg,flush=True))
    if preview:
        print('Preview complete, Task not submitted.')
        return 0
    if Path(automation.canonical(where))!=where:raise ValueError('Working directory changed.')
    print('Start Codex new session, submit first task…',flush=True)
    result=subprocess.call(argv,cwd=where,shell=False)
    if result:print('Codex Exited, Exit code',result,'. Check session status, PIR No retry.')
    return result

def main(store,preview=False):
    try:
        work=workdir(store)
        if work is None:return
        print('Current project ·',work)
        if preview:print('Preview only · Classify locally and read Codex model catalog, may connect online. Task will not reach Codex.')
        else:print('Auto send · Enter a task to submit to Codex, May use credits and attach approved memories. Task visible in process arguments.')
        if not sys.stdin.isatty() or (not preview and not sys.stdout.isatty()):
            raise ValueError('Run in an interactive terminal.')
        q=input('Single-line task, Blank to cancel\n> ').strip()
        if q:raise SystemExit(run(store,work,q,preview))
    except (KeyboardInterrupt,EOFError):
        print('Interrupted, Submitted to Codex check client for task status.')
        raise SystemExit(130)
    except (ValueError,OSError,KeyError,TypeError,subprocess.SubprocessError) as ex:
        print('PIR |',str(ex) if type(ex) is ValueError else 'Incomplete, Check selection Codex, folder and config.','No automatic retry.')
        raise SystemExit(1)
