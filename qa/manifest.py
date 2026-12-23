"""Refresh only the installer NEW mapping on a clean developer tree."""
from pathlib import Path
import hashlib,pprint
root=Path(__file__).resolve().parents[1]
program=root/'PIR'
new={}
for p in sorted(program.rglob('*')):
    name=p.relative_to(program).as_posix()
    if '__pycache__' in p.parts:continue
    if p.is_symlink() or p.is_dir() and name not in ('web','examples','web/fonts'):
        raise SystemExit('Unexpected folder/link: '+name)
    if p.is_file():
        if p.suffix.lower() not in ('.txt','.py','.cmd','.css','.md','.woff2','.html','.js','.json') and name!='.gitignore':
            raise SystemExit('Unexpected file: '+name)
        new[name]=hashlib.sha256(p.read_bytes().replace(b'\r\n',b'\n')).hexdigest()
target=root/'setup.py'
source=target.read_text(encoding='utf8')
target.write_text(source[:source.index('\nNEW=')]+'\nNEW='+pprint.pformat(new)+'\n'+source[source.index('# END GENERATED'):],encoding='utf8')
