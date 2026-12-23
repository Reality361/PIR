"use strict";
const $=id=>document.getElementById(id);
let apiKey='', generation=0;
const validKey=s=>typeof s==='string' && /^[A-Za-z0-9_-]{43}$/.test(s);
function readKey(value){
 const text=value.trim().replace(/[\r\n]/g,'');
 if(validKey(text))return text;
 try{
  const url=new URL(text);
  if(url.origin===location.origin && url.pathname==='/' && !url.username && !url.password){
   const candidate=url.hash.slice(1);
   if(validKey(candidate))return candidate;
  }
 }catch{}
 return '';
}
function sessionPrompt(detail){$('cloudKey').value='';
 $('sessionMsg').textContent=detail;
 if(!$('session').open)$('session').showModal();
 $('sessionInput').focus();
}
function savedKey(){
 try{return sessionStorage.getItem('pir')||''}catch{return ''}
}
function storeKey(value){
 try{
  if(value)sessionStorage.setItem('pir',value);
  else sessionStorage.removeItem('pir');
 }catch{} // Some browsers disable storage. In-memory use still works.
}
async function connect(value){
 clearPreview();
 clearLab();resetManagement();
 const key=readKey(value);
 if(!key){
  sessionPrompt('PIR-LINK · 请在下方粘贴本次 Start.cmd 显示的完整链接。');
  return;
 }
 const version=++generation;
 apiKey=key;
 try{
  await refresh();
  if(version!==generation)return;
  storeKey(key);
  $('sessionInput').value='';
  $('session').close();
  $('detected').textContent='';
  $('port').textContent=location.port+' · 已连接';
 }catch(e){
  if(version===generation && e.status!==403)sessionPrompt(e.message);
 }
}
function fromAddress(){
 const raw=location.hash;
 // Consume the fragment before making any application requests.
 if(raw || location.search)history.replaceState(null,'','/');
 return connect(raw?raw.slice(1):savedKey());
}
let tab='home',state,current,timer,serial=0;
let cxSeq=0,cxInboxSeq=0,cxEngineSeq=0;
const tabs={cx:['CODEX','Codex 助手'],home:['ROUTER','路由台'],doc:['KNOWLEDGE','知识库'],memory:['MEMORY','个人记忆'],setup:['SETTINGS','模型与数据']};
const labels={clarify:'等待选择',find:'查找原文',recall:'仅查记忆',draft:'记忆草稿',ask:'依据资料回答',chat:'普通对话'};
const paths={cx:'M4 4h16v16H4zM7 9l3 3-3 3M13 15h4',route:'M4 5h6v14H4zM10 12h5V5h5M15 12v7h5M18 3l2 2-2 2M18 17l2 2-2 2',docs:'M4 3h6l2 2h8v16H4zM8 10h8M8 15h6',memory:'M12 2l9 5v10l-9 5-9-5V7zM3 7l9 5 9-5M12 12v10',setup:'M3 6h4m4 0h10M3 18h10m4 0h4M7 4h4v4H7zM13 16h4v4h-4z',arrow:'M4 12h16m-6-6 6 6-6 6'};
function icon(el,key){
 const svg=document.createElementNS('http://www.w3.org/2000/svg','svg'),p=document.createElementNS(svg.namespaceURI,'path');
 for(const [k,v] of Object.entries({width:19,height:19,viewBox:'0 0 24 24',stroke:'currentColor',fill:'none','stroke-width':1.7,'stroke-linejoin':'round','stroke-linecap':'round'}))svg.setAttribute(k,v);
 p.setAttribute('d',paths[key]);svg.append(p);el.append(svg);
}
document.querySelectorAll('[data-i]').forEach(x=>icon(x,x.dataset.i));
function elem(tag,text,cls){
 const n=document.createElement(tag);n.textContent=text||'';if(cls)n.className=cls;return n;
}
function notify(m){
 if($('editor').open){$('err').textContent=m;return}
 clearTimeout(timer);$('toast').textContent=m;$('toast').hidden=false;timer=setTimeout(()=>$('toast').hidden=true,6000);
}
window.onunhandledrejection=e=>notify(e.reason?.message||'操作失败，请重试。');
function answerView(text){
 return typeof window.PIRRender==='function'?window.PIRRender(text):elem('p',text,'response');
}
async function readLive(response,update){
 const reader=response.body.getReader(),decoder=new TextDecoder();
 let buf='';
 try{
  for(;;){
   const {value,done}=await reader.read();
   buf+=decoder.decode(value,{stream:!done});
   const lines=buf.split('\n');buf=lines.pop();
   for(const line of lines){
    if(!line.trim())continue;
    const event=JSON.parse(line);
    if(event.stage==='final')return event.result;
    if(event.stage==='error')throw Object.assign(Error(event.error||'未完成结算'),{server:true});
    update(event);
   }
   if(done)throw Error('响应中断');
  }
 }finally{reader.releaseLock()}
}
function progressView(host,model){
 const start=Date.now(),bar=elem('div','','liveBar'),head=elem('div','','row'),stateLabel=elem('strong','正在核对预算'),
 chip=elem('span',model,'tag'),clock=elem('span','0 秒','push liveClock'),detail=elem('div','','muted'),
 reason=elem('p','','warn'),draft=elem('div','','response liveDraft');
 const labels={codex:'Codex CLI 正在请求回答',connecting:'连接云端',waiting:'已发送 · 等待云端响应',connected:'云端已连接 · 等待首段内容',
  thinking:'云端思考中',writing:'云端正在生成正文',local:'已回退 · 本机正在处理'};
 let stage='',last=start,body='',localStart=null;
 head.append(chip,stateLabel,clock);bar.append(head,detail);
 head.setAttribute('role','status');draft.setAttribute('aria-live','off');
 reason.hidden=true;
 host.replaceChildren(bar,reason,draft);
 const tick=()=>{
  const now=Date.now(),gap=Math.floor((now-last)/1000);
  clock.textContent='已用 '+Math.floor((now-start)/1000)+' 秒';
  let msg=localStart?'本机已用 '+Math.floor((now-localStart)/1000)+' 秒 · 等待 Ollama 返回':
   stage==='writing'?'已收到 '+body.length+' 个正文字符':stage==='thinking'?'正在接收思考信号，思考原文不显示':'等待服务响应';
  if(!localStart&&gap>=10)msg+=' · 已 '+gap+' 秒没有新数据，尚未切换到本机';
  detail.textContent=msg;
 };
 tick();
 const timer=setInterval(tick,1000);
 return {
  update(e){
   if(!Object.hasOwn(labels,e.stage))return;
   last=Date.now();
   if(stage!==e.stage){
    stage=e.stage;stateLabel.textContent=labels[stage];
    if(e.model)chip.textContent=e.model;
    if(stage==='local'){
     localStart=last;bar.className='liveBar liveLocal';
     reason.hidden=false;reason.textContent='云端 '+(e.cloud_ms/1000).toFixed(1)+' 秒 · '+e.reason;
     body='';draft.textContent='';
    }
   }
   if(stage==='writing'&&e.text){body+=e.text;draft.textContent=body}
   tick();
  },
  failed(msg){host.replaceChildren(elem('p',msg,'warn'));if(body)host.append(elem('p','已收到的部分正文','muted'),answerView(body))},
  stop(){clearInterval(timer)}
 };
}
async function api(action,data={},update=null){
 const version=generation;
 if(!apiKey){
  sessionPrompt('PIR-LINK · 需要本次启动链接。');
  throw Error('请先连接 PIR 工作台。');
 }
 let r,obj;
 try{
  r=await fetch('/api/'+action,{method:'POST',mode:'same-origin',redirect:'error',
    referrerPolicy:'same-origin',cache:'no-store',
    headers:{'Content-Type':'application/json','X-PIR-Key':apiKey},body:JSON.stringify(data)});
  obj=update&&r.ok?await readLive(r,event=>{if(version===generation)update(event)}):await r.json();
 }catch(err){
  if(err.server)throw err;
  if(update)throw Error('实时连接已中断，后台请求可能仍在执行。');
  throw Error('PIR-NET · 无法连接工作台。请确认 Start.cmd 正在运行，使用它显示的最新链接。');
 }
 if(version!==generation)throw Error('会话已切换，请核对当前页面。');
 if(!r.ok){
  const message=(obj.code?obj.code+' · ':'')+(obj.error||'服务不可用');
  if(r.status===403){
   apiKey='';storeKey('');resetManagement();clearLab();clearPreview();
   $('port').textContent='未连接';
   sessionPrompt(message);
  }
  const err=Error(message);
  err.status=r.status;
  err.code=obj.code;
  throw err;
 }
 return obj;
}
function options(el,list,blank,value){
 el.replaceChildren(new Option(blank,''));
 for(let x of list)el.add(new Option(x,x));
 if(list.includes(value))el.value=value;
}
function modelOptions(list=[]){
 for(const k of ['answer','embed']){
  const m=state.config[k], all=list.filter(name=>/embed|bge-|e5-/i.test(name)===(k==='embed'));
  const choices=[...new Set([...all,...(m?[m]:[])])];
  options($(k),choices,k==='embed'?'关闭向量 · 保留关键词与同义词':'关闭生成',m);
  for(const name of list)if(!choices.includes(name))$(k).add(new Option(name,name));
 }
}
let building=false,stop=false;
function showIndex(x){
 state.index=x;
 $('indexStatus').textContent=x.enabled?x.ready+' / '+x.total+' 个有效片段':'未开启';
 $('meter').max=x.total||1;$('meter').value=x.ready;
 $('indexInfo').textContent=!x.enabled?'关键词与同义词检索始终可用。开启向量后，在这里生成索引。':
 building?'正在本机处理，每批最多 6 片。保持页面开启，暂停后可继续。':
 x.total===0?'导入资料或保存记忆后再补建。':x.total===x.ready?'已覆盖所有有效片段。编辑后只需补建变化部分。':'还有 '+(x.total-x.ready)+' 个片段需要补建。其余片段仍可用关键词检索。';
 $('searchModel').textContent=x.enabled?'混合检索 · 向量 '+x.ready+'/'+x.total:'BM25 + 同义词';
 $('build').disabled=building||!x.enabled||x.total===x.ready;
 $('clearIndex').disabled=building||!x.enabled;
 $('pause').hidden=!building;
 for(const id of ['apply','off','detect'])$(id).disabled=building;
}
function clearResults(){$('results').dataset.review='';homeCandidates=[];serial++;$('results').hidden=true;$('results').replaceChildren()}
async function refresh(){
 state=await api('state');drawCloud(state.cloud);clearResults();resetManagement();
 $('dc').textContent=state.items.filter(x=>x.kind==='doc').length;
 $('mc').textContent=state.items.length-Number($('dc').textContent);
 const projects=[...new Set(state.items.map(x=>x.project))].sort();
 clearCx();options($('cxProject'),projects,'只判断任务，不查库',$('cxProject').value);
 options($('scope'),projects,'全部项目',$('scope').value);
 $('projects').replaceChildren(...projects.map(x=>new Option(x,x)));
 $('routeModel').textContent=state.config.embed?'规则 + 向量建议':'规则 + 字符近邻';
 showIndex(state.index);
 $('choices').hidden=true;$('choices').replaceChildren();
 $('ansModel').textContent=state.config.answer||'未开启';
 $('location').textContent=state.path;
 $('port').textContent=location.port+' · 已连接';
 modelOptions();render();
}
function entry(x){
 const btn=elem('button','','entry'),desc=elem('span',x.title),i=elem('i');
 icon(i,x.kind==='doc'?'docs':'memory');
 const exp=x.voided?' · 已取代':x.starts>state.day?' · 生效于 '+x.starts:x.expires?(x.expires<state.day?' · 已过期':' · 有效至 '+x.expires):'';
 desc.append(elem('small',[x.category,x.project,new Date(x.updated).toLocaleDateString(),x.size+' 字','L'+x.privacy].join(' · ')+exp));
 btn.append(i,desc);btn.onclick=()=>openItem(x.id);return btn;
}
function render(){
 $('en').textContent=tabs[tab][0];$('title').textContent=tabs[tab][1];
 document.querySelectorAll('[data-tab]').forEach(b=>b.classList.toggle('active',b.dataset.tab===tab));
 $('scopeBox').hidden=['setup','cx'].includes(tab);
 for(const n of ['home','records','setup','cx'])$(n).hidden=n!==(['doc','memory'].includes(tab)?'records':tab);
 if(!state||tab==='setup')return;
 if(tab==='cx'){loadCx();loadAgent();cxSettings('load');return}
 const items=state.items.filter(x=>!$('scope').value||x.project===$('scope').value);
 $('studio').hidden=tab!=='memory';
 const home=tab==='home',doc=tab==='doc';
 const host=$(home?'recent':'list');host.replaceChildren();
 const key=$('filter').value.trim().toLowerCase();
 const rows=home?items.slice(0,4):items.filter(x=>x.kind===tab&&[x.title,x.project,x.source,x.category].join(' ').toLowerCase().includes(key));
 $('importLevel').hidden=$('import').hidden=!doc;$('new').textContent=doc?'新增笔记':'新增记忆';
 $('listIntro').textContent=doc?'支持 DOCX、XLSX、PPTX、CSV、TSV、Markdown 和 TXT。先在本机预览，再选择要保存的内容。':'只有确认保存的内容才会写入。过期记忆保留在此处，不再参与检索。';
 if(!rows.length){
  const empty=elem('div','','empty');empty.append(elem('p',key&&!home?'没有符合条件的记录':'这里暂时没有记录'));
  if(home||doc){
   const b=elem('button','导入文档或表格','link');b.onclick=()=>$('files').click();empty.append(b);
   if(home)empty.append(elem('p','也可以先试试上方的「记住一条偏好」','muted'));
  }
  host.append(empty);
 }
 rows.forEach(x=>host.append(entry(x)));
}
function go(n){clearCx();$('cloudKey').value='';resetManagement();$('choices').hidden=true;$('choices').replaceChildren();tab=n;$('filter').value='';render()}
document.querySelectorAll('[data-tab]').forEach(b=>b.onclick=()=>go(b.dataset.tab));
$('goSetup').onclick=()=>go('setup');
$('scope').onchange=()=>{clearResults();clearLab();$('sourceDoc').value='';render()};
$('filter').oninput=render;
$('addDoc').onclick=()=>edit({kind:'doc'});
$('new').onclick=()=>edit({kind:tab});
async function openItem(id,pos,rev){
 const x=await api('item',{id});
 if(rev!==undefined&&x.rev!==rev){notify('该记录已修改，请重新检索。');return}
 edit(x);
 if(pos!==undefined){
  const chars=Array.from(x.body),start=chars.slice(0,pos).join('').length;
  $('body').focus();$('body').setSelectionRange(start,start+chars.slice(pos,pos+640).join('').length);
 }
}
function closePreview(){
 $('noteView').hidden=true;$('noteView').replaceChildren();$('notePreview').textContent='预览 Markdown 和公式';
}
$('body').oninput=closePreview;
$('notePreview').onclick=()=>{
 if(!$('noteView').hidden)return closePreview();
 $('noteView').replaceChildren(answerView($('body').value));$('noteView').hidden=false;
 $('notePreview').textContent='收起预览';
};
function edit(x){
 closePreview();
 reviewing=null;current=x;$('itemLevel').value=String(x.privacy??2);const mem=x.kind==='memory';
 $('starts').value=x.starts??state.day;$('slot').value=x.slot||'';
 $('temporal').hidden=!mem;$('review').hidden=true;$('review').replaceChildren();
 $('historyBox').open=false;$('historyBox').hidden=!mem||!x.id;$('revisions').replaceChildren();
 $('err').textContent='';$('editorTitle').textContent=(x.id?'编辑':'新增')+(mem?'记忆':'文档');
 $('name').value=x.title||'';$('body').maxLength=mem?3000:500000;$('body').value=x.body||'';
 $('project').value=x.project||$('scope').value||'个人';$('source').value=x.source||'手动录入';
 $('memFields').hidden=!mem;$('category').value=x.category||'事实';$('expires').value=x.expires||'';
 $('delete').hidden=!x.id;
 $('editHint').textContent=x.id?'保存会替换原文，并重建对应索引。':mem?'这是待确认的草稿。关闭窗口会放弃本次编辑。':'输入正文或粘贴 Markdown，保存后即可检索。';
 if(!$('editor').open)$('editor').showModal();
}
$('close').onclick=()=>$('editor').close();
async function mutation(button,action,data){
 if(button.dataset.busy)return;
 button.disabled=true;$('err').textContent='';
 try{
  button.dataset.busy='yes';
  const result=await api(action,{...data,confirm:true});
  if(result.conflicts){conflictReview(result,data.item);return}
  const homeBatch=reviewing&&homeCandidates.includes(reviewing)?homeCandidates.filter(x=>x!==reviewing):[];
  if(reviewing)queue=queue.filter(x=>x!==reviewing);
  $('editor').close();await refresh();
  if(homeBatch.length){
   homeCandidates=homeBatch;
   const host=$('results');host.hidden=false;host.replaceChildren(elem('p','尚未保存的候选','muted'));drawQueue(host,homeCandidates);
  }
  if(labMode)await lab(labMode);
  notify(action==='save'?'已保存并更新索引':'已从当前库删除');
 }finally{button.dataset.busy='';button.disabled=false}
}
$('save').onclick=()=>mutation($('save'),'save',{item:editorData()});
$('delete').onclick=()=>{
 if(confirm('从当前库永久删除「'+current.title+'」、全部修订历史及对应索引？此前的备份不会改变。'))
 return mutation($('delete'),'delete',{id:current.id,rev:current.rev});
};
async function run(override='',forced=''){
 const q=$('q').value.trim();if(!q||$('send').disabled){if(!q)$('q').focus();return}
 const id=++serial,r=$('results'),mode=override||$('mode').value,scope=$('scope').value;
 r.dataset.review='';$('send').disabled=true;r.hidden=false;r.replaceChildren(elem('p',$('engine').value==='codex'?'本机检索并核对 Codex CLI 模型，尚未发送问题…':'正在本机处理…'));
 try{
  const x=await api('query',{query:q,mode,project:scope,engine:forced||$('engine').value||'policy',knowledge:$('knowledge').value||'smart',codexModel:$('webModel').value,codexEffort:$('webEffort').value||'auto',privacy:Number($('questionLevel').value||1)});
  if(id!==serial)return;
  if(x.review&&q!==$('q').value.trim()){clearResults();notify('问题已更改，请重新运行。');return}
  const top=elem('div','','row');top.append(elem('span',labels[x.route],'tag'),elem('span',x.reason,'muted'),elem('span',(x.review?'本机路由 ':'')+x.ms+' ms','push hint'));
  top.append(elem('span',(x.review?'建议云端':x.execution.engine==='local'?'本机处理':'未发送')+' · '+x.execution.reason,'muted'));
  r.replaceChildren(top);
  if(x.warning)r.append(elem('p',x.warning,'warn'));
  if(x.route==='clarify')r.append(routePicker(q,scope,id,x.route));
  if(x.candidates?.length){
   r.append(elem('p','从你的输入提取了以下候选，尚未保存。','muted'));homeCandidates=x.candidates;drawQueue(r,homeCandidates);
  }
  if(x.review){cloudReview(x,id,r);return}
  if(x.route==='ask'&&!x.hits.length&&!q.startsWith('/'))r.append(action('不查库，改用普通对话',()=>run('chat'),'link'));
  if(x.execution.engine!=='local')r.append(action('改用本机处理',()=>run(/^\/(?:auto|deep|cloud|codex)\s+\/(?:ask|chat)\s/i.test($('q').value.trim())?'auto':x.route,'local')));
  if(x.draft){
   r.append(elem('p','记忆草稿在本机处理，无需调用 Codex 或设置思考强度。','muted'));
   r.append(elem('p',x.draft,'response'));
   const btn=elem('button','审核记忆草稿','primary');
   btn.onclick=()=>edit({kind:'memory',privacy:Math.max(2,x.privacy),body:x.draft,title:Array.from(x.draft).slice(0,32).join(''),source:'路由台 · 手动确认',category:/喜欢|习惯|偏好/.test(x.draft)?'偏好':'事实'});
   r.append(btn);
  }
  if(x.answer)r.append(answerView(x.answer),elem('p',x.model+' · 模型生成，请核对原文','muted'));
  if(x.hits.length){
   r.append(elem('p','检索到 '+x.hits.length+' 个片段，点击可查看原文'+(x.model?'。已向本机模型提供前 '+x.used+' 个片段。':''),'muted'));
   x.hits.forEach((h,i)=>{
    const b=elem('button','','hit');
    b.append(elem('strong','['+(i+1)+'] '+h.title),elem('small',[h.project,h.category,h.source,'第 '+(h.pos+1)+' 字起',...(h.channels||[]),...(h.similarity!=null?['相似度 '+h.similarity.toFixed(2)]:[])].join(' · ')),elem('p',h.snippet));
    b.onclick=()=>openItem(h.id,h.pos,h.rev);r.append(b);
   });
  }else if(!x.warning&&!x.draft&&!x.answer)r.append(elem('p','没有匹配的片段，请缩短关键词或更换项目。','muted'));
  if(x.route==='chat'&&!q.startsWith('/')&&!x.reason.includes('明确不查库'))r.append(action('改为依据资料回答',()=>run('ask'),'link'));
  if(x.route!=='clarify' && !q.startsWith('/')){
   const more=elem('details'),summary=elem('summary','路由不合适？改选操作');
   more.append(summary,routePicker(q,scope,id,x.route));r.append(more);
  }
 }catch(e){if(id===serial)r.replaceChildren(elem('p',e.message,'warn'))}
 finally{$('send').disabled=false}
}
function routePicker(q,scope,id,selected){
 const panel=elem('div','','picker'),row=elem('div','','row'),persist=elem('input'),label=elem('label','');
 persist.type='checkbox';label.append(persist,document.createTextNode('保存原句与选择，仅用于「'+(scope||'全部项目')+'」范围内相同的请求'));
 for(const route of ['chat','find','recall','ask','draft']){
  const b=elem('button',route==='chat'?'对话 · 不查库':labels[route]);
  b.dataset.choice=route;
  b.onclick=async()=>{
   if(id!==serial||$('send').disabled)return;
   if($('q').value.trim()!==q||$('scope').value!==scope){notify('问题或范围已变，请重新运行。');return}
   if(persist.checked){
    if(!confirm('将原句和「'+labels[route]+'」保存在本机，并在相同范围内自动执行此选择？'))return;
    $('send').disabled=true;
    try{await api('correct',{query:q,project:scope,route,confirm:true});notify('已保存路由纠错。')}
    finally{$('send').disabled=false}
    if(id!==serial||$('q').value.trim()!==q||$('scope').value!==scope)return;
   }
   await run(route);
  };
  row.append(b);
 }
 panel.append(row);
 if(!q.startsWith('/'))panel.append(label);
 return panel;
}
$('send').onclick=()=>run();$('q').onkeydown=e=>{if((e.ctrlKey||e.metaKey)&&e.key==='Enter')run()};
document.querySelectorAll('[data-example]').forEach(b=>b.onclick=()=>{if($('send').disabled)return;$('q').value=b.dataset.example;$('mode').value='auto';displayStrategy();run()});
let batchId=0, batch=[], importing=false;
const importDialog=$('docPreview');
function clearPreview(){
 ++batchId;batch=[];
 $('docRows').replaceChildren();$('docWarnings').replaceChildren();
 $('docResult').replaceChildren();$('docStatus').textContent='';
 $('docProject').value='';
 if(importDialog.open)importDialog.close();
}
function updateBatch(){
 const count=batch.filter(x=>x.box.checked).length;
 const level=Number($('docLevel').value);
 $('docPolicy').textContent=level===3?'L3 仅本机，已授权的 MCP 客户端也无法读取。':'L'+level+' · 已授权的 MCP 客户端可能读取。启用主动记忆后，相关摘录可能随任务发送给 Codex。';
 $('docCommit').textContent='确认导入 '+count+' 篇';
 $('docCommit').disabled=importing||!count||!$('docProject').value.trim();
}
function previewRow(doc){
 const item=elem('div','','docRow'),label=elem('label'),box=elem('input'),details=elem('details');
 box.type='checkbox';box.checked=true;box.onchange=updateBatch;
 label.append(box,elem('strong',doc.title));
 const summary=elem('summary',Array.from(doc.body).length.toLocaleString()+' 字 · 查看全文');
 const pre=elem('pre');details.ontoggle=()=>{pre.textContent=details.open?doc.body:''};
 details.append(summary,pre);item.append(label,details);
 $('docRows').append(item);batch.push({doc,box});
}
function encodedFile(buffer){
 const bytes=new Uint8Array(buffer),parts=[];
 for(let i=0;i<bytes.length;i+=24576)parts.push(btoa(String.fromCharCode(...bytes.subarray(i,i+24576))));
 return parts.join('');
}
function freezePreview(busy){
 importing=busy;
 for(const el of ['docProject','docLevel','docAll','docNone'])$(el).disabled=busy;
 for(const x of batch)x.box.disabled=busy;
 updateBatch();
}
$('docAll').onclick=()=>{for(const x of batch)x.box.checked=true;updateBatch()};
$('docNone').onclick=()=>{for(const x of batch)x.box.checked=false;updateBatch()};
$('docLevel').onchange=$('docProject').oninput=updateBatch;
$('docClose').onclick=clearPreview;
importDialog.oncancel=e=>{e.preventDefault();if(!$('docClose').disabled)clearPreview()};
$('import').onclick=()=>$('files').click();
$('files').onchange=async e=>{
 const files=Array.from(e.target.files);e.target.value='';
 if(!files.length)return;
 clearPreview();
 const id=batchId;
 $('docProject').value=$('scope').value||'个人';
 $('docLevel').value=$('importLevel').value||'3';
 $('docClose').disabled=false;$('docClose').textContent='取消';
 $('docOptions').hidden=$('docCommit').hidden=false;
 freezePreview(true);importDialog.showModal();
 let total=0,failed=0;
 for(const [i,file] of files.entries()){
  if(id!==batchId)return;
  $('docStatus').textContent='本机解析 '+(i+1)+' / '+files.length+' · '+file.name;
  try{
   if(file.size>16777216)throw Error('单个文件不能超过 16 MiB');
   const buffer=await file.arrayBuffer();
   if(id!==batchId)return;
   const res=await api('doc-preview',{name:file.name,base64:encodedFile(buffer)});
   if(id!==batchId)return;
   if(total+res.size>2000000||batch.length+res.docs.length>100)throw Error('超过本批 200 万字符或 100 篇限制，请单独导入此文件');
   total+=res.size;
   for(const doc of res.docs)previewRow(doc);
   for(const w of res.warnings)$('docWarnings').append(elem('div',file.name+' · '+w,'warn'));
  }catch(err){
   if(id!==batchId)return;
   failed++;$('docWarnings').append(elem('div',file.name+' · '+err.message,'warn'));
  }
 }
 if(id!==batchId)return;
 $('docStatus').textContent='可选 '+batch.length+' 篇 · '+total.toLocaleString()+' 字'+(failed?' · '+failed+' 个文件未解析':'');
 freezePreview(false);
};
$('docCommit').onclick=async()=>{
 if(importing||$('docCommit').disabled)return;
 const id=batchId,project=$('docProject').value.trim(),privacy=Number($('docLevel').value);
 const docs=batch.filter(x=>x.box.checked).map(x=>x.doc);
 freezePreview(true);$('docClose').disabled=true;
 $('docStatus').textContent='正在保存并建立本机关键词索引…';
 let result;
 try{
  result=await api('doc-import',{docs,project,privacy,confirm:true});
 }catch(err){
  if(id===batchId){
   $('docStatus').textContent=err.message+' 请检查知识库后再试。';
   $('docClose').disabled=false;freezePreview(false);
  }
  return;
 }
 if(id!==batchId)return;
 batch=[];$('docRows').replaceChildren();$('docWarnings').replaceChildren();
 $('docOptions').hidden=$('docCommit').hidden=true;
 $('docClose').textContent='完成';$('docClose').disabled=false;
 $('docStatus').textContent='「'+project+'」已导入 '+result.saved.length+' 篇 · L'+privacy+' · 跳过同名 '+result.skipped.length+' 篇';
 const host=$('docResult');
 if(result.skipped.length)host.append(elem('p','未覆盖已有记录 · '+result.skipped.join('、'),'warn'));
 try{await refresh()}catch{if(id===batchId)host.append(elem('p','已保存，请刷新工作台查看。'));return}
 if(id!==batchId||!result.saved.length)return;
 $('scope').value=project;clearLab();go('doc');
 host.append(elem('p','可立即检索。若要写入个人记忆，请选择一篇文档提取并审核候选。'));
 const select=elem('select');select.setAttribute('aria-label','提取候选的文档');
 for(const x of result.saved)select.add(new Option(x.title,x.id));
 select.value=result.saved[0].id;
 host.append(select,action('提取候选',async()=>{
  const selected=select.value;
  clearPreview();clearLab();go('memory');$('sourceDoc').value=selected;
  await lab('Extract');
  if($('sourceDoc').value===selected)await $('extractBtn').onclick();
 },'primary'));
};
$('detect').onclick=async()=>{
 $('detected').textContent='正在检测…';
 try{
  const {models}=await api('models');modelOptions(models);$('detected').textContent='发现 '+models.length+' 个候选模型。请选择后保存，程序会再验证模型。';
 }catch(e){$('detected').textContent=e.message+(e.code==='PIR-MODEL'?' 请检查 Model.cmd 窗口。':'')}
};
async function configure(embed,answer){
 if(state.config.embed && state.config.embed!==embed && !confirm('停用或更换向量模型会移除原向量，保留文档与记忆。继续？'))return;
 $('detected').textContent='正在校验本机模型…';
 $('apply').disabled=$('off').disabled=true;
 try{
  await api('configure',{embed,answer,confirm:true});await refresh();
  $('detected').textContent='配置已更新。'+(embed?' 请检查下方索引覆盖情况。':'');notify('已更新模型配置');
 }catch(e){$('detected').textContent=e.message}
 finally{$('apply').disabled=$('off').disabled=false}
}
$('apply').onclick=()=>configure($('embed').value,$('answer').value);
$('off').onclick=()=>configure('','');
$('build').onclick=async()=>{
 if(building||!confirm('将所有项目尚未索引的有效片段提交到本机向量模型？'))return;
 building=true;stop=false;showIndex(state.index);
 try{
  do{
   const x=await api('build',{confirm:true});showIndex(x);
   if(x.ready>=x.total)break;
  }while(!stop);
  notify(stop?'已暂停，进度已保留':'向量索引已更新');
 }catch(e){notify(e.message+' 已完成的批次保留，可继续补建。')}
 finally{building=false;showIndex(state.index)}
};
$('pause').onclick=()=>{stop=true;notify('将在本批处理完成后暂停')};
$('clearIndex').onclick=async()=>{
 if(confirm('清空所有项目的向量？不会删除文档、记忆和关键词索引。'))showIndex(await api('clear-index',{confirm:true}));
};
async function loadChoices(){
 const el=$('choices'),items=await api('choices');
 el.hidden=false;el.replaceChildren();
 if(!items.length)el.append(elem('p','还没有已保存的纠错。'));
 for(const x of items){
  const row=elem('div','','choice'),desc=elem('div',x.question),b=elem('button','删除','danger');
  desc.append(elem('small',(x.scope||'全部项目')+' · '+labels[x.route]));
  b.onclick=async()=>{if(confirm('删除这条路由纠错？')){await api('forget',{id:x.id,confirm:true});await loadChoices()}};
  row.append(desc,b);el.append(row);
 }
}
$('loadChoices').onclick=()=>{if($('choices').hidden)return loadChoices();$('choices').hidden=true;$('choices').replaceChildren()};
$('export').onclick=async()=>{
 const obj=await api('export'),blob=new Blob([JSON.stringify(obj)],{type:'application/json'});
 const a=elem('a');a.href=URL.createObjectURL(blob);a.download='PIR-'+state.day+'.json';a.click();setTimeout(()=>URL.revokeObjectURL(a.href),30000);
 if(blob.size>63000000)alert('备份超过网页恢复建议容量，请额外在程序关闭后复制 data 目录。');
};
$('restore').onclick=()=>$('backup').click();
$('backup').onchange=async e=>{
 const f=e.target.files[0];e.target.value='';if(!f||!confirm('将此备份恢复至空库并清除现有 MCP 授权？'))return;
 if(f.size>64000000)throw Error('文件过大，请使用 data 目录副本。');
 const backup=JSON.parse(await f.text());await api('restore',{backup,confirm:true});await refresh();notify('恢复成功');
};
$('session').oncancel=e=>e.preventDefault();
$('reconnect').onclick=()=>{
 const value=$('sessionInput').value;
 $('sessionInput').value='';
 return connect(value);
};
$('sessionInput').onkeydown=e=>{if(e.key==='Enter')$('reconnect').click()};
window.addEventListener('hashchange',()=>{if(location.hash)fromAddress()});
let homeCandidates=[],labMode='',queue=[],reviewing=null,labId=0,configSet=null,grantSeq=0;
function action(text,callback,cls=''){
 const b=elem('button',text,cls);b.onclick=callback;return b;
}
function range(x){
 return x.voided?'同日已取代':(x.starts||'起始日未知')+' 至 '+(x.expires||'长期');
}
function card(x){
 const host=elem('div','','memoryCard');
 host.append(elem('strong',x.title),elem('small',[x.project,x.slot||x.category,range(x)].join(' · ')),elem('p',x.body));
 return host;
}
function drawQueue(host,items){
 for(const x of items){
  const box=card(x),row=elem('div','','row');
  if(x.source)box.append(elem("small",x.source));
  const ignore=()=>{const i=items.indexOf(x);if(i!==-1)items.splice(i,1);box.remove()};
  row.append(action('审核入库',()=>{edit(x);reviewing=x},'primary'),action('忽略',ignore));
  box.append(row);host.append(box);
 }
}
function clearLab(){
 labId++;labMode='';queue=[];$('material').value='';$('assist').checked=false;
 $('labOut').replaceChildren();$('lab').hidden=true;
 for(const id of ['tabTime','tabAudit','tabExtract'])$(id).classList.toggle('active',false);
}
async function lab(mode){
 const code=++labId;labMode=mode;
 const out=$('labOut'),project=$('scope').value;
 $('lab').hidden=false;$('extractPane').hidden=mode!=='Extract';$('timePane').hidden=mode!=='Time';
 for(const name of ['Time','Audit','Extract'])$('tab'+name).classList.toggle('active',mode===name);
 out.replaceChildren();
 if(mode==='Extract'){
  const docs=state.items.filter(x=>x.kind==='doc'&&(!project||x.project===project));
  const old=$('sourceDoc').value;
  $('sourceDoc').replaceChildren(new Option('粘贴文本 · '+(project||'个人'),''));
  for(const x of docs)$('sourceDoc').add(new Option(x.project+' / '+x.title,x.id));
  $('sourceDoc').value=docs.some(x=>x.id===old)?old:'';
  $('material').hidden=!!$('sourceDoc').value;
  drawQueue(out,queue);return;
 }
 if(!$('asOf').value)$('asOf').value=state.day;
 const rows=await api(mode==='Audit'?'audit':'timeline',{project,day:$('asOf').value});
 if(code!==labId)return;
 if(mode==='Time'){
  out.append(elem('p','当日有效 · '+rows.length+' 条','muted'));
  for(const x of rows){
   const entry=card(x);entry.append(action('打开记录',()=>openItem(x.id,undefined,x.rev),'link'));out.append(entry);
  }
 }else{
  out.append(elem('p',rows.length?'可能重复或冲突的有效区间，最多显示 50 对。打开记录调整日期或主题。':'未发现当前或未来的主题重叠。规则可能漏判。','muted'));
  for(const pair of rows){
   const row=elem('div','','two');
   for(const x of [pair.left,pair.right]){
    const entry=card(x);entry.append(action('编辑记录',()=>openItem(x.id,undefined,x.rev),'link'));row.append(entry);
   }
   out.append(elem('span',pair.reason,'tag'),row);
  }
 }
}
for(const mode of ['Extract','Audit','Time'])$('tab'+mode).onclick=()=>labMode===mode?clearLab():lab(mode);
$('sourceDoc').onchange=()=>{$('material').hidden=!!$('sourceDoc').value;queue=[];$('labOut').replaceChildren();labId++};
$('showTime').onclick=()=>lab('Time');
$('extractBtn').onclick=async()=>{
 const model=$('assist').checked;
 if(model&&!confirm('将筛选后的部分原句交给本机回答模型选择候选？请先移除敏感信息。'))return;
 const id=++labId,host=$('labOut');
 $('extractBtn').disabled=true;
 try{
  const r=await api('extract',{model,confirm:model,id:$('sourceDoc').value,text:$('sourceDoc').value?'':$('material').value,project:$('scope').value||'个人'});
  if(id!==labId)return;
  queue=r.candidates;host.replaceChildren(elem('p','待审核 '+queue.length+' 条 · 关闭此页或切换项目将清空未保存的候选','muted'));
  if(r.warning)host.append(elem('p',r.warning,'warn'));drawQueue(host,queue);
 }finally{$('extractBtn').disabled=false}
};
function editorData(){
 const x={...current,privacy:Number($('itemLevel').value||2),title:$('name').value};
 for(const k of ['project','source','body','category','expires','slot','starts'])x[k]=$(k).value;
 return x;
}
function conflictReview(result,item){
 const panel=$('review');panel.hidden=false;
 panel.replaceChildren(elem('h2','请核对重叠记忆'),elem('p','以下是已保存的原文。主题相同也可能同时成立。你可以调整日期或修改主题后重新保存。','muted'));
 for(const x of result.conflicts)panel.append(elem('span',x.reason,'tag'),card(x));
 const row=elem('div','','row');
 function resolve(mode){
  if(JSON.stringify(editorData())!==JSON.stringify(item)){panel.hidden=true;notify('内容已变化，请重新确认保存。');return}
  if(mode==='replace'&&!confirm('将旧记忆截止到新记忆生效日前一天。相同生效日会把旧记录标为已取代。旧记忆不会在新记忆过期后自动恢复。继续？'))return;
  return mutation($('save'),'save',{item,resolution:mode,expected:result.expected});
 }
 row.append(action('仍然并存',()=>resolve('coexist')));
 if(result.conflicts.length===1)row.append(action('从生效日起取代旧记忆',()=>resolve('replace'),'primary'));
 row.append(action('取消本次保存',()=>$('editor').close(),'link'));
 panel.append(row);panel.scrollIntoView({block:'nearest'});
}
$('historyBox').ontoggle=async()=>{
 if(!$('historyBox').open||!current?.id)return;
 const id=current.id,rows=await api('history',{id});
 if(current.id!==id)return;
 const out=$('revisions');out.replaceChildren();
 if(!rows.length)out.append(elem('p','没有更早的修订。','muted'));
 for(const {item,changed} of rows){
  const el=card(item);
  el.append(elem('small','版本 '+item.rev+' · 修改于 '+new Date(changed).toLocaleString()));
  el.append(action('载入此版本待审核',()=>{
   if(!confirm('用旧版本填充编辑器？当前未保存的内容将被替换。'))return;
   edit({...item,id:current.id,rev:current.rev,privacy:Math.max(current.privacy??2,item.privacy??2),voided:0});
  },'link'));out.append(el);
 }
};
const scopeLabels={doc:'仅文档',memory:'仅有效记忆',both:'文档与有效记忆'};
function clearConfig(){
 configSet=null;$('configArea').hidden=true;$('configText').value='';
}
function resetManagement(){
 $('canOffer').checked=false;$('canOffer').onchange();grantSeq++;clearConfig();$('manageArea').hidden=true;$('grants').replaceChildren();
}
async function loadGrants(){
 const seq=++grantSeq;
 const grants=await api('grants');if(seq!==grantSeq)return;
 const list=$('grants');list.replaceChildren();
 if(!grants.length)list.append(elem('p','还没有客户端授权。','muted'));
 for(const g of grants){
  const row=elem('div','','choice'),desc=elem('div',g.label+' · pir_'+g.id.slice(0,8));
  desc.append(elem('small',[g.project,scopeLabels[g.scope]+(g.propose?' · 可投递候选':''),g.expires<state.day?'已过期':'截至 '+g.expires].join(' · ')));
  row.append(desc,action('撤销',async()=>{
   if(!confirm('撤销此客户端授权并删除它的待审候选？已经交给客户端的内容无法收回。'))return;
   await api('revoke',{id:g.id,confirm:true});clearConfig();await loadGrants();
  },'danger'));list.append(row);
 }
}
$('manage').onclick=async()=>{
 if(!$('manageArea').hidden){resetManagement();return}
 $('manageArea').hidden=false;
 options($('grantProject'),[...new Set(state.items.map(x=>x.project))],'选择一个项目','');
 $('grantDate').min=state.day;
 $('grantDate').value=new Date(Date.parse(state.day+'T00:00:00Z')+30*86400000).toISOString().slice(0,10);
 await loadGrants();
};
$('clientType').onchange=()=>{$('configText').value=configSet?.[$('clientType').value]||''};
$('canOffer').onchange=()=>{$('grantBtn').textContent=$('canOffer').checked?'创建含投递权限的授权':'创建只读授权'};
$('grantKind').onchange=()=>{$('canOffer').checked=false;$('canOffer').onchange()};
$('grantBtn').onclick=async()=>{
 const propose=$('canOffer').checked;
 if(propose&&$('grantKind').value==='doc'){notify('请先选择包含记忆的授权范围。');return}
 const project=$('grantProject').value,scope=$('grantKind').value,expires=$('grantDate').value,label=$('clientLabel').value.trim();
 if(!label||!project||!expires){notify('请填写备注、项目和有效期。');return}
 if(!confirm('允许 '+label+' 读取「'+project+'」的'+scopeLabels[scope]+'，含将来新增内容，至 '+expires+(propose?'，并允许投递待审候选':'')+'？客户端可能把结果发送给外部服务。'))return;
 const seq=grantSeq;$('grantBtn').disabled=true;
 try{
  const r=await api('issue',{label,project,scope,expires,propose,confirm:true});
  if(seq!==grantSeq){notify('已创建授权。若未取得配置，请撤销后重建。');return}
  configSet=r.config;$('configArea').hidden=false;$('clientType').onchange();await loadGrants();
 }finally{$('grantBtn').disabled=false}
};
$('hideConfig').onclick=clearConfig;
$('copyConfig').onclick=async()=>{
 try{await navigator.clipboard.writeText($('configText').value);notify('已复制，请保管好授权密钥。')}
 catch{$('configText').select();notify('请按 Ctrl+C 复制已选配置。')}
};

