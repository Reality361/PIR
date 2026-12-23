"""Local Ollama embeddings. No files scanned, no model pulls, no query log."""
from array import array
from functools import lru_cache
import heapq
import math
import re
import threading
import router
from vault import today, field

BATCH = 6
INDEX_LOCK = threading.Lock()
MIN_SCORE = .55  # engineering defaults, not calibrated probabilities
RECOMMENDED = 'qwen3-embedding:0.6b'


def identify(name):
    tags = router.request('tags').get('models')
    if not isinstance(tags,list) or 'cloud' in name.lower() or not re.fullmatch(r'[a-zA-Z0-9._:/-]{1,150}',name):
        raise router.ModelError('Cannot verify local embedding model.')
    tag=next((x for x in tags if isinstance(x,dict) and x.get('name')==name),{})
    digest=tag.get('digest')
    if (not isinstance(digest,str) or not re.fullmatch(r'(?:sha256:)?[a-fA-F0-9]{64}',digest)
            or tag.get('remote_host') or tag.get('remote_model')):
        raise router.ModelError('No verified local embedding model. Check Model.cmd or Semantic.cmd.')
    info=router.request('show',{'model':name},15)
    caps=info.get('capabilities')
    if (not info.get('model_info') or info.get('remote_host') or info.get('remote_model')
            or not isinstance(caps,list) or 'embedding' not in caps):
        raise router.ModelError('Choose a model supporting embedding locally.')
    return 'v1/'+name+'@'+digest


def embed(cfg, texts):
    name=cfg['embed']
    if not name or not texts or len(texts)>BATCH or identify(name)!=cfg['fingerprint']:
        raise router.ModelError('Embedding model changed, Save settings and rebuild the index.')
    res=router.request('embed',dict(model=name,input=texts,truncate=False,
                                   options={'num_ctx':4096}),120)
    rows=res.get('embeddings')
    if not isinstance(rows,list) or len(rows)!=len(texts):
        raise router.ModelError('Unexpected vector count.')
    vectors=[]
    dim=cfg['dim']
    for raw in rows:
        if (not isinstance(raw,list) or not 2<=len(raw)<=8192 or (dim and len(raw)!=dim)
            or any(type(v) not in (float,int) or not -1e6<v<1e6 for v in raw)):
            raise router.ModelError('Invalid vector dimensions or values.')
        length=math.hypot(*raw)
        if length<1e-10:
            raise router.ModelError('Invalid zero vector.')
        dim=len(raw)
        vectors.append(array('f',(v/length for v in raw)))
    return vectors


def validated(name):
    name=field(name,150,False)
    cfg=dict(embed=name, fingerprint=identify(name) if name else '',dim=0)
    if name:
        cfg['dim']=len(embed(cfg,['Local embedding test'])[0])
    return cfg


def dot(a,b):
    if len(a)!=len(b):
        raise router.ModelError('Invalid index dimensions. Clear embeddings and rebuild.')
    return sum(map(float.__mul__,a,b))


# No user content in the prototype cache.
PROTOTYPES = {
 'chat':('怎么编写程序','帮我写一段介绍','教我一个新概念','translate this sentence','help me solve a puzzle'),
 'recall':('过去我的个人选择','我通常用什么','我为自己定的目标','what were my preferences','recall my plans'),
 'find':('找到文件的位置','找出笔记里的原句','列出有关资源','locate a saved document','look up an old note'),
 'ask':('用文档中的内容作答','比较资料异同','从记录里提炼结论','summarize a report','answer from my files'),
 'draft':('保存一条新记忆','请记下我的习惯','记住这件事','store a new fact','remember my decision')
}


@lru_cache(maxsize=2)
def prototypes(name,fp,dim):
    cfg=dict(embed=name,fingerprint=fp,dim=dim)
    pairs=[(r,s) for r,ss in PROTOTYPES.items() for s in ss]
    vectors=[]
    for i in range(0,len(pairs),BATCH):
        vectors.extend(embed(cfg,[s for _,s in pairs[i:i+BATCH]]))
    return tuple((pair[0],v) for pair,v in zip(pairs,vectors))


