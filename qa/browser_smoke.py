from playwright.sync_api import sync_playwright
from pathlib import Path
import sys,subprocess,tempfile,os
os.chdir(Path(__file__).resolve().parents[1])
with tempfile.TemporaryDirectory() as d, sync_playwright() as p:
 srv=subprocess.Popen([sys.executable,'-I','PIR/app.py','--data',d,'--port','0','--no-browser'],stdout=subprocess.PIPE,text=True)
 try:
  print(srv.stdout.readline());url=srv.stdout.readline().strip()
  b=p.chromium.launch(headless=True)
  t=b.new_page(viewport={'width':1340,'height':850})
  err=[]
  t.on('pageerror',lambda e:err.append(str(e)))
  t.on('dialog',lambda x:x.accept())
  t.set_default_timeout(3500)
  def click(x): t.locator(x).first.click()
  def has(x,s): t.locator(x).get_by_text(s,exact=False).first.wait_for()
  t.goto(url);has('#recent','这里暂时');t.screenshot(path=str(Path(d)/'screen.png'))
  click('[data-example]');click('#results button');click('#save')
  has('#recent','我喜欢');click('[data-example^="/recall"]');has('#results','推导过程')
  click('[data-tab=doc]');t.set_input_files('#files','PIR/examples/复盘示例.md');has('#list','复盘示例')
  click('[data-tab=home]');click('[data-example^="/find"]');has('#results','16:30')
  t.screenshot(path=str(Path(d)/'screen2.png'),full_page=True)
  click('.hit');t.fill('#body','香蕉 test');click('#save');has('#recent','复盘示例')
  t.set_viewport_size({'width':390,'height':844})
  for tab in ['home','memory','doc','setup']:
   click('[data-tab='+tab+']')
   assert t.evaluate('document.documentElement.scrollWidth<=innerWidth'),tab
  with t.expect_download() as x:click('#export')
  backup=Path(d)/'backup.json';x.value.save_as(backup)
  for tab in ['memory','doc']:
   click('[data-tab='+tab+']');click('#list button.entry');click('#delete');has('#list','这里暂时')
  click('[data-tab=setup]');t.set_input_files('#backup',backup);has('body','恢复成功')
  click('[data-tab=home]');has('#recent','推导过程')
  t.reload();has('#recent','复盘示例')
  print('Browser errors:',err);assert not err
  b.close()
 finally:
  srv.terminate();srv.wait()
