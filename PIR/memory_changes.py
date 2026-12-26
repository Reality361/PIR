"""Transactional Codex writes and user-controlled undo for permanent memories."""
import datetime as dt
import json

from codex_local import SENSITIVE
from vault import Vault

REPORT='Report every actual creation, update and deletion to the user. Include the action, project, title, record ID and operation ID. Report failures accurately.'
EDITABLE=('project','title','body','category','starts','expires','slot','privacy','source')
WRITE_TOOLS={'pir_create_memory','pir_update_memory','pir_delete_memory'}


class Conflict(ValueError):
    pass


def writable_record(db,key):
    try:
        item=Vault.lookup(db,key)
    except ValueError:
        raise PermissionError from None
    if item['kind']!='memory' or item['privacy']==3:raise PermissionError
    return item


def mutate(db,grant,name,args):
    action=name.removeprefix('pir_').removesuffix('_memory')
    before=writable_record(db,args['id']) if action!='create' else None
    if before and before['rev']!=args['rev']:raise Conflict('Record revision changed. List memories again.')
    if action=='delete':
        key=before['id']
        Vault.remove(db,key)
        after=None
    else:
        fields={k:args[k] for k in EDITABLE if args.get(k) is not None}
        if not fields:raise Conflict('Supply at least one field to update.')
        if any(SENSITIVE.search(fields.get(k,'')) for k in ('title','body','source','slot')):
            raise Conflict('Possible credentials in memory fields.')
        item=dict(before or dict(kind='memory',source='Codex · '+grant['label']),**fields)
        key=Vault.put(db,item,allow_void=True)
        after=Vault.lookup(db,key)
    record=after or before
    def snapshot(item):
        return json.dumps(item,ensure_ascii=False) if item else None
    op=db.execute("""INSERT INTO pir_memory_log
        (grant_id,label,action,record_id,project,title,before_item,after_item,stamp)
        VALUES(?,?,?,?,?,?,?,?,?)""",(grant['grant_id'],grant['label'],action,key,record['project'],
         record['title'],snapshot(before),snapshot(after),dt.datetime.now(dt.timezone.utc).isoformat())).lastrowid
    return dict(status='applied',action=action,id=key,rev=record['rev'],project=record['project'],
                title=record['title'],operation_id=op,report=REPORT)


def listing(db,args):
    return [dict(row) for row in db.execute("""SELECT i.id,i.rev,i.project,i.title,i.category,i.expires,
        coalesce(p.level,2) privacy,substr(i.body,1,300) excerpt
        FROM item i LEFT JOIN pir_privacy p ON p.id=i.id
        WHERE i.kind='memory' AND coalesce(p.level,2)<3
          AND (? IS NULL OR i.project=?) AND i.id>? ORDER BY i.id LIMIT ?""",
        (args['project'],args['project'],args['after'] or '',args['limit']+1))]


def history(store,before=None):
    if before is not None and (type(before) is not int or not 0<before<2**63):
        raise ValueError('Invalid operation ID.')
    with store.connect() as db:
        rows=db.execute("""SELECT id,label,action,record_id,project,title,stamp,undone
            FROM pir_memory_log WHERE (? IS NULL OR id<?) ORDER BY id DESC LIMIT 51""",
            (before,before)).fetchall()
        return dict(operations=[dict(row) for row in rows[:50]],next=rows[49]['id'] if len(rows)>50 else None)


def undo(store,op):
    if type(op) is not int or not 0<op<2**63:raise ValueError('Invalid operation ID.')
    with store.connect(True) as db:
        row=db.execute("""SELECT l.*,coalesce(s.item,l.after_item) expected_item
            FROM pir_memory_log l LEFT JOIN pir_memory_undo_state s ON s.operation_id=l.id
            WHERE l.id=? AND l.undone IS NULL""",(op,)).fetchone()
        if not row:raise ValueError('Operation missing or already undone.')
        before=json.loads(row['before_item']) if row['before_item'] else None
        after=json.loads(row['expected_item']) if row['expected_item'] else None
        key=row['record_id']
        current=Vault.lookup(db,key) if db.execute('SELECT 1 FROM item WHERE id=?',(key,)).fetchone() else None
        if current!=after:raise ValueError('Memory has changed since this operation. Undo the later change first.')
        if before is None:
            Vault.remove(db,key)
            restored=None
        elif current is None:
            Vault.put(db,dict(before,id=None),allow_void=True,revive=(key,before['rev']+1))
            restored=Vault.lookup(db,key)
        else:
            Vault.put(db,dict(before,rev=current['rev']),allow_void=True)
            restored=Vault.lookup(db,key)
        db.execute('UPDATE pir_memory_log SET undone=? WHERE id=?',
                   (dt.datetime.now(dt.timezone.utc).isoformat(),op))
        db.execute('DELETE FROM pir_memory_undo_state WHERE operation_id=?',(op,))
        if before:
            # Restore the predecessor's undo eligibility only when its exact result was our input.
            db.execute("""INSERT OR REPLACE INTO pir_memory_undo_state
                SELECT l.id,? FROM pir_memory_log l LEFT JOIN pir_memory_undo_state s ON s.operation_id=l.id
                WHERE l.record_id=? AND l.id<? AND l.undone IS NULL AND coalesce(s.item,l.after_item)=?
                ORDER BY l.id DESC LIMIT 1""",(json.dumps(restored,ensure_ascii=False),key,op,row['before_item']))
        return dict(status='undone',operation_id=op,id=key)
