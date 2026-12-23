"""Workbench defaults and the shared Ollama configuration. No network on read."""
import json
import codex_ollama
import router
import semantic
from vault import field

DEFAULTS=dict(question=2,memory=2,doc=2,importLevel=3,agent=2)


def valid_levels(values):
    return (isinstance(values,dict) and values.keys()==DEFAULTS.keys()
            and all(type(v) is int and 0<=v<=3 for v in values.values()) and values['agent']<=2)


def levels(db):
    row=db.execute("SELECT v FROM config WHERE k='workbench_privacy'").fetchone()
    if not row:return DEFAULTS.copy()
    values=json.loads(row[0])
    if not valid_levels(values):raise ValueError('隐私设置格式异常。')
    return values


def privacy(store, data=None):
    if data is None:
        with store.connect() as db:return levels(db)
    changes=data.get('values')
    if (data.get('confirm') is not True or not isinstance(changes,dict) or not changes
            or not valid_levels({**DEFAULTS,**changes})):
        raise ValueError('请确认默认等级，取值应为 L0 至 L3。')
    with store.connect(True) as db:
        old=levels(db)
        if data.get('previous')!=old:raise ValueError('默认等级已在其他页面修改，请刷新后再试。')
        result={**old,**changes}
        db.execute("INSERT OR REPLACE INTO config VALUES('workbench_privacy',?)",(json.dumps(result),))
    return result


def catalog():
    # A single list for all three roles. Only inspect metadata, never run inference.
    names=router.models()
    chat=[]
    vector=[]
    skipped=0
    for name in dict.fromkeys(names):
        try:
            info=router.request('show',{'model':name},5)
        except router.ModelError:
            skipped+=1
            continue
        caps=info.get('capabilities')
        if not info.get('model_info') or info.get('remote_model') or info.get('remote_host') or not isinstance(caps,list):
            skipped+=1
            continue
        if 'completion' in caps:chat.append(name)
        if 'embedding' in caps:vector.append(name)
    return dict(chat=chat,vector=vector,skipped=skipped)


def snapshot(store,db):
    local=store.config(db)
    route=codex_ollama.read_config(db)
    return dict(answer=local['answer'],embed=local['embed'],fingerprint=local['fingerprint'],
                mode=route['mode'],model=route['model'],follow=route.get('follow',False))


def current(store):
    with store.connect() as db:return snapshot(store,db)


def configure(store,data):
    # Optimistic check before expensive local probes, then compare again inside the transaction.
    if data.get('confirm') is not True:raise ValueError('请确认保存本机模型。')
    previous=data.get('previous')
    if previous!=current(store):raise ValueError('配置已变更，请重新读取后再保存。')
    mode=data.get('mode')
    follow=data.get('follow')
    if mode not in codex_ollama.MODES or type(follow)!=bool:
        raise ValueError('请选择 Codex 路由策略。')
    answer=field(data.get('answer'),150,False)
    embed=field(data.get('embed'),150,False)
    follow=follow and mode!='off'
    if follow and not answer:raise ValueError('请先选本机回答模型，或将任务分档改为独立模型或离线规则。')
    model='' if mode=='off' else answer if follow else field(data.get('model'),150)
    recheck=data.get('checkSame') is True
    if answer and (answer!=previous['answer'] or recheck):router.verify(answer)
    change_embed=embed!=previous['embed']
    if change_embed and previous['embed'] and data.get('resetIndex') is not True:
        raise ValueError('换用向量模型需要确认清除旧向量。')
    vector=semantic.validated(embed) if change_embed or (recheck and embed) else None
    if vector and previous['fingerprint'] and vector['fingerprint']!=previous['fingerprint'] and data.get('resetIndex') is not True:
        raise ValueError('向量模型版本已更换，请确认后再重新生成索引。')
    route=dict(mode=mode,model=model)
    if follow:route['follow']=True
    if mode!='off' and (recheck or (mode,model,follow)!=(previous['mode'],previous['model'],previous['follow'])):
        codex_ollama.validate_model(model)
    with store.connect(True) as db:
        if snapshot(store,db)!=previous:raise ValueError('检测期间配置已变更，未覆盖。请重新读取。')
        local=store.config(db)
        local.update(answer=answer)
        if vector:local.update(vector)
        store.write_config(db,local)
        db.execute("INSERT OR REPLACE INTO config VALUES('codex_router',?)",(json.dumps(route),))
        return snapshot(store,db)
