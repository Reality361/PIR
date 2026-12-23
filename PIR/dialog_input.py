"""Explicit message boundaries for line-oriented terminals, including Windows conhost."""
import re

IDLE={'/workspace','/permissions','/new','/exit','/quit','/help','/models','/status','/resume'}
LIMIT=6200  # Body is separately validated against 6000 characters.
RESERVED=('/send','/cancel')

def normalize(text):
    return text.replace('\r\n','\n').replace('\r','\n')

def parse_message(text):
    """Consume exactly the command and one separator. Preserve whitespace in the body."""
    text=normalize(text)
    if not text.strip():return '',False,None
    candidate=text.lstrip(' \t')
    if not candidate.startswith('/'):return text,False,None
    match=re.match(r'^/(light|standard|deep|ultra|preview)(?:[ \t]|\n)',candidate)
    if not match:raise ValueError('命令未知或缺少正文，请查看 /help。')
    op=match[1]
    return candidate[match.end():],op=='preview',None if op=='preview' else op

class Composer:
    """Return a complete message or None. Never submit on EOF, timeout or blank line."""
    def __init__(self,show=print):
        self.show=show
        self.single=False
        self.reset()
    def reset(self):
        self.lines=[]
        self.size=0
        self.overflow=False
    @property
    def busy(self):
        return bool(self.lines) or self.overflow
    def cancel(self):
        self.reset()
        self.show('本条已取消，未发送。')
    def feed(self,line):
        if '\r' in line or '\n' in line:
            raise ValueError('需要逐行输入。')
        if line=='/cancel':
            self.cancel()
            return None
        if line=='/send':
            if self.overflow:
                self.reset()
                self.show('整条已丢弃，未发送。正文上限 6000 字。')
                return None
            text='\n'.join(self.lines)
            self.reset()
            if text.strip():return text
            self.show('没有待发送的正文。')
            return None
        if self.overflow:return None
        if not self.lines:
            cmd=line.strip()
            if not cmd:return None
            if cmd in IDLE or cmd.split()[0] in ('/map','/provider','/config','/save','/effort','/backup','/test-models','/login','/color','/models'):return cmd
            if cmd in ('/multi','/single'):
                self.single=cmd=='/single'
                self.show('单行模式 · 回车立即提交。粘贴多行前请先输入 /multi。' if self.single
                          else '多行模式 · 单独一行 /send 提交，/cancel 取消。')
                return None
            if self.single:return line
        # Escape literal terminator lines. One extra leading slash is removed.
        if line.startswith('//') and '/'+line.lstrip('/') in RESERVED:line=line[1:]
        self.size+=len(line)+int(bool(self.lines))
        if self.size>LIMIT:
            self.lines.clear()
            self.overflow=True
            self.show('输入超长，已停止收集。请单独输入 /cancel 或 /send 清除本条，后续行不会自动发送。')
        else:self.lines.append(line)
        return None
    def read(self,ask=input):
        while True:
            if self.overflow:prompt='丢弃中 · /cancel › '
            elif self.lines:prompt='  … ' if len(self.lines)>1 else '  … /send 提交 › '
            elif self.single:prompt='\nPIR 单行 › '
            else:prompt='\nPIR › '
            try:line=ask(prompt)
            except EOFError:
                self.reset()
                raise
            except KeyboardInterrupt:
                if not self.busy:raise
                self.cancel()
                continue
            result=self.feed(line)
            if result is not None:return result
