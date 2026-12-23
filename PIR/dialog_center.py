import os,json,re,hashlib,subprocess,tempfile,time,urllib.request,urllib.error
from pathlib import Path
from urllib.parse import urlsplit
import codex_cli as cli
from dialog_rpc import clean

TIERS=('light','standard','deep','ultra')
DEFAULT=dict(zip(TIERS,['low','medium','high','xhigh']))
def check(ok,msg):
    if not ok:raise ValueError(msg)
def valid(s):
    return isinstance(s,str) and bool(cli.MODEL.fullmatch(s))
def base(url):
    p=urlsplit(url)
    check(p.hostname and (p.scheme=='https' or (p.scheme=='http' and p.hostname in ('127.0.0.1','localhost','::1'))) and not (p.username or p.password or p.query or p.fragment or '@' in p.netloc or '\\' in url) and not re.search(r'[\s\x00-\x1f]',url),'Use HTTPS or loopback HTTP. Do not include credentials or query strings.')
    _=p.port
    return url.rstrip('/')
def write(path,data):
    path.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent,delete=False) as f:f.write(data.encode())
    os.replace(f.name,path)
def digest(s):return hashlib.sha256(s.encode()).hexdigest()[:16]

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args):return None

def fetch(url,key):
    headers={'Authorization':'Bearer '+key} if key else {}
    with urllib.request.build_opener(NoRedirect).open(urllib.request.Request(base(url)+'/models',headers=headers),timeout=8) as r:
        data=json.loads(r.read(2000000))['data']
    return sorted(set(x['id'] for x in data if isinstance(x,dict) and valid(x.get('id'))))

def probe(cmd,env,model,effort,expected):
    with tempfile.TemporaryDirectory() as td:
        file=Path(td)/'answer'
        args=[*cmd,'exec','--model',model,'--ephemeral','--skip-git-repo-check','--sandbox','read-only','-c','features.hooks=false','-c','mcp_servers={}','-o',str(file)]
        if effort:args+=['-c','model_reasoning_effort="'+effort+'"']
        try:
            r=subprocess.run(args+['Reply only OK. No tools.'],cwd=td,env=env,stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,timeout=90)
        except subprocess.TimeoutExpired:return 'Timeout'
        out=r.stdout.decode('utf8','replace')
        if not r.returncode and file.exists() and file.read_text(encoding='utf8').strip()=='OK':
            return 'Passed' if re.search(r'(?m)^provider:\s*'+re.escape(expected)+r'\s*$',out) else 'Provider not verified'
        for code,label in [('403','Forbidden'),('401','Authentication failed'),('429','Quota or rate limit'),('404','Model or path not found')]:
            if re.search(r'\b'+code+r'\b',out):return code+' '+label
        return 'Network error' if re.search('connect|timed out|dns',out,re.I) else 'Request failed'

