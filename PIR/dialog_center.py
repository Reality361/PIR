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
    check(p.hostname and (p.scheme=='https' or (p.scheme=='http' and p.hostname in ('127.0.0.1','localhost','::1'))) and not (p.username or p.password or p.query or p.fragment or '@' in p.netloc or '\\' in url) and not re.search(r'[\s\x00-\x1f]',url),'仅支持 HTTPS 或本机 HTTP 基址，禁止内嵌凭据和查询串。')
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
        except subprocess.TimeoutExpired:return '超时'
        out=r.stdout.decode('utf8','replace')
        if not r.returncode and file.exists() and file.read_text(encoding='utf8').strip()=='OK':
            return '通过' if re.search(r'(?m)^provider:\s*'+re.escape(expected)+r'\s*$',out) else '提供商未核实'
        for code,label in [('403','无权限'),('401','认证失败'),('429','额度或限流'),('404','模型或路径不存在')]:
            if re.search(r'\b'+code+r'\b',out):return code+' '+label
        return '网络异常' if re.search('connect|timed out|dns',out,re.I) else '调用未通过'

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
        check(not self.locked and re.fullmatch('[a-z][a-z0-9_-]{0,30}',name) and name not in ('default','official','openai'),'请使用新的英文小写代号')
        check(key=='-' or re.fullmatch('[A-Z][A-Z0-9_]*',key),'只填密钥环境变量名，例如 DAW_API_KEY')
        url=base(url)
        check(key!='-' or urlsplit(url).hostname in ('localhost','127.0.0.1','::1'),'仅本机可以免密钥')
        check(not key.startswith(('SK-','sk-')),'请填写环境变量名')
        self.custom[name]=dict(url=url,key=key)
        write(self.index,json.dumps(self.custom,indent=2))
    def activate(self,name):
        check(name in ['default','official',*self.custom] and (not self.locked or name=='default'),'未知提供商或独立官方入口已锁定')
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
                    check(c.get('model_provider','openai')=='openai' and not c.get('openai_base_url') and not c.get('profile'),'官方目录有自定义覆盖，已停止')
                else:write(cfg,'model_provider="openai"\nforced_login_method="chatgpt"\n')
                ident=str(home)
            else:
                spec=self.custom[name]
                self.url=base(spec['url'])
                self.key=spec['key']
                check(self.key=='-' or re.fullmatch('[A-Z][A-Z0-9_]*',self.key),'环境变量名称异常')
                check(re.fullmatch('[a-z][a-z0-9_-]{0,30}',name),'名称异常')
                ident=name+self.url+self.key
                home=self.dir/('home-'+digest(ident))
                self.expected='pir-'+name
                keyline='' if self.key=='-' else 'env_key="'+self.key+'"\n'
                if self.key in self.original:env[self.key]=self.original[self.key]
                if self.key!='-' and not env.get(self.key):self.ui('未设置密钥环境变量 '+self.key+'，推理可能失败。\n')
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
        self.ui('◆ 提供商   当前 '+self.name+' · '+(self.expected or 'CLI 配置')+'\n')
        if self.url:self.ui('  '+self.url+'\n')
        self.ui('  default  当前 CLI     official  个人订阅\n')
        for k,v in self.custom.items():self.ui('  '+k+'  '+v['url']+'  '+v['key']+'\n')
    def menu(self):
        self.list()
        self.ui('/provider 名称  切换并另开会话    /provider add 名称 URL 环境变量名\n/login  官方登录    /models remote  查询服务目录    /test-models 模型ID [强度]\n/map 档位 模型ID    /effort 档位 强度    /backup 档位 模型ID    /save  保存本提供商分档\n/ultra 任务  极深档    /color  关闭或开启颜色    /config  配置中心\n')
    def resolve(self,d,t):
        native={m['name']:m for m in d.models}
        alias='deep' if t=='ultra' else t
        n=d.overrides.get(t)
        if not n:
            if self.name=='default' and t!='ultra':
                import codex_auto
                pin=codex_auto.read_pins(d.store).get(t)
                if pin:
                    check(pin in self.extra or pin in native,'旧绑定不在目录，请用 /map 明确指定')
                    n=pin
            if not n:
                pool=[m for m in d.models if not self.remote or m['name'] in self.remote]
                pool.extend(dict(name=v,default=False,efforts=[]) for v in sorted(self.remote-native.keys()))
                n=cli.select(alias,pool)[0]
        check(valid(n),'请先用 /map 绑定模型')
        backup=self.data.get('backup',{}).get(t)
        if self.results.get(n,'').startswith(('403','404')):
            check(valid(backup) and self.results.get(backup)=='通过','主模型不可用。请手动改绑或验证同站备用模型。')
            self.ui('▸ 主模型受限，将使用已验证的同站备用 '+backup+'\n')
            n=backup
        levels=native.get(n,{}).get('efforts',[])
        e=self.data.get('effort',{}).get(t)
        if e:check(not levels or e in levels,'当前目录不支持该强度，请设置 /effort '+t+' auto')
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
            for k,v in self.data.get('backup',{}).items():self.ui('  同站备用 '+k+' · '+v+'\n')
        elif op=='/color':
            self.ui.color=not self.ui.color
            self.ui('颜色 '+('开' if self.ui.color else '关')+'\n')
        elif op=='/save':
            self.save(d)
            self.ui('✓ 已保存 '+self.name+' 的窗口映射、备用和思考强度\n')
        elif op in ('/map','/effort','/backup'):
            check(len(a)==3 and a[1] in TIERS,'用法 '+op+' light|standard|deep|ultra 值，auto 清除')
            t,v=a[1:]
            dest=d.overrides if op=='/map' else self.data.setdefault(op[1:],{})
            if v=='auto':dest.pop(t,None)
            elif op=='/effort':
                check(v in cli.EFFORTS,'可选 '+', '.join(cli.EFFORTS))
                dest[t]=v
            else:
                check(valid(v) and not v.startswith(('sk-','ghp_')),'模型 ID 无效')
                dest[t]=v
                if not any(x['name']==v for x in d.models):self.extra.add(v)
            d.mapping()
            self.ui('  /save 保存到当前提供商\n')
        elif op=='/models':
            if a[1:]==['remote']:
                check(self.url and self.key,'缺少明确的中转站 URL 或 env_key，可用 /map 手动指定')
                key=self.env.get(self.key,'')
                check(self.key=='-' or key,'未设置 '+self.key)
                self.ui('▸ GET '+base(self.url)+'/models\n')
                try:self.remote=set(fetch(self.url,key))
                except urllib.error.HTTPError as e:raise ValueError('目录 HTTP '+str(e.code)) from None
                except Exception:raise ValueError('目录请求失败，请检查网络或用 /map') from None
            else:
                import codex_dialog
                d.models=codex_dialog.catalog(d.rpc)
            native={x['name'] for x in d.models}
            for n in sorted(native|self.remote|self.extra|set(d.overrides.values())):
                src='服务目录' if n in self.remote else 'CLI' if n in native else '手动'
                self.ui('  '+n+' · '+src+' · '+self.results.get(n,'未测试')+'\n')
            d.mapping()
        elif op=='/test-models':
            check(len(a) in (2,3) and valid(a[1]) and (len(a)==2 or a[2] in cli.EFFORTS),'用法 /test-models 模型ID [强度]，一次只测一个')
            check(self.expected,'无法核对当前提供商，取消测试')
            n=a[1]
            self.ui('◆ '+self.name+' · '+self.expected+' · '+n+' · 运行一次独立 Codex 请求，可能计费或重试。\n')
            if input('输入 TEST 确认，回车取消 › ')=='TEST':
                self.results[n]=probe(d.rpc.cmd,self.env,n,a[2] if len(a)==3 else '',self.expected)
                self.extra.add(n)
                self.ui(n+' · '+self.results[n]+'\n')
        else:return False
        return True

