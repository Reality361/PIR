"""Self-contained measurements. No user database access or persistent results."""
import json
import math
import statistics
import tempfile
import time
from pathlib import Path
import router
import semantic
import retrieval
from vault import Vault

ROOT=Path(__file__).resolve().parent


def read(name):
    return json.loads((ROOT/name).read_text(encoding='utf-8-sig'))


def evaluate(name,vault):
    counts=[]
    correct=defer=0
    for label,questions in read(name).items():
        for q in questions:
            t=time.perf_counter()
            r=router.route_only(vault,q)
            counts.append(1000*(time.perf_counter()-t))
            correct+=label==r['route']
            defer+=r['route']=='clarify'
            if 'fallback' in r['reason']:
                raise router.ModelError(r['reason'])
            if label!=r['route']:
                print(' ',label,'->',r['route'],q)
    n=len(counts)
    print(f'{name}   correct {correct}/{n}   clarify {defer}   wrong {n-defer-correct}   '
          f'P50 {statistics.median(counts):.2f} ms   P95 {sorted(counts)[math.ceil(.95*n)-1]:.2f} ms')


def run(vectors=False):
    print('PIR 0.4.2 | synthetic tests | clarify counted as not correct')
    with tempfile.TemporaryDirectory() as tmp:
        vault=Vault(Path(tmp)/'benchmark.db')
        # Fixed policy examples with a clean, offline vault. No model or credentials.
        checks=read('engine24.json')
        for goal,questions in checks.items():
            correct=0
            for question in questions:
                result=vault.cloud.run(dict(query=question,engine='auto'))
                engine=result['execution']['engine']
                if engine==goal:correct+=1
                else:print(' ',goal,'->',engine,question)
            print(f'Engine recommendation {goal}: {correct}/{len(questions)}')
        cfg=vault.settings()
        if vectors:
            cfg=vault.settings(semantic.validated(semantic.RECOMMENDED))
            print('Local model',cfg['fingerprint'],'dimensions',cfg['dim'])
            print('Prototype smoke check',semantic.intent(cfg,'请替我做一首短诗'))
        for name in ('regression50.json','check30.json'):
            evaluate(name,vault)
        for dataset in ('probe.json','paraphrase.json'):
            print('Retrieval set',dataset)
            vault=Vault(Path(tmp)/(dataset+'.db'))
            vault.settings(cfg)
            rows=read(dataset)
            pairs=[(vault.save(dict(kind='memory',title=title,body=body)),q) for title,body,q in rows]
            if vectors:
                while True:
                    x=semantic.build(vault)
                    if x['ready']==x['total']:
                        break
            def hybrid(q):
                hits,warn=retrieval.search(vault,q,'','memory',cfg)
                if warn:
                    raise router.ModelError(warn)
                return hits
            methods={'BM25':vault.search,'BM25+aliases'+('+embedding' if vectors else ''):hybrid}
            if vectors:
                methods['embedding']=lambda q:semantic.nearest(vault,cfg,q,'','memory')
            for method,fn in methods.items():
                ranks=[]
                for target,q in pairs:
                    ids=[h['id'] for h in fn(q)]
                    ranks.append(ids.index(target)+1 if target in ids else 999)
                print(f'{method}  Hit@1 {ranks.count(1)}/{len(pairs)}   Hit@3 {sum(i<=3 for i in ranks)}/{len(pairs)}')
        print('Synthetic, curated examples only. No answer-quality score. No user data used.')
