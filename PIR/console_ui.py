"""Streaming terminal theme. Only locally generated SGR codes are allowed."""
import os,re,sys
from dialog_rpc import clean

def enable():
    if 'NO_COLOR' in os.environ or not sys.stdout.isatty() or os.getenv('TERM')=='dumb':return False
    if os.name!='nt':return True
    import ctypes as c
    k=c.windll.kernel32
    k.GetStdHandle.restype=c.c_void_p
    h=c.c_void_p(k.GetStdHandle(-11))
    m=c.c_ulong()
    return bool(k.GetConsoleMode(h,c.byref(m)) and k.SetConsoleMode(h,m.value|4))

class Screen:
    def __init__(self):
        self.color=enable()
        self.buf=''
        self.code=False
        self.active=False
    def ink(self,s,n):
        return f'\033[{n}m{s}\033[0m' if self.color else s
    def prompt(self,p):
        return input(self.ink(p,'1;96'))
    def __call__(self,s):
        if self.buf:self.finish()
        for line in clean(s).splitlines(True):
            a=line.strip()
            n=('1;91' if re.search('Failed|Denied|Error|Unavailable|Forbidden',a,re.I) else
               '1;93' if 'grants' in a or 'Approval' in a else
               '1;92' if a.startswith('✓') else
               '1;95' if a.startswith(('Deep','Ultra','Turn ','Preview','◆')) else
               '96' if a.startswith(('Standard','/','PIR','▸')) else
               '92' if a.startswith('Light') else '90' if a.startswith(('·','Codex ','Waiting','Session ','Local')) else '0')
            print(self.ink(line,n),end='',flush=True)
    def render(self,s):
        if not self.color:return s
        if s.lstrip().startswith('```'):
            self.code=not self.code
            return self.ink('  ┃ '+(s.strip()[3:] or ('Code' if self.code else 'End')),'90')
        if self.code:return self.ink('  ┃ ','90')+self.ink(s,'93')
        if re.match('^#{1,6} ',s):return self.ink('▎ '+s.lstrip('# '),'1;96')
        s=re.sub(r'^(\s*)[-*] ',r'\1• ',s)
        return re.sub(r'`([^`]+)`|\*\*(.+?)\*\*',lambda m:self.ink(m[1] or m[2],'93' if m[1] else '1;97'),s)
    def delta(self,s):
        if not s:return
        if not self.active:
            self('◆ Codex  ──────────────────────\n')
            self.active=True
        self.buf+=clean(s).replace('\r','')
        while '\n' in self.buf or len(self.buf)>=160:
            i=self.buf.find('\n')
            n=i if i>=0 else 160
            print(self.render(self.buf[:n]),end='\n' if i>=0 else '',flush=True)
            self.buf=self.buf[n+int(i>=0):]
    def finish(self):
        if self.buf:print(self.render(self.buf),flush=True)
        self.buf=''
        self.code=self.active=False
