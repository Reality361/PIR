"""Optional authoring cross-check. Uses python-docx, openpyxl and python-pptx in development only."""
import sys
from pathlib import Path
import io
import datetime
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'PIR'))
from documents import parse
from docx import Document
from openpyxl import Workbook
from pptx import Presentation

def verify(obj,name):
    stream=io.BytesIO()
    obj.save(stream)
    result=parse(name,stream.getvalue())
    print(name,result)
    return result['docs']

doc=Document()
doc.add_heading('开发备忘录',level=1)
p=doc.add_paragraph('我喜欢')
p.add_run('用 Python。').bold=True
table=doc.add_table(rows=1,cols=2)
table.cell(0,0).text='数据库'
table.cell(0,1).text='SQLite'
doc.add_paragraph('项目代号')
d,=verify(doc,'笔记.docx')
assert '我喜欢用 Python。' in d['body'] and d['body'].index('SQLite') < d['body'].index('项目代号')
wb=Workbook()
ws=wb.active
ws.title='计划'
ws.append(['模块','日期','预算'])
ws.append(['知识库',datetime.date(2026,12,23),200])
ws['F4']='=SUM(C2:C3)'
ws.column_dimensions['G'].hidden=True
ws['G1']='omit'
wb.create_sheet('其他')['C7']='项目进度'
wb.create_sheet('隐藏').sheet_state='hidden'
a,b=verify(wb,'明细.xlsx')
assert '2026-12-23' in a['body'] and 'omit' not in a['body'] and 'C7=项目进度' in b['body']
ppt=Presentation()
slide=ppt.slides.add_slide(ppt.slide_layouts[1])
slide.shapes.title.text='工作回顾'
slide.placeholders[1].text='自动记忆'
slide.notes_slide.notes_text_frame.text='omit'
s,=verify(ppt,'工作回顾.pptx')
assert '工作回顾' in s['body'] and '自动记忆' in s['body'] and 'omit' not in s['body']