const yuan=n=>'¥'+(n/1e6).toFixed(6).replace(/0{1,4}$/,'');
function usageLine(x){
 const pieces=['输入 '+(x.input??'—'),'输出 '+(x.output??'—')+(x.cap?' / 上限 '+x.cap:'')];
 if(x.cap)pieces.push('其中思考 '+(x.reasoning??(x.effort==='none'?'已关闭':'未报告')));
 if(x.ended)pieces.push('结束原因 '+x.ended);
 return pieces.join(' · ');
}
const official='https://api.deepseek.com';
function normalizedBase(){
 return $('cloudBase').value.trim().replace(/\/+$/,'').replace(/\/chat\/completions$/,'');
}
function updateSite(){
 const base=normalizedBase(),custom=base!==official;
 $('relayOptions').hidden=!custom;
 $('cloudTarget').textContent=base?'请求地址 · '+base+'/chat/completions':'请输入 HTTPS 基址';
 $('cloudKey').placeholder=base===state.cloud.base?'不更换时留空':'地址已变，请输入此站点的密钥';
}
$('cloudBase').oninput=()=>{$('cloudKey').value='';updateSite()};
$('cloudOfficial').onclick=()=>{$('cloudBase').value=official;$('cloudBase').oninput()};
function drawCloud(c){
 state.cloud=c;$('cloudKey').value='';
 $('cloudBase').value=c.base;$('relayFlash').value=c.models.flash;$('relayPro').value=c.models.deep;
 $('relayCompat').checked=c.compat;updateSite();
 const caption=!c.enabled?'未开启':!c.ready?'等待密钥':c.auto?'自动建议 · 逐次确认':'手动 · 逐次确认';
 $('cloudBadge').textContent=caption;
 $('cloudState').textContent=(c.base!==official?'中转 · '+c.base+' · ':'')+caption+(c.ready?' · 已存密钥，调用时验证':'');
 $('cloudBudget').textContent='今日 '+yuan(c.spent.day)+' / '+yuan(c.daily)+'　　本月 '+yuan(c.spent.month)+' / '+yuan(c.monthly)+'　· 含未结算预留';
 for(const k of ['daily','monthly'])$(k).value=String(c[k]/1e6);
 for(const k of ['Enabled','Auto','Fallback'])$('cloud'+k).checked=c[k.toLowerCase()];
 $('cloudStorage').value=c.storage;$('winCred').disabled=!c.windows;$('cloudLimit').value=String(c.limit);
 const recent=$('recentCloud');recent.replaceChildren();
 if(!c.recent.length)recent.append(elem('p','还没有调用记录。'));
 for(const x of c.recent)recent.append(elem('p',[x.stamp.replace('T',' '),x.model,x.status,yuan(x.amount),usageLine(x),(x.elapsed??'—')+' ms'].join(' · ')));
}
$('refreshCloud').onclick=async()=>drawCloud(await api('cloud-status'));
async function setCloud(forget){
 if(forget&&!confirm('关闭云端并移除当前工作台的密钥？平台侧密钥仍然有效。'))return;
 const base=normalizedBase(),changed=base!==state.cloud.base;
 if(!forget&&changed&&!confirm('即将改用 '+base+'/chat/completions 。新请求会发送给该站，保存后旧地址凭据将被替换。确认使用此站独立签发的密钥？'))return;
 const args=forget?{forget}:{base,acceptTarget:changed,compat:$('relayCompat').checked,
  models:{flash:$('relayFlash').value.trim(),deep:$('relayPro').value.trim()},enabled:$('cloudEnabled').checked,auto:$('cloudAuto').checked,fallback:$('cloudFallback').checked,
  storage:$('cloudStorage').value,key:$('cloudKey').value.trim(),daily:$('daily').value,monthly:$('monthly').value,limit:Number($('cloudLimit').value)};
 $('cloudKey').value='';
 $('saveCloud').disabled=$('forgetCloud').disabled=true;
 try{
  drawCloud(await api('cloud-configure',{...args,confirm:true}));clearResults();
  notify(forget?'已关闭并移除密钥':'已保存，未发起云端调用。');
 }finally{$('saveCloud').disabled=$('forgetCloud').disabled=false}
}
$('saveCloud').onclick=()=>setCloud(false);
$('forgetCloud').onclick=()=>setCloud(true);
function displayStrategy(){
 $('knowledge').hidden=$('mode').value!=='auto';
 $('knowledgeHint').hidden=$('knowledge').hidden||$('knowledge').value!=='first';
 $('webCodex').hidden=$('engine').value!=='codex';
}
try{
 const strategy=localStorage.getItem('pir-knowledge');
 if(['smart','first','classic'].includes(strategy))$('knowledge').value=strategy;
}catch{}
$('knowledge').onchange=()=>{
 try{localStorage.setItem('pir-knowledge',$('knowledge').value)}catch{}
 clearResults();displayStrategy();
};
let webCatalog=[];
const effortNames={none:'关闭',minimal:'最低',low:'低',medium:'中',high:'高',xhigh:'极高'};
function effortName(e){return e?effortNames[e]+' · '+e:'模型默认'}
function effortOptions(available,auto='PIR 自动'){
 return [[auto,'auto'],['模型默认','default'],...Object.keys(effortNames).filter(k=>available.includes(k)).map(k=>[effortName(k),k])];
}
function updateEffort(){
 const model=$('webModel').value,select=$('webEffort'),last=select.value||'auto';
 const available=webCatalog.filter(x=>!model||x.name===model).flatMap(x=>x.efforts||[]);
 const options=effortOptions(available),reset=!options.some(o=>o[1]===last);
 select.replaceChildren(...options.map(([label,value])=>new Option(label,value)));
 select.value=reset?'auto':last;
 select.title=model?'仅显示该模型支持的手动强度':'指定强度时，PIR 只在支持该档的模型中选择';
 if(webCatalog.length)$('webStatus').textContent=reset?'原强度不可用，已切回 PIR 自动':!available.length?'CLI 未报告可调强度，将使用模型默认':model?'可固定模型，让 PIR 按任务选强度':webCatalog.length+' 个候选 · 确认前可调整强度';
}
$('webDetect').onclick=async()=>{
 if($('webDetect').disabled||$('send').disabled)return;
 clearResults();
 const previous=$('webModel').value;
 $('webDetect').disabled=$('send').disabled=true;$('webStatus').textContent='正在读取 CLI 模型…';
 try{
  const {models}=await api('cx-models');
  $('webModel').replaceChildren(new Option('PIR 自动分档',''));
  for(const m of models)$('webModel').add(new Option(m.name+(m.default?' · 默认':''),m.name));
  $('webModel').value=models.some(m=>m.name===previous)?previous:'';
  webCatalog=models;updateEffort();
 }catch(e){$('webStatus').textContent=e.message}
 finally{$('webDetect').disabled=$('send').disabled=false}
};
$('engine').onchange=()=>{clearResults();displayStrategy();if(!$('webCodex').hidden)return $('webDetect').onclick()};
$('mode').onchange=()=>{clearResults();displayStrategy()};
$('webModel').onchange=()=>{clearResults();updateEffort()};
$('webEffort').onchange=$('questionLevel').onchange=clearResults;
displayStrategy();
$('q').oninput=()=>{if($('results').dataset.review==='yes')clearResults()};
function cloudReview(x,id,r){
 const v=x.review,box=elem('div','','cloudReview'),final=elem('div'),fields=[];
 r.dataset.review='yes';r.append(box);
 const configure=()=>{go('setup');$('cloudOptions').open=true;$('cloudPanel').scrollIntoView()};
 box.append(elem('h2','审核后发送 · '+v.model),elem('p','当前仅在本机预览。请核对自动遮盖结果，手动删去仍可识别个人或组织的信息。未勾选的片段不会发送。','muted'));
 box.append(elem('p','目标 · '+v.target+(v.codex?' · 新建单次只读问答，使用 ChatGPT 登录额度，不续接项目会话。':''),'muted'));
 if(!v.codex&&(!v.enabled||!state.cloud.ready))box.append(action('配置 DeepSeek',configure,'link'));
 let change=0,busy=false;
 function invalidate(){change++;final.replaceChildren()}
 function area(title,body,limit,check){
  const label=elem('label'),a=elem('textarea');
  if(check){label.append(check);check.onchange=invalidate}
  label.append(document.createTextNode(title));a.maxLength=limit;a.value=body;a.rows=3;
  a.setAttribute('aria-label',title);a.oninput=invalidate;box.append(label,a);fields.push(a);return a;
 }
 const controls=elem('div','','row');
 function parameter(label,values,current){
  const line=elem('label',label+' '),select=elem('select');
  for(const [name,value] of values)select.add(new Option(name,String(value)));
  select.value=String(current);select.onchange=invalidate;fields.push(select);
  line.append(select);controls.append(line);return select;
 }
 let perTurn=null;
 if(v.codex){
  const plan=v.reasoning;
  perTurn=parameter('本次思考强度',effortOptions(plan.supported,'PIR 自动 · '+effortName(plan.suggested)),plan.choice);
  perTurn.setAttribute('aria-label','本次思考强度');
  const detail=elem('p','','muted');
  function explain(){
   const e=perTurn.value==='auto'?plan.suggested:perTurn.value==='default'?'':perTurn.value;
   detail.textContent='本次请求 · '+v.model+' · '+effortName(e)+(perTurn.value==='auto'?'。根据原问题建议，改写问题后可重新运行。':'。仅调整本次请求，不更换模型。');
  }
  perTurn.onchange=()=>{invalidate();explain()};explain();box.append(controls,detail);
 }
 const cap=v.codex?null:parameter('本次输出上限',[512,1024,2048,4096,8192,16384,32768].map(n=>[String(n),n]),v.limit);
 const thinking=v.engine==='deep'&&!v.compat?parameter('Pro 思考',[['开启 · 高','high'],['关闭','none']],'high'):null;
 if(!v.codex)box.append(controls,elem('p',thinking?'思考与正文共用额度。复杂证明可试 16384，长任务可选 32768。仅本次有效，预留金额会重新计算。':'仅本次有效。长文可试 4096 或 8192，预留金额会重新计算。','muted'));
 const question=area(' 问题 · L'+v.level,v.question,3000);
 if(v.excluded)box.append(elem('p','已排除 '+v.excluded+' 个仅限本机、失效或含敏感格式的片段。','muted'));
 const refs=v.refs.map(h=>{
  const check=elem('input');check.type='checkbox';check.checked=false;fields.push(check);
  return {check,input:area(' L'+h.level+' · '+h.title+'（标题仅供本地核对）',h.snippet,640,check)};
 });
 const row=elem('div','','row'),local=action('用原问题在本机处理',()=>run(/^\/(?:auto|deep|cloud|codex)\s+\/(?:ask|chat)\s/i.test($('q').value.trim())?'auto':x.route,'local'));
 const preview=action('核对发送正文',async()=>{
  if(busy||id!==serial)return;
  invalidate();const version=change;
  const selected=refs.flatMap((ref,index)=>ref.check.checked?[{index,text:ref.input.value}]:[]);
  preview.disabled=true;
  try{
   const quote=await api('cloud-quote',{draft:v.draft,question:question.value,selected,codexEffort:perTurn?.value,live:true,limit:cap?Number(cap.value):undefined,effort:thinking?.value||'none'});
   if(id!==serial||version!==change)return;
   final.append(elem('h2','将发往 '+quote.target+' · L'+quote.level+(v.codex?' · 思考强度 '+effortName(quote.body.effort):'')),elem('pre',JSON.stringify(quote.body,null,2)),
    elem('p',v.codex?'Codex CLI 将在临时目录运行，CLI 可能附加系统上下文。占用你的 Codex 额度，不计入 DeepSeek 预算。':(quote.custom?'第三方按参考价估算，实际扣费可能不同。':'')+'预算预留 '+yuan(quote.amount)+' · 可用 '+yuan(quote.remaining)+' · 10 分钟内有效，实际以平台账单为准。'));
   if(!quote.ready){final.append(action('先配置密钥并启用云端',configure,'link'));return}
   if(!quote.allowed){final.append(elem('p','日或月预算不足，本次已拦截。','warn'));return}
   const consent=elem('input');consent.type='checkbox';consent.checked=false;
   const send=action(v.codex?'确认发送给 Codex · 使用订阅额度':quote.custom?'确认发送给中转站 · 可能收费':'确认发送给 DeepSeek · 可能收费',async()=>{
    if(busy||id!==serial||version!==change||send.disabled)return;
    busy=true;send.disabled=local.disabled=preview.disabled=true;fields.forEach(f=>f.disabled=true);
    consent.disabled=true;send.textContent='已提交，请等待结果…';
    const summary=elem('details'),brief=elem('summary','本次已核对的请求 · '+v.model+(v.codex?' · 思考强度 '+effortName(quote.body.effort):' · 上限 '+quote.body.max_tokens));
    summary.append(brief,elem('pre',JSON.stringify(quote.body,null,2)));
    box.replaceChildren(summary,final);
    const live=progressView(final,v.model);if(v.codex)live.update({stage:'codex'});
    const locked=['send','engine','mode','scope','webModel','webEffort','webDetect','knowledge','questionLevel','q','saveCloud','forgetCloud'];
    locked.forEach(k=>$(k).disabled=true);
    r.dataset.review='sent';final.scrollIntoView({block:'nearest'});
    try{
     const y=await api('cloud-live',{ticket:quote.ticket,confirm:true,private:consent.checked},live.update);
     if(id!==serial)return;
     final.replaceChildren(elem('h2',y.cloud_model+' · 云端'+y.status+(y.fallback?' → '+y.model+' 本机回退':'')));
     if(y.warning)final.append(elem('p',y.warning,'warn'));
     if(y.answer)final.append(answerView(y.answer));
     if(y.codex)final.append(elem('p','Codex CLI · 请求强度 '+effortName(y.effort)+' · '+(y.ms/1000).toFixed(1)+' 秒 · 使用情况以账号为准','muted'));
     else final.append(elem('p',(quote.custom?'中转参考估算 ':'云端记账 ')+yuan(y.amount)+' · '+usageLine(y)+' · 云端 '+(y.ms/1000).toFixed(1)+' 秒'+(y.local_ms!=null?' · 本机 '+(y.local_ms/1000).toFixed(1)+' 秒':''),'muted'));
     selected.forEach(({index},i)=>{
      const h=v.refs[index];final.append(action('['+(i+1)+'] '+h.title,()=>openItem(h.id,h.pos,h.rev),'link'));
     });
    }catch(e){if(id===serial)live.failed(e.message+(v.codex?' 请先核对账号用量，勿重复提交。':' 请核对调用记录，勿重复提交。'))}
    finally{
     live.stop();locked.forEach(k=>$(k).disabled=false);
     if(!v.codex)try{drawCloud(await api('cloud-status'))}catch{}
    }
   },'primary');
   if(quote.level===2){
    const line=elem('label');line.append(consent,document.createTextNode(' 我确认本次允许将上述私人内容发送给 '+quote.target));
    final.append(line);send.disabled=true;consent.onchange=()=>{send.disabled=!consent.checked};
   }
   final.append(send);
  }catch(e){if(version===change)final.replaceChildren(elem('p',e.message,'warn'))}
  finally{preview.disabled=false}
 },'primary');
 row.append(preview,local);box.append(row,final);
}

