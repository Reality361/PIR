"""Offline English UI checks. Requires Playwright with Chromium."""
from playwright.sync_api import sync_playwright
from pathlib import Path
import re,sys,subprocess,tempfile,shutil
root=Path(__file__).resolve().parents[1]
with tempfile.TemporaryDirectory() as d, sync_playwright() as p:
 srv=subprocess.Popen([sys.executable,'-I','-B','PIR/app.py','--data',d,'--port','0','--no-browser'],cwd=root,stdout=subprocess.PIPE,text=True)
 try:
  print(srv.stdout.readline());url=srv.stdout.readline().strip()
  b=p.chromium.launch(headless=True)
  t=b.new_page()
  errors=[]
  t.on('pageerror',lambda e:errors.append(str(e)))
  t.set_default_timeout(4500)
  t.goto(url)
  t.wait_for_selector('#recent .empty')
  for width in [390,1366]:
   t.set_viewport_size(dict(width=width,height=850))
   for tab in ['memory','doc','setup','cx','home']:
    t.click('[data-tab='+tab+']')
    text=t.locator('body').inner_text()
    assert not re.search('[一-龥]',text),text
    assert t.evaluate('document.documentElement.scrollWidth<=innerWidth'),(tab,width)
  t.click('[data-example]')
  t.get_by_text('Review memory draft',exact=True).click()
  t.click('#save')
  t.locator('#recent').get_by_text('Preference',exact=False).first.wait_for()
  t.click('[data-example^="/recall"]')
  t.locator('#results').get_by_text('reasoning',exact=False).first.wait_for()
  t.click('[data-tab=doc]')
  t.set_input_files('#files',root/'PIR/examples/复盘示例.md')
  t.click('#docAll')
  t.click('#docCommit')
  t.click('#docClose')
  t.click('[data-tab=home]')
  t.click('[data-example^="/find"]')
  t.locator('#results').get_by_text('16:30',exact=False).first.wait_for()
  assert not errors,errors
  print('English UI OK')
  b.close()
 except Exception:
  if 't' in locals():print(t.locator('body').inner_text()[-850:],errors)
  raise
 finally:
  srv.terminate()
  srv.wait()
