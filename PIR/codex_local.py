"""Small offline classifier and text budget for PIR. No model downloads or API calls."""
import math
import re
import unicodedata
from collections import Counter
from functools import lru_cache
from vault import field, tokens

# A small editable nearest-examples model. Ambiguous prompts stay on standard.
SAMPLES = {
 'light': ['翻译这段文字为英文','润色这句话','修改按钮文案','修正 README 的错别字','简短解释这个参数','列出目录名称','给函数补充注释','用一句话概括','调整字体颜色','格式化这段 JSON','summarize in one line','translate this text','fix typo in readme','add comments to a function','rename a variable'],
 'standard':['实现搜索功能并写测试','修复单元测试报错','分析代码给出改进建议','优化现有页面布局','为接口写使用文档','本地调试 Python 脚本','帮我添加一个新页面','根据文档回答问题','debug a failing test','implement a new endpoint','review this pull request','write a parser'],
 'deep':['设计整个项目的架构','分析并发场景下偶发的数据丢失','严格证明算法的时间复杂度','跨模块重构并验证向后兼容','分析分布式系统死锁','规划生产数据库迁移与回滚','排查内存泄漏并验证根因','设计完整的权限管理系统','diagnose a race condition','design a distributed system','prove correctness of the algorithm','refactor multiple modules without regressions']
}
LABELS={'local':'Local only','light':'Light','standard':'Standard','deep':'Deep'}
SENSITIVE=re.compile(r'(?i)(?:\b(?:sk|ghp|github_pat|xox[baprs])[-_][a-z0-9_-]{10,}|-----BEGIN [^\n]*PRIVATE KEY|(?:api[-_ ]?key|password|passwd|cookie|token|secret|密码|密钥|PIR_GRANT)\s*[:=：]\s*\S+|bearer\s+\S{8,}|127\.0\.0\.1:\d+/\S*#\S+)')

def features(text):
    s=unicodedata.normalize('NFKC',text).casefold()
    parts=re.findall(r'[a-z0-9]+|[\u3400-\u9fff]+',s)
    return Counter(x for part in parts for x in (
        [part] if part.isascii() else [part[i:i+n] for n in (2,3) for i in range(len(part)-n+1)]))

@lru_cache(maxsize=1)
def examples():
    rows=[(tier,features(x)) for tier,xs in SAMPLES.items() for x in xs]
    df=Counter(k for _,v in rows for k in v)
    return rows,{k:1+math.log((1+len(rows))/(1+n)) for k,n in df.items()}

def classify_detail(q):
    q=field(q,6000)
    s=q.casefold()
    if re.match(r'^/(find|recall|local)(?:\s|$)',s):
        return 'local','Local search requested','local'
    if SENSITIVE.search(q):
        return 'local','Possible credentials, Launch blocked. Redact first','blocked'
    if re.search(r'架构|并发|死锁|竞态|权限|安全审计|严格证明|迁移.{0,12}(数据|库|回滚)|数据.{0,8}(迁移|损坏|丢失)|跨(模块|服务|仓库)|全量重构|分布式|race condition|deadlock|architecture|security audit|prove\b|multi.service|migration',s):
        return 'deep','Complex reasoning or high-impact change','deep_rule'
    if len(q)>1600:return 'standard','Long input kept at Standard','long'
    if re.search(r'(修复|实现|开发|测试|重构|debug|implement|refactor|fix bug|复盘|retrospective|(?:unit|integration|regression) tests?\b)',s) and not re.search(r'错别字|拼写|typo',s):
        return 'standard','Code changes or verification','code'
    if re.search(r'错别字|拼写|一句话|润色|翻译|改文案|补.{0,3}注释|translate\b|typo\b',s) and len(q)<360:
        return 'light','Short text or small edit','light_rule'
    rows,weights=examples()
    v=features(q)
    def size(a):return math.sqrt(sum((n*weights.get(k,3))**2 for k,n in a.items())) or 1
    norm=size(v)
    scores=Counter()
    for tier,r in rows:
        sim=sum(v[k]*n*weights[k]**2 for k,n in r.items())/(norm*size(r))
        scores[tier]=max(scores[tier],sim)
    (best,score),(_,other)=scores.most_common(2)
    if score<.26 or score-other<.09:return 'standard','Low similarity, Keeping Standard','ambiguous'
    return best,'Local nearest match','near'

def classify(q):
    return classify_detail(q)[:2]

def shorten(s,q,cap):
    # Keep the densest window around matching terms, including hits at the tail.
    if len(s)<=cap:return 0,s
    folded=s.lower()
    words=list(dict.fromkeys(w for w in tokens(q) if len(w)>1))[:48]
    hits=[(pos,len(w)) for w in [q.lower()]+words if (pos:=folded.find(w))>=0]
    if not hits:return 0,s[:cap]
    def weight(i):return sum(n for p,n in hits if i<=p<i+cap)
    starts=[min(len(s)-cap,max(0,p-cap//4)) for p,_ in hits]
    start=max(starts,key=weight)
    return start,s[start:start+cap]

def compact(db,grant,q,budget=480,kind=''):
    from mcp_bridge import execute
    q=field(q,500)
    if type(budget)!=int or not 100<=budget<=1200:raise ValueError('Context budget must be 100 to 1200 chars.')
    groups=[]
    for k,tool in [('memory','pir_recall'),('doc','pir_search')]:
        if grant['scope'] not in ('both',k) or (kind and kind!=k):continue
        groups.append(execute(db,grant,tool,dict(query=q,limit=3))['hits'])
    unique=set()
    chosen=[]
    for i in range(3):
        for rows in groups:
            if i>=len(rows):continue
            row=rows[i]
            key=''.join(row['snippet'].split()).casefold()
            if not key or key in unique:continue
            unique.add(key)
            chosen.append(row)
    rows=chosen[:min(3,max(1,budget//80))]
    left=budget
    out=[]
    for i,r in enumerate(rows):
        delta,text=shorten(r['snippet'],q,left//(len(rows)-i))
        left-=len(text)
        out.append(dict(id=r['id'],rev=r['rev'],kind=r['kind'],title=r['title'][:60],
                        offset=r['pos']+delta,text=text))
    return dict(hits=out,chars=budget-left)

def preview(store,data):
    q=field(data.get('query'),6000)
    import codex_ollama
    r=codex_ollama.decide(store,q)
    result=dict(r,label=LABELS[r['tier']],reason=codex_ollama.describe(r),hits=[],chars=0)
    proj=field(data.get('project',''),50,False)
    if not proj or SENSITIVE.search(q):return result
    match=re.match(r'^/(find|recall|local)(?:\s|$)',q,re.I)
    kind={'find':'doc','recall':'memory'}.get(match[1].lower(),'') if match else ''
    words=field(data.get('keywords',''),500,False) or (q[match.end():] if match else q)[:500]
    with store.connect() as db:
        result.update(compact(db,dict(project=proj,scope='both'),words,data.get('budget',480),kind))
    return result
