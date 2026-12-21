const vm=require('node:vm'),fs=require('node:fs'),assert=require('node:assert/strict');
const page=fs.readFileSync('web/index.html','utf8'),source=fs.readFileSync('web/app.js','utf8');
const entry=new URL(process.env.TEST_URL),root=entry.origin;
const old='b'.repeat(43);
class Element {
  constructor(){this.children=[];this.open=false;this.value='';this.dataset={};this.classList={toggle(){}}}
  append(...v){this.children.push(...v)}
  add(v){this.append(v)}
  replaceChildren(...v){this.children=v}
  showModal(){this.open=true}
  close(){this.open=false}
  focus(){} setAttribute(){} scrollIntoView(){} remove(){}
}
const errorLog=[];
function start(hash,stored,blocked){
 const dom=Object.fromEntries(Array.from(page.matchAll(/ id="([^"]+)"/g),m=>[m[1],new Element()]));
 const events={},location={hash,origin:root,port:entry.port,search:entry.search};
 const sandbox={confirm:()=>true,document:{getElementById:id=>{assert(dom[id],id);return dom[id]},querySelectorAll:()=>[],createTextNode:t=>t,createElement:()=>new Element(),createElementNS:()=>new Element()},
  URL,TextDecoder,setInterval,clearInterval,location,window:{addEventListener:(k,v)=>events[k]=v},history:{replaceState(){location.hash=location.search=''}},
  sessionStorage:{getItem(){if(blocked)throw Error('blocked');return stored},setItem(k,v){if(blocked)throw Error('blocked');stored=v},removeItem(){stored=''}},
  Option:class { constructor(text,value){this.text=text;this.value=value} },
  setTimeout(){},clearTimeout(){},fetch:async(path,req)=>{
    assert.equal(req.mode,'same-origin');assert.equal(req.referrerPolicy,'same-origin');
    req.headers.Origin=root;
    try{return await fetch(root+path,req)}catch(e){console.log(e.cause);throw e}
  }};
 vm.createContext(sandbox);
 const done=vm.runInContext(source,sandbox);
 return {dom,events,location,done,stored:()=>stored};
}
const wait=async cond=>{for(let i=0;i<100;i++){if(cond())return;await new Promise(r=>setTimeout(r,20))}throw Error('timeout')};
(async()=>{
 const s=start(entry.hash,old,false);await s.done; console.log(s.dom.sessionMsg.textContent);
 assert.equal(s.stored(),entry.hash.slice(1));assert.equal(s.location.hash,'');assert.match(s.dom.port.textContent,/已连接/);
 await s.dom.detect.onclick();assert.match(s.dom.detected.textContent,/发现 2/);
 s.dom.embed.value='vec'; s.dom.answer.value='gen';
 await s.dom.apply.onclick();assert.equal(s.dom.routeModel.textContent,'规则 + 向量建议');
 await s.dom.build.onclick();assert.match(s.dom.indexStatus.textContent,/1 \/ 1/);
 s.dom.q.value='请介绍一下什么是动态规划';s.dom.mode.value='auto';
 await s.dom.send.onclick();
 assert.equal(s.dom.results.children[0].children[0].textContent,'普通对话');
 assert.equal(s.dom.results.children[1].textContent,'摘要 [1]');
 s.dom.q.value='crimson';await s.dom.send.onclick();
 assert.equal(s.dom.results.children[0].children[0].textContent,'等待选择');
 const picker=s.dom.results.children[2];
 picker.children[1].children[0].checked=true;
 await picker.children[0].children.find(x=>x.dataset.choice==='recall').onclick();
 assert.equal(s.dom.results.children[0].children[0].textContent,'仅查记忆');
 assert.match(s.dom.results.children[2].children[0].textContent,/果蔬/);
 await s.dom.send.onclick();assert.match(s.dom.results.children[0].children[1].textContent,/纠错/);
 await s.dom.loadChoices.onclick();await s.dom.choices.children[0].children[1].onclick();
 await s.dom.send.onclick();assert.equal(s.dom.results.children[0].children[0].textContent,'等待选择');
 await s.dom.clearIndex.onclick();assert.match(s.dom.indexStatus.textContent,/0 \/ 1/);
 console.log('Vector build, conversational route, abstain, manual override, correction, forget and clear OK');
 const d=s.dom;
 d.scope.value='';d.material.value='我喜欢用中文回答。我希望用英语回答。';d.sourceDoc.value='';
 await d.tabExtract.onclick();await d.extractBtn.onclick();
 assert.equal(d.labOut.children.length,3);
 d.labOut.children[1].children.at(-1).children[0].onclick();
 assert.equal(d.slot.value,'回答语言');await d.save.onclick();
 assert.equal(d.editor.open,false);
 d.labOut.children.at(-1).children.at(-1).children[0].onclick();
 await d.save.onclick();assert.equal(d.review.hidden,false);
 await d.review.children.at(-1).children[1].onclick();assert.equal(d.editor.open,false);
 await d.tabTime.onclick();assert.equal(d.labOut.children.length,3);
 await d.manage.onclick();
 d.clientLabel.value='test';d.grantKind.value='memory';d.grantProject.value='个人';d.clientType.value='codex';
 await d.grantBtn.onclick();
 assert.match(d.configText.value,/mcp_servers/);
 d.clientType.value='vscode';d.clientType.onchange();assert.ok(JSON.parse(d.configText.value).servers);
 await d.grants.children[0].children[1].onclick();assert.equal(d.configText.value,'');
 console.log('V3 extract / review / conflict / replace / timeline / MCP grant and revoke OK');
 d.cloudEnabled.checked=true;d.cloudKey.value='offline-fixture-key';
 await d.saveCloud.onclick();assert.equal(d.cloudKey.value,'');
 d.q.value='/deep /ask 苹果';await d.send.onclick();
 const nodes=e=>e instanceof Element?[e,...e.children.flatMap(nodes)]:[];
 const find=t=>nodes(d.results).find(x=>x.textContent?.includes(t));
 assert.ok(find('审核后发送'));
 const check=nodes(d.results).find(x=>x.type==='checkbox');assert.equal(check.checked,false);
 check.checked=true;check.onchange();await find('核对发送正文').onclick();
 assert.ok(find('api.deepseek.com'));
 const area=nodes(d.results).find(x=>x.rows===3);
 area.value='苹果资料';area.oninput();assert.ok(!find('确认发送给'));
 await find('核对发送正文').onclick();
 const cap=nodes(d.results).find(x=>x.value==='2048' && x.children.length===7);
 cap.value='8192';cap.onchange();assert.ok(!find('确认发送给'));
 await find('核对发送正文').onclick();
 assert.ok(find('"max_tokens": 8192'));
 const button=find('确认发送给');
 assert.equal(button.disabled,true);
 const consent=nodes(d.results).filter(x=>x.type==='checkbox').at(-1);
 consent.checked=true;consent.onchange();await button.onclick();
 assert.ok(find('模拟回答'));assert.ok(find('上限 8192'));assert.ok(find('结束原因 stop'));assert.match(d.cloudBudget.textContent,/0.00072/);
 await d.forgetCloud.onclick();assert.match(d.cloudBadge.textContent,/未开启/);
 console.log('V4 key, fragment opt-in, re-preview, private approval, mocked spending and removal OK');
 const reload=start('',s.stored(),false);await reload.done;assert.match(reload.dom.port.textContent,/已连接/);
 const stale=start('',old,false);await stale.done;assert.equal(stale.dom.session.open,true);assert.match(stale.dom.sessionMsg.textContent,/PIR-KEY/);
 stale.location.hash=entry.hash;stale.events.hashchange();await wait(()=>!stale.dom.session.open);assert.match(stale.dom.port.textContent,/已连接/);
 const noKey=start('','',true);await noKey.done;assert.equal(noKey.dom.session.open,true);
 noKey.dom.sessionInput.value='https://example.org/'+entry.hash;await noKey.dom.reconnect.onclick();assert.equal(noKey.dom.session.open,true);
 noKey.dom.sessionInput.value=entry.href;await noKey.dom.reconnect.onclick();assert.equal(noKey.dom.session.open,false);
 await noKey.dom.detect.onclick();assert.match(noKey.dom.detected.textContent,/发现 2/);
 console.log('JS + live HTTP: newest key, reload, stale tab, fragment refresh, manual link, wrong origin, blocked storage, detect, configure OK');
})().catch(e=>{console.error(e.stack);process.exitCode=1});
