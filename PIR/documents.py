"""Local, read-only text extraction. No Office automation, link fetching or formula execution."""
import base64
import csv
import datetime as dt
import io
import posixpath
import re
import xml.etree.ElementTree as ET
import zipfile
import zlib
from vault import field, LIMIT

MAX_FILE = 16 * 1024**2
MAX_TEXT = 2_000_000
MAX_DOCS = 100
FORMATS = {'docx','xlsx','pptx','csv','tsv','txt','md','markdown'}


class Tree(ET.TreeBuilder):
    def __init__(self):
        super().__init__()
        self.depth = self.count = 0

    def doctype(self, *args):
        raise ValueError('Document contains XML entity declarations, Parsing stopped.')

    def start(self, tag, attrs):
        self.count += 1
        self.depth += 1
        if self.count > 300_000 or self.depth > 96:
            raise ValueError('Document too complex, Split before importing.')
        return super().start(tag, attrs)

    def end(self, tag):
        self.depth -= 1
        return super().end(tag)


def local(tag):
    return tag.rsplit('}',1)[-1]


def attr(node, name, default=''):
    if node is not None:
        for k,v in node.attrib.items():
            if local(k)==name:
                return v
    return default


def on(value):
    return str(value).lower() in ('1','true','on','yes')


def clean(text):
    return ' '.join(text.split())


class Parts:
    def __init__(self, archive):
        files=archive.infolist()
        if len(files)>4096 or sum(f.file_size for f in files)>96*1024**2:
            raise ValueError('Uncompressed size exceeds 96 MiB or too many entries, Split the file or compress images.')
        self.files={}
        self.archive=archive
        self.read_bytes=0
        for f in files:
            name=f.filename
            if (f.flag_bits & 1 or name in self.files or name.startswith('/') or
                '\\' in name or '..' in name.split('/') or name.lower().endswith('vbaproject.bin')):
                raise ValueError('Unsupported encryption, macros or invalid paths.')
            self.files[name]=f

    def xml(self,name):
        f=self.files.get(name)
        if not f:
            raise ValueError('Missing document component, Use Office Save in a standard format.')
        self.read_bytes+=f.file_size
        if f.file_size>16*1024**2 or self.read_bytes>64*1024**2:
            raise ValueError('Document XML too large, Split before importing.')
        return ET.fromstring(self.archive.read(f),parser=ET.XMLParser(target=Tree()))

    def links(self,base,kind):
        folder,file=posixpath.split(base)
        rels=self.xml(folder+'/_rels/'+file+'.rels')
        result={}
        for r in rels:
            if not attr(r,'Type').endswith('/'+kind) or attr(r,'TargetMode','Internal')!='Internal':
                continue
            target=attr(r,'Target')
            path=posixpath.normpath(posixpath.join(folder,target)).lstrip('/')
            if path.startswith(folder+'/') and path.endswith('.xml') and ':' not in target:
                result[attr(r,'Id')]=path
        return result


class Output:
    def __init__(self,name):
        self.name=name
        self.docs=[]
        self.warnings={}
        self.lines=[]
        self.length=self.total=0

    def warn(self,message):
        self.warnings[message]=self.warnings.get(message,0)+1

    def line(self,text):
        if not text.strip():
            return
        amount=len(text)+bool(self.lines)
        self.length+=amount
        self.total+=amount
        if self.length>LIMIT or self.total>MAX_TEXT:
            raise ValueError('Per document or sheet limit 50 × 10,000 characters, Per file 200 × 10,000. Split and retry.')
        self.lines.append(text)

    def finish(self,suffix=''):
        if not self.lines:
            return
        name=self.name+suffix
        if len(name)>150:
            raise ValueError('Title exceeds 150 characters, Shorten the filename.')
        if len(self.docs)>=MAX_DOCS:
            raise ValueError('Too many sheets, Split into several files.')
        self.docs.append(dict(title=name,source=name,body=field('\n'.join(self.lines),LIMIT)))
        self.lines=[]
        self.length=0


def paragraph(node,word=True):
    def visit(n):
        tag=local(n.tag)
        if tag in ('del','moveFrom','instrText','drawing','pict','AlternateContent'):
            return
        if word and tag=='r':
            for prop in n.findall('./{*}rPr/*'):
                if local(prop.tag) in ('vanish','webHidden') and on(attr(prop,'val','1')):
                    return
        if tag=='t':
            yield n.text or ''
        elif tag in ('br','cr','tab'):
            yield ' '
        else:
            for child in n:
                yield from visit(child)
    return clean(''.join(visit(node)))