$('demoMath').onclick=()=>{
 if($('send').disabled)return;
 clearResults();
 const host=$('results');host.hidden=false;
 host.replaceChildren(elem('span','本机示例 · 不调用模型','tag'),answerView("## 归并排序的时间复杂度\n\n**结论**　对标准数组归并排序，任意长度 $n \\ge 2$ 的输入都需要 $\\Theta(n\\log n)$ 时间。假设比较和复制一个元素的成本为常数，合并时写出全部元素。\n\n### 1. 递推关系\n\n\\[\nT(n) = T\\!\\left(\\left\\lfloor \\frac n2 \\right\\rfloor\\right)\n+ T\\!\\left(\\left\\lceil \\frac n2 \\right\\rceil\\right)\n+ \\Theta(n),\\qquad T(1)=\\Theta(1).\n\\]\n\n合并时，每次比较至少输出一个元素。因此总比较次数至多为 \\(n-1\\)，同时需要写出 \\(n\\) 个元素。**单个元素可能被比较多次**，线性上界来自总操作数。\n\n### 2. 用递归树证明\n\n最浅的叶子在第 $\\lfloor\\log_2 n\\rfloor$ 层，最深的叶子在第 $\\lceil\\log_2 n\\rceil$ 层。根记为第 0 层。\n\n| 界 | 层数与工作量 |\n| --- | --- |\n| 下界 | 前 $\\lfloor\\log_2 n\\rfloor$ 层的每一层都要合并全部 $n$ 个元素 |\n| 上界 | 至多 $\\lceil\\log_2 n\\rceil$ 层有合并，每层处理至多 $n$ 个元素 |\n\n再加上 $n$ 个叶子的常数工作量，得到\n\n$$\\boxed{T(n)=\\Theta(n\\log n)}$$\n\n### 3. 下标写法\n\n~~~cpp\n// 对半开区间 [left, right) 进行划分\nint mid = left + (right - left) / 2;\n~~~\n"));
};

