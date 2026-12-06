(() => {
  'use strict';
  const $ = id => document.getElementById(id);
  const ns = 'http://www.w3.org/2000/svg';
  const state = {diagram:null, elements:new Map(), targets:new Map(), notes:{}, selected:null, scale:.6, requestId:crypto.randomUUID(), busy:false};
  const kinds = {node:'方框',database:'資料庫',edge:'箭頭',text:'文字',group:'區塊',actor:'使用者',canvas:'整體配置'};
  let svg, overlay, storageKey;
  const node = (tag, label) => { const el=document.createElement(tag);if(label!==undefined)el.textContent=label;return el; };
  const shape = (tag, attrs={}) => {const el=document.createElementNS(ns,tag);for(const [key,value] of Object.entries(attrs))el.setAttribute(key,String(value));return el;};
  function error(message=''){$('page-error').hidden=!message;$('page-error').textContent=message;}
  async function api(path, body) {
    const response=await fetch(path,body===undefined?undefined:{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});
    const result=await response.json();if(!response.ok)throw new Error(result.error||'目前無法送出，註解仍保留。');return result;
  }
  function hasNote(id){const note=state.notes[id];return !!note&&!!note.comment.trim();}
  function persist(){try{localStorage.setItem(storageKey,JSON.stringify({requestId:state.requestId,notes:state.notes,selected:state.selected}));$('draft-status').textContent='草稿已暫存';}catch{$('draft-status').textContent='瀏覽器無法暫存，請保持頁面開啟';}}
  function setZoom(value){state.scale=Math.min(1.6,Math.max(.2,value));svg.style.width=`${state.diagram.width*state.scale}px`;$('zoom-label').textContent=`${Math.round(state.scale*100)}%`;}
  function select(id, scroll=false){
    const item=state.elements.get(id);if(!item)return;
    state.selected=id;$('editor').hidden=false;$('selected-id').textContent=`${id} · ${kinds[item.kind]}`;
    $('selected-title').textContent=item.label;$('comment').value=state.notes[id]?.comment||'';
    $('element-picker').value=id;$('remove-note').disabled=state.busy||!hasNote(id);
    for(const [key,target] of state.targets){target.classList.toggle('selected',key===id);target.setAttribute('aria-pressed',String(key===id));}
    if(scroll&&id!=='D00')state.targets.get(id)?.scrollIntoView({block:'center',inline:'center',behavior:'instant'});
    persist();
  }
  function refresh(){
    const ids=Object.keys(state.notes).filter(hasNote);
    $('pending-count').textContent=ids.length;$('empty-notes').hidden=ids.length>0;
    $('submit-all').disabled=state.busy||ids.length===0;
    $('submit-all').textContent=state.busy?'正在送出⋯':`一次送出修改${ids.length?`（${ids.length}）`:''}`;
    $('comment').disabled=state.busy;$('remove-note').disabled=state.busy||!hasNote(state.selected);
    $('pending-list').replaceChildren();
    for(const id of ids){const button=node('button');button.type='button';button.className='pending-note';button.append(node('strong',`${id} · ${state.elements.get(id).label.split('\n')[0]}`),node('span',state.notes[id].comment));button.addEventListener('click',()=>select(id,true));$('pending-list').append(button);}
    for(const [id,target] of state.targets){for(const pin of target.querySelectorAll('.pin,.pin-label'))pin.toggleAttribute('hidden',!hasNote(id));}
  }
  function buildDiagram(){
    const d=state.diagram;
    svg=shape('svg',{viewBox:`0 0 ${d.width} ${d.height}`,role:'group','aria-label':'cRAG 架構圖，點選元素加入註解'});
    svg.append(shape('image',{href:'/review-architecture.png',width:d.width,height:d.height,'aria-hidden':'true'}));
    overlay=shape('g',{transform:'translate(31.68 20.16) scale(.97 .965)'});svg.append(overlay);
    const measure=document.createElement('canvas').getContext('2d');
    for(const item of d.elements){
      if(item.kind==='canvas')continue;
      const g=shape('g',{'data-element-id':item.id,class:`hit ${item.kind}`,role:'button',tabindex:'0','aria-label':`${item.id} ${kinds[item.kind]} ${item.label}`,'aria-pressed':'false'});
      const title=shape('title');title.textContent=`${item.id} · ${item.label}`;g.append(title);
      let x=item.x,y=item.y,w=item.width,h=item.height,target;
      if(item.kind==='edge'){
        const pts=item.points;target=shape('polyline',{points:pts.map(p=>p.join(',')).join(' '),class:'target'});
        let longest=-1,point=pts[0];for(let i=1;i<pts.length;i++){const length=Math.hypot(pts[i][0]-pts[i-1][0],pts[i][1]-pts[i-1][1]);if(length>longest){longest=length;point=[(pts[i][0]+pts[i-1][0])/2,(pts[i][1]+pts[i-1][1])/2];}}[x,y]=point;w=0;h=0;
      }else if(item.kind==='text'){
        const lines=item.label.split('\n');measure.font=`${item.font_size}px "Microsoft JhengHei", sans-serif`;
        w=Math.max(...lines.map(line=>measure.measureText(line).width))+12;h=lines.length*item.font_size*1.35+8;
        const anchor=item.align==='left'?item.x:item.align==='right'?item.x+item.width:item.x+item.width/2;
        x=item.align==='left'?anchor-6:item.align==='right'?anchor-w+6:anchor-w/2;y=item.y+item.height/2-h/2;
        target=shape('rect',{x,y,width:w,height:h,rx:3,class:'target'});
      }else{target=shape('rect',{x,y,width:w,height:h,rx:item.kind==='group'?4:8,class:'target'});}
      g.append(target);
      const pinX=item.kind==='edge'?x+8:x+w-5,pinY=item.kind==='edge'?y-10:y+5;
      const pin=shape('circle',{cx:pinX,cy:pinY,r:10,class:'pin',hidden:''});
      const pinLabel=shape('text',{x:pinX,y:pinY,class:'pin-label',hidden:''});pinLabel.textContent='1';g.append(pin,pinLabel);
      g.addEventListener('click',event=>{event.stopPropagation();select(item.id);});
      g.addEventListener('keydown',event=>{if(event.key==='Enter'||event.key===' '){event.preventDefault();select(item.id);$('comment').focus();}});
      overlay.append(g);state.targets.set(item.id,g);
    }
    svg.addEventListener('click',()=>select('D00'));
    $('diagram').replaceChildren(svg);$('loading').hidden=true;
    const picker=$('element-picker');picker.replaceChildren();
    const ordered=[...d.elements].sort((a,b)=>a.id.localeCompare(b.id));
    for(const item of ordered){const option=node('option',`${item.id} · ${item.label.split('\n')[0]}`);option.value=item.id;picker.append(option);}picker.disabled=false;
    setZoom(.6);
  }
  $('comment').addEventListener('input',()=>{
    if(!state.selected||state.busy)return;
    state.notes[state.selected]={comment:$('comment').value};
    if(!$('comment').value.trim())delete state.notes[state.selected];
    state.requestId=crypto.randomUUID();error();$('submit-status').textContent='';persist();refresh();
  });
  $('remove-note').addEventListener('click',()=>{delete state.notes[state.selected];state.requestId=crypto.randomUUID();$('comment').value='';persist();refresh();});
  $('element-picker').addEventListener('change',event=>select(event.target.value,true));
  $('zoom-out').addEventListener('click',()=>{if(svg)setZoom(state.scale/1.2);});
  $('zoom-in').addEventListener('click',()=>{if(svg)setZoom(state.scale*1.2);});
  $('fit').addEventListener('click',()=>{if(svg){const view=$('canvas-viewport');setZoom(Math.min((view.clientWidth-36)/state.diagram.width,(view.clientHeight-36)/state.diagram.height));view.scrollTop=0;view.scrollLeft=0;}});
  $('submit-all').addEventListener('click',async()=>{
    if(state.busy)return;
    const annotations=Object.keys(state.notes).filter(hasNote).map(id=>({element_id:id,comment:state.notes[id].comment}));
    if(!annotations.length)return;
    state.busy=true;error();refresh();
    try{
      const batch=await api('/api/diagram-reviews',{diagram_id:state.diagram.id,revision:state.diagram.revision,request_id:state.requestId,annotations});
      state.notes={};state.requestId=crypto.randomUUID();$('comment').value='';persist();
      $('submit-status').textContent=`已整批送出 ${batch.annotation_count} 則註解。\n回到對話告訴我「處理最新註解」，即可接著修改。`;
    }catch(failure){error(failure.message||'送出失敗，註解仍保留，請重試。');}
    finally{state.busy=false;refresh();}
  });
  async function initialize(){
    try{
      const data=await api('/api/diagram-review-state');state.diagram=data.diagram;
      state.elements=new Map(data.diagram.elements.map(item=>[item.id,item]));storageKey=`crag-review-${data.diagram.revision}`;
      let selected='A06';try{const draft=JSON.parse(localStorage.getItem(storageKey)||'null');if(draft){for(const [id,note] of Object.entries(draft.notes||{})){if(state.elements.has(id)&&typeof note?.comment==='string'&&note.comment.length<=2000)state.notes[id]={comment:note.comment};}if(typeof draft.requestId==='string')state.requestId=draft.requestId;if(state.elements.has(draft.selected))selected=draft.selected;}}catch{/* A malformed draft does not block the diagram. */}
      buildDiagram();select(selected);refresh();
    }catch(failure){$('loading').textContent='架構圖暫時無法載入。';error(failure.message||'請確認本機服務正在執行。');}
  }
  initialize();
})();
