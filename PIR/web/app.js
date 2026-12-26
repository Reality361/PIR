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
function sessionPrompt(detail){if($('answerModal').open)$('answerModal').close();$('cloudKey').value='';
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
  sessionPrompt('PIR-LINK · Paste the full link below from this Start.cmd session.');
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
  $('port').textContent=location.port+' · Connected';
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
const tabs={cx:['CODEX','Codex Assistant'],home:['ROUTER','Router'],doc:['KNOWLEDGE','Knowledge'],memory:['MEMORY','Memory'],setup:['SETTINGS','Models & data']};
const labels={clarify:'Choose an option',find:'Find sources',recall:'Recall memory',draft:'Draft memory',ask:'Answer from sources',chat:'Chat'};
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
window.onunhandledrejection=e=>notify(e.reason?.message||'Action failed, Try again.');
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
    if(event.stage==='error')throw Object.assign(Error(event.error||'Unsettled'),{server:true});
    update(event);
   }
   if(done)throw Error('Stream interrupted');
  }
 }finally{reader.releaseLock()}
}
function progressView(host,model){
 const start=Date.now(),bar=elem('div','','liveBar'),head=elem('div','','row'),stateLabel=elem('strong','Checking budget'),
 chip=elem('span',model,'tag'),clock=elem('span','0 s','push liveClock'),detail=elem('div','','muted'),
 reason=elem('p','','warn'),draft=elem('div','','response liveDraft');
 const labels={codex:'Requesting an answer from Codex CLI',connecting:'Connecting',waiting:'Sent · Waiting for cloud',connected:'Connected to cloud · Waiting for first chunk',
  thinking:'Cloud reasoning',writing:'Generating answer',local:'Fallback · Local model running'};
 let stage='',last=start,body='',localStart=null;
 head.append(chip,stateLabel,clock);bar.append(head,detail);
 head.setAttribute('role','status');draft.setAttribute('aria-live','off');
 reason.hidden=true;
 host.replaceChildren(bar,reason,draft);
 const tick=()=>{
  const now=Date.now(),gap=Math.floor((now-last)/1000);
  clock.textContent='Elapsed '+Math.floor((now-start)/1000)+' s';
  let msg=localStart?'Local elapsed '+Math.floor((now-localStart)/1000)+' s · Waiting for Ollama':
   stage==='writing'?'Received '+body.length+' characters':stage==='thinking'?'Reasoning signal received, Reasoning text is hidden':'Waiting for service';
  if(!localStart&&gap>=10)msg+=' · Already '+gap+' seconds without data, Still using cloud';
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
     reason.hidden=false;reason.textContent='Cloud '+(e.cloud_ms/1000).toFixed(1)+' s · '+e.reason;
     body='';draft.textContent='';
    }
   }
   if(stage==='writing'&&e.text){body+=e.text;draft.textContent=body}
   tick();
  },
  failed(msg){host.replaceChildren(elem('p',msg,'warn'));if(body)host.append(elem('p','Partial answer','muted'),answerView(body))},
  stop(){clearInterval(timer)}
 };
}
async function api(action,data={},update=null){
 const version=generation;
 if(!apiKey){
  sessionPrompt('PIR-LINK · Current launch URL required.');
  throw Error('Connect to the PIR workspace first.');
 }
 let r,obj;
 try{
  r=await fetch('/api/'+action,{method:'POST',mode:'same-origin',redirect:'error',
    referrerPolicy:'same-origin',cache:'no-store',
    headers:{'Content-Type':'application/json','X-PIR-Key':apiKey},body:JSON.stringify(data)});
  obj=update&&r.ok?await readLive(r,event=>{if(version===generation)update(event)}):await r.json();
 }catch(err){
  if(err.server)throw err;
  if(update)throw Error('Connection lost, Request may still be running.');
  throw Error('PIR-NET · Workspace unreachable. Verify Start.cmd is running, Use the latest link.');
 }
 if(version!==generation)throw Error('Session changed, Check this page.');
 if(!r.ok){
  const message=(obj.code?obj.code+' · ':'')+(obj.error||'Service unavailable');
  if(r.status===403){
   apiKey='';storeKey('');resetManagement();clearLab();clearPreview();
   $('port').textContent='Disconnected';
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
const initialLevels={question:2,memory:2,doc:2,importLevel:3,agent:2};
const levelFields={question:'defaultQuestion',memory:'defaultMemory',doc:'defaultDoc',importLevel:'defaultImport',agent:'defaultAgent'};
const levelText=['L0 · Public','L1 · General','L2 · Private','L3 · Local only'];
for(const id of Object.values(levelFields)){
 levelText.slice(0,id==='defaultAgent'?3:4).forEach((label,n)=>$(id).add(new Option(label,String(n))));
}
function drawDefaults(values){
 for(const [key,id] of Object.entries(levelFields))$(id).value=String(values[key]);
}
function showQuestionDefault(){
 const level=state.defaults.question;
 $('setQuestionDefault').hidden=Number($('questionLevel').value)===level;
 $('resetQuestion').hidden=$('setQuestionDefault').hidden;
 $('resetQuestion').textContent='Restore L'+level;
 $('questionLevel').title='Default '+levelText[level]+'. Change this in Models & data.';
}
function applyDefaults(values,before){
 drawDefaults(values);
 if(!before||before.question!==values.question)$('questionLevel').value=String(values.question);
 if(!before||before.importLevel!==values.importLevel)$('importLevel').value=String(values.importLevel);
 showQuestionDefault();
}
$('allPrivate').onclick=()=>drawDefaults({...initialLevels,importLevel:2});
$('resetLevels').onclick=()=>drawDefaults(initialLevels);
$('resetQuestion').onclick=()=>{$('questionLevel').value=String(state.defaults.question);$('questionLevel').onchange()};
async function saveLevels(values){
 const before=state.defaults;
 if(before.importLevel===3&&values.importLevel<3&&!confirm('New imports will be visible to authorized MCP clients. Change import privacy?'))return;
 const controls=['saveLevels','setQuestionDefault','allPrivate','resetLevels',...Object.values(levelFields)];
 controls.forEach(id=>$(id).disabled=true);
 try{
  const cfg=await api('privacy-defaults',{confirm:true,values,previous:before});
  state.defaults=cfg;applyDefaults(cfg,before);
  if(before.question!==cfg.question&&$('results').dataset.review==='yes')clearResults();
  $('levelStatus').textContent='Saved · Router default L'+cfg.question;
  notify('Defaults saved, Existing data unchanged.');
 }catch(e){$('levelStatus').textContent=e.message;notify(e.message)}
 finally{controls.forEach(id=>$(id).disabled=false)}
}
$('saveLevels').onclick=()=>saveLevels(Object.fromEntries(Object.entries(levelFields).map(([k,id])=>[k,Number($(id).value)])));
$('setQuestionDefault').onclick=()=>saveLevels({question:Number($('questionLevel').value)});

let catalog={chat:[],vector:[],skipped:0},localBusy=false;
const FOLLOW='@answer';
const strategies={off:'Offline rules',hybrid:'Hybrid',model:'Model first'};
function routeSummary(cfg){
 $('cxStatus').textContent=cfg.mode==='off'?strategies.off:strategies[cfg.mode]+' · '+(cfg.follow?'Follow answer model · ':'')+cfg.model;
 $('cxExplanation').textContent=cfg.mode==='off'?'Rule-based routing. Automatic launch and chat routing require a local router model.':
  'PIR classifies tasks locally. Codex generates the answer. Preview a task to check your settings.';
}
function draftRoles(){
 const mode=$('cxMode').value,choice=$('cxModel').value;
 const answer=$('answer').value,follow=mode!=='off'&&choice===FOLLOW;
 return {answer,embed:$('embed').value,mode,follow,model:mode==='off'?'':follow?answer:choice};
}
function roleInfo(){
 const r=draftRoles();
 $('cxModel').disabled=localBusy||building||r.mode==='off';
 $('roleInfo').textContent=r.mode==='off'?'Model routing off. Local answers and retrieval remain available.':
 (r.follow?(r.answer?'Follow local answer model · '+r.answer+'. Router changes with answer model.':'Select an answer model first.'):'Independent router, Answer model changes have no effect here.')+
 'Only task text goes to the router, Excerpts excluded. Actual Codex answer model selected by Router or CLI settings.';
}
function modelOptions(cfg=state.roles){
 const fill=(id,names,title,value)=>{
  options($(id),[...new Set([...names,...(value?[value]:[])])],title,value);
  $(id).value=value||'';
 };
 fill('answer',catalog.chat,'Disable local answers',cfg.answer);
 fill('embed',catalog.vector,'Disable vectors · keep keywords',cfg.embed);
 $('cxMode').value=cfg.mode;
 const choice=cfg.follow?FOLLOW:cfg.model;
 const model=$('cxModel');
 fill('cxModel',catalog.chat,'Select router model',choice===FOLLOW?'':choice);
 model.add(new Option('Follow answer model',FOLLOW));model.value=choice||'';
 roleInfo();routeSummary(state.roles);
}
function lockLocal(busy){
 localBusy=busy;
 for(const id of ['apply','off','detect','reloadLocal','answer','embed','cxMode','cxModel'])$(id).disabled=busy||building;
 roleInfo();
}
$('cxMode').onchange=()=>{
 if($('cxMode').value!=='off'&&!$('cxModel').value&&$('answer').value)$('cxModel').value=FOLLOW;
 roleInfo();
};
$('answer').onchange=$('cxModel').onchange=roleInfo;
$('cxManage').onclick=()=>{go('setup');$('modelHub').scrollIntoView({block:'start'});$('detect').focus({preventScroll:true})};
async function reloadRoles(){
 const data=await api('state');
 state.roles=data.roles;state.config=data.config;
 modelOptions();showIndex(data.index);
 $('ansModel').textContent=data.config.answer||'Disabled';
 $('routeModel').textContent=data.config.embed?'Rules + Vector suggestion':'Rules + Character neighbors';
}
$('reloadLocal').onclick=async()=>{
 lockLocal(true);
 try{await reloadRoles();$('detected').textContent='Settings loaded.'}catch(e){$('detected').textContent=e.message}
 finally{lockLocal(false)}
};
$('detect').onclick=async()=>{
 const selected=draftRoles();
 lockLocal(true);$('detected').textContent='Checking local capabilities…';
 try{
  catalog=await api('ollama-catalog');modelOptions(selected);
  const sum=new Set([...catalog.chat,...catalog.vector]).size;
  $('detected').textContent='Found '+sum+' available models · Chat '+catalog.chat.length+' · Vectors '+catalog.vector.length+
   (catalog.skipped?' · Unverified '+catalog.skipped+' items':'')+'. Save to apply.';
  const missing=[selected.answer,selected.model].some(x=>x&&!catalog.chat.includes(x))||(selected.embed&&!catalog.vector.includes(selected.embed));
  if(missing)$('detected').textContent+=' Selected model not detected, Settings retained.';
 }catch(e){$('detected').textContent=e.message+' Check Model.cmd window.'}
 finally{lockLocal(false)}
};
async function saveRoles(disable=false){
 const previous=state.roles,r=disable?{answer:'',embed:'',mode:'off',model:'',follow:false}:draftRoles();
 if(r.mode!=='off'&&!r.model)return notify('Select an available answer model, or a separate router model.');
 const checkSame=!disable&&Object.keys(r).every(k=>r[k]===previous[k]);
 const resetIndex=!!previous.embed&&previous.embed!==r.embed;
 const probe=r.mode!=='off'&&(r.model!==previous.model||r.mode!==previous.mode||r.follow!==previous.follow);
 const notes=[];
 if(disable)notes.push('Disable local answers, vector search and Codex model routing. Will not stop Ollama or remove model files.');
 if(resetIndex)notes.push('Remove existing vectors, Keep all sources.');
 if(probe)notes.push('Verify using synthetic tasks '+r.model+'. When enabled, Codex task text may go to local Ollama routing.');
 if(notes.length&&!confirm(notes.join('\n')+'\n Save?'))return;
 lockLocal(true);$('detected').textContent='Checking local setup…';
 let committed=false;
 try{
  try{
   await api('local-roles',{...r,previous,confirm:true,resetIndex,checkSame});
  }catch(e){
   if(!checkSame||!e.message.includes('Embedding version changed')||!confirm('Embedding version changed, Rebuild after clearing vectors. Continue?'))throw e;
   await api('local-roles',{...r,previous,confirm:true,resetIndex:true,checkSame:true});
  }
  committed=true;
  await reloadRoles();clearCx();clearResults();
  $('detected').textContent='Saved · '+$('cxStatus').textContent+(r.embed?'. Check vector coverage.':'');
  notify('Local settings updated.');
 }catch(e){$('detected').textContent=(committed?'Saved, Refresh to view.':'Unchanged · ')+e.message}
 finally{lockLocal(false)}
}
$('apply').onclick=()=>saveRoles();
$('off').onclick=()=>saveRoles(true);
let building=false,stop=false;
function showIndex(x){
 state.index=x;
 $('indexStatus').textContent=x.enabled?x.ready+' / '+x.total+' active excerpts':'Disabled';
 $('meter').max=x.total||1;$('meter').value=x.ready;
 $('indexInfo').textContent=!x.enabled?'Keyword and synonym search always available. With embeddings enabled, build the index here.':
 building?'Processing locally, Batch size up to 6 chunks. Keep this tab open, Resume after pausing.':
 x.total===0?'Import documents or save memories first.':x.total===x.ready?'Index up to date. Only changed chunks need indexing.':'Remaining '+(x.total-x.ready)+' chunks pending. Keyword search still works.';
 $('searchModel').textContent=x.enabled?'Hybrid search · Vectors '+x.ready+'/'+x.total:'BM25 + Synonyms';
 $('build').disabled=building||!x.enabled||x.total===x.ready;
 $('clearIndex').disabled=building||!x.enabled;
 $('pause').hidden=!building;
 lockLocal(localBusy);
}
function clearResults(){$('results').dataset.review='';homeCandidates=[];serial++;$('results').hidden=true;$('results').replaceChildren()}
async function refresh(){
 const previousLevels=state?.defaults;
 state=await api('state');applyDefaults(state.defaults,previousLevels);applyAnswerPrefs(state.answers);drawCloud(state.cloud);clearResults();resetManagement();
 $('dc').textContent=state.items.filter(x=>x.kind==='doc').length;
 $('mc').textContent=state.items.length-Number($('dc').textContent);
 const projects=[...new Set(state.items.map(x=>x.project))].sort();
 clearCx();options($('cxProject'),projects,'Task classification only, no retrieval',$('cxProject').value);
 options($('scope'),projects,'All projects',$('scope').value);
 $('projects').replaceChildren(...projects.map(x=>new Option(x,x)));
 $('routeModel').textContent=state.config.embed?'Rules + Vector suggestion':'Rules + Character neighbors';
 showIndex(state.index);
 $('choices').hidden=true;$('choices').replaceChildren();
 $('ansModel').textContent=state.config.answer||'Disabled';
 $('location').textContent=state.path;
 $('port').textContent=location.port+' · Connected';
 cxEngineSeq++;modelOptions();render();
}
function entry(x){
 const btn=elem('button','','entry'),desc=elem('span',x.title),i=elem('i');
 icon(i,x.kind==='doc'?'docs':'memory');
 const exp=x.voided?' · Superseded':x.starts>state.day?' · Effective '+x.starts:x.expires?(x.expires<state.day?' · Expired':' · Expires '+x.expires):'';
 desc.append(elem('small',[categoryName(x.category),x.project,new Date(x.updated).toLocaleDateString(),x.size+' chars','L'+x.privacy].join(' · ')+exp));
 btn.append(i,desc);btn.onclick=()=>openItem(x.id);return btn;
}
function render(){
 $('en').textContent=tabs[tab][0];$('title').textContent=tabs[tab][1];
 document.querySelectorAll('[data-tab]').forEach(b=>b.classList.toggle('active',b.dataset.tab===tab));
 $('answerTools').hidden=tab!=='home';
 $('scopeBox').hidden=['setup','cx'].includes(tab);
 for(const n of ['home','records','setup','cx'])$(n).hidden=n!==(['doc','memory'].includes(tab)?'records':tab);
 if(!state||tab==='setup')return;
 if(tab==='cx'){
  loadCx();loadAgent();loadMemoryLog();
  const seq=++cxEngineSeq;
  api('local-roles').then(cfg=>{
   if(seq!==cxEngineSeq)return;
   const r=draftRoles();
   if(!localBusy&&Object.keys(r).every(k=>r[k]===state.roles[k])){
    state.roles=cfg;modelOptions();
   }
   routeSummary(cfg);
  }).catch(e=>{if(seq===cxEngineSeq)$('cxStatus').textContent=e.message});
  return;
 }
 const items=state.items.filter(x=>!$('scope').value||x.project===$('scope').value);
 $('studio').hidden=tab!=='memory';
 const home=tab==='home',doc=tab==='doc';
 const host=$(home?'recent':'list');host.replaceChildren();
 const key=$('filter').value.trim().toLowerCase();
 const memory=tab==='memory',category=$('filterCategory').value,privacy=$('filterPrivacy').value,validity=$('filterValidity').value;
 const status=x=>x.voided?'superseded':x.starts>state.day?'scheduled':x.expires&&x.expires<state.day?'expired':'active';
 const rows=home?items.slice(0,4):items.filter(x=>x.kind===tab&&
  [x.title,x.project,x.source,x.category,categoryName(x.category),x.slot,topicName(x.slot||'')].join(' ').toLowerCase().includes(key)&&
  (!memory||((!category||x.category===category)&&(!privacy||String(x.privacy)===privacy)&&(!validity||status(x)===validity))));
 $('memoryFilters').hidden=!memory;
 if(memory&&$('memorySort').value==='title')rows.sort((a,b)=>a.title.localeCompare(b.title));
 if(memory&&$('memorySort').value==='oldest')rows.reverse();
 $('importLevel').hidden=$('import').hidden=!doc;$('new').textContent=doc?'New note':'New memory';
 $('listIntro').textContent=doc?'Supports DOCX, XLSX, PPTX, CSV, TSV, Markdown and TXT. Preview locally, then choose what to save.':rows.length+' of '+items.filter(x=>x.kind==='memory').length+' memories in this scope';
 if(!rows.length){
  const empty=elem('div','','empty');empty.append(elem('p',!home&&(key||memory&&(category||privacy||validity))?'No matching records':'No records yet'));
  if(home||doc){
   const b=elem('button','Import a document or spreadsheet','link');b.onclick=()=>$('files').click();empty.append(b);
   if(home)empty.append(elem('p','Try the Save a preference example above.','muted'));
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
const memoryFilters=['filterCategory','filterPrivacy','filterValidity','memorySort'];
memoryFilters.forEach(id=>$(id).onchange=render);
$('clearMemoryFilters').onclick=()=>{
 $('filter').value='';memoryFilters.forEach(id=>$(id).selectedIndex=0);render();
};
$('addDoc').onclick=()=>edit({kind:'doc'});
$('new').onclick=()=>edit({kind:tab});
async function openItem(id,pos,rev){
 const x=await api('item',{id});
 if(rev!==undefined&&x.rev!==rev){notify('Record changed, Search again.');return}
 edit(x);
 if(pos!==undefined){
  const chars=Array.from(x.body),start=chars.slice(0,pos).join('').length;
  $('body').focus();$('body').setSelectionRange(start,start+chars.slice(pos,pos+640).join('').length);
 }
}
function closePreview(){
 $('noteView').hidden=true;$('noteView').replaceChildren();$('notePreview').textContent='Preview Markdown and math';
}
$('body').oninput=closePreview;
$('notePreview').onclick=()=>{
 if(!$('noteView').hidden)return closePreview();
 $('noteView').replaceChildren(answerView($('body').value));$('noteView').hidden=false;
 $('notePreview').textContent='Collapse';
};
function edit(x){
 closePreview();
 reviewing=null;current=x;
 const minimum=state.defaults[x.kind]??2;
 const level=x.id||x.proposalRev>0?(x.privacy??2):Math.max(minimum,x.privacy??minimum);
 $('itemLevel').value=String(level);const mem=x.kind==='memory';
 $('starts').value=x.starts??state.day;$('slot').value=topicName(x.slot||'');
 $('temporal').hidden=!mem;$('review').hidden=true;$('review').replaceChildren();
 $('historyBox').open=false;$('historyBox').hidden=!mem||!x.id;$('revisions').replaceChildren();
 $('err').textContent='';$('editorTitle').textContent=x.proposal?'Review memory proposal':(x.id?'Edit ':'Add ')+(mem?'memory':'document');
 $('name').value=x.title||'';$('body').maxLength=mem?3000:500000;$('body').value=x.body||'';
 $('project').value=x.project||$('scope').value||defaultProject();$('source').value=x.source||'Manual entry';
 $('memFields').hidden=!mem;$('category').value=x.category||'事实';$('expires').value=x.expires||'';
 $('delete').hidden=!x.id;
 $('saveDraft').hidden=!x.proposal;
 $('save').textContent=x.proposal?'Approve and save':'Save';
 $('save').classList.toggle('push',!x.proposal);
 $('editHint').textContent=x.id?'Saving replaces the original, and rebuilds its index.':mem?'Unconfirmed draft. Closing discards changes.':'Enter text or paste Markdown, Searchable after saving.';
 if(x.proposal)$('editHint').textContent='Save draft to keep your edits in the inbox, or approve to add the memory to the library.';
 if(!$('editor').open)$('editor').showModal();
 $('name').focus();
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
   const host=$('results');host.hidden=false;host.replaceChildren(elem('p','Unsaved candidate','muted'));drawQueue(host,homeCandidates);
  }
  if(labMode)await lab(labMode);
  notify(action==='save'?'Saved and indexed':'Deleted locally');
 }finally{button.dataset.busy='';button.disabled=false}
}
$('save').onclick=()=>mutation($('save'),'save',{item:editorData()});
$('saveDraft').onclick=async()=>{
 const button=$('saveDraft');button.disabled=true;$('err').textContent='';
 try{
  await api('cx-save-draft',{item:editorData(),confirm:true});
  $('editor').close();await loadCx();notify('Draft saved in the inbox');
 }catch(error){$('err').textContent=error.message}
 finally{button.disabled=false}
};
$('editor').addEventListener('keydown',e=>{
 if(e.key==='Enter'&&(e.ctrlKey||e.metaKey)){
  e.preventDefault();$(current?.proposal?'saveDraft':'save').click();
 }
});
$('delete').onclick=()=>{
 if(confirm('Permanently delete ‘'+current.title+'’, all revisions and indexes? Existing backups remain unchanged.'))
 return mutation($('delete'),'delete',{id:current.id,rev:current.rev});
};
async function run(override='',forced=''){
 const q=$('q').value.trim();if(!q||$('send').disabled){if(!q)$('q').focus();return}
 const id=++serial,r=$('results'),mode=override||$('mode').value,scope=$('scope').value;
 r.dataset.review='';$('send').disabled=true;r.hidden=false;r.replaceChildren(elem('p',$('engine').value==='codex'?'Checking Codex CLI models locally. Your question has not been sent…':'Processing locally…'));
 try{
  const x=await api('query',{historyEpoch:state.answers.save&&$('saveAnswers').checked?state.answers.epoch:null,query:q,mode,project:scope,engine:forced||$('engine').value||'policy',knowledge:$('knowledge').value||'smart',codexModel:$('webModel').value,codexEffort:$('webEffort').value||'auto',privacy:Number($('questionLevel').value||state.defaults.question)});
  if(id!==serial)return;
  if(x.review&&q!==$('q').value.trim()){clearResults();notify('Question changed, Run again.');return}
  const top=elem('div','','row');top.append(elem('span',labels[x.route],'tag'),elem('span',x.reason,'muted'),elem('span',(x.review?'Local routing ':'')+x.ms+' ms','push hint'));
  top.append(elem('span',(x.review?'Cloud suggested':x.execution.engine==='local'?'Local processing':'Not sent')+' · '+x.execution.reason,'muted'));
  r.replaceChildren(top);
  if(x.warning)r.append(elem('p',x.warning,'warn'));
  if(x.route==='clarify')r.append(routePicker(q,scope,id,x.route));
  if(x.candidates?.length){
   r.append(elem('p','Candidates from your input, Not saved.','muted'));homeCandidates=x.candidates;drawQueue(r,homeCandidates);
  }
  if(x.review){cloudReview(x,id,r);return}
  if(x.route==='ask'&&!x.hits.length&&!q.startsWith('/'))r.append(action('Switch to chat without sources',()=>run('chat'),'link'));
  if(x.execution.engine!=='local')r.append(action('Use local processing',()=>run(/^\/(?:auto|deep|cloud|codex)\s+\/(?:ask|chat)\s/i.test($('q').value.trim())?'auto':x.route,'local')));
  if(x.draft){
   r.append(elem('p','Memory drafts stay local, No need to call Codex or set reasoning effort.','muted'));
   r.append(elem('p',x.draft,'response'));
   const btn=elem('button','Review memory draft','primary');
   btn.onclick=()=>edit({kind:'memory',privacy:Math.max(2,x.privacy),body:x.draft,title:Array.from(x.draft).slice(0,32).join(''),source:'Router · Confirmed manually',category:/喜欢|习惯|偏好|prefer|i like/i.test(x.draft)?'偏好':'事实'});
   r.append(btn);
  }
  if(x.answer)r.append(answerView(x.answer),elem('p',x.model+' · Model output, Check the source'+(x.logNote?' · '+x.logNote:''),'muted'));
  if(x.hits.length){
   r.append(elem('p','Found '+x.hits.length+' excerpts, Click for source'+(x.model?'. Local model received the first '+x.used+' excerpts.':''),'muted'));
   x.hits.forEach((h,i)=>{
    const b=elem('button','','hit');
    b.append(elem('strong','['+(i+1)+'] '+h.title),elem('small',[h.project,categoryName(h.category),h.source,'Offset '+(h.pos+1),...(h.channels||[]),...(h.similarity!=null?['Similarity '+h.similarity.toFixed(2)]:[])].join(' · ')),elem('p',h.snippet));
    b.onclick=()=>openItem(h.id,h.pos,h.rev);r.append(b);
   });
  }else if(!x.warning&&!x.draft&&!x.answer)r.append(elem('p','No matches, Shorten keywords or change project.','muted'));
  if(x.route==='chat'&&!q.startsWith('/')&&!x.reason.includes('Retrieval disabled'))r.append(action('Use sources',()=>run('ask'),'link'));
  if(x.route!=='clarify' && !q.startsWith('/')){
   const more=elem('details'),summary=elem('summary','Wrong route? Change action');
   more.append(summary,routePicker(q,scope,id,x.route));r.append(more);
  }
 }catch(e){if(id===serial)r.replaceChildren(elem('p',e.message,'warn'))}
 finally{$('send').disabled=false}
}
function routePicker(q,scope,id,selected){
 const panel=elem('div','','picker'),row=elem('div','','row'),persist=elem('input'),label=elem('label','');
 persist.type='checkbox';label.append(persist,document.createTextNode('Remember this route for identical prompts in ‘'+(scope||'All projects')+'’'));
 for(const route of ['chat','find','recall','ask','draft']){
  const b=elem('button',route==='chat'?'Chat · no retrieval':labels[route]);
  b.dataset.choice=route;
  b.onclick=async()=>{
   if(id!==serial||$('send').disabled)return;
   if($('q').value.trim()!==q||$('scope').value!==scope){notify('Prompt or scope changed, Run again.');return}
   if(persist.checked){
    if(!confirm('Save the prompt and ‘'+labels[route]+'’ locally for matching requests in this scope?'))return;
    $('send').disabled=true;
    try{await api('correct',{query:q,project:scope,route,confirm:true});notify('Correction saved.')}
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
 $('docPolicy').textContent=level===3?'L3 Local only, Authorized MCP clients also blocked.':'L'+level+' · Authorized MCP clients may read. With active memory enabled, Matching excerpts may reach Codex.';
 $('docCommit').textContent='Import selected '+count+' documents';
 $('docCommit').disabled=importing||!count||!$('docProject').value.trim();
}
function previewRow(doc){
 const item=elem('div','','docRow'),label=elem('label'),box=elem('input'),details=elem('details');
 box.type='checkbox';box.checked=true;box.onchange=updateBatch;
 label.append(box,elem('strong',doc.title));
 const summary=elem('summary',Array.from(doc.body).length.toLocaleString()+' chars · Read more');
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
 $('docProject').value=$('scope').value||defaultProject();
 $('docLevel').value=$('importLevel').value||String(state.defaults.importLevel);
 $('docClose').disabled=false;$('docClose').textContent='Cancel';
 $('docOptions').hidden=$('docCommit').hidden=false;
 freezePreview(true);importDialog.showModal();
 let total=0,failed=0;
 for(const [i,file] of files.entries()){
  if(id!==batchId)return;
  $('docStatus').textContent='Local parsing '+(i+1)+' / '+files.length+' · '+file.name;
  try{
   if(file.size>16777216)throw Error('Maximum file size 16 MiB');
   const buffer=await file.arrayBuffer();
   if(id!==batchId)return;
   const res=await api('doc-preview',{name:file.name,base64:encodedFile(buffer)});
   if(id!==batchId)return;
   if(total+res.size>2000000||batch.length+res.docs.length>100)throw Error('Batch exceeds 200 x 10000 chars or 100 documents, Import separately');
   total+=res.size;
   for(const doc of res.docs)previewRow(doc);
   for(const w of res.warnings)$('docWarnings').append(elem('div',file.name+' · '+w,'warn'));
  }catch(err){
   if(id!==batchId)return;
   failed++;$('docWarnings').append(elem('div',file.name+' · '+err.message,'warn'));
  }
 }
 if(id!==batchId)return;
 $('docStatus').textContent='Ready to import · '+batch.length+' documents · '+total.toLocaleString()+' chars'+(failed?' · '+failed+' files failed':'');
 freezePreview(false);
};
$('docCommit').onclick=async()=>{
 if(importing||$('docCommit').disabled)return;
 const id=batchId,project=$('docProject').value.trim(),privacy=Number($('docLevel').value);
 const docs=batch.filter(x=>x.box.checked).map(x=>x.doc);
 freezePreview(true);$('docClose').disabled=true;
 $('docStatus').textContent='Saving and indexing locally…';
 let result;
 try{
  result=await api('doc-import',{docs,project,privacy,confirm:true});
 }catch(err){
  if(id===batchId){
   $('docStatus').textContent=err.message+' Check the library before retrying.';
   $('docClose').disabled=false;freezePreview(false);
  }
  return;
 }
 if(id!==batchId)return;
 batch=[];$('docRows').replaceChildren();$('docWarnings').replaceChildren();
 $('docOptions').hidden=$('docCommit').hidden=true;
 $('docClose').textContent='Done';$('docClose').disabled=false;
 $('docStatus').textContent='‘'+project+'’ · Imported '+result.saved.length+' documents · L'+privacy+' · Duplicates skipped '+result.skipped.length+' documents';
 const host=$('docResult');
 if(result.skipped.length)host.append(elem('p','Existing items unchanged · '+result.skipped.join(', '),'warn'));
 try{await refresh()}catch{if(id===batchId)host.append(elem('p','Saved, Refresh workspace.'));return}
 if(id!==batchId||!result.saved.length)return;
 $('scope').value=project;clearLab();go('doc');
 host.append(elem('p','Ready to search. To create memories, select one document and review candidates.'));
 const select=elem('select');select.setAttribute('aria-label','Source document');
 for(const x of result.saved)select.add(new Option(x.title,x.id));
 select.value=result.saved[0].id;
 host.append(select,action('Extract candidates',async()=>{
  const selected=select.value;
  clearPreview();clearLab();go('memory');$('sourceDoc').value=selected;
  await lab('Extract');
  if($('sourceDoc').value===selected)await $('extractBtn').onclick();
 },'primary'));
};
$('build').onclick=async()=>{
 if(building||!confirm('Send missing active excerpts across projects to the local embedding model?'))return;
 building=true;stop=false;showIndex(state.index);
 try{
  do{
   const x=await api('build',{confirm:true});showIndex(x);
   if(x.ready>=x.total)break;
  }while(!stop);
  notify(stop?'Paused, Progress saved':'Vector index updated');
 }catch(e){notify(e.message+' Completed batches retained, Resume indexing.')}
 finally{building=false;showIndex(state.index)}
};
$('pause').onclick=()=>{stop=true;notify('Pausing after this batch')};
$('clearIndex').onclick=async()=>{
 if(confirm('Clear vectors for all projects? Keep documents, memories and keyword indexes.'))showIndex(await api('clear-index',{confirm:true}));
};
async function loadChoices(){
 const el=$('choices'),items=await api('choices');
 el.hidden=false;el.replaceChildren();
 if(!items.length)el.append(elem('p','No corrections saved.'));
 for(const x of items){
  const row=elem('div','','choice'),desc=elem('div',x.question),b=elem('button','Delete','danger');
  desc.append(elem('small',(x.scope||'All projects')+' · '+labels[x.route]));
  b.onclick=async()=>{if(confirm('Delete correction?')){await api('forget',{id:x.id,confirm:true});await loadChoices()}};
  row.append(desc,b);el.append(row);
 }
}
$('loadChoices').onclick=()=>{if($('choices').hidden)return loadChoices();$('choices').hidden=true;$('choices').replaceChildren()};
$('export').onclick=async()=>{
 const obj=await api('export'),blob=new Blob([JSON.stringify(obj)],{type:'application/json'});
 const a=elem('a');a.href=URL.createObjectURL(blob);a.download='PIR-'+state.day+'.json';a.click();setTimeout(()=>URL.revokeObjectURL(a.href),30000);
 if(blob.size>63000000)alert('Large backup, Also copy after shutdown data folder.');
};
$('restore').onclick=()=>$('backup').click();
$('backup').onchange=async e=>{
 const f=e.target.files[0];e.target.value='';if(!f||!confirm('Restore to empty library and clear existing MCP grants?'))return;
 if(f.size>64000000)throw Error('File too large, Use data folder backup.');
 const backup=JSON.parse(await f.text());await api('restore',{backup,confirm:true});await refresh();notify('Restored');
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
 return x.voided?'Superseded same day':(x.starts||'Start unknown')+' through '+(x.expires||'No expiry');
}
function card(x){
 const host=elem('div','','memoryCard');
 host.append(elem('strong',x.title),elem('small',[x.project,topicName(x.slot)||categoryName(x.category),range(x)].join(' · ')),elem('p',x.body));
 return host;
}
function drawQueue(host,items){
 for(const x of items){
  const box=card(x),row=elem('div','','row');
  if(x.source)box.append(elem("small",x.source));
  const ignore=()=>{const i=items.indexOf(x);if(i!==-1)items.splice(i,1);box.remove()};
  row.append(action('Review and save',()=>{edit(x);reviewing=x},'primary'),action('Ignore',ignore));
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
  $('sourceDoc').replaceChildren(new Option('Paste text · '+(project||defaultProject()),''));
  for(const x of docs)$('sourceDoc').add(new Option(x.project+' / '+x.title,x.id));
  $('sourceDoc').value=docs.some(x=>x.id===old)?old:'';
  $('material').hidden=!!$('sourceDoc').value;
  drawQueue(out,queue);return;
 }
 if(!$('asOf').value)$('asOf').value=state.day;
 const rows=await api(mode==='Audit'?'audit':'timeline',{project,day:$('asOf').value});
 if(code!==labId)return;
 if(mode==='Time'){
  out.append(elem('p','Active on date · '+rows.length+' records','muted'));
  for(const x of rows){
   const entry=card(x);entry.append(action('Open record',()=>openItem(x.id,undefined,x.rev),'link'));out.append(entry);
  }
 }else{
  out.append(elem('p',rows.length?'Possible overlapping periods, Showing up to 50 pairs. Open records to adjust dates or topics.':'No current or future overlap found. Rules may miss conflicts.','muted'));
  for(const pair of rows){
   const row=elem('div','','two');
   for(const x of [pair.left,pair.right]){
    const entry=card(x);entry.append(action('Edit record',()=>openItem(x.id,undefined,x.rev),'link'));row.append(entry);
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
 if(model&&!confirm('Send filtered excerpts to the local model? Remove sensitive data first.'))return;
 const id=++labId,host=$('labOut');
 $('extractBtn').disabled=true;
 try{
  const r=await api('extract',{model,confirm:model,id:$('sourceDoc').value,text:$('sourceDoc').value?'':$('material').value,project:$('scope').value||defaultProject()});
  if(id!==labId)return;
  queue=r.candidates;host.replaceChildren(elem('p','Pending '+queue.length+' records · Leaving or switching projects clears unsaved candidates','muted'));
  if(r.warning)host.append(elem('p',r.warning,'warn'));drawQueue(host,queue);
 }finally{$('extractBtn').disabled=false}
};
function editorData(){
 const x={...current,privacy:Number($('itemLevel').value||2),title:$('name').value};
 for(const k of ['project','source','body','category','expires','slot','starts'])x[k]=$(k).value;
 if(x.slot===topicName(current.slot||''))x.slot=current.slot||'';
 return x;
}
function conflictReview(result,item){
 const panel=$('review');panel.hidden=false;
 panel.replaceChildren(elem('h2','Review overlapping memories'),elem('p','Saved text below. Both may apply. Adjust dates or topic and save again.','muted'));
 for(const x of result.conflicts)panel.append(elem('span',x.reason.split(' · ').map(topicName).join(' · '),'tag'),card(x));
 const row=elem('div','','row');
 function resolve(mode){
  if(JSON.stringify(editorData())!==JSON.stringify(item)){panel.hidden=true;notify('Content changed, Confirm again.');return}
  if(mode==='replace'&&!confirm('End previous memory the day before this one starts. Same-day records become superseded. Earlier memories will not reactivate automatically. Continue?'))return;
  return mutation($('save'),'save',{item,resolution:mode,expected:result.expected});
 }
 row.append(action('Keep both',()=>resolve('coexist')));
 if(result.conflicts.length===1)row.append(action('Replace from effective date',()=>resolve('replace'),'primary'));
 row.append(action('Cancel save',()=>$('editor').close(),'link'));
 panel.append(row);panel.scrollIntoView({block:'nearest'});
}
$('historyBox').ontoggle=async()=>{
 if(!$('historyBox').open||!current?.id)return;
 const id=current.id,rows=await api('history',{id});
 if(current.id!==id)return;
 const out=$('revisions');out.replaceChildren();
 if(!rows.length)out.append(elem('p','No earlier revisions.','muted'));
 for(const {item,changed} of rows){
  const el=card(item);
  el.append(elem('small','Version '+item.rev+' · Modified '+new Date(changed).toLocaleString()));
  el.append(action('Load for review',()=>{
   if(!confirm('Load earlier version? Unsaved changes will be replaced.'))return;
   edit({...item,id:current.id,rev:current.rev,privacy:Math.max(current.privacy??2,item.privacy??2),voided:0});
  },'link'));out.append(el);
 }
};
const scopeLabels={doc:'Documents only',memory:'Active memories only',both:'Documents and memories'};
function clearConfig(){
 configSet=null;$('configArea').hidden=true;$('configText').value='';
}
function resetManagement(){
 $('canOffer').checked=false;$('canWriteMemory').checked=false;$('canOffer').onchange();grantSeq++;clearConfig();$('manageArea').hidden=true;$('grants').replaceChildren();
}
async function loadGrants(){
 const seq=++grantSeq;
 const grants=await api('grants');if(seq!==grantSeq)return;
 const list=$('grants');list.replaceChildren();
 if(!grants.length)list.append(elem('p','No client access yet.','muted'));
 for(const g of grants){
  const row=elem('div','','choice'),desc=elem('div',g.label+' · pir_'+g.id.slice(0,8));
  desc.append(elem('small',[g.project,scopeLabels[g.scope]+(g.propose?' · Proposals enabled':'')+(g.writable?' · Permanent memory changes across projects':''),g.expires<state.day?'Expired':'Until '+g.expires].join(' · ')));
  row.append(desc);
  if(g.writable||(g.scope!=='doc'&&g.expires>=state.day)){
   row.append(action(g.writable?'Disable permanent changes':'Enable permanent changes',async()=>{
    if(!g.writable&&!confirm('Allow '+g.label+' to list, create, edit and delete L0–L2 memories across all projects?'))return;
    await api('grant-memory-write',{id:g.id,enabled:!g.writable,confirm:true});await loadGrants();
   }));
  }
  row.append(action('Revoke',async()=>{
   if(!confirm('Revoke and delete pending proposals? Previously shared content cannot be recalled.'))return;
   await api('revoke',{id:g.id,confirm:true});clearConfig();await loadGrants();
  },'danger'));list.append(row);
 }
}
$('manage').onclick=async()=>{
 if(!$('manageArea').hidden){resetManagement();return}
 $('manageArea').hidden=false;
 options($('grantProject'),[...new Set(state.items.map(x=>x.project))],'Select project','');
 $('grantDate').min=state.day;
 $('grantDate').value=new Date(Date.parse(state.day+'T00:00:00Z')+30*86400000).toISOString().slice(0,10);
 await loadGrants();
};
$('clientType').onchange=()=>{$('configText').value=configSet?.[$('clientType').value]||''};
$('canOffer').onchange=$('canWriteMemory').onchange=()=>{
 $('grantBtn').textContent=$('canWriteMemory').checked?'Grant permanent memory access':$('canOffer').checked?'Grant access with proposals':'Grant read access';
};
$('grantKind').onchange=()=>{
 if($('grantKind').value==='doc')$('canOffer').checked=$('canWriteMemory').checked=false;
 $('canOffer').onchange();
};
$('grantBtn').onclick=async()=>{
 const propose=$('canOffer').checked,write=$('canWriteMemory').checked;
 if((propose||write)&&$('grantKind').value==='doc'){notify('Select a scope including memories.');return}
 const project=$('grantProject').value,scope=$('grantKind').value,expires=$('grantDate').value,label=$('clientLabel').value.trim();
 if(!label||!project||!expires){notify('Enter label, project and expiry.');return}
 if(!confirm('Grant '+label+' access through '+expires+'? Read scope: '+project+' · '+scopeLabels[scope]+
  (propose?'\nPropose memories for any project.':'')+
  (write?'\nList, create, edit and delete L0–L2 permanent memories across all projects. Changes are logged and can be undone in PIR.':'')+
  '\nThe client may forward visible content externally.'))return;
 const seq=grantSeq;$('grantBtn').disabled=true;
 try{
  const r=await api('issue',{label,project,scope,expires,propose,write,confirm:true});
  if(seq!==grantSeq){notify('Access granted. If configuration was lost, revoke and recreate.');return}
  configSet=r.config;$('configArea').hidden=false;$('clientType').onchange();await loadGrants();
 }finally{$('grantBtn').disabled=false}
};
$('hideConfig').onclick=clearConfig;
$('copyConfig').onclick=async()=>{
 try{await navigator.clipboard.writeText($('configText').value);notify('Copied, Protect the access token.')}
 catch{$('configText').select();notify('Press Ctrl+C to copy selection.')}
};

const yuan=n=>'¥'+(n/1e6).toFixed(6).replace(/0{1,4}$/,'');
function usageLine(x){
 const pieces=['Input '+(x.input??'—'),'Output '+(x.output??'—')+(x.cap?' / Limit '+x.cap:'')];
 if(x.cap)pieces.push('Reasoning '+(x.reasoning??(x.effort==='none'?'Off':'Unknown')));
 if(x.ended)pieces.push('Finish reason '+x.ended);
 return pieces.join(' · ');
}
const official='https://api.deepseek.com';
function normalizedBase(){
 return $('cloudBase').value.trim().replace(/\/+$/,'').replace(/\/chat\/completions$/,'');
}
function updateSite(){
 const base=normalizedBase(),custom=base!==official;
 $('relayOptions').hidden=!custom;
 $('httpNotice').hidden=!base.startsWith('http://');
 $('cloudTarget').textContent=base?'Endpoint · '+base+'/chat/completions':'Enter HTTPS or LAN HTTP Base URL';
 $('cloudKey').placeholder=base===state.cloud.base?'Leave blank to keep':'Address changed, Enter the key for this site';
}
$('cloudBase').oninput=()=>{$('cloudKey').value='';$('allowLanHttp').checked=false;updateSite()};
$('cloudOfficial').onclick=()=>{$('cloudBase').value=official;$('cloudBase').oninput()};
function drawCloud(c){
 state.cloud=c;$('cloudKey').value='';
 $('cloudBase').value=c.base;$('relayFlash').value=c.models.flash;$('relayPro').value=c.models.deep;
 $('allowLanHttp').checked=c.approved_http===c.base&&c.base.startsWith('http://');
 $('relayCompat').checked=c.compat;updateSite();
 const caption=!c.enabled?'Disabled':!c.ready?'Key required':c.auto?'Auto suggest · Review each send':'Manual · Review each send';
 $('cloudBadge').textContent=caption;
 $('cloudState').textContent=(c.base!==official?'Gateway · '+c.base+' · ':'')+caption+(c.ready?' · Key saved, Verified on use':'');
 $('cloudBudget').textContent='Today '+yuan(c.spent.day)+' / '+yuan(c.daily)+'　　This month '+yuan(c.spent.month)+' / '+yuan(c.monthly)+'　· Includes outstanding reservations';
 for(const k of ['daily','monthly'])$(k).value=String(c[k]/1e6);
 for(const k of ['Enabled','Auto','Fallback'])$('cloud'+k).checked=c[k.toLowerCase()];
 $('cloudStorage').value=c.storage;$('winCred').disabled=!c.windows;$('cloudLimit').value=String(c.limit);
 const recent=$('recentCloud');recent.replaceChildren();
 if(!c.recent.length)recent.append(elem('p','No requests yet.'));
 for(const x of c.recent)recent.append(elem('p',[x.stamp.replace('T',' '),x.model,x.status,yuan(x.amount),usageLine(x),(x.elapsed??'—')+' ms'].join(' · ')));
}
$('refreshCloud').onclick=async()=>drawCloud(await api('cloud-status'));
async function setCloud(forget){
 if(forget&&!confirm('Disable cloud and remove local key? Provider key remains valid.'))return;
 const base=normalizedBase(),changed=base!==state.cloud.base;
 const acceptHttp=base.startsWith('http://')&&$('allowLanHttp').checked;
 if(!forget&&$('cloudEnabled').checked&&base.startsWith('http://')&&!acceptHttp){
  notify('Verify destination and enable LAN HTTP Unencrypted.');$('allowLanHttp').focus();return;
 }
 if(!forget&&changed&&!confirm('Switch to '+base+'/chat/completions . Requests will go to this site, Saving replaces old credentials. Confirm a dedicated key for this site?'))return;
 const args=forget?{forget}:{base,acceptHttp,acceptTarget:changed,compat:$('relayCompat').checked,
  models:{flash:$('relayFlash').value.trim(),deep:$('relayPro').value.trim()},enabled:$('cloudEnabled').checked,auto:$('cloudAuto').checked,fallback:$('cloudFallback').checked,
  storage:$('cloudStorage').value,key:$('cloudKey').value.trim(),daily:$('daily').value,monthly:$('monthly').value,limit:Number($('cloudLimit').value)};
 $('cloudKey').value='';
 $('saveCloud').disabled=$('forgetCloud').disabled=true;
 try{
  drawCloud(await api('cloud-configure',{...args,confirm:true}));clearResults();
  notify(forget?'Disabled and removed key':'Saved, No cloud request sent.');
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
const effortNames={none:'Off',minimal:'Minimal',low:'Low',medium:'Medium',high:'High',xhigh:'Extra high'};
function effortName(e){return e?effortNames[e]+' · '+e:'Model default'}
function effortOptions(available,auto='PIR Auto'){
 return [[auto,'auto'],['Model default','default'],...Object.keys(effortNames).filter(k=>available.includes(k)).map(k=>[effortName(k),k])];
}
function updateEffort(){
 const model=$('webModel').value,select=$('webEffort'),last=select.value||'auto';
 const available=webCatalog.filter(x=>!model||x.name===model).flatMap(x=>x.efforts||[]);
 const options=effortOptions(available),reset=!options.some(o=>o[1]===last);
 select.replaceChildren(...options.map(([label,value])=>new Option(label,value)));
 select.value=reset?'auto':last;
 select.title=model?'Only supported levels shown':'When specifying effort, PIR only compatible models are selected';
 if(webCatalog.length)$('webStatus').textContent=reset?'Previous effort unavailable, Switched to PIR Auto':!available.length?'No effort levels reported. Using the model default':model?'Model pinned, let PIR select effort per task':webCatalog.length+' candidates · Adjust before confirming';
}
$('webDetect').onclick=async()=>{
 if($('webDetect').disabled||$('send').disabled)return;
 clearResults();
 const previous=$('webModel').value;
 $('webDetect').disabled=$('send').disabled=true;$('webStatus').textContent='Loading CLI Model…';
 try{
  const {models,info={},tiers=[]}=await api('cx-models');
  $('webModel').replaceChildren(new Option('PIR Auto tier',''));
  for(const m of models)$('webModel').add(new Option(m.name+(m.default?' · Catalog default':''),m.name));
  $('webModel').value=models.some(m=>m.name===previous)?previous:'';
  webCatalog=models;updateEffort();
  $('pickerDetails').hidden=false;
  $('pickerSummary').textContent=(info.source||'Codex CLI')+' · '+models.length+' candidates · '+(tiers[2]||'Show tiers');
  $('pickerMap').replaceChildren(...tiers.map(t=>elem('div',t)));
  $('pickerInfo').textContent=['Tier preview · Manual selection, Effort can affect selection. Terminal settings are independent.',
    info.version?'Codex CLI '+info.version:'',info.executable,info.rpcCount!=null?'model/list returned '+info.rpcCount+' candidates.':'',info.note].filter(Boolean).join(' ');
  if(previous&&!$('webModel').value)$('webStatus').textContent='Selected model no longer listed, Automatic selection enabled, Check selection.';
 }catch(e){$('pickerDetails').hidden=true;$('webStatus').textContent=e.message+' Refresh again, Catalog may be stale.'}
 finally{$('webDetect').disabled=$('send').disabled=false}
};
$('engine').onchange=()=>{clearResults();displayStrategy();if(!$('webCodex').hidden)return $('webDetect').onclick()};
$('mode').onchange=()=>{clearResults();displayStrategy()};
$('webModel').onchange=()=>{clearResults();updateEffort()};
$('webEffort').onchange=clearResults;
$('questionLevel').onchange=()=>{showQuestionDefault();clearResults()};
displayStrategy();
$('q').oninput=()=>{if($('results').dataset.review==='yes')clearResults()};
let archiveSeq=0,searchDelay;
function applyAnswerPrefs(prefs){
 state.answers=prefs;$('saveAnswers').checked=prefs.save;
}
async function saveOption(control,name){
 const value=control.checked;
 control.disabled=true;
 try{
  const prefs=await api('answers-options',{confirm:true,name,value});
  applyAnswerPrefs(prefs);
  if(name==='save')notify(value?'Save future answers locally.':'Saving paused, Existing history retained.');
 }catch(e){control.checked=!value;notify(e.message)}
 finally{control.disabled=false}
}
$('saveAnswers').onchange=()=>saveOption($('saveAnswers'),'save');
function dismissAnswers(){
 clearTimeout(searchDelay);archiveSeq++;
 $('archiveRows').replaceChildren();$('archiveDetail').replaceChildren();$('archiveSearch').value='';
}
$('answerModal').onclose=dismissAnswers;
$('closeAnswers').onclick=()=>$('answerModal').close();
function logMeta(x){
 const origin={local:'Local',codex:'Codex',flash:'Flash',deep:'Pro'}[x.engine];
 return [new Date(x.stamp).toLocaleString(),x.project||'All projects',labels[x.route],origin+' · '+x.model,'L'+x.level,x.status].join('  ·  ');
}
async function loadAnswers(){
 clearTimeout(searchDelay);
 const seq=++archiveSeq,host=$('archiveRows');
 $('archiveDetail').hidden=true;$('archiveDetail').replaceChildren();
 $('archiveList').hidden=false;$('archiveMessage').textContent='';
 const query=$('archiveSearch').value.trim(),project=$('archiveScope').checked?$('scope').value:'';
 try{
  const data=await api('answers-list',{query,project});
  if(seq!==archiveSeq)return;
  applyAnswerPrefs(data.options);
  $('archiveCount').textContent=data.rows.length+' records';
  host.replaceChildren();
  if(!data.rows.length)host.append(elem('p',query||project?'No matches.':'No answers yet. Enable Save answers to see new answers here.','empty'));
  for(const x of data.rows){
   const row=elem('div','','archiveRow'),link=action('',()=>viewAnswer(x.id),'entry');
   link.append(elem('strong',x.question),elem('small',logMeta(x)));
   row.append(link,action('Delete',()=>deleteAnswer(x.id),'link danger'));host.append(row);
  }
 }catch(e){if(seq===archiveSeq)$('archiveMessage').textContent=e.message}
}
$('showAnswers').onclick=()=>{
 if(!state)return;
 const scope=$('scope').value;
 $('archiveScope').checked=!!scope;$('archiveScopeLabel').hidden=!scope;
 $('archiveProject').textContent='Only show answers for ‘'+scope+'’';
 $('answerModal').showModal();$('archiveSearch').focus();return loadAnswers();
};
$('archiveScope').onchange=loadAnswers;
$('archiveSearch').oninput=()=>{archiveSeq++;clearTimeout(searchDelay);searchDelay=setTimeout(loadAnswers,180)};
async function deleteAnswer(id){
 if(!confirm(id?'Delete this answer locally?':'Clear answer history for all projects? Cannot be undone, Knowledge and usage are unaffected.'))return;
 try{
  const data=await api(id?'answers-delete':'answers-clear',{id,confirm:true});
  if(!id){applyAnswerPrefs(data);$('archiveSearch').value=''}
  await loadAnswers();
 }catch(e){$('archiveMessage').textContent=e.message}
}
$('clearAnswers').onclick=()=>deleteAnswer();
async function viewAnswer(id){
 const seq=++archiveSeq,detail=$('archiveDetail');
 try{
  const x=await api('answers-get',{id});
  if(seq!==archiveSeq)return;
  const tools=elem('div','','row');
  tools.append(action('← Back',loadAnswers,'link'),action('Reuse prompt',()=>{
   if($('send').disabled){$('archiveMessage').textContent='Wait for current request.';return}
   if($('q').value.trim()&&$('q').value.trim()!==x.question&&!confirm('Replace current input with saved question? Will not run automatically.'))return;
   $('answerModal').close();clearResults();
   $('q').value=x.question;$('questionLevel').value=String(x.level);showQuestionDefault();
   $('mode').value=x.route;displayStrategy();$('q').focus();notify('Question and privacy restored. Check scope and engine before running.');
  },'push'),action('Delete',()=>deleteAnswer(x.id),'link danger'));
  $('archiveList').hidden=true;detail.hidden=false;$('archiveMessage').textContent='';
  detail.replaceChildren(tools,elem('p',logMeta(x),'muted'),elem('h3',x.question,'archiveQuestion'),answerView(x.answer));
  if(x.refs.length){
   const sources=elem('div','','row');sources.append(elem('span','Sources used','muted'));
   x.refs.forEach((ref,i)=>sources.append(action('['+(i+1)+'] '+ref.title,async()=>{
    try{
     const item=await api('item',{id:ref.id});
     if(item.rev!==ref.rev)throw Error('Source modified, Search again.');
     $('answerModal').close();await openItem(ref.id,ref.pos,ref.rev);
    }catch(e){if($('answerModal').open)$('archiveMessage').textContent=e.message;else notify(e.message)}
   },'link')));
   detail.append(sources);
  }
  $('answerModal').scrollTop=0;
 }catch(e){if(seq===archiveSeq)$('archiveMessage').textContent=e.message}
}

function cloudReview(x,id,r){
 const v=x.review,box=elem('div','','cloudReview'),final=elem('div'),fields=[];
 r.dataset.review='yes';r.append(box);
 const configure=()=>{go('setup');$('cloudOptions').open=true;$('cloudPanel').scrollIntoView()};
 box.append(elem('h2','Review and send · '+v.model),elem('p','Local preview only. Check redactions, Remove identifying details manually. Unchecked excerpts stay local.','muted'));
 box.append(elem('p','Destination · '+v.target+(v.codex?' · New read-only request, Use ChatGPT account allowance, Independent of project conversations.':''),'muted'));
 if(!v.codex&&(!v.enabled||!state.cloud.ready))box.append(action('Configuration DeepSeek',configure,'link'));
 let change=0,busy=false;
 function invalidate(){change++;previewOpen=false;final.replaceChildren();privateOK.checked=false;refreshRefs()}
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
  perTurn=parameter('Reasoning for this request',effortOptions(plan.supported,'PIR Auto · '+effortName(plan.suggested)),plan.choice);
  perTurn.setAttribute('aria-label','Reasoning for this request');
  const detail=elem('p','','muted');
  function explain(){
   const e=perTurn.value==='auto'?plan.suggested:perTurn.value==='default'?'':perTurn.value;
   detail.textContent='This request · '+v.model+' · '+effortName(e)+(perTurn.value==='auto'?'. Suggested from original question, Run again after editing.':'. This request only, Keep model.');
  }
  perTurn.onchange=()=>{invalidate();explain()};explain();box.append(controls,detail);
 }
 const cap=v.codex?null:parameter('Output limit',[512,1024,2048,4096,8192,16384,32768].map(n=>[String(n),n]),v.limit);
 const thinking=v.engine==='deep'&&!v.compat?parameter('Pro Reasoning',[['Enable · High','high'],['Off','none']],'high'):null;
 if(!v.codex)box.append(controls,elem('p',thinking?'Reasoning and answer share this budget. For proofs try 16384, Long tasks 32768. One request only, Reservation will be recalculated.':'One request only. For longer answers try 4096 or 8192, Reservation will be recalculated.','muted'));
 const question=area('Question · L'+v.level,v.question,3000);
 if(v.excluded)box.append(elem('p','Excluded '+v.excluded+' local-only, expired or sensitive excerpts.','muted'));
 const withRefs=v.refs.length>0,plain=v.target.startsWith('http://');
 const toolbar=elem('div','','row sourceBar'),count=elem('strong','','muted');
 const defaults=elem('input'),privateOK=elem('input'),permission=elem('label','','privateOK');
 defaults.type=privateOK.type='checkbox';privateOK.checked=false;
 defaults.checked=state.answers.selectAll;
 const pref=elem('label','','push');
 pref.append(defaults,document.createTextNode(' Select all by default'));
 const all=action('Select all',()=>selectRefs(true),'link'),none=action('Deselect all',()=>selectRefs(false),'link');
 toolbar.append(count,all,none,pref);
 if(withRefs)box.append(toolbar);
 const refs=v.refs.map(h=>{
  const check=elem('input');check.type='checkbox';check.checked=defaults.checked;fields.push(check);
  return {check,input:area(' L'+h.level+' · '+h.title+'(Titles for local review only)',h.snippet,640,check)};
 });
 function selectRefs(value){
  refs.forEach(r=>r.check.checked=value);invalidate();
 }
 defaults.onchange=()=>{
  if(defaults.checked)selectRefs(true);
  return saveOption(defaults,'selectAll');
 };
 const row=elem('div','','row'),local=action('Run original locally',()=>run(/^\/(?:auto|deep|cloud|codex)\s+\/(?:ask|chat)\s/i.test($('q').value.trim())?'auto':x.route,'local'));
 const quick=action('Send selection',()=>prepare(true),'primary');
 const preview=action('Review request',()=>prepare(false),withRefs?'':'primary');
 let checking=false,previewOpen=false;
 function refreshRefs(){
  const n=refs.filter(r=>r.check.checked).length;
  const personal=v.level===2||refs.some((r,i)=>r.check.checked&&v.refs[i].level===2);
  count.textContent='Selected '+n+' / '+refs.length+' excerpts';
  all.disabled=n===refs.length;none.disabled=!n;
  permission.hidden=!personal||previewOpen;
  quick.hidden=previewOpen;
  quick.disabled=checking||busy||!n||(personal&&!privateOK.checked);
  quick.textContent=(plain?'HTTP Plain text':'Send selection')+'('+n+')';
  preview.disabled=checking||busy;
 }
 privateOK.onchange=refreshRefs;
 if(withRefs){
  permission.append(privateOK,document.createTextNode(' Allow direct sharing of L2 private content with '+v.target));
  box.append(elem('p',(plain?'HTTP sends the key and content without encryption. ':'')+'Send directly to '+v.target+' · '+v.model+(v.codex?' · Uses subscription.':' · Charges may apply.')+' Full preview available.',plain?'warn':'muted'),permission);
  row.append(quick);refreshRefs();
 }
 async function prepare(fast){
  if(busy||checking||id!==serial||(fast&&quick.disabled))return;
  previewOpen=false;
  const approved=fast&&privateOK.checked;
  final.replaceChildren();const version=++change;
  const selected=refs.flatMap((ref,index)=>ref.check.checked?[{index,text:ref.input.value}]:[]);
  checking=true;refreshRefs();
  try{
   const quote=await api('cloud-quote',{draft:v.draft,question:question.value,selected,codexEffort:perTurn?.value,live:true,limit:cap?Number(cap.value):undefined,effort:thinking?.value||'none'});
   if(id!==serial||version!==change)return;
   if(fast&&(quote.target!==v.target||quote.body.model!==v.model||!!quote.plain_http!==plain||
       (quote.level===2&&!approved)||quote.level>2)){
    throw Error('Destination, Model or privacy changed, Review again.');
   }
   final.append(elem('h2','Send to '+quote.target+' · L'+quote.level+(v.codex?' · Reasoning effort '+effortName(quote.body.effort):'')),elem('pre',JSON.stringify(quote.body,null,2)),
    elem('p',v.codex?'Codex CLI Runs in a temporary folder, CLI System context may be included. Uses your Codex allowance, Outside DeepSeek budget.':(quote.custom?'Estimated gateway pricing, Actual charges may differ.':'')+'Reserved '+yuan(quote.amount)+' · Available '+yuan(quote.remaining)+' · 10 minutes remaining, Provider billing applies.'));
   if(quote.plain_http)final.append(elem('p','HTTP Unencrypted · Network peers could read or alter the key, prompt and answer. Verify the destination.','warn'));
   if(!quote.ready){final.append(action('Configure key and enable cloud first',configure,'link'));return}
   if(!quote.allowed){final.append(elem('p','Daily or monthly budget insufficient, Blocked.','warn'));return}
   async function submit(privateApproved){
    if(busy||id!==serial||version!==change||(quote.level===2&&!privateApproved))return;
    busy=true;local.disabled=preview.disabled=true;fields.forEach(f=>f.disabled=true);
    const summary=elem('details'),brief=elem('summary',(fast?'Direct request · ':'Reviewed request · ')+v.model+(v.codex?' · Reasoning effort '+effortName(quote.body.effort):' · Limit '+quote.body.max_tokens));
    summary.append(brief,elem('pre',JSON.stringify(quote.body,null,2)));
    box.replaceChildren(summary,final);
    const live=progressView(final,v.model);if(v.codex)live.update({stage:'codex'});
    const locked=['send','engine','mode','scope','webModel','webEffort','webDetect','knowledge','questionLevel','setQuestionDefault','resetQuestion','q','saveCloud','forgetCloud'];
    locked.forEach(k=>$(k).disabled=true);
    r.dataset.review='sent';final.scrollIntoView({block:'nearest'});
    try{
     const y=await api('cloud-live',{ticket:quote.ticket,confirm:true,acceptHttp:quote.plain_http===true,private:privateApproved},live.update);
     if(id!==serial)return;
     final.replaceChildren(elem('h2',y.cloud_model+' · Cloud · '+y.status+(y.fallback?' → '+y.model+' Local fallback':'')));
     if(y.warning)final.append(elem('p',y.warning,'warn'));
     if(y.answer)final.append(answerView(y.answer));
     if(y.logNote)final.append(elem('p',y.logNote,'muted'));
     if(y.codex)final.append(elem('p','Codex CLI · Requested effort '+effortName(y.effort)+' · '+(y.ms/1000).toFixed(1)+' s · Check account usage','muted'));
     else final.append(elem('p',(quote.custom?'Gateway estimate ':'Cloud cost ')+yuan(y.amount)+' · '+usageLine(y)+' · Cloud '+(y.ms/1000).toFixed(1)+' s'+(y.local_ms!=null?' · Local '+(y.local_ms/1000).toFixed(1)+' s':''),'muted'));
     selected.forEach(({index},i)=>{
      const h=v.refs[index];final.append(action('['+(i+1)+'] '+h.title,()=>openItem(h.id,h.pos,h.rev),'link'));
     });
    }catch(e){if(id===serial)live.failed(e.message+(v.codex?' Check usage first, Do not resubmit.':' Check usage log, Do not resubmit.'))}
    finally{
     live.stop();locked.forEach(k=>$(k).disabled=false);
     if(!v.codex)try{drawCloud(await api('cloud-status'))}catch{}
    }
   }
   if(fast){await submit(approved);return}
   previewOpen=true;
   const consent=elem('input');consent.type='checkbox';consent.checked=false;
   const send=action(v.codex?'Confirm send to Codex · Uses subscription':quote.plain_http?'Confirm via HTTP Plain text · Charges may apply':quote.custom?'Confirm gateway submission · Charges may apply':'Confirm send to DeepSeek · Charges may apply',()=>submit(consent.checked),'primary');
   if(quote.level===2){
    const line=elem('label');line.append(consent,document.createTextNode(' Allow this private content to be sent to '+quote.target));
    final.append(line);send.disabled=true;consent.onchange=()=>{send.disabled=!consent.checked};
   }
   if(withRefs)final.append(action('Back to selection',invalidate,'link'));
   final.append(send);
  }catch(e){if(version===change)final.replaceChildren(elem('p',e.message,'warn'))}
  finally{checking=false;refreshRefs()}
 }
 row.append(preview,local);box.append(row,final);
}

$('demoMath').onclick=()=>{
 if($('send').disabled)return;
 clearResults();
 const host=$('results');host.hidden=false;
 host.replaceChildren(elem('span','Local demo · No inference','tag'),answerView("## Merge sort complexity\n\n**Result**　For array merge sort, any length $n \\ge 2$ requires $\\Theta(n\\log n)$ time. Assume constant-time comparison and copying, Merging writes all elements. \n\n### 1. Recurrence\n\n\\[\nT(n) = T\\!\\left(\\left\\lfloor \\frac n2 \\right\\rfloor\\right)\n+ T\\!\\left(\\left\\lceil \\frac n2 \\right\\rceil\\right)\n+ \\Theta(n),\\qquad T(1)=\\Theta(1).\n\\]\n\n During merging, each comparison emits at least one element. so comparison count is at most \\(n-1\\), and writes \\(n\\) elements. **An element may be compared repeatedly**, The total work is linear. \n\n### 2. Recursion tree proof\n\n Shallowest leaf at $\\lfloor\\log_2 n\\rfloor$ level, Deepest leaf at $\\lceil\\log_2 n\\rceil$ level. Root at 0 level. \n\n| Bound | Levels and work |\n| --- | --- |\n| Lower bound | First $\\lfloor\\log_2 n\\rfloor$ levels each merge all $n$ elements |\n| Upper bound | At most $\\lceil\\log_2 n\\rceil$ merge levels, Each processes at most $n$ elements |\n\n plus $n$ constant-time leaves, Hence\n\n$$\\boxed{T(n)=\\Theta(n\\log n)}$$\n\n### 3. Indexing\n\n~~~cpp\n// For half-open interval [left, right) split\nint mid = left + (right - left) / 2;\n~~~\n"));
};

function clearCx(){
 cxSeq++;$('cxResult').hidden=true;$('cxResult').replaceChildren();
}
for(const k of ['cxTask','cxProject','cxBudget'])$(k).oninput=clearCx;
document.querySelectorAll('[data-cx]').forEach(b=>b.onclick=()=>{clearCx();$('cxTask').value=b.dataset.cx;$('cxTask').focus()});
$('cxPlan').onclick=async()=>{
 clearCx();
 const seq=cxSeq,query=$('cxTask').value.trim(),project=$('cxProject').value;
 if(!query)return notify('Enter a task first.');
 let data;
 const btn=$('cxPlan');btn.disabled=true;btn.textContent='Classifying locally…';
 try{data=await api('cx-preview',{query,project,budget:Number($('cxBudget').value)})}
 finally{btn.disabled=false;btn.textContent='Local preview →'}
 if(seq!==cxSeq)return;
 const out=$('cxResult'),top=elem('div','','row');
 top.append(elem('span',data.label,'tag'),elem('strong',data.reason),
     elem('small',data.hits.length+' excerpts · '+data.chars+' chars · Not sent to cloud','push muted'));
 out.append(top);out.hidden=false;
 for(const hit of data.hits){
  const card=elem('div','','cxHit');
  card.append(elem('small',(hit.kind==='doc'?'Document':'Memory')+' · '+hit.title+' · Offset '+hit.offset,'muted'),elem('p',hit.text));
  out.append(card);
 }
 if(!data.hits.length)out.append(elem('p',project?'No relevant excerpts.':'Select a project to preview excerpts.','muted'));
 if(data.tier!=='local'){
  const copy=action('Copy task',async()=>{
   try{await navigator.clipboard.writeText(query);notify('Task copied, No sources attached. Paste in Codex.cmd terminal.')}
   catch{notify('Copy task manually.')}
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
 if(!rows.length)box.append(elem('div','No pending candidates','empty'));
 for(const x of rows){
  const item=elem('div','','cxHit'),buttons=elem('div','','row');
  const source='pir_'+x.grant_id.slice(0,8);
  item.append(elem('small',x.project+' · '+source+' · '+x.created,'muted'),elem('h3',x.title),elem('p',x.body));
  buttons.append(action('Review',()=>edit({...x,id:undefined,kind:'memory',
   category:x.category??(/^(进度|Progress) · /.test(x.title)?'项目':/^(偏好|Preference) · /.test(x.title)?'偏好':/^(约定|Agreement) · /.test(x.title)?'决定':'事实'),
   source:x.source??'Codex · '+source,proposal:x.id,privacy:x.privacy??2}),'primary'),
   action('Discard',async()=>{if(confirm('Discard candidate?')){await api('cx-discard',{id:x.id,confirm:true});await loadCx()}},'danger'));
  item.append(buttons);box.append(item);
 }
}
let memoryLogCursor=null,memoryLogSeq=0;
async function loadMemoryLog(append=false){
 const seq=++memoryLogSeq,host=$('memoryLog'),more=$('memoryLogMore');
 more.disabled=true;
 try{
  const page=await api('cx-memory-log',append?{before:memoryLogCursor}:{});
  if(seq!==memoryLogSeq||tab!=='cx')return;
  if(!append)host.replaceChildren();
  if(!page.operations.length&&!append)host.append(elem('div','No permanent memory changes','empty'));
  for(const x of page.operations){
   const row=elem('div','','cxHit');
   row.append(elem('h3',({create:'Created',update:'Updated',delete:'Deleted'})[x.action]+' · '+x.title));
   row.append(elem('p',[x.project,x.label,'#'+x.id,new Date(x.stamp).toLocaleString()].join(' · '),'muted'));
   if(x.undone)row.append(elem('small','Undone '+new Date(x.undone).toLocaleString()));
   else row.append(action('Undo',async()=>{
    if(!confirm('Undo operation #'+x.id+' on ‘'+x.title+'’?'))return;
    try{
     await api('cx-undo-memory',{id:x.id,confirm:true});await refresh();notify('Operation undone');
    }catch(error){notify(error.message)}
   }));
   host.append(row);
  }
  memoryLogCursor=page.next;more.hidden=!page.next;
 }finally{more.disabled=false}
}
$('memoryLogLoad').onclick=()=>loadMemoryLog();
$('memoryLogMore').onclick=()=>loadMemoryLog(true);
let agentSeq=0;
$('agentLoad').onclick=()=>{loadCx();loadAgent()};
async function loadAgent(change){
 const seq=++agentSeq,host=$('agentRows'),status=$('agentCount');
 const rows=change?await api('agent-control',change):await api('agent-state');
 if(seq!==agentSeq||tab!=='cx')return;
 host.replaceChildren();
 status.textContent=rows.length?rows.filter(x=>x.enabled&&x.valid).length+' / '+rows.length+' folders enabled':'Not bound';
 for(const x of rows){
  const card=elem('div','','cxHit'),line=elem('div','','row');
  const button=(name,op)=>action(name,async()=>{
   if(op==='remove'&&!confirm('Remove binding and activity? Keep pending candidates and original MCP grants.'))return;
   if(op==='resume'&&!confirm('Resume sharing with Codex Auto-attach related excerpts?'))return;
   await loadAgent({op,path:x.path,confirm:true});
  },op==='remove'?'link danger':'link');
  line.append(elem('strong',x.project),elem('span',!x.valid?'Access expired':!x.enabled?'Paused':x.capture?'Recall and proposals':'Recall only','tag'),
    elem('small','≤ L'+x.level+' · '+x.budget+' chars · Access until '+x.expires,'muted push'),
    button(x.enabled?'Pause':'Restore',x.enabled?'pause':'resume'),button('Unbind','remove'));
  card.append(line,elem('p',x.path,'agentPath'));
  if(x.valid){
   const limits=elem('div','','row agentLimit'),level=elem('select');
   level.setAttribute('aria-label','Auto-attach limit · '+x.project);
   for(let i=0;i<=2;i++)level.add(new Option('Maximum '+levelText[i],String(i)));
   level.value=String(x.level);
   const update=action('Save limit',async()=>{
    const next=Number(level.value),more=next>x.level;
    if(next===x.level)return;
    if(more&&!confirm('Change the limit for ‘'+x.project+'’ from L'+x.level+' to L'+next+'? \n'+x.path+'\n Matched excerpts may reach Codex Cloud, without per-turn confirmation. This folder only.'))return;
    update.disabled=level.disabled=true;
    try{
     await loadAgent({op:'level',path:x.path,gid:x.gid,previous:x.level,level:next,confirm:true,allowMore:more});
     notify('Limit updated.');
    }finally{level.disabled=false;update.disabled=Number(level.value)===x.level}
   });
   update.disabled=true;level.onchange=()=>{update.disabled=Number(level.value)===x.level};
   limits.append(elem('span','Auto-attach limit','muted'),level,update);
   card.append(limits);
  }
  if(x.enabled&&x.valid){
   const input=elem('input'),output=elem('div','','agentPreview');
   input.placeholder='Simulate task, e.g. Continue previous work';input.maxLength=6000;
   input.setAttribute('aria-label','Sample task · '+x.project);
   const row=elem('div','','row agentTry');
   let nonce=0;
   input.oninput=()=>{nonce++;output.replaceChildren()};
   row.append(input,action('Simulate recall',async()=>{
    const query=input.value.trim(),n=++nonce;
    if(!query)return notify('Enter a task to simulate.');
    const v=await api('agent-preview',{path:x.path,query});
    if(n!==nonce)return;
    output.replaceChildren(elem('small','Local preview · '+v.chars+' chars · Not sent, Not queued','muted'),elem('p',v.text));
    if(v.draft)output.append(elem('strong','Proposed candidate'),elem('p',v.draft.body));
   }));
   card.append(row,output);
  }
  const logs=elem('details');
  logs.append(elem('summary',x.logs.length?'Recent activity · '+x.logs[0].stamp:'No activity · Check /hooks and working directory'));
  for(const l of x.logs)logs.append(elem('p',l.stamp+'　'+(l.event==='Stop'?'End':'Submit · '+l.hits+' records · '+l.chars+' chars')+'　'+l.status,'muted'));
  card.append(logs);host.append(card);
 }
}
render();fromAddress();

function defaultProject(){return state.items.some(x=>x.project==='个人')?'个人':'Personal'}
function categoryName(v){return ({偏好:'Preference',事实:'Fact',项目:'Project',决定:'Decision',其他:'Other',文档:'Document'})[v]||v}

function topicName(v){
 const names={回答语言:'Reply language',回答格式:'Response format',编程语言:'Programming language',编辑器:'Editor',居住地:'Residence',称呼:'Preferred name',预算:'Budget',操作系统:'Operating system',饮食:'Diet',升学目标:'Study goals',回复字体:'Font',时区:'Time zone',喜好:'Preference'};
 return Object.prototype.hasOwnProperty.call(names,v)?names[v]:v?.replace(/^喜好 · /,'Preference · ');
}