function clearCx(){
 cxSeq++;$('cxResult').hidden=true;$('cxResult').replaceChildren();
}
for(const k of ['cxTask','cxProject','cxBudget'])$(k).oninput=clearCx;
document.querySelectorAll('[data-cx]').forEach(b=>b.onclick=()=>{clearCx();$('cxTask').value=b.dataset.cx;$('cxTask').focus()});
$('cxPlan').onclick=async()=>{
 clearCx();
 const seq=cxSeq,query=$('cxTask').value.trim(),project=$('cxProject').value;
 if(!query)return notify('请先输入任务。');
 let data;
 const btn=$('cxPlan');btn.disabled=true;btn.textContent='正在本机判断…';
 try{data=await api('cx-preview',{query,project,budget:Number($('cxBudget').value)})}
 finally{btn.disabled=false;btn.textContent='本机预览 →'}
 if(seq!==cxSeq)return;
 const out=$('cxResult'),top=elem('div','','row');
 top.append(elem('span',data.label,'tag'),elem('strong',data.reason),
     elem('small',data.hits.length+' 条摘录 · '+data.chars+' 字 · 未发往云端','push muted'));
 out.append(top);out.hidden=false;
 for(const hit of data.hits){
  const card=elem('div','','cxHit');
  card.append(elem('small',(hit.kind==='doc'?'文档':'记忆')+' · '+hit.title+' · 偏移 '+hit.offset,'muted'),elem('p',hit.text));
  out.append(card);
 }
 if(!data.hits.length)out.append(elem('p',project?'没有可展示的相关摘录。':'选择一个项目可预览本地摘录。','muted'));
 if(data.tier!=='local'){
  const copy=action('复制任务正文',async()=>{
   try{await navigator.clipboard.writeText(query);notify('已复制任务，未附加资料。请在 Codex.cmd 中粘贴。')}
   catch{notify('请手动复制任务。')}
  },'link');out.append(copy);
 }
};
$('cxGrants').onclick=()=>{go('setup');$('manage').click();$('mcpPanel').scrollIntoView({block:'start'})};
$('cxLoad').onclick=loadCx;
async function loadCx(){
 const seq=++cxInboxSeq,box=$('cxPending');
 box.replaceChildren();
 const rows=await api('cx-inbox');
 if(seq!==cxInboxSeq||tab!=='cx')return;
 if(!rows.length)box.append(elem('div','目前没有待审候选','empty'));
 for(const x of rows){
  const item=elem('div','','cxHit'),buttons=elem('div','','row');
  const source='pir_'+x.grant_id.slice(0,8);
  item.append(elem('small',x.project+' · '+source+' · '+x.created,'muted'),elem('h3',x.title),elem('p',x.body));
  buttons.append(action('审核',()=>edit({kind:'memory',title:x.title,project:x.project,body:x.body,category:x.title.startsWith('进度 · ')?'项目':x.title.startsWith('偏好 · ')?'偏好':x.title.startsWith('约定 · ')?'决定':'事实',source:'Codex · '+source,proposal:x.id,privacy:2}),'primary'),
   action('丢弃',async()=>{if(confirm('丢弃此候选？')){await api('cx-discard',{id:x.id,confirm:true});await loadCx()}},'danger'));
  item.append(buttons);box.append(item);
 }
}
async function cxSettings(op){
 const seq=++cxEngineSeq, mode=$('cxMode'), model=$('cxModel'), status=$('cxStatus');
 const controls=[mode,model,$('cxSave'),$('cxDetect')];
 if(op==='save'&&mode.value!=='off'){
  if(!model.value){notify('请检测并选择本地模型。');return}
  if(!confirm('用合成任务验证该模型并保存？今后的 Codex 路由可能将任务正文交给本机 11439 上的 Ollama。'))return;
 }
 clearCx();
 controls.forEach(x=>x.disabled=true);
 status.textContent=op==='save'?'验证并保存中…':op==='detect'?'检测中…':'读取中…';
 try{
  const cfg=await api('cx-router',op==='save'?{confirm:true,mode:mode.value,model:model.value}:{});
  if(seq!==cxEngineSeq)return;
  const names=op==='detect'?(await api('models')).models.filter(x=>!/embed|bge-|e5-/i.test(x)):[];
  if(seq!==cxEngineSeq)return;
  const all=[...new Set([...names,...(cfg.model?[cfg.model]:[])])];
  const pick=names.includes(cfg.model)?cfg.model:names.includes('qwen3:1.7b')?'qwen3:1.7b':names[0]||cfg.model;
  options(model,all,'选择对话模型',pick);
  mode.value=op==='detect'&&cfg.mode==='off'&&names.length?'hybrid':cfg.mode;
  status.textContent=op==='detect'?'可选 '+names.length+' 个 · 保存后生效':
    cfg.mode==='off'?'已设为离线':(cfg.mode==='hybrid'?'混合 · ':'优先 · ')+cfg.model;
 }catch(e){if(seq===cxEngineSeq)status.textContent='未更改 · '+e.message}
 finally{if(seq===cxEngineSeq)controls.forEach(x=>x.disabled=false)}
}
$('cxDetect').onclick=()=>cxSettings('detect');
$('cxSave').onclick=()=>cxSettings('save');

