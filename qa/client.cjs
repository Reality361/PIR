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
  URL,btoa,TextDecoder,setInterval,clearInterval,location,window:{addEventListener:(k,v)=>events[k]=v},history:{replaceState(){location.hash=location.search=''}},
  sessionStorage:{getItem(){if(blocked)throw Error('blocked');return stored},setItem(k,v){if(blocked)throw Error('blocked');stored=v},removeItem(){stored=''}},
  Option:class { constructor(text,value){this.text=text;this.value=value} },
  setTimeout(){},clearTimeout(){},fetch:async(path,req)=>{
    assert.equal(req.mode,'same-origin');assert.equal(req.referrerPolicy,'same-origin');
    req.headers.Origin=root;
    try{return await fetch(root+path,req)}catch(e){console.log(e.cause);throw e}
  }};
 vm.createContext(sandbox);
 const done=vm.runInContext(source,sandbox);
 return {dom,events,location,done,openCx:()=>vm.runInContext("go('cx')",sandbox),stored:()=>stored};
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
 s.openCx();
 await wait(()=>d.cxPending.children.length);
 await wait(()=>d.agentRows.children.length);
 const control=label=>nodes(d.agentRows).find(x=>x.textContent===label);
 nodes(d.agentRows).find(x=>x.placeholder?.startsWith('模拟一句任务')).value='参考苹果文档';
 await control('模拟召回').onclick();
 assert.ok(nodes(d.agentRows).some(x=>x.textContent?.includes('苹果')));
 await control('暂停').onclick();assert.ok(control('已暂停'));
 await control('恢复').onclick();assert.ok(control('模拟召回'));
 console.log('Automation preview, suspension and resume OK');
 d.cxTask.value='/recall 苹果';d.cxProject.value='个人';d.cxBudget.value='240';
 await d.cxPlan.onclick();assert.ok(nodes(d.cxResult).some(x=>x.textContent==='苹果'));
 assert.ok(!nodes(d.cxResult).some(x=>x.textContent==='喜欢青苹果'));
 nodes(d.cxPending).find(x=>x.textContent==='审核').onclick();
 assert.equal(d.body.value,'喜欢青苹果');await d.save.onclick();
 assert.equal(d.editor.open,false);
 await wait(()=>nodes(d.cxPending).some(x=>x.textContent==='目前没有待审候选'));
 await d.cxPlan.onclick();assert.ok(nodes(d.cxResult).some(x=>x.textContent==='喜欢青苹果'));
 await d.cxDetect.onclick();
 d.cxMode.value='hybrid';d.cxModel.value='gen';await d.cxSave.onclick();
 assert.match(d.cxStatus.textContent,/混合/);
 d.cxTask.value='两台电脑同时保存时有时会覆盖，怎么解决？';
 await d.cxPlan.onclick();
 assert.ok(nodes(d.cxResult).some(x=>x.textContent==='深入'));
 assert.ok(nodes(d.cxResult).some(x=>x.textContent?.includes('gen · ')));
 d.cxMode.value='off';await d.cxSave.onclick();
 assert.match(d.cxStatus.textContent,/离线/);
 console.log('Ollama detect, configure, route and disable OK');
 console.log('Codex UI preview, suggestion review and active recall OK');
 d.mode.value='auto';d.engine.value='codex';await d.engine.onchange();
 assert.equal(d.webCodex.hidden,false);assert.equal(d.webModel.children.length,2);
 d.webModel.value='example-sol';d.webModel.onchange();
 assert.equal(d.webEffort.value,'auto');assert.equal(d.webEffort.children.length,5);
 d.webEffort.value='low';d.webEffort.onchange();d.q.value='/ask 苹果';d.scope.value='';await d.send.onclick();
 assert.ok(find('审核后发送 · example-sol'));
 const permit=nodes(d.results).find(x=>x.type==='checkbox');permit.checked=true;permit.onchange();
 await find('核对发送正文').onclick();
 const perTurn=nodes(d.results).find(x=>x.value==='low'&&x.children.length===5);
 assert.ok(perTurn);assert.ok(find('"effort": "low"'));
 perTurn.value='high';perTurn.onchange();assert.ok(!find('确认发送给 Codex'));
 await find('核对发送正文').onclick();assert.ok(find('"effort": "high"'));
 const codexSend=find('确认发送给 Codex');assert.ok(codexSend.disabled);
 const agree=nodes(d.results).filter(x=>x.type==='checkbox').at(-1);
 agree.checked=true;agree.onchange();await codexSend.onclick();
 assert.ok(find('苹果 [1]'));assert.ok(find('请求强度 高 · high'));assert.equal(d.webEffort.value,'low');
 d.engine.value='flash';d.engine.onchange();
 d.cloudBase.value='https://relay.example.org/v1/chat/completions';d.cloudBase.oninput();
 assert.equal(d.relayOptions.hidden,false);
 d.relayCompat.checked=true;d.relayFlash.value='relay-example';d.cloudKey.value='dummy-relay-credential';d.cloudEnabled.checked=true;
 await d.saveCloud.onclick();assert.equal(d.cloudKey.value,'');
 assert.equal(d.cloudBase.value,'https://relay.example.org/v1');
 d.q.value='/chat 你好';await d.send.onclick();await find('核对发送正文').onclick();
 assert.ok(find('https://relay.example.org/v1/chat/completions'));
 assert.ok(find('relay-example'));assert.ok(find('确认发送给中转站'));
 await d.forgetCloud.onclick();d.engine.value='local';d.engine.onchange();
 d.knowledge.value='first';d.knowledge.onchange();d.q.value='什么是苹果？';
 await d.send.onclick();assert.ok(find('依据资料回答'));
 console.log('Codex picker + private consent + simulated exec, relay preview and knowledge-first OK');
 const office=Buffer.from(process.env.TEST_BOOK,'base64');
 const picked=()=>d.files.onchange({target:{files:[{name:'计划.xlsx',size:office.length,arrayBuffer:async()=>office}]}});
 d.importLevel.value='3';d.scope.value='';await picked();
 assert.equal(d.docPreview.open,true);
 assert.equal(d.docRows.children.length,2);
 const sheet=d.docRows.children[0].children[1];sheet.open=true;sheet.ontoggle();
 assert.match(sheet.children[1].textContent,/A3=我喜欢用 Python/);
 d.docClose.onclick();assert.equal(d.docRows.children.length,0);
 await picked();d.docNone.onclick();assert.equal(d.docCommit.disabled,true);
 d.docAll.onclick();const other=d.docRows.children[1].children[0].children[0];
 other.checked=false;other.onchange();assert.match(d.docCommit.textContent,/1 篇/);
 d.docProject.value='新项目';await d.docCommit.onclick();
 assert.match(d.docStatus.textContent,/已导入 1 篇/);
 const extract=nodes(d.docResult).find(x=>x.textContent==='提取候选');
 await extract.onclick();
 assert.ok(nodes(d.labOut).some(x=>x.textContent?.includes('研发 · A3')));
 assert.equal(d.docPreview.open,false);
 console.log('XLSX local preview, cancel, select sheet, import, candidates with cell provenance OK');
 const reload=start('',s.stored(),false);await reload.done;assert.match(reload.dom.port.textContent,/已连接/);
 const stale=start('',old,false);await stale.done;assert.equal(stale.dom.session.open,true);assert.match(stale.dom.sessionMsg.textContent,/PIR-KEY/);
 stale.location.hash=entry.hash;stale.events.hashchange();await wait(()=>!stale.dom.session.open);assert.match(stale.dom.port.textContent,/已连接/);
 const noKey=start('','',true);await noKey.done;assert.equal(noKey.dom.session.open,true);
 noKey.dom.sessionInput.value='https://example.org/'+entry.hash;await noKey.dom.reconnect.onclick();assert.equal(noKey.dom.session.open,true);
 noKey.dom.sessionInput.value=entry.href;await noKey.dom.reconnect.onclick();assert.equal(noKey.dom.session.open,false);
 await noKey.dom.detect.onclick();assert.match(noKey.dom.detected.textContent,/发现 2/);
 console.log('JS + live HTTP: newest key, reload, stale tab, fragment refresh, manual link, wrong origin, blocked storage, detect, configure OK');
})().catch(e=>{console.error(e.stack);process.exitCode=1});