def wizard(c,d):
    print('◆  Codex 配置中心    '+c.name)
    print('  1  分档与备用    2  添加服务    3  切换服务    4  检查模型    5  保存分档')
    print('  6  查看目录      7  刷新中转站目录     8  删除自建配置     回车返回')
    k=input('选择 › ').strip()
    if k=='1':
        t=input('档位 light / standard / deep / ultra › ').strip()
        check(t in TIERS,'未知档位')
        for op,label in [('/map','模型 ID'),('/effort','强度 low / medium / high / xhigh'),('/backup','同站备用 ID')]:
            v=input(label+'（回车保留，auto 清除）› ').strip()
            if v:c.manage(d,op+' '+t+' '+v)
        if input('保存本提供商当前设置？[y/N] ').lower()=='y':c.manage(d,'/save')
    if k=='2':
        name=input('英文代号 › ').strip()
        url=input('Responses 基址，通常以 /v1 结束 › ').strip()
        key=input('环境变量名（不要输入密钥，本机免认证填 -）› ').strip()
        if name in c.custom and input('替换该配置？输入 YES › ')!='YES':return
        c.add(name,url,key)
        print('已保存，切换请用 /provider '+name)
    if k=='3':return input('提供商代号 › ').strip()
    if k=='4':c.manage(d,'/test-models '+input('模型 ID 和可选强度 › ').strip())
    if k=='5':c.manage(d,'/save')
    if k=='6':c.manage(d,'/models')
    if k=='7':c.manage(d,'/models remote')
    if k=='8':
        name=input('删除自建配置代号（保留独立历史）› ').strip()
        check(name in c.custom and name!=c.name,'不能删除当前或内置配置')
        if input('输入 DELETE 确认 › ')=='DELETE':
            del c.custom[name]
            write(c.index,json.dumps(c.custom,indent=2))