class Center:
    def __init__(self,store,screen):
        self.dir=store.path.parent/'dialog-profiles'
        self.ui=screen
        self.original=os.environ.copy()
        self.native=cli.config_file()
        self.index=self.dir/'providers.json'
        self.custom=json.loads(self.index.read_text(encoding='utf8')) if self.index.exists() else {}
        self.locked=self.native.parent.name=='.pir-codex-personal'
    def add(self,name,url,key):
        check(not self.locked and re.fullmatch('[a-z][a-z0-9_-]{0,30}',name) and name not in ('default','official','openai'),'Use a new lowercase ID')
        check(key=='-' or re.fullmatch('[A-Z][A-Z0-9_]*',key),'Key environment variable name only, Example DAW_API_KEY')
        url=base(url)
        check(key!='-' or urlsplit(url).hostname in ('localhost','127.0.0.1','::1'),'Only localhost can omit key')
        check(not key.startswith(('SK-','sk-')),'Enter environment variable name')
        self.custom[name]=dict(url=url,key=key)
        write(self.index,json.dumps(self.custom,indent=2))
    def activate(self,name):
        check(name in ['default','official',*self.custom] and (not self.locked or name=='default'),'Unknown provider or official mode locked')
        env=self.original.copy()
        self.name=name
        self.url=self.key=''
        self.expected=''
        if name=='default':
            try:c=cli.parse(cli.read_config(self.native)) if self.native.exists() else {}
            except ValueError:c={}
            self.expected=c.get('model_provider','openai') if not c.get('profile') and os.sys.version_info>=(3,11) else ''
            p=c.get('model_providers',{}).get(self.expected,{})
            self.url=p.get('base_url','')
            self.key=p.get('env_key','')
            if self.url:
                try:self.url=base(self.url)
                except ValueError:self.url=''
            ident=str(self.native)+self.expected+self.url
        else:
            for k in ['OPENAI_BASE_URL','OPENAI_API_KEY','CODEX_API_KEY','OPENAI_API_BASE','CODEX_HOME']:env.pop(k,None)
            if name=='official':
                home=Path.home()/'.pir-codex-personal'
                self.expected='openai'
                home.mkdir(exist_ok=True)
                cfg=home/'config.toml'
                if cfg.exists():
                    c=cli.parse(cli.read_config(cfg))
                    check(c.get('model_provider','openai')=='openai' and not c.get('openai_base_url') and not c.get('profile'),'Custom override in official profile, Stopped')
                else:write(cfg,'model_provider="openai"\nforced_login_method="chatgpt"\n')
                ident=str(home)
            else:
                spec=self.custom[name]
                self.url=base(spec['url'])
                self.key=spec['key']
                check(self.key=='-' or re.fullmatch('[A-Z][A-Z0-9_]*',self.key),'Invalid variable')
                check(re.fullmatch('[a-z][a-z0-9_-]{0,30}',name),'Invalid name')
                ident=name+self.url+self.key
                home=self.dir/('home-'+digest(ident))
                self.expected='pir-'+name
                keyline='' if self.key=='-' else 'env_key="'+self.key+'"\n'
                if self.key in self.original:env[self.key]=self.original[self.key]
                if self.key!='-' and not env.get(self.key):self.ui('Missing key variable '+self.key+', Inference may fail. \n')
                write(home/'config.toml',f'model_provider="{self.expected}"\n[model_providers.{self.expected}]\nname="{name}"\nbase_url={json.dumps(self.url)}\nwire_api="responses"\nrequires_openai_auth=false\n'+keyline)
            env['CODEX_HOME']=str(home)
        if name!='default':
            for entry in self.custom.values():
                k=entry['key']
                if k!=self.key:env.pop(k,None)
        self.env=env
        self.path=self.dir/(digest(ident)+'.json')
        self.data=json.loads(self.path.read_text('utf8')) if self.path.exists() else {}
        self.extra=set(self.data.get('extra',[]))
        if name=='default' and self.expected!='openai':self.extra.add('gpt-6.2-sol')
        self.remote=set()
        self.results={}
    def save(self,d):
        self.data.update(pins=d.overrides,extra=sorted(self.extra))
        write(self.path,json.dumps(self.data,ensure_ascii=False,indent=2))
    def list(self):
        self.ui('◆ Provider   Current '+self.name+' · '+(self.expected or 'CLI Configuration')+'\n')
        if self.url:self.ui('  '+self.url+'\n')
        self.ui('  default  Current CLI     official  Personal subscription\n')
        for k,v in self.custom.items():self.ui('  '+k+'  '+v['url']+'  '+v['key']+'\n')
    def menu(self):
        self.list()
        self.ui('/provider NAME  Switch and open fresh thread    /provider add NAME URL ENV_VAR\n/login  Official login    /models remote  Fetch provider catalog    /test-models Model ID [EFFORT]\n/map TIER Model ID    /effort TIER EFFORT    /backup TIER Model ID    /save  Save tiers for provider\n/ultra task  Ultra tier    /color  Toggle colors    /config  Settings\n')
    def resolve(self,d,t):
        native={m['name']:m for m in d.models}
        alias='deep' if t=='ultra' else t
        n=d.overrides.get(t)
        if not n:
            if self.name=='default' and t!='ultra':
                import codex_auto
                pin=codex_auto.read_pins(d.store).get(t)
                if pin:
                    check(pin in self.extra or pin in native,'Saved model not listed, Use /map explicitly')
                    n=pin
            if not n:
                pool=[m for m in d.models if not self.remote or m['name'] in self.remote]
                pool.extend(dict(name=v,default=False,efforts=[]) for v in sorted(self.remote-native.keys()))
                n=cli.select(alias,pool)[0]
        check(valid(n),'Use /map to pin a model')
        backup=self.data.get('backup',{}).get(t)
        if self.results.get(n,'').startswith(('403','404')):
            check(valid(backup) and self.results.get(backup)=='Passed','Primary model unavailable. Rebind or verify same-provider fallback.')
            self.ui('▸ Primary model restricted, Using verified fallback '+backup+'\n')
            n=backup
        levels=native.get(n,{}).get('efforts',[])
        e=self.data.get('effort',{}).get(t)
        if e:check(not levels or e in levels,'Unsupported reasoning effort, Set /effort '+t+' auto')
        else:
            e=DEFAULT[t]
            if levels and e not in levels:e=next((v for v in (['high','medium','low'] if alias=='deep' else ['medium','low','high']) if v in levels),levels[0])
        return n,e
    def manage(self,d,line):
        a=line.split()
        if not a:return False
        op=a[0]
        if op=='/config':
            self.menu()
            d.mapping()
            for k,v in self.data.get('backup',{}).items():self.ui('  Same-provider fallback '+k+' · '+v+'\n')
        elif op=='/color':
            self.ui.color=not self.ui.color
            self.ui('Color '+('On' if self.ui.color else 'Off')+'\n')
        elif op=='/save':
            self.save(d)
            self.ui('✓ Saved '+self.name+' overrides, fallback and effort\n')
        elif op in ('/map','/effort','/backup'):
            check(len(a)==3 and a[1] in TIERS,'Usage '+op+' light|standard|deep|ultra VALUE, auto clear')
            t,v=a[1:]
            dest=d.overrides if op=='/map' else self.data.setdefault(op[1:],{})
            if v=='auto':dest.pop(t,None)
            elif op=='/effort':
                check(v in cli.EFFORTS,'Optional '+', '.join(cli.EFFORTS))
                dest[t]=v
            else:
                check(valid(v) and not v.startswith(('sk-','ghp_')),'Model ID invalid')
                dest[t]=v
                if not any(x['name']==v for x in d.models):self.extra.add(v)
            d.mapping()
            self.ui('  /save Save for active provider\n')
        elif op=='/models':
            if a[1:]==['remote']:
                check(self.url and self.key,'Missing explicit gateway URL or env_key, Available /map manual selection')
                key=self.env.get(self.key,'')
                check(self.key=='-' or key,'Not set '+self.key)
                self.ui('▸ GET '+base(self.url)+'/models\n')
                try:self.remote=set(fetch(self.url,key))
                except urllib.error.HTTPError as e:raise ValueError('folder HTTP '+str(e.code)) from None
                except Exception:raise ValueError('Catalog request failed, Check connection or use /map') from None
            else:
                import codex_dialog
                d.models=codex_dialog.catalog(d.rpc)
            native={x['name'] for x in d.models}
            for n in sorted(native|self.remote|self.extra|set(d.overrides.values())):
                src='Provider catalog' if n in self.remote else 'CLI' if n in native else 'Manual'
                self.ui('  '+n+' · '+src+' · '+self.results.get(n,'Untested')+'\n')
            d.mapping()
        elif op=='/test-models':
            check(len(a) in (2,3) and valid(a[1]) and (len(a)==2 or a[2] in cli.EFFORTS),'Usage /test-models Model ID [EFFORT], Test one at a time')
            check(self.expected,'Cannot verify provider, Test cancelled')
            n=a[1]
            self.ui('◆ '+self.name+' · '+self.expected+' · '+n+' · Launch one isolated Codex request, Charges or retries possible. \n')
            if input('Type TEST to confirm or press Enter to cancel › ')=='TEST':
                self.results[n]=probe(d.rpc.cmd,self.env,n,a[2] if len(a)==3 else '',self.expected)
                self.extra.add(n)
                self.ui(n+' · '+self.results[n]+'\n')
        else:return False
        return True