def word(parts,out):
    body=parts.xml('word/document.xml').find('{*}body')
    if body is None:
        raise ValueError('Unrecognized Word Body.')
    def blocks(node):
        for n in node:
            tag=local(n.tag)
            if tag in ('p','tbl'):
                yield n
            elif tag in ('sdt','sdtContent','ins','customXml','moveTo'):
                yield from blocks(n)
    p=t=0
    for node in blocks(body):
        if local(node.tag)=='p':
            p+=1
            text=paragraph(node)
            if text:
                out.line(f'【Paragraph {p}】{text}')
        else:
            t+=1
            for i,row in enumerate(node.findall('{*}tr'),1):
                cells=[' / '.join(filter(None,(paragraph(n) for n in cell.iterfind('.//{*}p'))))
                       for cell in row.findall('{*}tc')]
                if any(cells):
                    out.line(f'【Table {t} · Row {i}】'+' | '.join(cells))
    out.finish()


def slides(parts,out):
    main='ppt/presentation.xml'
    rels=parts.links(main,'slide')
    for i,ref in enumerate(parts.xml(main).findall('./{*}sldIdLst/{*}sldId'),1):
        key=next((v for k,v in ref.attrib.items() if k.endswith('}id')),None)
        if key not in rels:
            raise ValueError('Unknown slide order.')
        slide=parts.xml(rels[key])
        if attr(slide,'show','1').lower() in ('0','false','off'):
            out.warn('Skipped hidden slide')
            continue
        for p in slide.findall('.//{*}spTree//{*}p'):
            text=paragraph(p,False)
            if text:
                out.line(f'【Slide {i}】{text}')
    out.finish()


def rich(n):
    if n is None:
        return ''
    return clean(''.join(x.text or '' for x in n if local(x.tag)=='t') if n.find('{*}r') is None
                 else ''.join(x.text or '' for x in n.findall('./{*}r/{*}t')))


def column(index):
    label=''
    while index:
        index,remainder=divmod(index-1,26)
        label=chr(65+remainder)+label
    return label


def date_styles(parts):
    if 'xl/styles.xml' not in parts.files:
        return set()
    root=parts.xml('xl/styles.xml')
    codes={int(attr(n,'numFmtId')):attr(n,'formatCode') for n in root.findall('./{*}numFmts/{*}numFmt')}
    result=set()
    for i,n in enumerate(root.findall('./{*}cellXfs/{*}xf')):
        fmt=int(attr(n,'numFmtId','0'))
        pattern=re.sub(r'"[^"]*"|\[[^]]*\]|\\.','',codes.get(fmt,'').lower().split(';')[0])
        if fmt in (14,15,16,17,22,27,28,29,30,31,34,35,36,50,51,52,53,54,55,56,57,58) or re.search(r'[yd]',pattern):
            result.add(i)
    return result


def excel_date(value,epoch):
    serial=float(value)
    if serial<0 or (not epoch and 60<=serial<61):
        return value
    base=dt.datetime(1904,1,1) if epoch else dt.datetime(1899,12,30 if serial>=61 else 31)
    d=base+dt.timedelta(days=serial)
    return d.isoformat(' ',timespec='seconds') if d.time()!=dt.time() else d.date().isoformat()


def value_of(cell,strings,dates,epoch,out):
    kind=attr(cell,'t','n')
    raw=cell.findtext('{*}v','') or ''
    formula=cell.find('{*}f') is not None
    if formula:
        if not raw:
            out.warn('Missing formula cache, Marked as missing')
            return '[Missing formula cache]'
        out.warn('Using cached formula values, Results may be stale')
    if kind=='inlineStr':
        return rich(cell.find('{*}is'))
    if kind=='s':
        index=int(raw)
        if not 0<=index<len(strings):
            raise ValueError('Invalid shared string index.')
        return strings[index]
    if kind=='b':
        return 'TRUE' if on(raw) else 'FALSE'
    if kind=='n' and raw and int(attr(cell,'s','0')) in dates:
        return excel_date(raw,epoch)
    return clean(raw)


def workbook(parts,out):
    main='xl/workbook.xml'
    root=parts.xml(main)
    rels=parts.links(main,'worksheet')
    epoch=on(attr(root.find('{*}workbookPr'),'date1904'))
    strings=[]
    if 'xl/sharedStrings.xml' in parts.files:
        strings=[rich(n) for n in parts.xml('xl/sharedStrings.xml').findall('{*}si')]
    dates=date_styles(parts)
    for sheet in root.findall('./{*}sheets/{*}sheet'):
        if attr(sheet,'state','visible')!='visible':
            out.warn('Skipped hidden sheet')
            continue
        key=attr(sheet,'id')
        if key not in rels:
            out.warn('Skipped external or unsupported sheet')
            continue
        tab=parts.xml(rels[key])
        hidden=bytearray(16385)
        for c in tab.findall('./{*}cols/{*}col'):
            if on(attr(c,'hidden')):
                lo,hi=int(attr(c,'min')),int(attr(c,'max'))
                if not 1<=lo<=hi<=16384:
                    raise ValueError('Invalid column range.')
                hidden[lo:hi+1]=b'\1'*(hi-lo+1)
                out.warn('Skipped hidden columns')
        number=0
        for row in tab.findall('./{*}sheetData/{*}row'):
            number=int(attr(row,'r',str(number+1)))
            if on(attr(row,'hidden')):
                out.warn('Skipped hidden row')
                continue
            values=[]
            size=col=0
            for cell in row.findall('{*}c'):
                ref=attr(cell,'r')
                if ref:
                    match=re.fullmatch(r'([A-Z]{1,3})([1-9][0-9]{0,6})',ref)
                    if not match or int(match[2])!=number:
                        raise ValueError('Invalid cell reference.')
                    col=0
                    for ch in match[1]:
                        col=col*26+ord(ch)-64
                else:
                    col+=1
                    ref=column(col)+str(number)
                if col>16384:
                    raise ValueError('Column out of range.')
                if hidden[col]:
                    continue
                val=value_of(cell,strings,dates,epoch,out)
                if val:
                    size+=len(val)+len(ref)+1
                    if size>LIMIT:
                        raise ValueError('Row exceeds 50 × 10,000 characters, Split the table.')
                    values.append(ref+'='+val)
            if values:
                out.line(f'【Row {number}】'+' | '.join(values))
        if not out.lines:
            out.warn('Skipped empty sheet')
        else:
            out.finish(' · '+field(attr(sheet,'name'),50))


