"""Explicit message boundaries for line-oriented terminals, including Windows conhost."""
import re

IDLE={'/workspace','/permissions','/new','/exit','/quit','/help','/models','/status','/resume','/attachments','/detach'}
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
    if not match:raise ValueError('Unknown command or missing prompt, See /help.')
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
        self.show('Draft cancelled, Not sent.')
    def feed(self,line):
        if '\r' in line or '\n' in line:
            raise ValueError('Enter one line at a time.')
        if line=='/cancel':
            self.cancel()
            return None
        if line=='/send':
            if self.overflow:
                self.reset()
                self.show('Draft discarded, Not sent. Maximum 6000 chars.')
                return None
            text='\n'.join(self.lines)
            self.reset()
            if text.strip():return text
            self.show('No draft.')
            return None
        if self.overflow:return None
        if not self.lines:
            cmd=line.strip()
            if not cmd:return None
            if cmd in IDLE or cmd.split()[0] in ('/map','/provider','/config','/save','/effort','/backup','/test-models','/login','/color','/models','/threads','/switch'):return cmd
            if cmd in ('/multi','/single'):
                self.single=cmd=='/single'
                self.show('Single-line mode · Enter sends immediately. Before pasting use /multi.' if self.single
                          else 'Multiline mode · Type /send on a new line to submit or /cancel to discard.')
                return None
            if self.single:return line
        # Escape literal terminator lines. One extra leading slash is removed.
        if line.startswith('//') and '/'+line.lstrip('/') in RESERVED:line=line[1:]
        self.size+=len(line)+int(bool(self.lines))
        if self.size>LIMIT:
            self.lines.clear()
            self.overflow=True
            self.show('Input too long, Stopped reading. Type /cancel or /send to clear, Following lines will not be sent.')
        else:self.lines.append(line)
        return None
    def read(self,ask=input):
        while True:
            if self.overflow:prompt='Discarding · /cancel › '
            elif self.lines:prompt='  … ' if len(self.lines)>1 else '  … /send Submit › '
            elif self.single:prompt='\nPIR Single line › '
            else:prompt='\nPIR › '
            try:line=ask(prompt)
            except EOFError:
                self.reset()
                raise
            except KeyboardInterrupt:
                if not self.busy:raise
                self.cancel()
                continue
            if line is None:continue
            result=self.feed(line)
            if result is not None:return result
