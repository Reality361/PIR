'use strict';
// Map a Markdown token tree to a restricted DOM. No HTML input, remote resources or active links.
window.PIRRender=(()=>{
 const md=markdownit({html:false,linkify:false,typographer:false,maxNesting:40});
 const tags=new Set('p blockquote ul ol li table thead tbody tr th td h1 h2 h3 h4 h5 h6 em strong s'.split(' '));
 function mathRule(state,silent){
  const text=state.src,i=state.pos;
  const open=text.startsWith('$$',i)?'$$':text[i]==='$'?'$':text.startsWith('\\(',i)?'\\(':text.startsWith('\\[',i)?'\\[':'';
  if(!open)return false;
  const close=open==='\\('? '\\)':open==='\\['?'\\]':open;
  const start=i+open.length;
  if(open==='$'&&/\s/.test(text[start]||''))return false;
  let end=start;
  while(end<state.posMax&&end-start<6000){
   if(open==='$'&&text[end]==='\n')return false;
   if(text.startsWith(close,end))break;
   if(text[end]==='\\')end++;
   end++;
  }
  if(end<=start||end+close.length>state.posMax||!text.startsWith(close,end))return false;
  if(open==='$'&&(/\s/.test(text[end-1])||/[0-9]/.test(text[end+1]||'')))return false;
  if(!silent){
   const t=state.push('pir_math','',0);
   t.content=text.slice(start,end);t.markup=open;t.meta={raw:text.slice(i,end+close.length)};
  }
  state.pos=end+close.length;
  return true;
 }
 md.inline.ruler.before('escape','pir_math',mathRule);
 // Recognize display math before Markdown can mistake a line containing "+" for a list.
 md.block.ruler.before('fence','pir_display',(s,start,end,silent)=>{
  if(s.sCount[start]-s.blkIndent>=4)return false;
  const line=i=>s.src.slice(s.bMarks[i]+s.tShift[i],s.eMarks[i]);
  const first=line(start).trim();
  const open=first.startsWith('\\[')?'\\[':first.startsWith('$$')?'$$':'';
  if(!open)return false;
  const close=open==='$$'?'$$':'\\]';
  let i=start,part=first.slice(2),body='';
  for(;i<end&&body.length<6000;i++){
   if(i!==start)part=line(i).trimEnd();
   if(part.endsWith(close)){
    if(part.indexOf(close)!==part.length-2)return false;
    body+=part.slice(0,-2);
    if(!body.trim()||body.length>6000)return false;
    if(silent)return true;
    const t=s.push('pir_math','',0);
    t.content=body;t.markup=open;t.meta={raw:open+body+close};t.map=[start,i+1];
    s.line=i+1;
    return true;
   }
   if(part.includes(close))return false;
   body+=part+'\n';
  }
  return false;
 },{alt:['paragraph','reference','blockquote','list']});
 const node=(tag,cls,txt)=>{
  const n=document.createElement(tag);if(cls)n.className=cls;if(txt!==undefined)n.textContent=txt;return n;
 };
 function copy(text,label){
  const b=node('button','readAction',label);
  b.type='button';
  b.onclick=async()=>{
   try{await navigator.clipboard.writeText(text);b.textContent='Copied'}
   catch{b.textContent='Select and copy original'}
   setTimeout(()=>b.textContent=label,1900);
  };
  return b;
 }
 function code(t,root){
  const box=node('div','snippetBox'),top=node('div','row'),pre=node('pre'),c=node('code','hljs',t.content);
  const lang=t.info.trim().split(/\s/)[0].slice(0,32);
  top.append(node('span','',lang||'Code'),copy(t.content,'Copy code'));
  if(lang&&window.hljs&&t.content.length<32000&&/^[a-zA-Z0-9+#_.-]+$/.test(lang)&&hljs.getLanguage(lang)){
   c.className='hljs language-'+lang;
   try{hljs.highlightElement(c)}catch{c.textContent=t.content}
  }
  pre.append(c);box.append(top,pre);root.append(box);
 }
 function draw(text,root){
  const tokens=md.parse(text,{});let count=0;
  function push(ts,parent){
   const stack=[parent];
   for(const t of ts){
    const target=stack[stack.length-1];
    if(t.type==='inline'){push(t.children,target);continue}
    if(t.nesting===-1){if(stack.length>1)stack.pop();continue}
    if(t.nesting===1){
     if(t.hidden||t.tag==='a'||!tags.has(t.tag)){stack.push(target);continue}
     const el=node(t.tag);
     if(t.tag==='ol'&&t.attrGet('start'))el.start=Number(t.attrGet('start'));
     if(t.tag==='table'){const wrap=node('div','tableScroll');wrap.append(el);target.append(wrap)}
     else target.append(el);
     stack.push(el);continue;
    }
    if(t.type==='pir_math'){
     const display=t.markup==='$$'||t.markup==='\\[';
     const m=node('span',display?'blockMath':'inlineMath');target.append(m);
     try{
      if(++count>400)throw Error();
      katex.render(t.content,m,{displayMode:display,throwOnError:true,strict:'ignore',trust:false,maxSize:12,maxExpand:500,macros:{}});
     }catch{m.className='mathError';m.textContent=t.meta.raw;m.title='Math rendering failed, Original retained'}
    }else if(t.type==='fence'||t.type==='code_block')code(t,target);
    else if(t.type==='code_inline')target.append(node('code','inlineCode',t.content));
    else if(t.type==='softbreak'||t.type==='hardbreak')target.append(node('br'));
    else if(t.type==='hr')target.append(node('hr'));
    else if(t.type==='image')target.append(document.createTextNode('[Image not loaded] '+t.content));
    else if(t.content)target.append(document.createTextNode(t.content));
   }
  }
  push(tokens,root);
 }
 return function(text){
  const host=node('section','reader'),tools=node('div','row readTools'),view=node('div','prose'),src=node('div','response rawAnswer',text);
  const toggle=node('button','readAction','View source');toggle.type='button';
  toggle.onclick=()=>{src.hidden=!src.hidden;view.hidden=!src.hidden;toggle.textContent=src.hidden?'View source':'Formatted'};
  src.hidden=true;
  tools.append(toggle,copy(text,'Copy source'));
  host.append(tools,view,src);
  try{
   if(text.length>200000)throw Error();
   draw(text,view);
  }catch{view.hidden=true;src.hidden=false;toggle.hidden=true;tools.append(node('small','muted','Showing source'))}
  return host;
 };
})();
