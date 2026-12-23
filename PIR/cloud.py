"""Local intent -> model recommendation -> editable draft -> immutable review -> one send."""
import datetime as dt
import json
import os
import re
import secrets
import threading
import time
import unicodedata
from decimal import Decimal
import deepseek
import endpoint
import hashlib
import keyring_win
import answer_log
import router
from vault import field,today

LIMITS=(512,1024,2048,4096,8192,16384)
DEFAULT=dict(enabled=False,auto=False,fallback=True,storage='session',daily=2000000,monthly=30000000,
             limit=2048,revision='',base=endpoint.OFFICIAL,approved_http='',models=deepseek.MODELS.copy(),compat=False)
COMMAND=re.compile(r'^/(local|cloud|deep|auto|codex)(?:\s+(.+))?$',re.S|re.I)
LOCAL_ONLY=re.compile(r'仅本地|只在本地|不要(?:上云|上传|联网|外发|发往云端|调用云端)|不(?:许|要|能|可)?(?:上云|联网|外发)|禁止外发|本地处理|离线处理|local[ -]only|do not (?:upload|send|use cloud)|no cloud|offline only',re.I)
SECRET=re.compile(r'密码|口令|密钥|验证码|银行卡|身份证|护照号|私钥|\b(?:password|passcode|secret|api[ _-]?key|pir_grant|authorization)\s*[:=]|bearer\s+\S+|sk-[a-z0-9_-]{8,}|-----begin .{0,20}private key|(?:\d[ -]?){15,}|(?<![\w-])[a-z0-9_-]{43,}(?![\w-])',re.I)
MASK=[
 (re.compile(r'[\w.+-]+@[\w.-]+\.[a-zA-Z]{2,}'),'[邮箱]'),
 (re.compile(r'(?<!\d)(?:\+?\d[ ()-]?){8,14}(?!\d)'),'[电话或编号]'),
 (re.compile(r'\b[a-z]{2,6}\d{6,12}\b',re.I),'[编号]'),
 (re.compile(r'(?i)[a-z]:[\\/]+users[\\/][^\\/\s]+'),'[用户目录]'),
 (re.compile(r'(?:我叫|姓名[：:]?)\s*[\u4e00-\u9fff]{2,4}'),'[姓名]')]
HARD=re.compile(r'数学证明|严格证明|证明.{0,20}(?:正确性|下界|上界)|复杂度.{0,16}(?:优化|证明)|算法.{0,20}优化|审稿|论文.{0,30}(?:缺陷|创新|审查|实验设计)|多步推理|深度分析|prove\b|rigorous|complexity analysis|peer review',re.I)
EXPERIMENT=re.compile(r'实验设计.{0,50}(?:控制变量|基线|消融|统计检验|样本量)|(?:设计|规划).{0,30}(?:对照实验|消融实验|随机试验)|(?:ablation study|experimental design).{0,60}(?:controls|baseline|sample size)',re.I)
MEDIUM=re.compile(r'架构|系统设计|设计.{0,24}(?:系统|方案|数据库)|制定.{0,20}(?:策略|计划)|比较|权衡|对比|综合分析|研究方案|重构|排查|综述|algorithm design|architecture|compare|trade.off|refactor|debug',re.I)


def blocked(text):
    norm=unicodedata.normalize('NFKC',text)
    return bool(LOCAL_ONLY.search(norm) or SECRET.search(norm))


def mask(text):
    for pattern,value in MASK:text=pattern.sub(value,text)
    return text


def choose(q,route):
    if route not in ('ask','chat','clarify'):return 'local','Search, Memory and drafts stay local'
    if blocked(q):return 'local','Local-only or sensitive data'
    if HARD.search(q) or EXPERIMENT.search(q) or len(q)>=1800:return 'deep','Complex reasoning or long question'
    if MEDIUM.search(q) or len(q)>=420 or (route=='ask' and len(q)>=70):return 'flash','Analysis, design or long-form task'
    return 'local','Short question or unclear intent'