def plain(raw,fmt,out):
    try:
        text=raw.decode('utf-8-sig')
    except UnicodeDecodeError:
        if fmt not in ('csv','tsv'):
            raise ValueError('Save as UTF-8 encoding.') from None
        try:
            text=raw.decode('gb18030')
        except UnicodeDecodeError:
            raise ValueError('Unsupported encoding, Save a copy as UTF-8.') from None
        out.warn('Read as GB18030 read access, Check Chinese characters')
    if '\0' in text:
        raise ValueError('Unsupported binary or UTF-16 text, Save a copy as UTF-8.')
    if fmt in ('csv','tsv'):
        rows=csv.reader(io.StringIO(text,newline=''),delimiter=',' if fmt=='csv' else '\t',strict=True)
        for i,row in enumerate(rows,1):
            if len(row)>16384:
                raise ValueError('Too many columns, Check delimiter.')
            vals=[column(j)+str(i)+'='+clean(c) for j,c in enumerate(row,1) if c.strip()]
            if vals:
                out.line(f'【Row {i}】'+' | '.join(vals))
    else:
        out.line(text.replace('\r\n','\n').replace('\r','\n'))
    out.finish()


def parse(name,raw):
    name=field(name,150)
    fmt=name.rsplit('.',1)[-1].lower()
    if '/' in name or '\\' in name or '.' not in name or fmt not in FORMATS:
        raise ValueError('Choose DOCX, XLSX, PPTX, CSV, TSV, Markdown or TXT.')
    if not raw or len(raw)>MAX_FILE:
        raise ValueError('File empty or larger than 16 MiB.')
    out=Output(name)
    try:
        readers={'docx':word,'xlsx':workbook,'pptx':slides}
        if fmt in readers:
            with zipfile.ZipFile(io.BytesIO(raw)) as archive:
                readers[fmt](Parts(archive),out)
        else:
            plain(raw,fmt,out)
    except (ET.ParseError,zipfile.BadZipFile,RuntimeError,EOFError,zlib.error,LookupError,
            OSError,OverflowError,csv.Error,UnicodeError) as e:
        raise ValueError('Cannot read, Check format, encryption or corruption, Save a new copy if needed.') from e
    if not out.docs:
        raise ValueError('No visible text to import. Images and scans require OCR.')
    return dict(docs=out.docs,warnings=[f'{k}（{v}）' for k,v in out.warnings.items()],size=out.total)


def preview(data):
    encoded=data.get('base64')
    if not isinstance(encoded,str) or len(encoded)>4*((MAX_FILE+2)//3):
        raise ValueError('Invalid data or size exceeds 16 MiB.')
    try:
        raw=base64.b64decode(encoded,validate=True)
    except ValueError:
        raise ValueError('Incomplete transfer.') from None
    return parse(data.get('name'),raw)


def commit(store,data):
    docs=data.get('docs')
    if data.get('confirm') is not True or not isinstance(docs,list) or not 1<=len(docs)<=MAX_DOCS:
        raise ValueError('Select and confirm documents to import.')
    project=field(data.get('project'),50)
    saved=[]
    skipped=[]
    total=0
    with store.connect(True) as db:
        for doc in docs:
            if not isinstance(doc,dict):
                raise ValueError('Invalid document format.')
            title=field(doc.get('title'),150)
            total+=len(field(doc.get('body'),LIMIT))
            if total>MAX_TEXT:
                raise ValueError('Batch exceeds 200 × 10,000 characters, Import in smaller batches.')
            if db.execute("SELECT 1 FROM item WHERE project=? AND kind='doc' AND title=?",(project,title)).fetchone():
                skipped.append(title)
                continue
            key=store.put(db,dict(kind='doc',title=title,body=doc['body'],source=doc.get('source'),
                                  project=project,privacy=data.get('privacy')))
            saved.append(dict(id=key,title=title))
    return dict(saved=saved,skipped=skipped)
