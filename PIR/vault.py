"""Local PIR records, indexes, permissions and change history."""
import collections
import contextlib
import datetime as dt
import json
import pathlib
import re
import sqlite3
import unicodedata
import uuid

KINDS = ('doc', 'memory')
CATS = ('偏好', '事实', '项目', '决定', '其他')
LIMIT = 500_000
STOP = set('我 的 了 是 呢 吗 在 和 及 与 可以 什么 怎么 如何 为什么 需要 帮我 查找 我的 哪些 多少 这个 那个 一下 资料 搜索 请问 知识 笔记 根据 记忆 问题 the a to i how is are my for about what where find search in on of'.split())


def field(v, n, required=True):
    if not isinstance(v, str) or '\x00' in v or len(v) > n or (required and not v.strip()):
        raise ValueError(f'Enter text up to {n} characters, Check input.')
    try:
        v.encode()
    except UnicodeError:
        raise ValueError('Invalid text encoding, Use UTF-8.') from None
    return v.strip()


def tokens(s):
    s = unicodedata.normalize('NFKC', s).casefold()
    for term in re.findall(r'[\u3400-\u9fff]+|[a-z0-9]+(?:\+\+|#)?|[^\W_]+', s):
        if '\u3400' <= term[0] <= '\u9fff':
            for size in (1, 2):
                for k in range(len(term)-size+1):
                    word = term[k:k+size]
                    if word not in STOP:
                        yield word
        elif term not in STOP:
            yield term.replace('+', 'plus').replace('#','sharp')


def chunks(body):
    for start in range(0, len(body), 540):
        yield start, body[start:start+640]
        if start + 640 >= len(body):
            break


def day(value):
    value=field(value,10)
    try:
        if dt.date.fromisoformat(value).isoformat()==value:return value
    except ValueError:
        pass
    raise ValueError('Use the date format YYYY-MM-DD.')


def validate(x,allow_void=False):
    if not isinstance(x, dict) or x.get('kind') not in KINDS:
        raise ValueError('Invalid record type.')
    privacy=x.get('privacy',2)
    if type(privacy)!=int or not 0<=privacy<=3:raise ValueError('Privacy level must be L0 through L3.')
    k = x['kind']
    cat = x.get('category', '事实') if k == 'memory' else '文档'
    if k == 'memory' and cat not in CATS:
        raise ValueError('Invalid memory category.')
    expires = field(x.get('expires', ''), 10, False) if k == 'memory' else ''
    if expires: day(expires)
    starts=field(x.get('starts',today()),10,False) if k=='memory' else ''
    if starts:day(starts)
    if expires and starts>expires and 'starts' not in x:
        starts=''
    voided=int(bool(x.get('voided'))) if allow_void and k=='memory' else 0
    if expires and starts>expires and not voided:
        raise ValueError('Start date must precede or equal the expiration date.')
    topic=field(x.get('slot',''),64,False) if k=='memory' else ''
    return dict(kind=k,privacy=privacy,starts=starts,slot=topic,voided=voided,title=field(x.get('title'), 150),
                body=field(x.get('body'), LIMIT if k == 'doc' else 3000),
                project=field(x.get('project','个人'), 50),
                category=cat, expires=expires,
                source=field(x.get('source','Manual entry'), 250))


def today():
    return dt.date.today().isoformat()


