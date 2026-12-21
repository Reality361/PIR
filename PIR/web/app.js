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
const tabs={home:['ROUTER','路由台'],doc:['KNOWLEDGE','知识库'],memory:['MEMORY','个人记忆'],setup:['SETTINGS','模型与数据']};
const labels={clarify:'等待选择',find:'查找原文',recall:'仅查记忆',draft:'记忆草稿',ask:'依据资料回答',chat:'普通对话'};
const paths={route:'M4 5h6v14H4zM10 12h5V5h5M15 12v7h5M18 3l2 2-2 2M18 17l2 2-2 2',docs:'M4 3h6l2 2h8v16H4zM8 10h8M8 15h6',memory:'M12 2l9 5v10l-9 5-9-5V7zM3 7l9 5 9-5M12 12v10',setup:'M3 6h4m4 0h10M3 18h10m4 0h4M7 4h4v4H7zM13 16h4v4h-4z',arrow:'M4 12h16m-6-6 6 6-6 6'};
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
    if(event.stage==='error')throw Error('未完成结算');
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
 const labels={connecting:'连接云端',waiting:'已发送 · 等待云端响应',connected:'云端已连接 · 等待首段内容',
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
 }catch{
  if(update)throw Error('实时连接已中断，后台请求可能仍在执行。');
  throw Error('PIR-NET · 无法连接工作台。请确认 Start.cmd 正在运行，使用它显示的最新链接。');
 }
 if(version!==generation)throw Error('会话已切换，请核对当前页面。');
 if(!r.ok){
  const message=(obj.code?obj.code+' · ':'')+(obj.error||'服务不可用');
  if(r.status===403){
   apiKey='';storeKey('');resetManagement();clearLab();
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
 $('scopeBox').hidden=tab==='setup';
 for(const n of ['home','records','setup'])$(n).hidden=n!==(['doc','memory'].includes(tab)?'records':tab);
 if(!state||tab==='setup')return;
 const items=state.items.filter(x=>!$('scope').value||x.project===$('scope').value);
 $('studio').hidden=tab!=='memory';
 const home=tab==='home',doc=tab==='doc';
 const host=$(home?'recent':'list');host.replaceChildren();
 const key=$('filter').value.trim().toLowerCase();
 const rows=home?items.slice(0,4):items.filter(x=>x.kind===tab&&[x.title,x.project,x.source,x.category].join(' ').toLowerCase().includes(key));
 $('importLevel').hidden=$('import').hidden=!doc;$('new').textContent=doc?'新增笔记':'新增记忆';
 $('listIntro').textContent=doc?'支持 UTF-8 Markdown 和 TXT，每篇最多 50 万字符。导入后保存独立副本。':'只有确认保存的内容才会写入。过期记忆保留在此处，不再参与检索。';
 if(!rows.length){
  const empty=elem('div','','empty');empty.append(elem('p',key&&!home?'没有符合条件的记录':'这里暂时没有记录'));
  if(home||doc){
   const b=elem('button','导入 Markdown 或 TXT','link');b.onclick=()=>$('files').click();empty.append(b);
   if(home)empty.append(elem('p','也可以先试试上方的「记住一条偏好」','muted'));
  }
  host.append(empty);
 }
 rows.forEach(x=>host.append(entry(x)));
}
function go(n){$('cloudKey').value='';resetManagement();$('choices').hidden=true;$('choices').replaceChildren();tab=n;$('filter').value='';render()}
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
 r.dataset.review='';$('send').disabled=true;r.hidden=false;r.replaceChildren(elem('p','正在本机处理…'));
 try{
  const x=await api('query',{query:q,mode,project:scope,engine:forced||$('engine').value||'policy',privacy:Number($('questionLevel').value||1)});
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
  if(x.execution.engine!=='local')r.append(action('改用本机处理',()=>run(/^\/(?:auto|deep|cloud)\s+\/(?:ask|chat)\s/i.test($('q').value.trim())?'auto':x.route,'local')));
  if(x.draft){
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
document.querySelectorAll('[data-example]').forEach(b=>b.onclick=()=>{if($('send').disabled)return;$('q').value=b.dataset.example;$('mode').value='auto';run()});
$('import').onclick=()=>$('files').click();
$('files').onchange=async e=>{
 const files=[...e.target.files];e.target.value='';
 const project=$('scope').value||'个人',privacy=Number($('importLevel').value||2);
 if(!files.length||!confirm('将选中的 '+files.length+' 篇文档作为独立副本导入「'+($('scope').value||'个人')+'」？本次按 L'+privacy+' 导入。'+(privacy===3?'禁止 MCP 读取。':'授权的 MCP 客户端可能读取这些文档。')+'同名记录会跳过。'))return;
 const errors=[];let count=0;
 for(const f of files){
  try{
   if(!/\.(txt|md|markdown)$/i.test(f.name)||f.size>2000000)throw Error('格式不符或文件过大');
   const body=new TextDecoder('utf-8',{fatal:true}).decode(await f.arrayBuffer()).replace(/\r\n?/g,'\n');
   await api('save',{confirm:true,item:{kind:'doc',project,privacy,source:f.name,title:f.name,body}});
   count++;
  }catch(e){errors.push(f.name+' — '+e.message)}
 }
 await refresh();notify('成功导入 '+count+' 篇');if(errors.length)alert('以下文件未导入\n'+errors.join('\n'));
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
 grantSeq++;clearConfig();$('manageArea').hidden=true;$('grants').replaceChildren();
}
async function loadGrants(){
 const seq=++grantSeq;
 const grants=await api('grants');if(seq!==grantSeq)return;
 const list=$('grants');list.replaceChildren();
 if(!grants.length)list.append(elem('p','还没有客户端授权。','muted'));
 for(const g of grants){
  const row=elem('div','','choice'),desc=elem('div',g.label+' · pir_'+g.id.slice(0,8));
  desc.append(elem('small',[g.project,scopeLabels[g.scope],g.expires<state.day?'已过期':'截至 '+g.expires].join(' · ')));
  row.append(desc,action('撤销',async()=>{
   if(!confirm('撤销此客户端授权？已经交给客户端的内容无法收回。'))return;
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
$('grantBtn').onclick=async()=>{
 const project=$('grantProject').value,scope=$('grantKind').value,expires=$('grantDate').value,label=$('clientLabel').value.trim();
 if(!label||!project||!expires){notify('请填写备注、项目和有效期。');return}
 if(!confirm('允许 '+label+' 读取「'+project+'」的'+scopeLabels[scope]+'，含将来新增内容，至 '+expires+'？客户端可能把结果发送给外部服务。'))return;
 const seq=grantSeq;$('grantBtn').disabled=true;
 try{
  const r=await api('issue',{label,project,scope,expires,confirm:true});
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
function drawCloud(c){
 state.cloud=c;$('cloudKey').value='';
 const caption=!c.enabled?'未开启':!c.ready?'等待密钥':c.auto?'自动建议 · 逐次确认':'手动 · 逐次确认';
 $('cloudBadge').textContent=caption;
 $('cloudState').textContent=caption+(c.ready?' · 已存密钥，调用时验证':'');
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
 const args=forget?{forget}:{enabled:$('cloudEnabled').checked,auto:$('cloudAuto').checked,fallback:$('cloudFallback').checked,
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
for(const k of ['engine','mode','questionLevel'])$(k).onchange=clearResults;
$('q').oninput=()=>{if($('results').dataset.review==='yes')clearResults()};
function cloudReview(x,id,r){
 const v=x.review,box=elem('div','','cloudReview'),final=elem('div'),fields=[];
 r.dataset.review='yes';r.append(box);
 const configure=()=>{go('setup');$('cloudOptions').open=true;$('cloudPanel').scrollIntoView()};
 box.append(elem('h2','审核后发送 · '+v.model),elem('p','当前仅在本机预览。请核对自动遮盖结果，手动删去仍可识别个人或组织的信息。未勾选的片段不会发送。','muted'));
 if(!v.enabled||!state.cloud.ready)box.append(action('配置 DeepSeek',configure,'link'));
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
 const cap=parameter('本次输出上限',[512,1024,2048,4096,8192,16384,32768].map(n=>[String(n),n]),v.limit);
 const thinking=v.engine==='deep'?parameter('Pro 思考',[['开启 · 高','high'],['关闭','none']],'high'):null;
 box.append(controls,elem('p',thinking?'思考与正文共用额度。复杂证明可试 16384，长任务可选 32768。仅本次有效，预留金额会重新计算。':'仅本次有效。长文可试 4096 或 8192，预留金额会重新计算。','muted'));
 const question=area(' 问题 · L'+v.level,v.question,3000);
 if(v.excluded)box.append(elem('p','已排除 '+v.excluded+' 个仅限本机、失效或含敏感格式的片段。','muted'));
 const refs=v.refs.map(h=>{
  const check=elem('input');check.type='checkbox';check.checked=false;fields.push(check);
  return {check,input:area(' L'+h.level+' · '+h.title+'（标题仅供本地核对）',h.snippet,640,check)};
 });
 const row=elem('div','','row'),local=action('用原问题在本机处理',()=>run(/^\/(?:auto|deep|cloud)\s+\/(?:ask|chat)\s/i.test($('q').value.trim())?'auto':x.route,'local'));
 const preview=action('核对发送正文',async()=>{
  if(busy||id!==serial)return;
  invalidate();const version=change;
  const selected=refs.flatMap((ref,index)=>ref.check.checked?[{index,text:ref.input.value}]:[]);
  preview.disabled=true;
  try{
   const quote=await api('cloud-quote',{draft:v.draft,question:question.value,selected,live:true,limit:Number(cap.value),effort:thinking?.value||'none'});
   if(id!==serial||version!==change)return;
   final.append(elem('h2','将发往 api.deepseek.com · L'+quote.level),elem('pre',JSON.stringify(quote.body,null,2)),
    elem('p','预算预留 '+yuan(quote.amount)+' · 可用 '+yuan(quote.remaining)+' · 10 分钟内有效，实际以平台账单为准。'));
   if(!quote.ready){final.append(action('先配置密钥并启用云端',configure,'link'));return}
   if(!quote.allowed){final.append(elem('p','日或月预算不足，本次已拦截。','warn'));return}
   const consent=elem('input');consent.type='checkbox';consent.checked=false;
   const send=action('确认发送给 DeepSeek · 可能收费',async()=>{
    if(busy||id!==serial||version!==change||send.disabled)return;
    busy=true;send.disabled=local.disabled=preview.disabled=true;fields.forEach(f=>f.disabled=true);
    consent.disabled=true;send.textContent='已提交，请等待结果…';
    const summary=elem('details'),brief=elem('summary','本次已核对的请求 · '+v.model+' · 上限 '+quote.body.max_tokens);
    summary.append(brief,elem('pre',JSON.stringify(quote.body,null,2)));
    box.replaceChildren(summary,final);
    const live=progressView(final,v.model);
    const locked=['send','engine','mode','scope','questionLevel','q','saveCloud','forgetCloud'];
    locked.forEach(k=>$(k).disabled=true);
    r.dataset.review='sent';final.scrollIntoView({block:'nearest'});
    try{
     const y=await api('cloud-live',{ticket:quote.ticket,confirm:true,private:consent.checked},live.update);
     if(id!==serial)return;
     final.replaceChildren(elem('h2',y.cloud_model+' · 云端'+y.status+(y.fallback?' → '+y.model+' 本机回退':'')));
     if(y.warning)final.append(elem('p',y.warning,'warn'));
     if(y.answer)final.append(answerView(y.answer));
     final.append(elem('p','云端记账 '+yuan(y.amount)+' · '+usageLine(y)+' · 云端 '+(y.ms/1000).toFixed(1)+' 秒'+(y.local_ms!=null?' · 本机 '+(y.local_ms/1000).toFixed(1)+' 秒':''),'muted'));
     selected.forEach(({index},i)=>{
      const h=v.refs[index];final.append(action('['+(i+1)+'] '+h.title,()=>openItem(h.id,h.pos,h.rev),'link'));
     });
    }catch(e){if(id===serial)live.failed(e.message+' 请核对调用记录，勿重复提交。')}
    finally{
     live.stop();locked.forEach(k=>$(k).disabled=false);
     try{drawCloud(await api('cloud-status'))}catch{}
    }
   },'primary');
   if(quote.level===2){
    const line=elem('label');line.append(consent,document.createTextNode(' 我确认本次允许将上述私人内容发送给 DeepSeek'));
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
render();fromAddress();