def cost_setting(value):
    if not re.fullmatch(r'\d{1,5}(?:\.\d{1,2})?',str(value)):raise ValueError('Budget must be 0 through 99999.99 CNY, Up to two decimal places.')
    return int(Decimal(str(value))*1000000)


def config(db):
    row=db.execute("SELECT v FROM config WHERE k='pir4'").fetchone()
    return {**DEFAULT,**json.loads(row[0])} if row else DEFAULT.copy()


def totals(db,date):
    d,m=db.execute("""SELECT coalesce(sum(CASE WHEN day=? THEN amount ELSE 0 END),0),
            coalesce(sum(amount),0) FROM pir_usage WHERE substr(day,1,7)=?""",(date,date[:7])).fetchone()
    return dict(day=d,month=m)


def within(cfg,spent,amount):
    return spent['day']+amount<=cfg['daily'] and spent['month']+amount<=cfg['monthly']


def level_of(db,h):
    row=db.execute("""SELECT coalesce(p.level,2) FROM pir_now i LEFT JOIN pir_privacy p ON p.id=i.id
       WHERE i.id=? AND i.rev=? AND i.project=? AND (i.expires='' OR i.expires>=?)""",
                   (h['id'],h['rev'],h['project'],today())).fetchone()
    return row[0] if row else 3


