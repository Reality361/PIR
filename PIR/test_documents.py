"""Office and text ingestion, offline with small in-memory fixtures."""
import base64
import io
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import zipfile

from app import dispatch
import documents as docs
from vault import Vault


def package(parts):
    buf=io.BytesIO()
    with zipfile.ZipFile(buf,'w',zipfile.ZIP_DEFLATED) as f:
        for path,xml in parts.items():
            f.writestr(path,xml)
    return buf.getvalue()


def word():
    return package({'word/document.xml':'''<w:document xmlns:w="urn:w"><w:body>
    <w:p><w:r><w:t>我喜欢用</w:t></w:r><w:hyperlink><w:r><w:t>Python。</w:t></w:r></w:hyperlink></w:p>
    <w:tbl><w:tr><w:tc><w:p><w:r><w:t>数据库</w:t></w:r></w:p></w:tc>
    <w:tc><w:p><w:r><w:t>SQLite</w:t></w:r></w:p></w:tc></w:tr></w:tbl>
    <w:p><w:del><w:r><w:t>omit</w:t></w:r></w:del><w:r><w:rPr><w:vanish/></w:rPr><w:t>omit</w:t></w:r>
    <w:r><w:t>结束</w:t></w:r></w:p></w:body></w:document>'''})


def book(epoch='0'):
    return package({
    'xl/workbook.xml':f'''<workbook xmlns:r="urn:r"><workbookPr date1904="{epoch}"/><sheets>
    <sheet name="研发" r:id="a"/><sheet name="排期" r:id="b"/>
    <sheet name="私人" state="veryHidden" r:id="h"/></sheets></workbook>''',
    'xl/_rels/workbook.xml.rels':'''<Relationships>
    <Relationship Id="b" Type="rel/worksheet" Target="/xl/worksheets/x.xml"/>
    <Relationship Id="h" Type="rel/worksheet" Target="worksheets/hidden.xml"/>
    <Relationship Id="a" Type="rel/worksheet" Target="worksheets/second.xml"/></Relationships>''',
    'xl/worksheets/hidden.xml':'<worksheet><sheetData><row><c><v>omit</v></c></row></sheetData></worksheet>',
    'xl/sharedStrings.xml':'''<sst><si><r><t>我喜欢</t></r><r><t>用 Python。</t></r><rPh><t>omit</t></rPh></si></sst>''',
    'xl/styles.xml':'<styleSheet><cellXfs><xf numFmtId="0"/><xf numFmtId="14"/></cellXfs></styleSheet>',
    'xl/worksheets/second.xml':'''<worksheet><cols><col min="2" max="3" hidden="1"/></cols><sheetData>
    <row r="3"><c r="A3" t="s"><v>0</v></c><c r="C3"><v>omit</v></c><c r="Z3" t="b"><v>1</v></c>
    <c r="AA3"><f>omit()</f><v>67</v></c><c r="AB3"><f>omit()</f></c></row>
    <row hidden="true"><c><v>omit</v></c></row></sheetData></worksheet>''',
    'xl/worksheets/x.xml':'''<worksheet><sheetData><row r="11"><c r="F11" t="inlineStr"><is><t>截止</t></is></c>
    <c s="1"><v>1</v></c></row></sheetData></worksheet>''' })