def wizard(c,d):
    print('◆  Codex Settings    '+c.name)
    print('  1  Tiers and fallback    2  Add provider    3  Switch provider    4  Test model    5  Save tiers')
    print('  6  View catalog      7  Refresh provider catalog     8  Remove custom profile     Enter to return')
    k=input('settings › ').strip()
    if k=='1':
        t=input('TIER light / standard / deep / ultra › ').strip()
        check(t in TIERS,'Unknown tier')
        for op,label in [('/map','Model ID'),('/effort','EFFORT low / medium / high / xhigh'),('/backup','Same-provider fallback ID')]:
            v=input(label+' (Enter to keep, auto to clear) › ').strip()
            if v:c.manage(d,op+' '+t+' '+v)
        if input('Save current settings? [y/N] ').lower()=='y':c.manage(d,'/save')
    if k=='2':
        name=input('Short ID › ').strip()
        url=input('Responses Base URL, normally ends with /v1 › ').strip()
        key=input('Key environment variable (never enter the key itself, use - for local access) › ').strip()
        if name in c.custom and input('Replace profile? Enter YES › ')!='YES':return
        c.add(name,url,key)
        print('Saved, To switch use /provider '+name)
    if k=='3':return input('Provider ID › ').strip()
    if k=='4':c.manage(d,'/test-models '+input('Model ID and optional effort › ').strip())
    if k=='5':c.manage(d,'/save')
    if k=='6':c.manage(d,'/models')
    if k=='7':c.manage(d,'/models remote')
    if k=='8':
        name=input('Profile to delete(Keep separate history)› ').strip()
        check(name in c.custom and name!=c.name,'Cannot remove active or built-in profile')
        if input('Type DELETE to confirm › ')=='DELETE':
            del c.custom[name]
            write(c.index,json.dumps(c.custom,indent=2))