let agentSeq=0;
$('agentLoad').onclick=()=>{loadCx();loadAgent()};
async function loadAgent(change){
 const seq=++agentSeq,host=$('agentRows'),status=$('agentCount');
 const rows=change?await api('agent-control',change):await api('agent-state');
 if(seq!==agentSeq||tab!=='cx')return;
 host.replaceChildren();
 status.textContent=rows.length?rows.filter(x=>x.enabled&&x.valid).length+' / '+rows.length+' 个目录已启用':'尚未绑定';
 for(const x of rows){
  const card=elem('div','','cxHit'),line=elem('div','','row');
  const button=(name,op)=>action(name,async()=>{
   if(op==='remove'&&!confirm('移除此目录绑定和活动记录？保留待审候选与原 MCP 授权。'))return;
   if(op==='resume'&&!confirm('恢复向 Codex 自动附加此项目的相关摘录？'))return;
   await loadAgent({op,path:x.path,confirm:true});
  },op==='remove'?'link danger':'link');
  line.append(elem('strong',x.project),elem('span',!x.valid?'授权失效':!x.enabled?'已暂停':x.capture?'召回与候选':'仅召回','tag'),
    elem('small','≤ L'+x.level+' · '+x.budget+' 字 · 授权至 '+x.expires,'muted push'),
    button(x.enabled?'暂停':'恢复',x.enabled?'pause':'resume'),button('解绑','remove'));
  card.append(line,elem('p',x.path,'agentPath'));
  if(x.enabled&&x.valid){
   const input=elem('input'),output=elem('div','','agentPreview');
   input.placeholder='模拟一句任务，例如「继续上次的工作」';input.maxLength=6000;
   input.setAttribute('aria-label','模拟任务 · '+x.project);
   const row=elem('div','','row agentTry');
   let nonce=0;
   input.oninput=()=>{nonce++;output.replaceChildren()};
   row.append(input,action('模拟召回',async()=>{
    const query=input.value.trim(),n=++nonce;
    if(!query)return notify('请输入需要模拟的任务。');
    const v=await api('agent-preview',{path:x.path,query});
    if(n!==nonce)return;
    output.replaceChildren(elem('small','本机预览 · '+v.chars+' 字 · 未发送，未入队','muted'),elem('p',v.text));
    if(v.draft)output.append(elem('strong','拟提交候选'),elem('p',v.draft.body));
   }));
   card.append(row,output);
  }
  const logs=elem('details');
  logs.append(elem('summary',x.logs.length?'最近活动 · '+x.logs[0].stamp:'尚无活动 · 检查 /hooks 与启动目录'));
  for(const l of x.logs)logs.append(elem('p',l.stamp+'　'+(l.event==='Stop'?'结束':'提交 · '+l.hits+' 条 · '+l.chars+' 字')+'　'+l.status,'muted'));
  card.append(logs);host.append(card);
 }
}
render();fromAddress();
