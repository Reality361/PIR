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
    if not valid_levels(values):raise ValueError('Invalid privacy settings.')
    return values


def privacy(store, data=None):
    if data is None:
        with store.connect() as db:return levels(db)
    changes=data.get('values')
    if (data.get('confirm') is not True or not isinstance(changes,dict) or not changes
            or not valid_levels({**DEFAULTS,**changes})):
        raise ValueError('Confirm default level, Expected L0 through L3.')
    with store.connect(True) as db:
        old=levels(db)
        if data.get('previous')!=old:raise ValueError('Default changed elsewhere, Refresh and retry.')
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
    if data.get('confirm') is not True:raise ValueError('Confirm local model settings.')
    previous=data.get('previous')
    if previous!=current(store):raise ValueError('Settings changed, Reload before saving.')
    mode=data.get('mode')
    follow=data.get('follow')
    if mode not in codex_ollama.MODES or type(follow)!=bool:
        raise ValueError('Choose Codex Routing strategy.')
    answer=field(data.get('answer'),150,False)
    embed=field(data.get('embed'),150,False)
    follow=follow and mode!='off'
    if follow and not answer:raise ValueError('Choose a local answer model, or use a dedicated router or offline rules.')
    model='' if mode=='off' else answer if follow else field(data.get('model'),150)
    recheck=data.get('checkSame') is True
    if answer and (answer!=previous['answer'] or recheck):router.verify(answer)
    change_embed=embed!=previous['embed']
    if change_embed and previous['embed'] and data.get('resetIndex') is not True:
        raise ValueError('Changing embedding models requires clearing existing vectors.')
    vector=semantic.validated(embed) if change_embed or (recheck and embed) else None
    if vector and previous['fingerprint'] and vector['fingerprint']!=previous['fingerprint'] and data.get('resetIndex') is not True:
        raise ValueError('Embedding version changed, Confirm and rebuild the index.')
    route=dict(mode=mode,model=model)
    if follow:route['follow']=True
    if mode!='off' and (recheck or (mode,model,follow)!=(previous['mode'],previous['model'],previous['follow'])):
        codex_ollama.validate_model(model)
    with store.connect(True) as db:
        if snapshot(store,db)!=previous:raise ValueError('Settings changed during detection, No changes made. Reload.')
        local=store.config(db)
        local.update(answer=answer)
        if vector:local.update(vector)
        store.write_config(db,local)
        db.execute("INSERT OR REPLACE INTO config VALUES('codex_router',?)",(json.dumps(route),))
        return snapshot(store,db)
