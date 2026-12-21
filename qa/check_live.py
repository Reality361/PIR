"""Dev-only browser integration with local fixtures, no provider or live secrets."""
from pathlib import Path
import os,sys,tempfile,threading,time,json,io
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'PIR'))
import app,deepseek,router
from vault import Vault
from playwright.sync_api import sync_playwright

proof=r"""## 归并排序的时间复杂度

设最坏运行时间为 \(T(n)\)。合并两个有序数组时，每次比较至少输出一个元素，所以总比较次数至多为 $n-1$。

**递推关系**

\[
 T(n)=T\left(\left\lfloor \frac n2\right\rfloor\right)
+
 T\left(\left\lceil \frac n2\right\rceil\right)+\Theta(n)
\]

**结论**　标准归并排序的各层合并工作量均有线性上界。

$$\boxed{T(n)=\Theta(n \log n)}$$

| 阶段 | 时间 |
|---|---|
| 合并 | $\Theta(n)$ |

~~~cpp
int mid = left + (right - left) / 2; // $literal$
~~~

代码 \x60$not_math$\x60 保留。<script>bad()</script> ![no](https://example.invalid/test.png)
""".replace(r'\x60',chr(96))
attempts=[]
def remote(key,body,report):
    attempts.append(1)
    assert body['stream'] and body['stream_options']['include_usage']
    report('waiting')
    time.sleep(.2)
    if len(attempts)==2:raise deepseek.Failure('模拟 503')
    report('connected')
    class Reader:
        def __init__(self):self.rows=iter([dict(reasoning_content='private-fixture'),dict(content=proof[:65]),dict(content=proof[65:]),{}])
        def readline(self,n):
            row=next(self.rows,None)
            if row is None:return b'data: [DONE]\n'
            time.sleep(.45)
            data=dict(choices=[dict(delta=row,finish_reason=None if row else 'stop')])
            if not row:data['usage']=dict(prompt_tokens=121,completion_tokens=12411,completion_tokens_details={'reasoning_tokens':10539})
            return b'data: '+json.dumps(data).encode()+b'\n'
    return deepseek.read_stream(Reader(),key,report)
def local(*args):
    time.sleep(.65)
    return r'本机回答 $O(n\log n)$'
def snap(page,name):
    if os.getenv('PIR_QA_SCREEN'):
        page.locator('#results').screenshot(path=str(Path(os.environ['PIR_QA_SCREEN'])/(name+'.png')))
with tempfile.TemporaryDirectory() as td, sync_playwright() as pw:
 v=Vault(Path(td)/'browser.db')
 v.settings(dict(answer='qwen2.5:1.5b'))
 v.cloud.configure(dict(enabled=True,storage='session',key='local-test-fixture',auto=True,monthly=30,daily=2,limit=16384,fallback=True))
 with patch.object(deepseek,'call',side_effect=remote),patch.object(router,'generate',side_effect=local),app.server(v,0) as srv:
    threading.Thread(target=srv.serve_forever,daemon=True).start()
    b=pw.chromium.launch(executable_path=os.getenv('PIR_TEST_BROWSER') or None,headless=True,args=['--disable-gpu'])
    try:
        p=b.new_page(viewport={'width':1360,'height':900},locale='zh-CN')
        p.set_default_timeout(4500)
        errors=[];hosts=[]
        p.on('pageerror',lambda e:errors.append(str(e)))
        p.on('console',lambda m: print(m.text[:200]) if m.type=='error' else None)
        p.on('request',lambda req:hosts.append(req.url))
        p.goto(f'http://127.0.0.1:{srv.server_port}/?run={srv.launch}#{srv.key}')
        p.locator('#port').get_by_text('已连接',exact=False).wait_for()
        p.click('#demoMath')
        p.locator('.prose .katex').first.wait_for()
        assert not p.locator('.mathError').count()
        p.evaluate('document.fonts.ready')
        snap(p,'demo')
        assert not attempts
        def send():
            p.fill('#q','/deep 请严格证明归并排序的时间复杂度，并解释递推关系。')
            p.click('#send')
            p.get_by_text('核对发送正文',exact=True).click()
            p.get_by_text('确认发送给 DeepSeek · 可能收费',exact=True).click()
        send()
        p.get_by_text('云端思考中',exact=True).wait_for()
        snap(p,'thinking')
        p.get_by_text('云端正在生成正文',exact=True).wait_for()
        p.locator('.liveDraft').get_by_text('归并排序',exact=False).first.wait_for()
        p.locator('.prose').wait_for()
        p.evaluate('document.fonts.ready')
        snap(p,'rendered')
        print('math',p.locator('.prose .katex').count(),'table',p.locator('.prose table').count(),'hl',p.locator('.hljs-keyword,.hljs-type').count(),errors)
        assert p.locator('.prose .katex').count()==5
        assert p.locator('.prose table').count()==1
        assert p.locator('.prose .hljs span').count()>0
        assert not p.locator('.prose script,.prose img,.prose a').count()
        assert 'private-fixture' not in p.content()
        p.get_by_text('查看原文',exact=True).click()
        assert p.locator('.rawAnswer').is_visible() and p.locator('.rawAnswer').text_content()==proof.strip()
        p.get_by_text('查看排版',exact=True).click()
        p.set_viewport_size(dict(width=390,height=844))
        assert p.evaluate('document.documentElement.scrollWidth<=innerWidth')
        p.set_viewport_size(dict(width=1360,height=900))
        send()
        p.locator('.liveLocal').wait_for()
        assert 'qwen2.5:1.5b' in p.locator('.liveLocal').inner_text()
        snap(p,'fallback')
        p.locator('.prose .katex').first.wait_for()
        assert '本机回答' in p.locator('.prose').inner_text()
        p.fill('#q','/local /chat 归并排序');p.click('#send')
        p.locator('.prose .katex').first.wait_for()
        p.click('#addDoc')
        p.fill('#body',proof+r' $\unknowncommand{x}$')
        p.click('#notePreview')
        assert p.locator('#noteView .katex').count()==5 and p.locator('#noteView .mathError').count()==1
        assert all(u.startswith('http://127.0.0.1:') for u in hosts),hosts
        assert not errors and len(attempts)==2,(errors,attempts)
        print('Live, fallback, local, offline assets, Math, code, Markdown, document preview and mobile layout passed')
    finally:
        b.close();srv.shutdown()