class Tests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.v=Vault(Path(tmp.name)/'db.sqlite3')

    def save(self,rows,**overrides):
        options=dict(project='测试',privacy=3,docs=rows,confirm=True)
        return dispatch(self.v,'doc-import',dict(options,**overrides))

    def test_docx(self):
        d,=docs.parse('备忘.DOCX',word())['docs']
        self.assertEqual(d['body'],'【Paragraph 1】我喜欢用Python。\n【Table 1 · Row 1】数据库 | SQLite\n【Paragraph 2】结束')

    def test_xlsx(self):
        parsed=docs.parse('项目.xlsx',book())
        a,b=parsed['docs']
        self.assertEqual(a['title'],'项目.xlsx · 研发')
        self.assertIn('A3=我喜欢用 Python。 | Z3=TRUE | AA3=67 | AB3=[Missing formula cache]',a['body'])
        self.assertNotIn('omit',str(parsed))
        self.assertEqual(len(parsed['warnings']),5)
        self.assertEqual(b['body'],'【Row 11】F11=截止 | G11=1900-01-01')

    def test_date1904(self):
        self.assertIn('1904-01-02',docs.parse('b.xlsx',book('1'))['docs'][1]['body'])

    def test_pptx(self):
        raw=package({'ppt/presentation.xml':'''<presentation xmlns:r="r"><sldIdLst><sldId id="3" r:id="b"/><sldId id="4" r:id="a"/></sldIdLst></presentation>''',
                     'ppt/_rels/presentation.xml.rels':'''<rels><r Type="x/slide" Id="a" Target="slides/1.xml"/><r Type="x/slide" Id="b" Target="slides/2.xml"/></rels>''',
                     'ppt/slides/1.xml':'<sld><spTree><p><r><t>回顾</t></r></p></spTree></sld>',
                     'ppt/slides/2.xml':'<sld show="0"><spTree><p><r><t>omit</t></r></p></spTree></sld>'})
        self.assertEqual(docs.parse('演示.pptx',raw)['docs'][0]['body'],'【Slide 2】回顾')

    def test_csv(self):
        s='任务,说明\r\n测试,"逗号,\n下行"\r\n'
        r=docs.parse('内容.csv',s.encode('gb18030'))
        self.assertIn('B2=逗号, 下行',r['docs'][0]['body'])
        self.assertTrue(r['warnings'])

    def test_tsv(self):
        self.assertIn('C1=hi',docs.parse('t.tsv',b'A\t\thi')['docs'][0]['body'])

    def test_text(self):
        for kind in ['md','markdown','txt']:
            self.assertEqual(docs.parse('x.'+kind,'\ufeff# 标题\r\n文本'.encode())['docs'][0]['body'],'# 标题\n文本')

    def test_preview(self):
        r=dispatch(self.v,'doc-preview',dict(name='测试.xlsx',base64=base64.b64encode(book()).decode()))
        self.assertEqual(self.v.list(),[])
        self.assertEqual(len(r['docs']),2)
        self.assertRaises(ValueError,self.save,r['docs'],confirm=False)
        self.assertFalse(self.v.list())

    def test_candidate(self):
        for name,raw,where in [('记录.xlsx',book(),'研发 · A3'),('记录.docx',word(),'Paragraph 1')]:
            row=docs.parse(name,raw)['docs'][0]
            saved=self.save([row])['saved'][0]
            x,=dispatch(self.v,'extract',dict(id=saved['id']))['candidates']
            self.assertTrue(x['body'].startswith('我喜欢用'))
            self.assertTrue(x['source'].endswith(where))
            self.assertEqual(x['privacy'],3)
        self.assertTrue(all(x['kind']=='doc' for x in self.v.list()))

    def test_boundary(self):
        a,b=docs.parse('记录.xlsx',book())['docs']
        self.save([a])
        self.assertFalse(self.v.search('截止'))
        self.assertTrue(self.v.search('Python','测试'))
        self.assertFalse(self.v.search('Python','其他'))
        self.v.external=True
        self.assertFalse(self.v.search('Python','测试'))
        self.save([b],privacy=2)
        self.assertTrue(self.v.search('截止','测试'))

    def test_no_overwrite(self):
        data=docs.parse('记录.docx',word())['docs']
        first=self.save(data)['saved'][0]
        second=self.save([dict(data[0],body='changed')],privacy=1)
        self.assertEqual(second['skipped'],['记录.docx'])
        self.assertEqual(self.v.get(first['id'])['body'],data[0]['body'])

    def test_atomic(self):
        self.assertRaises(ValueError,self.save,[dict(title='ok',body='test',source='a'),{}])
        self.assertEqual(self.v.list(),[])

    def test_kind(self):
        self.save([dict(title='x',source='x',body='我喜欢喝茶',kind='memory',id='fake',privacy=0)])
        x,=self.v.list()
        self.assertEqual(x['kind'],'doc')
        self.assertEqual(x['privacy'],3)
        self.assertNotEqual(x['id'],'fake')

    def test_xml(self):
        for encoding in ['utf-8','utf-16']:
            xml='<!DOCTYPE document [<!ENTITY x "omit">]><document><body><p><t>&x;</t></p></body></document>'
            with self.assertRaisesRegex(ValueError,'entity'):
                docs.parse('x.docx',package({'word/document.xml':xml.encode(encoding)}))

    def test_invalid(self):
        for name,raw in [('x.doc',word()),('x.docx',b'bad'),('x.xls',book()),('x.docx',package({'../evil':'test'})),
                         ('x.docx',package({'word/document.xml':'<document><body/></document>'})),('x.txt',b'\xff')]:
            self.assertRaises(ValueError,docs.parse,name,raw)
        self.assertRaises(ValueError,docs.preview,dict(base64='***'))

    def test_limits(self):
        with patch.object(docs,'LIMIT',20):
            self.assertRaises(ValueError,docs.parse,'x.docx',word())
        with patch.object(docs,'MAX_FILE',3):
            self.assertRaises(ValueError,docs.parse,'x.docx',word())

    def test_external(self):
        raw=package({'xl/workbook.xml':'<workbook><sheets><sheet name="x" id="a"/></sheets></workbook>',
                     'xl/_rels/workbook.xml.rels':'<rels><r Type="x/worksheet" Id="a" TargetMode="External" Target="https://example.invalid/s"/></rels>'})
        self.assertRaises(ValueError,docs.parse,'x.xlsx',raw)
