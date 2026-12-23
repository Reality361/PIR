import os,shutil,tempfile,sys,json,threading
from pathlib import Path
from playwright.sync_api import sync_playwright
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'PIR'))
import app,access,mcp_bridge
from vault import Vault
with tempfile.TemporaryDirectory() as tmp, sync_playwright() as p:
    v=Vault(Path(tmp)/'pir.sqlite3')
    v.save(dict(kind='doc',project='测试',title='山海计划',body='山海计划 16:30'))
    v.save(dict(kind='memory',project='测试',title='山海计划代号',body='山海计划 K902'))
    g=access.issue(v,dict(label='test',scope='both',project='测试',propose=True,expires='2099-01-01'))
    s=mcp_bridge.Server(v.path,json.loads(g['config']['standard'])['mcpServers'][g['name']]['env']['PIR_GRANT'])
    assert not s.tools('tools/call',dict(name='pir_propose_memory',arguments=dict(title='开发流程',body='先离线自测，再发布。')))['isError']
    import automation as auto
    os.environ['CODEX_HOME']=str(Path(tmp)/'codex')
    auto.cli.attach(v,auto.cli.config_file(),'测试',True)
    work=Path(tmp)/'repo'
    work.mkdir()
    with v.connect(True) as db:
        auto.bind(db,work,next(iter(auto.credentials(db))),True,2)
    auto.dispatch_event(dict(hook_event_name=auto.SUBMIT,cwd=str(work),prompt='查找山海计划'),v.path,work)
    with app.server(v,0) as srv:
        threading.Thread(target=srv.serve_forever,daemon=True).start()
        b=p.chromium.launch(headless=True,executable_path=shutil.which('chromium'))
        t=b.new_page(viewport={'width':1250,'height':900})
        errors=[]
        t.on('pageerror',lambda x:errors.append(str(x)))
        t.on('dialog',lambda x:x.accept())
        t.set_default_timeout(4000)
        t.goto(f'http://127.0.0.1:{srv.server_port}/?run={srv.launch}#{srv.key}')
        t.wait_for_selector('#recent button')
        t.click('[data-tab=cx]')
        t.fill('#agentRows input','查找山海计划')
        t.click('button:has-text("模拟召回")')
        t.wait_for_selector('.agentPreview:has-text("K902")')
        t.click('#agentRows button:has-text("暂停")')
        t.wait_for_selector('#agentRows .tag:has-text("已暂停")')
        t.click('#agentRows button:has-text("恢复")')
        t.wait_for_selector('#agentRows input')
        t.select_option('#cxProject','测试')
        t.click('[data-cx^="/local"]')
        t.click('#cxPlan')
        t.wait_for_selector('#cxResult:has-text("K902")')
        t.wait_for_selector('#cxResult:has-text("16:30")')
        if len(sys.argv)>1:t.screenshot(path=sys.argv[1],full_page=True)
        t.click('#cxPending button.primary')
        t.click('#save')
        t.wait_for_selector('#cxPending .empty')
        assert len(v.list())==3
        t.set_viewport_size({'width':390,'height':800})
        assert t.evaluate('document.documentElement.scrollWidth<=innerWidth')
        t.click('#cxGrants')
        t.wait_for_selector('#grantBtn')
        assert not errors,errors
        print('Codex preview, proposal acceptance, grant link and mobile width OK')
        b.close()
        srv.shutdown()