class Vault:
    standalone=False

    def __init__(self, path):
        self.path = pathlib.Path(path)
        self.path.parent.mkdir(exist_ok=True, parents=True)
        with self.connect() as db:
            if db.execute('PRAGMA user_version').fetchone()[0] not in (0, 1):
                raise ValueError('Newer database version, Upgrade PIR.')
            db.executescript("""
                CREATE TABLE IF NOT EXISTS item(
                  id TEXT PRIMARY KEY, kind TEXT, title TEXT, body TEXT, project TEXT,
                  category TEXT, expires TEXT, source TEXT, updated TEXT, rev INTEGER,
                  UNIQUE(project,kind,title));
                CREATE VIRTUAL TABLE IF NOT EXISTS idx USING fts5(
                  id UNINDEXED, offset_ UNINDEXED, title, text_);
                CREATE TABLE IF NOT EXISTS config(k TEXT PRIMARY KEY,v TEXT);
                CREATE TABLE IF NOT EXISTS pir_vector(
                  id TEXT, rev INTEGER, pos INTEGER, model TEXT, vec BLOB NOT NULL,
                  PRIMARY KEY(id,rev,pos,model)) WITHOUT ROWID;
                CREATE TRIGGER IF NOT EXISTS pir_clear_vectors AFTER DELETE ON item
                  BEGIN DELETE FROM pir_vector WHERE id=OLD.id; END;
                CREATE TABLE IF NOT EXISTS pir_choice(
                  id TEXT PRIMARY KEY, scope TEXT NOT NULL, question TEXT NOT NULL,
                  route TEXT NOT NULL, UNIQUE(scope,question));
                CREATE TABLE IF NOT EXISTS pir_span(id TEXT PRIMARY KEY,starts TEXT,slot TEXT,voided INTEGER);
                CREATE TABLE IF NOT EXISTS pir_versions(id TEXT,rev INTEGER,snapshot TEXT,changed TEXT,PRIMARY KEY(id,rev));
                CREATE TABLE IF NOT EXISTS pir_access(id TEXT PRIMARY KEY,hash TEXT UNIQUE,label TEXT,project TEXT,scope TEXT,expires TEXT);
                CREATE TABLE IF NOT EXISTS pir_auto(path TEXT PRIMARY KEY,gid TEXT,capture INTEGER,level INTEGER,budget INTEGER,enabled INTEGER);
                CREATE TABLE IF NOT EXISTS pir_auto_turn(path TEXT,ticket TEXT,stamp TEXT,PRIMARY KEY(path,ticket));
                CREATE TABLE IF NOT EXISTS pir_auto_log(path TEXT,stamp TEXT,event TEXT,hits INTEGER,chars INTEGER,status TEXT);
                CREATE TRIGGER IF NOT EXISTS pir_auto_end AFTER DELETE ON pir_access
                    BEGIN DELETE FROM pir_auto WHERE gid=OLD.id; END;
                CREATE TRIGGER IF NOT EXISTS pir_auto_clean AFTER DELETE ON pir_auto
                    BEGIN DELETE FROM pir_auto_turn WHERE path=OLD.path;
                    DELETE FROM pir_auto_log WHERE path=OLD.path; END;
                CREATE TABLE IF NOT EXISTS pir_offers(grant_id TEXT PRIMARY KEY);
                CREATE TABLE IF NOT EXISTS pir_memory_writers(grant_id TEXT PRIMARY KEY);
                CREATE TABLE IF NOT EXISTS pir_memory_log(
                    id INTEGER PRIMARY KEY, grant_id TEXT NOT NULL, label TEXT NOT NULL,
                    action TEXT NOT NULL, record_id TEXT NOT NULL, project TEXT NOT NULL,
                    title TEXT NOT NULL, before_item TEXT, after_item TEXT, stamp TEXT NOT NULL,
                    undone TEXT);
                CREATE TABLE IF NOT EXISTS pir_memory_undo_state(
                    operation_id INTEGER PRIMARY KEY, item TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS pir_inbox(id TEXT PRIMARY KEY,grant_id TEXT,project TEXT,title TEXT,body TEXT,created TEXT);
                CREATE TABLE IF NOT EXISTS pir_inbox_edits(id TEXT PRIMARY KEY,rev INTEGER NOT NULL,item TEXT NOT NULL);
                CREATE TRIGGER IF NOT EXISTS pir_inbox_clear AFTER DELETE ON pir_inbox
                    BEGIN DELETE FROM pir_inbox_edits WHERE id=OLD.id; END;
                CREATE TRIGGER IF NOT EXISTS pir_writer_revoke AFTER DELETE ON pir_access
                    BEGIN DELETE FROM pir_memory_writers WHERE grant_id=OLD.id; END;
                CREATE TRIGGER IF NOT EXISTS pir_end_grant AFTER DELETE ON pir_access
                    BEGIN DELETE FROM pir_offers WHERE grant_id=OLD.id;
                    DELETE FROM pir_inbox WHERE grant_id=OLD.id; END;
                CREATE TRIGGER IF NOT EXISTS pir_clear_span AFTER DELETE ON item
                    BEGIN DELETE FROM pir_span WHERE id=OLD.id; END;
                INSERT OR IGNORE INTO pir_span SELECT id,
                    CASE WHEN expires!='' AND date(updated,'localtime')>expires THEN '' ELSE coalesce(date(updated,'localtime'),'') END,
                    '',0 FROM item WHERE kind='memory';
                CREATE VIEW IF NOT EXISTS pir_now AS SELECT i.* FROM item i LEFT JOIN pir_span s ON i.id=s.id
                    WHERE i.kind='doc' OR (s.starts<=date('now','localtime') AND s.voided=0);
                CREATE TABLE IF NOT EXISTS pir_privacy(id TEXT PRIMARY KEY,level INTEGER NOT NULL CHECK(level BETWEEN 0 AND 3));
                CREATE TRIGGER IF NOT EXISTS pir_drop_privacy AFTER DELETE ON item
                    BEGIN DELETE FROM pir_privacy WHERE id=OLD.id; END;
                CREATE TABLE IF NOT EXISTS pir_answers(
                    id INTEGER PRIMARY KEY AUTOINCREMENT, stamp TEXT, project TEXT, question TEXT, answer TEXT,
                    model TEXT, engine TEXT, route TEXT, level INTEGER, status TEXT, refs TEXT);
                CREATE TABLE IF NOT EXISTS pir_usage(id INTEGER PRIMARY KEY,day TEXT,stamp TEXT,model TEXT,
                    amount INTEGER,input INTEGER,output INTEGER,elapsed INTEGER,status TEXT);
                CREATE TABLE IF NOT EXISTS pir_cloud_detail(
                    id INTEGER PRIMARY KEY,cap INTEGER,effort TEXT,ended TEXT,reasoning INTEGER);
                CREATE INDEX IF NOT EXISTS usage_day ON pir_usage(day);
                PRAGMA user_version=1;
            """)

        from cloud import Gateway
        self.cloud=Gateway(self)

    @contextlib.contextmanager
    def connect(self, write=False):
        with contextlib.closing(sqlite3.connect(self.path, timeout=8)) as db:
            db.row_factory = sqlite3.Row
            db.execute('PRAGMA secure_delete=ON')
            with db:
                db.execute('BEGIN IMMEDIATE' if write else 'BEGIN')
                yield db

    @staticmethod
    def config(db):
        row = db.execute("SELECT v FROM config WHERE k='pir2'").fetchone()
        if row:
            return json.loads(row[0])
        legacy = db.execute("SELECT v FROM config WHERE k='model'").fetchone()
        return dict(router='', answer=json.loads(legacy[0]).get('answer','') if legacy else '',
                    embed='', fingerprint='', dim=0)

    def settings(self, new=None):
        with self.connect(new is not None) as db:
            if new is not None:
                cfg=dict(router='',answer='',embed='',fingerprint='',dim=0)
                cfg.update(new)
                self.write_config(db,cfg)
            return self.config(db)

    @staticmethod
    def write_config(db,cfg):
        if Vault.config(db)['fingerprint']!=cfg['fingerprint']:
            db.execute('DELETE FROM pir_vector')
        db.execute("INSERT OR REPLACE INTO config VALUES ('pir2',?)", (json.dumps(cfg),))

    def correction(self, scope, question):
        with self.connect() as db:
            row=db.execute('SELECT route FROM pir_choice WHERE scope=? AND question=?',
                           (scope,question)).fetchone()
            return row[0] if row else None

    def remember_route(self, scope, question, route):
        with self.connect(True) as db:
            db.execute('INSERT OR REPLACE INTO pir_choice VALUES (?,?,?,?)',
                       (uuid.uuid4().hex,scope,question,route))

    def choices(self):
        with self.connect() as db:
            return [dict(x) for x in db.execute('SELECT * FROM pir_choice ORDER BY rowid DESC')]

    def forget(self,key):
        with self.connect(True) as db:
            db.execute('DELETE FROM pir_choice WHERE id=?',(field(key,40),))

    def list(self, full=False):
        select = 'i.*' if full else 'i.id,kind,title,project,category,expires,source,updated,rev,length(body) AS size'
        select+=",coalesce((SELECT level FROM pir_privacy WHERE id=i.id),2) privacy,coalesce(s.starts,'') starts,coalesce(s.slot,'') slot,coalesce(s.voided,0) voided" 
        with self.connect() as db:
            return [dict(r) for r in db.execute(f'SELECT {select} FROM item i LEFT JOIN pir_span s ON s.id=i.id ORDER BY updated DESC')]

    @staticmethod
    def lookup(db, key, rev=None):
        row = db.execute('SELECT * FROM item WHERE id=?', (field(key, 40),)).fetchone()
        if not row or (rev is not None and row['rev'] != rev):
            raise ValueError('Record missing or changed, Refresh and reopen.')
        result=dict(row)
        level=db.execute('SELECT level FROM pir_privacy WHERE id=?',(result['id'],)).fetchone()
        result['privacy']=level[0] if level else 2
        span=db.execute("SELECT starts,slot,voided FROM pir_span WHERE id=?",(result['id'],)).fetchone()
        if span: result.update(dict(span))
        return result

    def history(self,key):
        with self.connect() as db:
            self.lookup(db,key)
            return [dict(item=json.loads(r[0]),changed=r[1]) for r in db.execute(
                'SELECT snapshot,changed FROM pir_versions WHERE id=? ORDER BY rev DESC',(key,))]

    def get(self, key):
        with self.connect() as db:
            return self.lookup(db, key)

    def delete(self, key, rev):
        with self.connect(True) as db:
            key=self.lookup(db,key,int(rev))['id']
            db.execute('DELETE FROM pir_versions WHERE id=?',(key,))
            self.remove(db,key)

    @staticmethod
    def remove(db,key):
        db.execute('DELETE FROM idx WHERE id=?',(key,))
        db.execute('DELETE FROM item WHERE id=?',(key,))

    @staticmethod
    def put(db, x, restore=False, allow_void=False, revive=None):
        d = validate(x,allow_void=restore or allow_void)
        key = x.get('id') if not restore else None
        rev = 1
        if key:
            old = Vault.lookup(db, key, int(x.get('rev',0)))
            if old['kind'] != d['kind']:
                raise ValueError('Cannot change record type.')
            key=old['id']
            if 'privacy' not in x:d['privacy']=old['privacy']
            rev = old['rev'] + 1
            if d['kind']=='memory':
                db.execute('INSERT OR REPLACE INTO pir_versions VALUES(?,?,?,?)',
                           (key,old['rev'],json.dumps(old,ensure_ascii=False),dt.datetime.now(dt.timezone.utc).isoformat()))
            Vault.remove(db,key)
        elif revive:
            key,rev=revive
        else:
            key = uuid.uuid4().hex
        when = dt.datetime.now(dt.timezone.utc).isoformat()
        if restore and x.get('updated'):
            when = dt.datetime.fromisoformat(field(x['updated'],64)).astimezone(dt.timezone.utc).isoformat()
        d.update(id=key, rev=rev, updated=when)
        try:
            db.execute("""INSERT INTO item VALUES (:id,:kind,:title,:body,:project,
                       :category,:expires,:source,:updated,:rev)""", d)
        except sqlite3.IntegrityError:
            raise ValueError('Title already exists in this project, Edit the original record or use another title.') from None
        if d['kind']=='memory':
            db.execute('INSERT INTO pir_span VALUES (?,?,?,?)',(key,d['starts'],d['slot'],d['voided']))
        db.execute('INSERT INTO pir_privacy VALUES(?,?)',(key,d['privacy']))
        title = ' '.join(tokens(d['title']+' '+d['category']))
        db.executemany('INSERT INTO idx VALUES(?,?,?,?)',
                       ((key,off,title,' '.join(tokens(txt))) for off,txt in chunks(d['body'])))
        return key

    def save(self, x):
        with self.connect(True) as db:
            return self.put(db, x)

    def restore(self, backup):
        if not isinstance(backup,dict) or backup.get('format') not in ('pir-1','pir-3','pir-4') or not isinstance(backup.get('items'),list):
            raise ValueError('Choose a PIR export in JSON.')
        with self.connect(True) as db:
            if db.execute('SELECT COUNT(*) FROM item').fetchone()[0]:
                raise ValueError('Restore requires an empty database. Restore into a separate installation.')
            db.execute('DELETE FROM pir_access')
            for x in backup['items']:
                if not isinstance(x,dict):raise ValueError('Unknown record.')
                if x.get('kind')=='memory' and 'starts' not in x and x.get('updated'):
                    start=dt.datetime.fromisoformat(field(x['updated'],64)).astimezone().date().isoformat()
                    x=dict(x,starts='' if x.get('expires') and x['expires']<start else start)
                self.put(db, x, True)

    def search(self, query, project='', kind='', limit=5,when=''):
        when=day(when) if when else today()
        words = list(dict.fromkeys(tokens(query)))
        # Prefer pairs for Chinese. Allow single-character search when requested.
        terms = [w for w in words if len(w)>1 or w.isascii()] or words
        if not terms:
            return []
        terms = terms[:72]
        expr = ' OR '.join('"'+w+'"' for w in terms)
        with self.connect() as db:
            rows = db.execute("""SELECT i.id,i.rev,i.kind,i.title,i.project,i.category,i.source,
                            i.updated,s.starts,i.expires,s.slot,idx.offset_ AS pos,substr(i.body,idx.offset_+1,640) AS snippet,
                            bm25(idx,0,0,3,1) AS score
                            FROM idx JOIN item i ON i.id=idx.id LEFT JOIN pir_span s ON i.id=s.id
                            WHERE idx MATCH ? AND (i.kind='doc' OR (s.starts<=? AND s.voided=0)) AND (i.expires='' OR i.expires>=?)
                            AND (?='' OR i.project=?) AND (?='' OR i.kind=?)
                            AND (?=0 OR coalesce((SELECT l.level FROM pir_privacy l WHERE l.id=i.id),2)<=?)
                            ORDER BY score, i.updated DESC, idx.offset_ LIMIT 100""",
                              (expr,when,when,project,project,kind,kind,int(getattr(self,'external',False)),getattr(self,'max_privacy',2))).fetchall()
        picked = []
        seen = collections.Counter()
        for row in rows:
            r = dict(row)
            r.pop('score')
            if seen[r['id']] >= 2:
                continue
            if seen[r['id']] and any(abs(p['pos']-r['pos'])<=540 and p['id']==r['id']
                                      and p['snippet'][-100:] == r['snippet'][:100]
                                      and all(t not in r['snippet'][100:].lower() for t in terms) for p in picked):
                continue
            seen[r['id']] += 1
            picked.append(r)
            if len(picked) >= limit:
                break
        return picked