class Gateway:
    def __init__(self,vault):
        self.v=vault
        self.lock=threading.RLock()
        self.pending={}
        self.session_key=''
        self.session_base=endpoint.OFFICIAL

    def namespace(self,cfg):
        base=endpoint.base(cfg['base'])
        if base==endpoint.OFFICIAL:return self.v.path
        return self.v.path.with_name(self.v.path.name+'.relay-'+hashlib.sha256(base.encode()).hexdigest()[:24])

    def key(self,cfg):
        if cfg['storage']=='windows':
            return keyring_win.manage(self.namespace(cfg),'read')
        return self.session_key if self.session_base==cfg['base'] else ''

    def status(self):
        with self.lock,self.v.connect() as db:
            cfg=config(db)
            recent=[dict(r) for r in db.execute('SELECT u.*,d.cap,d.effort,d.ended,d.reasoning FROM pir_usage u LEFT JOIN pir_cloud_detail d ON d.id=u.id ORDER BY u.id DESC LIMIT 15')]
            try:ready=bool(self.key(cfg))
            except (ValueError,OSError):ready=False
            return dict(**cfg,ready=ready,windows=os.name=='nt',spent=totals(db,today()),recent=recent)

    def configure(self,data):
        with self.lock,self.v.connect(True) as db:
            old=config(db)
            if data.get('forget') is True:
                cfg=dict(old,enabled=False,auto=False,storage='session',approved_http='')
                if old['storage']=='windows':keyring_win.manage(self.namespace(old),'delete')
                self.session_key=''
            else:
                cfg={k:data.get(k) for k in ('enabled','auto','fallback','storage','limit')}
                if (any(type(cfg[k])!=bool for k in ('enabled','auto','fallback'))
                    or cfg['storage'] not in ('session','windows') or type(cfg['limit'])!=int
                    or cfg['limit'] not in LIMITS):
                    raise ValueError('Invalid cloud settings.')
                cfg.update(daily=cost_setting(data.get('daily')),monthly=cost_setting(data.get('monthly')))
                new=field(data.get('key',''),256,False)
                target=endpoint.base(data.get('base',old['base']))
                if target.startswith('http://') and cfg['enabled']:
                    if data.get('acceptHttp') is not True:
                        raise ValueError('Allow LAN access before enabling HTTP Unencrypted.')
                    cfg['approved_http']=target
                else:
                    cfg['approved_http']=''
                changed=target!=old['base']
                custom=target!=endpoint.OFFICIAL
                aliases=data.get('models',old['models'])
                if not isinstance(aliases,dict):raise ValueError('Check the model ID.')
                cfg.update(base=target,compat=custom and data.get('compat',old['compat']) is True,
                           models={k:endpoint.model(aliases.get(k,v)) if custom else v for k,v in deepseek.MODELS.items()})
                if changed and (data.get('acceptTarget') is not True or not new):
                    raise ValueError('Changing the API address requires confirmation and a new key.')
                if new:keyring_win.validated(new)
                if changed and new and new==self.key(old):
                    raise ValueError('Use a key issued by the new provider, Do not reuse the previous key.')
                if not new and cfg['storage']!=old['storage']:raise ValueError('Enter the key again to change storage.')
                if cfg['enabled'] and not (new or self.key(old)):raise ValueError('Before enabling enter your DeepSeek key.')
                if new:
                    if cfg['storage']=='windows':
                        keyring_win.manage(self.namespace(cfg),'write',new)
                        self.session_key=''
                    else:
                        if old['storage']=='windows':keyring_win.manage(self.namespace(old),'delete')
                        self.session_key=new
                        self.session_base=target
                    if changed and old['storage']=='windows' and cfg['storage']=='windows':
                        keyring_win.manage(self.namespace(old),'delete')
            cfg['revision']=secrets.token_hex(12)
            db.execute("INSERT OR REPLACE INTO config VALUES('pir4',?)",(json.dumps(cfg),))
            self.pending.clear()
        return self.status()

    def keep(self,kind,entry):
        with self.lock:
            now=time.monotonic()
            self.pending={k:v for k,v in self.pending.items() if v[0]>now}
            while len(self.pending)>=48:self.pending.pop(next(iter(self.pending)))
            if kind=='send':
                self.take(entry['draft'],'draft')
                self.pending={k:v for k,v in self.pending.items() if v[2].get('draft')!=entry['draft']}
            key=secrets.token_urlsafe(24)
            self.pending[key]=(now+600,kind,entry)
            return key

    def take(self,key,kind,consume=False):
        with self.lock:
            raw=self.pending.get(field(key,60))
            if not raw or raw[0]<time.monotonic() or raw[1]!=kind:
                raise ValueError('Preview expired or already used, Run again.')
            if consume:self.pending.pop(key)
            return raw[2]

    def run(self,data):
        text=field(data.get('query'),3000)
        project=field(data.get('project',''),50,False)
        mode=data.get('mode','auto')
        engine=data.get('engine','policy')
        if 'privacy' in data:
            privacy=data['privacy']
        else:
            from workbench_settings import privacy as default_levels
            privacy=default_levels(self.v)['question']
        if engine not in ('policy','local','auto','flash','deep','codex') or type(privacy)!=int or privacy not in range(4):
            raise ValueError('Unsupported model or privacy level.')
        prefix=COMMAND.fullmatch(text)
        if prefix:
            name=prefix[1].lower()
            text=field(prefix[2],3000)
            command={'cloud':'flash'}.get(name,name)
            if engine!='local' or command=='local':engine=command
        if COMMAND.match(text):raise ValueError('Use one model command per request.')
        with self.v.connect() as db:cfg=config(db)
        if engine=='policy':
            engine='local'
            if cfg['enabled'] and cfg['auto']:
                try:
                    if self.key(cfg):engine='auto'
                except (ValueError,OSError):pass
        # Explicit cloud requests default to question only. /cloud /ask explicitly permits retrieval.
        if prefix and engine in ('flash','deep','codex') and mode=='auto' and not router.CMD.match(text):mode='chat'
        decision=router.workbench(self.v,text,mode,project,data.get('knowledge','smart'))
        if engine in ('flash','deep','codex') and decision[0]=='clarify' and mode=='auto' and not router.CMD.match(text):
            decision=('chat','Answer engine selected, No sources selected',text)
        route,reason,q=decision
        why='Manual selection'
        if engine=='auto':
            engine,why=choose(q,route)
            if route=='clarify' and engine!='local' and not router.CMD.match(text) and mode=='auto':
                # No implied authorization to access stored documents.
                route='chat'
                decision=(route,'Complex general question, no retrieval',q)
        if privacy==3 or blocked(q):engine,why='local','L3, Local-only or potentially sensitive'
        if route not in ('chat','ask') and privacy!=3 and not blocked(q):engine,why='local','No external search, Memory, draft or pending request'
        local=engine=='local'
        result=router.run(self.v,text,mode,project,decision=decision,preview=not local)
        result['execution']=dict(engine=engine,reason=why)
        result['privacy']=privacy
        if local and why=='Manual selection':result['execution']['reason']='Local preferred or required'
        for candidate in result['candidates']:candidate['privacy']=max(2,privacy)
        epoch=data.get('historyEpoch')
        if not isinstance(epoch,str) or len(epoch)>32:epoch=None
        if epoch is not None and answer_log.no_save(q):epoch=None
        if local:
            answer_log.capture(self,result,epoch,q,project,route,engine,privacy,result['hits'][:result['used']])
            return result
        refs=[]
        with self.v.connect() as db:
            for h in result['hits']:
                level=level_of(db,h)
                if level==3 or blocked(h['snippet']):continue
                refs.append(dict(id=h['id'],rev=h['rev'],project=h['project'],pos=h['pos'],level=level,
                                 snippet=mask(h['snippet']),title=h['title']))
        if route=='ask' and not refs:
            if result['hits']:result['warning']='All matches are L3 or contain restricted data, External sharing blocked. Try a local model.'
            return result
        seed=dict(epoch=epoch,project=project,refs=refs,route=route,level=privacy,engine=engine,revision=cfg['revision'])
        is_codex=engine=='codex'
        if is_codex:
            import codex_workbench
            seed['plan']=codex_workbench.plan(self.v,q,data.get('codexModel',''),data.get('codexEffort','auto'))
            result['execution']['reason']=seed['plan']['why']
        result['review']=dict(codex=is_codex,compat=cfg['compat'],target='Codex CLI · ChatGPT' if is_codex else cfg['base']+endpoint.SUFFIX,draft=self.keep('draft',seed),question=mask(q),level=privacy,engine=engine,
                limit=cfg['limit'],model=seed['plan']['model'] if is_codex else cfg['models'][engine],
                refs=refs,excluded=len(result['hits'])-len(refs),enabled=is_codex or cfg['enabled'])
        if is_codex:
            plan=seed['plan']
            result['review']['reasoning']={k:plan[k] for k in ('supported','suggested','choice','tier','effort')}
        return result

    def quote(self,data):
        seed=self.take(data.get('draft'),'draft')
        text=field(data.get('question'),3000)
        if blocked(text):raise ValueError('Question is local-only or sensitive, External sharing blocked.')
        selected=data.get('selected',[])
        if not isinstance(selected,list) or len(selected)>5:raise ValueError('Invalid excerpt.')
        if seed['route']=='ask' and not selected:raise ValueError('Select at least one excerpt to answer from sources.')
        log=dict(epoch=seed['epoch'],q=mask(text),project=seed['project'],route=seed['route'],engine=seed['engine'])
        used=[]
        parts=[]
        indices=set()
        with self.v.connect() as db:
            cfg=config(db)
            if cfg['revision']!=seed['revision']:raise ValueError('Settings changed, Run again.')
            for x in selected:
                i=x.get('index') if isinstance(x,dict) else None
                if type(i)!=int or i not in range(len(seed['refs'])) or i in indices:raise ValueError('Invalid selection.')
                indices.add(i)
                ref=seed['refs'][i]
                if level_of(db,ref)!=ref['level']:raise ValueError('Source changed or expired.')
                part=field(x.get('text'),640)
                if blocked(part):raise ValueError('Excerpt is sensitive or local-only, External sharing blocked.')
                used.append(ref)
                parts.append(mask(part))
            if seed['engine']=='codex':
                import codex_workbench
                body=codex_workbench.payload(seed['plan'],mask(text),parts,
                                             data.get('codexEffort',seed['plan']['choice']))
                level=max([seed['level']]+[r['level'] for r in used])
                ticket=self.keep('send',dict(log=log,body=body,refs=used,revision=cfg['revision'],level=level,
                                             draft=data['draft'],codex=True))
                return dict(ticket=ticket,body=body,level=level,allowed=True,ready=True,codex=True,
                            target='Codex CLI · ChatGPT')
            limit=data.get('limit',cfg['limit'])
            if type(limit)!=int or limit not in LIMITS+(32768,):raise ValueError('Invalid output limit.')
            body=deepseek.payload(seed['engine'],mask(text),parts,limit)
            effort=data.get('effort',body['reasoning_effort'])
            if effort not in (('none','high') if seed['engine']=='deep' else ('none',)):
                raise ValueError('Unsupported reasoning option.')
            body['reasoning_effort']=effort
            if data.get('live') is True:
                body.update(stream=True,stream_options=dict(include_usage=True))
            rate=deepseek.RATES[body['model']]
            body['model']=cfg['models'][seed['engine']]
            if cfg['compat']:
                for k in ('reasoning_effort','stream_options'):body.pop(k,None)
                body['stream']=False
            amount=deepseek.estimate(body,rate)
            spent=totals(db,today())
            allowed=within(cfg,spent,amount)
        try:ready=cfg['enabled'] and bool(self.key(cfg))
        except (ValueError,OSError):ready=False
        level=max([seed['level']]+[r['level'] for r in used])
        ticket=self.keep('send',dict(log=log,body=body,refs=used,amount=amount,rate=rate,revision=cfg['revision'],level=level,
                                     draft=data['draft']))
        return dict(ticket=ticket,body=body,amount=amount,plain_http=cfg['base'].startswith('http://'),target=cfg['base']+endpoint.SUFFIX,custom=cfg['base']!=endpoint.OFFICIAL,level=level,allowed=allowed,ready=ready,
                    remaining=min(cfg['daily']-spent['day'],cfg['monthly']-spent['month']))

    def reserve(self,data):
        with self.lock,self.v.connect(True) as db:
            job=self.take(data.get('ticket'),'send',True)
            # At most one paid call for all previews of this draft.
            self.take(job['draft'],'draft',True)
            cfg=config(db)
            if (not job.get('codex') and not cfg['enabled']) or cfg['revision']!=job['revision']:raise ValueError('Cloud disabled or settings changed.')
            if job['level']==2 and data.get('private') is not True:raise ValueError('Confirm private excerpts separately.')
            if any(level_of(db,r)!=r['level'] for r in job['refs']):raise ValueError('Content changed or expired, Not sent.')
            if job.get('codex'):
                key=self.key(cfg)
                if key and key in job['body']['input']:raise ValueError('Secret detected, Send blocked.')
                return None,job,None,cfg
            if cfg['base'].startswith('http://') and (cfg['approved_http']!=cfg['base'] or data.get('acceptHttp') is not True):
                raise ValueError('Plain HTTP to this address has not been approved, Blocked.')
            date=today()
            if not within(cfg,totals(db,date),job['amount']):raise ValueError('Daily or monthly budget exceeded, Not sent.')
            key=self.key(cfg)
            if not key:raise ValueError('No key for this session, Not sent.')
            if key in deepseek.encode(job['body']).decode():raise ValueError('Secret detected, Send blocked.')
            cursor=db.execute("""INSERT INTO pir_usage(day,stamp,model,amount,status)
                 VALUES(?,?,?,?,?)""",(date,dt.datetime.now().isoformat(timespec='seconds'),
                                       job['body']['model'],job['amount'],'Reserved'))
            ident=cursor.lastrowid
            db.execute('INSERT INTO pir_cloud_detail(id,cap,effort) VALUES (?,?,?)',
                       (ident,job['body']['max_tokens'],job['body'].get('reasoning_effort','none')))
            return ident,job,key,cfg

    def send(self,data,report=None):
        if data.get('confirm') is not True:raise ValueError('Explicit confirmation required for cloud use.')
        ident,job,key,cfg=self.reserve(data)
        result=self.execute(ident,job,key,cfg,report)
        answer_log.capture(self,result,**job['log'],level=job['level'],refs=job['refs'])
        return result

    def execute(self,ident,job,key,cfg,report):
        body=job['body']
        if job.get('codex'):
            import codex_workbench
            result=codex_workbench.invoke(body,report)
            result['effort']=body['effort']
            if job['refs']:
                refs=re.findall(r'\[(\d+)\]',result['answer'])
                if not refs or not set(refs)<={str(i+1) for i in range(len(job['refs']))}:
                    result['warning']='Missing or invalid citations, Check the excerpts.'
            return result
        start=time.monotonic()
        usage=None
        status='Usage unknown'
        end=thinking=None
        warning=''
        answer=''
        try:
            kwargs={} if cfg['base']==endpoint.OFFICIAL else dict(base=cfg['base'])
            if cfg['base'].startswith('http://'):
                kwargs['allow_http']=cfg['approved_http']==cfg['base']
            if report:
                report('connecting',model=body['model'])
                response=deepseek.call(key,body,report,**kwargs)
            else:
                response=deepseek.call(key,body,**kwargs)
            usage=deepseek.charge(body,response,job['rate'])
            end,thinking=deepseek.diagnostics(response)
            answer,warning=deepseek.answer(response)
            answer=answer.replace(key,'[key]')
            if end=='length':status='Truncated'
            elif end=='interrupted':status='Interrupted, Partial answer'
            elif usage:status='Done'
            if job['refs']:
                refs=re.findall(r'\[(\d+)\]',answer)
                if not refs or not set(refs)<={str(i+1) for i in range(len(job['refs']))}:
                    warning+=' Missing or invalid citations, Check the excerpts.'
        except deepseek.Failure as exc:
            warning=str(exc)+'. No automatic retry.'
            if not exc.uncertain:usage=(0,0,0)
            status='Failed' if usage else 'Usage unknown'
            if end=='length':status='Limit reached without an answer'
            elif end is not None:status='No answer'
        if end=='interrupted' and not answer:status='Stream ended without an answer'
        if end=='length':
            if usage and usage[1]>=body['max_tokens']:
                warning+=' Output limit reached.'
                if thinking==usage[1]:warning+=' All output tokens went to reasoning.'
            else:warning+=' Output or context limit may have been reached.'
            warning+=' Try again, Increase the limit or shorten the task. Sending again requires confirmation, Additional charges may apply.'
        elapsed=round((time.monotonic()-start)*1000)
        a,b,billed=usage or (None,None,job['amount'])
        if not usage:warning+=' Usage unavailable, Estimated cost remains reserved.'
        with self.v.connect(True) as db:
            db.execute('UPDATE pir_usage SET amount=?,input=?,output=?,elapsed=?,status=? WHERE id=?',
                       (billed,a,b,elapsed,status,ident))
            db.execute('UPDATE pir_cloud_detail SET ended=?,reasoning=? WHERE id=?',(end,thinking,ident))
        model=body['model']
        fallback=False
        local_ms=None
        if not answer and cfg['fallback']:
            local=self.v.settings()['answer']
            if local and len(body['messages'][1]['content'])<=3100:
                local_start=time.monotonic()
                if report:report('local',model=local,reason=warning,cloud_ms=elapsed)
                try:
                    answer=router.generate(local,body['messages'][0]['content'],body['messages'][1]['content'])
                    fallback=True
                    model=local
                    warning+=' Local model used the same reviewed text.'
                except router.ModelError:warning+=' Local model also unavailable.'
                local_ms=round((time.monotonic()-local_start)*1000)
            else:warning+=' Local model missing or context too long.'
        return dict(answer=answer,model=model,warning=warning,amount=billed,input=a,output=b,ms=elapsed,
                    local_ms=local_ms,cap=body['max_tokens'],effort=body.get('reasoning_effort','none'),ended=end,reasoning=thinking,
                    cloud_model=body['model'],status=status,fallback=fallback,used=len(job['refs']))
