"""Codex stdio callback. Run with Python -I. Never block or continue a turn."""
from pathlib import Path
import json
import os
import sys

def run():
    if os.getenv('PIR_STANDALONE')=='1':return {}
    root=Path(__file__).resolve().parent
    sys.path.insert(0,str(root))
    import automation
    raw=sys.stdin.buffer.read(524289)
    if len(raw)>524288:return {}
    ev=json.loads(raw.decode('utf-8-sig'))
    return automation.dispatch_event(ev,root/'data'/'pir.sqlite3',Path.cwd())

if __name__=='__main__':
    try:out=json.dumps(run(),ensure_ascii=True)
    except Exception:out='{}'
    sys.stdout.write(out+'\n')