def intent(cfg,q):
    vec=embed(cfg,[q])[0]
    ranks={r:[] for r in PROTOTYPES}
    for r,v in prototypes(cfg['embed'],cfg['fingerprint'],cfg['dim']):
        ranks[r].append(dot(vec,v))
    scores=sorted(((sum(sorted(vals)[-2:])/2,k) for k,vals in ranks.items()),reverse=True)
    score,route=scores[0]
    margin=score-scores[1][0]
    return route,score,margin


PENDING=""" FROM idx x JOIN pir_now i ON i.id=x.id
 LEFT JOIN pir_vector v ON v.id=i.id AND v.rev=i.rev AND v.pos=x.offset_ AND v.model=?
 WHERE (i.expires='' OR i.expires>=?) """


def status(vault):
    with vault.connect() as db:
        cfg=vault.config(db)
        total,ready=db.execute('SELECT count(*),count(v.id)'+PENDING,
                               (cfg['fingerprint'],today())).fetchone()
        return dict(total=total,ready=ready,enabled=bool(cfg['embed']))


def clear(vault):
    with INDEX_LOCK, vault.connect(True) as db:
        db.execute('DELETE FROM pir_vector')


def build(vault):
    """Incremental and interruptible. Do not hold a DB transaction during inference."""
    if not INDEX_LOCK.acquire(False):
        raise ValueError('Index build in progress, Try again later.')
    try:
        with vault.connect() as db:
            cfg=vault.config(db)
            if not cfg['embed']:
                raise ValueError('Enable a local embedding model first.')
            rows=db.execute('SELECT i.id,i.rev,x.offset_,i.title,substr(i.body,x.offset_+1,640)'
                            +PENDING+' AND v.id IS NULL LIMIT ?',
                            (cfg['fingerprint'],today(),BATCH)).fetchall()
        if rows:
            vectors=embed(cfg,[r[3]+'\n'+r[4] for r in rows])
            with vault.connect(True) as db:
                if vault.config(db)['fingerprint']!=cfg['fingerprint']:
                    raise ValueError('Settings updated, Rebuild the index.')
                for (key,rev,pos,_,_),v in zip(rows,vectors):
                    db.execute("""INSERT OR REPLACE INTO pir_vector
                        SELECT id,rev,?,?,? FROM pir_now WHERE id=? AND rev=?
                        AND (expires='' OR expires>=?)""",
                        (pos,cfg['fingerprint'],v.tobytes(),key,rev,today()))
        return status(vault)
    finally:
        INDEX_LOCK.release()


def nearest(vault,cfg,q,project,kind):
    filt=""" FROM pir_vector v JOIN pir_now i ON i.id=v.id AND i.rev=v.rev
          WHERE v.model=? AND (i.expires='' OR i.expires>=?)
          AND (?='' OR i.project=?) AND (?='' OR i.kind=?) """
    args=(cfg['fingerprint'],today(),project,project,kind,kind)
    with vault.connect() as db:
        if not db.execute('SELECT 1'+filt+' LIMIT 1',args).fetchone():
            return []
    query=embed(cfg,[q])[0]
    with vault.connect() as db:
        if vault.config(db)['fingerprint']!=cfg['fingerprint']:
            raise router.ModelError('Semantic settings changed.')
        rows=db.execute('SELECT v.id,v.rev,v.pos,v.vec'+filt,args)
        best=heapq.nlargest(20,((dot(query,array('f',blob)),key,rev,pos)
                               for key,rev,pos,blob in rows))
        out=[]
        for sim,key,rev,pos in best:
            if sim<MIN_SCORE:
                break
            h=dict(db.execute("""SELECT id,rev,kind,title,project,category,source,updated,
                        ? AS pos,substr(body,?+1,640) AS snippet FROM pir_now WHERE id=?""",
                              (pos,pos,key)).fetchone())
            h['similarity']=round(sim,4)
            out.append(h)
        return out
