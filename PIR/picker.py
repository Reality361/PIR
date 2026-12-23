"""Codex picker discovery. No prompt, credentials, inference or account writes."""
import datetime as dt
import json
import os
from pathlib import Path
import re
import subprocess
import codex_cli as cli

class Catalog(list):
    def __init__(self,rows,origin,cmd,version,rpc_count,note=''):
        super().__init__(rows)
        self.info=dict(source=origin,executable=' '.join(cmd[:2] if len(cmd)>1 and cmd[1].endswith('.js') else cmd[:1]),
                       version=version,rpcCount=rpc_count,note=note)

def run(cmd,work,env,*args,timeout=5):
    try:
        p=subprocess.run([*cmd,*args],cwd=work,env=env,stdin=subprocess.DEVNULL,
            capture_output=True,timeout=timeout,shell=False)
        if not p.returncode and len(p.stdout)<=16_000_000:
            return p.stdout,p.stderr
    except (OSError,subprocess.SubprocessError):
        pass
    return b'',b''

def visible(payload,rpc):
    if not isinstance(payload,dict) or not isinstance(payload.get('models'),list):return []
    rows=[]
    old={r['name']:r for r in rpc}
    for x in payload['models']:
        if not isinstance(x,dict) or x.get('visibility')!='list' or x.get('hidden'):continue
        name=x.get('slug')
        if not isinstance(name,str) or not cli.MODEL.fullmatch(name):continue
        prev=old.get(name,{})
        levels=x.get('supported_reasoning_levels')
        efforts=[e.get('effort') for e in levels if isinstance(e,dict)] if isinstance(levels,list) else prev.get('efforts',[])
        rows.append(dict(model=name,isDefault=prev.get('default',False),
                    supportedReasoningEfforts=[dict(reasoningEffort=e) for e in efforts]))
    return cli.normalize(rows)

def recent(version,rpc):
    if not version:return []
    try:
        file=cli.config_file().with_name('models_cache.json')
        if file.is_symlink() or not file.is_file() or file.stat().st_size>16_000_000:return []
        data=json.loads(file.read_bytes())
        if not isinstance(data,dict) or data.get('client_version')!=version:return []
        stamp=dt.datetime.fromisoformat(data['fetched_at'].replace('Z','+00:00'))
        if not 0<=(dt.datetime.now(dt.timezone.utc)-stamp).total_seconds()<=300:return []
        return visible(data,rpc)
    except (OSError,ValueError,KeyError,TypeError,AttributeError,OverflowError,RecursionError):
        return []

def default_provider(work,env):
    # Never import a ChatGPT cache into a project/provider-specific catalog.
    if any(env.get(k) for k in ('CODEX_PROFILE','OPENAI_BASE_URL','CODEX_REMOTE','CODEX_API_KEY','OPENAI_API_KEY')):return False
    try:
        for path in [cli.config_file(),*[p/'.codex'/'config.toml' for p in (Path(work),*Path(work).parents)]]:
            if not path.exists():continue
            cfg=cli.parse(cli.read_config(path))
            if cfg.get('model_provider','openai')!='openai' or any(k in cfg for k in
                    ('profile','model_catalog_json','openai_base_url','chatgpt_base_url')):return False
        return True
    except (ValueError,OSError):return False

def discover(cmd,work,rpc,env=None,*,workbench=False):
    env=os.environ if env is None else env
    ver=run(cmd,work,env,'--version')[0].decode('utf8','replace')
    match=re.search(r'\bcodex(?:-cli)?\s+([\w.+-]{1,80})',ver)
    version=match[1] if match else ''
    def result(rows,src,note=''):
        return Catalog(rows,src,cmd,version,len(rpc),note)
    if not workbench:
        if not default_provider(work,env):
            return result(rpc,'model/list','Custom environment, Using provider catalog.')
        status=b' '.join(run(cmd,work,env,'login','status'))
        if not re.search(rb'logged in (?:with|using|via) chatgpt\b',status,re.I):
            return result(rpc,'model/list','Not confirmed ChatGPT sign-in, Using provider catalog.')
    raw=run(cmd,work,env,'debug','models',timeout=10)[0]
    try: native=visible(json.loads(raw),rpc)
    except (ValueError,RecursionError):native=[]
    cached=recent(version,rpc) if default_provider(work,env) else []
    keys=lambda rows:{r['name'] for r in rows}
    if native:
        # Prefer a wider, single-source list only when debug returned a known
        # bundled snapshot. Never union catalogs, providers or hidden entries.
        if keys(native)<keys(rpc) or keys(native)<keys(cached):
            raw=run(cmd,work,env,'debug','models','--bundled')[0]
            try: bundled=visible(json.loads(raw),rpc)
            except (ValueError,RecursionError):bundled=[]
            if keys(native)==keys(bundled):
                if keys(native)<keys(rpc):return result(rpc,'model/list','CLI Built-in catalog, Using broader provider catalog.')
                if keys(native)<keys(cached) and keys(rpc)<=keys(cached):
                    return result(cached,'CLI · Recent cache','Same version 5 minute catalog, Refresh after switching accounts.')
        return result(native,'CLI · debug models','Catalog may be cached or built in.')
    if cached and keys(rpc)<keys(cached):
        return result(cached,'CLI · Recent cache','Same version 5 minute catalog, Refresh after switching accounts.')
    return result(rpc,'model/list','Native catalog unavailable, Current app-server List, May contain built-in models only.')
