(function(){
'use strict';
const N=DATA.nodes, ORDER=DATA.order, ROOT=DATA.root;
const T={en:{outline:'Outline',graph:'Graph',read:'Read in order',single:'One section',lp:'Open this section in the long paper',lean:'Lean',
  one:'Statement',concept:'New concept',idea:'Key idea',kids:'Subsections and their roles',known:'Known results used',diff:'Subtle point',
  solves:'Problem it solves',why:'Why it is introduced here',interp:'interpretation',interpnote:'An editor\'s reading of the argument, checked against the paper; not a statement of the paper.',
  pend:'This section is still being verified; its explanation will appear here once it is included.',role:'Role in the parent result',
  noexpl:'The explainer text for this section is not written yet; the card below summarises it.',expand:'Expand all',collapse:'Collapse',fit:'Fit',
  prev:'Previous',next:'Next',home:'Guide',paper:'Long paper',stale:'(English: the Chinese version of this field is being updated)',
  readhint:'All sections in tree order. The outline/graph on the left follows your position.',qtype:{why:'why',how:'how','how-to-construct':'construction',what:'what',which:'which',when:'when',other:'question'},
  legend:'depth',subs:'subsections',noq:'(question pending)',core:'Summary used by the agents',corenote:'The one-to-two-sentence core idea that the agents worked from, quoted literally.'},
 zh:{outline:'目录',graph:'图',read:'按顺序阅读',single:'单节',lp:'在长论文中打开本节',lean:'Lean',
  one:'陈述',concept:'新概念',idea:'关键想法',kids:'子节及其作用',known:'用到的已知结果',diff:'微妙之处',
  solves:'解决的问题',why:'为何在此引入',interp:'解读',interpnote:'编者对论证的解读，已对照论文核查；并非论文中的陈述。',
  pend:'本节仍在验证中；收入后其讲解将显示在这里。',role:'在上级结果中的作用',
  noexpl:'本节的讲解正文尚未写出；下面的卡片给出其要点。',expand:'全部展开',collapse:'收起',fit:'适配',
  prev:'上一节',next:'下一节',home:'导读',paper:'长论文',stale:'（英文：此字段的中文版正在更新）',
  readhint:'按树的顺序排列全部各节。左侧目录/图会跟随当前阅读位置。',qtype:{why:'为什么',how:'如何','how-to-construct':'构造',what:'是什么',which:'哪个',when:'何时',other:'问题'},
  legend:'深度',subs:'个子节',noq:'（问题待生成）',core:'Agent 使用的总结（译文）',corenote:'各 agent 工作时依据的一两句核心想法；此处为英文原文的中文译文。'}};
let lang='en', view='outline', mode='single', sel=ROOT;
const gOpen=new Set([ROOT]);
const olClosed=new Set();
const $=s=>document.querySelector(s);
const esc=s=>(s==null?'':String(s)).replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
const t=()=>T[lang];
const store={get(k){try{return localStorage.getItem(k)}catch(e){return null}},set(k,v){try{localStorage.setItem(k,v)}catch(e){}}};
const SEC={};Object.values(N).forEach(n=>{if(n.num)SEC[n.num]=n.id;});
const title=n=>lang==='zh'?(n.title_zh||n.title):n.title;
const kind=n=>lang==='zh'?n.kind_zh:n.kind;
const label=n=>lang==='zh'?n.label_zh:n.label;
const quest=n=>n.q?(lang==='zh'?(n.q.zh||n.q.en):n.q.en):'';
const num=n=>n.num&&n.num!=='0'?n.num:'';
const lpHref=n=>DATA.lp+'#'+n.anchor;
function linkify(s){return esc(s).replace(/§\s?(\d+(?:\.\d+)*)(?![\d])/g,(m,x)=>SEC[x]?`<a href="#${SEC[x]}" data-go="${SEC[x]}">§${x}</a>`:m);}
function colour(d){return [`var(--d${d%4})`,`var(--d${d%4}b)`];}
function anc(id){const a=[];let p=N[id].parent;while(p){a.unshift(p);p=N[p].parent;}return a;}

/* ---------- outline ---------- */
function olNode(id){const n=N[id],k=n.children||[],c=colour(n.depth)[0];
 return `<div class="ol-node${olClosed.has(id)?' closed':''}" data-id="${id}"><div class="ol-row ${n.status}" data-id="${id}">`+
  `<span class="ol-tog" data-tog="${id}">${k.length?(olClosed.has(id)?'▸':'▾'):''}</span><span class="ol-dot" style="background:${n.status==='ok'?c:'var(--grey)'}"></span>`+
  `<span class="ol-txt"><div class="ol-h">${num(n)?`<span class="n">${num(n)}</span>`:''}<span class="k">${esc(kind(n))}</span>${esc(title(n))}</div>`+
  `<div class="ol-q">${esc(quest(n))||(n.status==='ok'?'':'')}</div></span></div>`+
  (k.length?`<div class="ol-kids">${k.map(olNode).join('')}</div>`:'')+'</div>';}
function renderOutline(){$('#outline').innerHTML=olNode(ROOT);markOutline(true);}
function markOutline(scroll){document.querySelectorAll('.ol-row.sel').forEach(e=>e.classList.remove('sel'));
 let changed=false;anc(sel).forEach(a=>{if(olClosed.has(a)){olClosed.delete(a);changed=true;}});
 if(changed){renderOutline();return;}
 const r=document.querySelector(`.ol-row[data-id="${CSS.escape(sel)}"]`);if(r){r.classList.add('sel');if(scroll)scrollIntoViewIn(r,$('#outline'));}}
function scrollIntoViewIn(el,box){const er=el.getBoundingClientRect(),br=box.getBoundingClientRect();
 if(er.top<br.top+20||er.bottom>br.bottom-20)box.scrollTop+=er.top-br.top-br.height/3;}

/* ---------- graph ---------- */
const G={scale:1,tx:0,ty:0,pos:{},bounds:null};
const DX=128,DY=118;const Y=d=>d*DY+(d>0?40:0);
function radius(n){return 7+3.2*Math.sqrt(n.size);}
function wrap(s,max){const w=s.split(/\s+/),out=[];let cur='';
 if(lang==='zh'){const a=[...s];for(let i=0;i<a.length;i+=11)out.push(a.slice(i,i+11).join(''));return out.slice(0,4);}
 w.forEach(x=>{if((cur+' '+x).trim().length>max&&cur){out.push(cur);cur=x;}else cur=(cur+' '+x).trim();});if(cur)out.push(cur);
 if(out.length>4){out.length=4;out[3]+='…';}return out;}
function layout(){const pos={};let x=0;
 (function rec(id,d){const n=N[id],k=gOpen.has(id)?(n.children||[]):[];
  if(!k.length){pos[id]={x:x*DX,y:Y(d)};x++;}else{k.forEach(c=>rec(c,d+1));pos[id]={x:(pos[k[0]].x+pos[k[k.length-1]].x)/2,y:Y(d)};}})(ROOT,0);
 return pos;}
function renderGraph(){const svg=$('#gsvg');if(!svg)return;const pos=layout();G.pos=pos;
 let e='',v='';const ids=Object.keys(pos);
 let minx=1e9,maxx=-1e9,maxy=0;
 ids.forEach(id=>{const p=pos[id],n=N[id];minx=Math.min(minx,p.x);maxx=Math.max(maxx,p.x);maxy=Math.max(maxy,p.y);
  if(n.parent&&pos[n.parent]){const q=pos[n.parent],my=(q.y+p.y)/2;e+=`<path class="g-edge" d="M${q.x},${q.y}C${q.x},${my} ${p.x},${my} ${p.x},${p.y}"/>`;}});
 ids.forEach(id=>{const p=pos[id],n=N[id],r=radius(n),[c,cb]=colour(n.depth),k=(n.children||[]).length;
  const lines=wrap(quest(n)||title(n),18);
  let lab=lines.map((l,i)=>`<text x="0" y="${r+15+i*14}" text-anchor="middle">${esc(l)}</text>`).join('');
  const nm=num(n)?`<text class="num" x="0" y="${-r-5}" text-anchor="middle">${num(n)}</text>`:'';
  const cnt=k&&!gOpen.has(id)?`<text class="cnt" x="0" y="4" text-anchor="middle">+${k}</text>`:'';
  v+=`<g class="g-node ${n.status}${id===sel?' sel':''}" data-id="${id}" transform="translate(${p.x},${p.y})"><title>${esc(label(n)+' — '+title(n))}</title>`+
   `<circle r="${r}" style="fill:${cb};stroke:${c}"/>${id===sel?`<circle class="ring" r="${r+4}"/>`:''}${cnt}${nm}${lab}</g>`;});
 G.bounds={minx:minx-DX/2,maxx:maxx+DX/2,miny:-40,maxy:maxy+90};
 svg.innerHTML=`<g id="gview">${e}${v}</g>`;applyView();}
function applyView(){const g=$('#gview');if(g)g.setAttribute('transform',`translate(${G.tx},${G.ty}) scale(${G.scale})`);}
function fitGraph(){const svg=$('#gsvg');if(!svg||!G.bounds)return;const W=svg.clientWidth,H=svg.clientHeight,b=G.bounds;
 const s=Math.min(1.1,Math.max(.25,Math.min(W/(b.maxx-b.minx),H/(b.maxy-b.miny))));G.scale=s;
 G.tx=W/2-s*(b.minx+b.maxx)/2;G.ty=20-s*b.miny;applyView();}
function centerOn(id,force){const svg=$('#gsvg'),p=G.pos[id];if(!svg||!p)return;const W=svg.clientWidth,H=svg.clientHeight;
 const sx=G.tx+G.scale*p.x,sy=G.ty+G.scale*p.y;
 if(!force&&sx>60&&sx<W-60&&sy>50&&sy<H-80)return;
 G.tx=W/2-G.scale*p.x;G.ty=H/3-G.scale*p.y;applyView();}
function graphSelect(id,toggle){anc(id).forEach(a=>gOpen.add(a));
 if(toggle&&(N[id].children||[]).length){if(gOpen.has(id)&&id===sel)gOpen.delete(id);else gOpen.add(id);}}
function initGraph(){const box=$('#graph');let drag=null;
 box.addEventListener('pointerdown',e=>{if(e.target.closest('.g-node'))return;drag={x:e.clientX,y:e.clientY,tx:G.tx,ty:G.ty};box.classList.add('pan');box.setPointerCapture(e.pointerId);});
 box.addEventListener('pointermove',e=>{if(!drag)return;G.tx=drag.tx+e.clientX-drag.x;G.ty=drag.ty+e.clientY-drag.y;applyView();});
 const end=()=>{drag=null;box.classList.remove('pan');};box.addEventListener('pointerup',end);box.addEventListener('pointercancel',end);
 box.addEventListener('wheel',e=>{e.preventDefault();const r=box.getBoundingClientRect(),mx=e.clientX-r.left,my=e.clientY-r.top;
  const f=Math.exp(-e.deltaY*0.0015),s=Math.min(2.5,Math.max(.15,G.scale*f));G.tx=mx-(mx-G.tx)*s/G.scale;G.ty=my-(my-G.ty)*s/G.scale;G.scale=s;applyView();},{passive:false});
 box.addEventListener('click',e=>{const g=e.target.closest('.g-node');if(!g)return;const id=g.dataset.id;graphSelect(id,true);go(id,{from:'graph'});});}

/* ---------- right pane ---------- */
function cardOf(n){if(lang==='zh'&&n.card_zh){const c=Object.assign({},n.card_zh);(n.zh_stale||[]).forEach(k=>{if(n.card&&n.card[k])c[k]=n.card[k];c['_stale_'+k]=1;});return c;}return n.card||{};}
function unitHtml(id,inRead){const n=N[id],c=cardOf(n),L=t();
 let h=`<section class="unit" id="sec-${id.replace(/\./g,'-')}" data-unit="${id}">`;
 const a=anc(id);
 if(a.length)h+=`<div class="crumbs">${a.map(x=>`<a href="#${x}" data-go="${x}">${esc(num(N[x])||label(N[x]))}</a>`).join(' › ')}</div>`;
 h+=`<div class="ubar"><a class="lp" href="${lpHref(n)}" target="_blank" rel="noopener">${L.lp}${num(n)?' §'+num(n):''} ↗</a>`;
 if(n.lean)h+=`<span class="lean">${L.lean}: <code>${esc(n.lean.name)}</code>${n.lean.file?` · <code>${esc(n.lean.file)}${n.lean.line?':'+n.lean.line:''}</code>`:''}</span>`;
 (n.lean_extra||[]).forEach(l=>{h+=`<span class="lean"><code>${esc(l.name)}</code> · <code>${esc(l.file)}:${l.line}</code></span>`;});
 h+='</div>';
 h+=`<h2><span class="hlabel">${esc(label(n))}${num(n)&&!n.label.endsWith(' '+num(n))?' · §'+num(n):''}</span>${esc(title(n))}</h2>`;
 if(n.q)h+=`<div class="uq">${esc(quest(n))}<span class="qt">${esc(L.qtype[n.q.type]||L.qtype.other)}</span></div>`;
 if(n.status!=='ok'){h+=`<p class="pendnote">${L.pend}</p>`;const r=lang==='zh'?(n.role_zh||n.role):n.role;
  if(r)h+=`<div class="cardbox"><div class="f"><div class="k">${L.role}</div><div>${linkify(r)}</div></div></div>`;
  return h+pn(id,inRead)+'</section>';}
 const cz=lang==='zh'&&n.core_zh;if(n.core)h+=`<div class="corebox"><div class="k">${cz||lang!=='zh'?L.core:'Summary used by the agents'}</div>`+`<div class="ct"${cz?'':' lang="en"'}>${esc(cz?n.core_zh:n.core)}</div><div class="cn">${cz||lang!=='zh'?L.corenote:''}</div></div>`;
 const ex=lang==='zh'?(n.expl_zh||n.expl):n.expl;
 if(ex&&ex.length)h+='<div class="expl">'+ex.map(p=>`<p class="${esc(p.kind)}" data-unit="${id}">${linkify(p.text)}</p>`).join('')+'</div>';
 else h+=`<p class="pendnote">${L.noexpl}</p>`;
 h+='<div class="cardbox">';
 const F=(k,lab)=>c[k]?`<div class="f"><div class="k">${lab}</div><div>${linkify(c[k])}${c['_stale_'+k]?` <span class="stale">${L.stale}</span>`:''}</div></div>`:'';
 h+=F('one_sentence',L.one)+F('key_idea',L.idea);
 if((c.children_roles||[]).length)h+=`<div class="f"><div class="k">${L.kids}</div><ul>`+c.children_roles.map(r=>{const m=N[r.unit];
  return `<li><a href="#${r.unit}" data-go="${r.unit}">${m?esc((num(m)?'§'+num(m)+' ':'')+title(m)):esc(r.unit)}</a>${m&&m.q?` <i class="stale">${esc(quest(m))}</i>`:''} — ${linkify(r.role)}</li>`;}).join('')+'</ul></div>';
 if((c.known_results_used||[]).length)h+=`<div class="f"><div class="k">${L.known}</div><ul>`+c.known_results_used.map(x=>`<li>${linkify(x)}</li>`).join('')+'</ul></div>';
 const I=(k,lab)=>c[k]?`<div class="f interp"><div class="k">${lab}<span class="tag">解读 / interpretation</span></div><div>${linkify(c[k])}${c['_stale_'+k]?` <span class="stale">${L.stale}</span>`:''}</div></div>`:'';
 const ih=I('problem_solved',L.solves)+I('why_introduced',L.why);
 if(ih)h+=ih+`<div class="stale" style="margin:-4px 0 6px">${L.interpnote}</div>`;
 h+='</div>';
 return h+pn(id,inRead)+'</section>';}
function pn(id,inRead){if(inRead)return '';const i=ORDER.indexOf(id),L=t(),p=ORDER[i-1],nx=ORDER[i+1];
 const lk=(x,lab,al)=>x?`<a href="#${x}" data-go="${x}" style="text-align:${al}">${al==='left'?'← ':''}${lab}: ${esc((num(N[x])?num(N[x])+' ':'')+title(N[x]))}${al==='right'?' →':''}</a>`:'<span></span>';
 return `<div class="pn">${lk(p,L.prev,'left')}${lk(nx,L.next,'right')}</div>`;}
function renderRight(){const R=$('#right');
 if(mode==='read'){R.classList.add('reading');R.innerHTML=`<div class="readhead">${t().readhint}</div>`+ORDER.map(id=>unitHtml(id,true)).join('');scrollToUnit(sel,false);}
 else{R.classList.remove('reading');R.innerHTML=unitHtml(sel,false);R.scrollTop=0;}}
let suppress=0;
function scrollToUnit(id){const R=$('#right'),e=document.getElementById('sec-'+id.replace(/\./g,'-'));if(!e)return;
 suppress=Date.now();R.scrollTop=e.offsetTop-R.offsetTop-4;}
function onReadScroll(){if(mode!=='read'||Date.now()-suppress<150)return;const R=$('#right'),top=R.scrollTop+R.offsetTop+60;
 let cur=ORDER[0];for(const id of ORDER){const e=document.getElementById('sec-'+id.replace(/\./g,'-'));if(!e)continue;if(e.offsetTop<=top)cur=id;else break;}
 if(cur!==sel){sel=cur;syncLeft(false);history.replaceState(null,'',qs());}}

/* ---------- state ---------- */
function syncLeft(fromGraphClick){if(view==='outline')markOutline(true);else{anc(sel).forEach(a=>gOpen.add(a));renderGraph();if(!fromGraphClick)centerOn(sel,false);}}
function go(id,o){o=o||{};if(!N[id])return;sel=id;
 if(view==='graph')anc(id).forEach(a=>gOpen.add(a));
 syncLeft(o.from==='graph');
 if(mode==='read')scrollToUnit(id);else renderRight();
 history.replaceState(null,'',qs());}
function qs(){const p=new URLSearchParams();if(lang!=='en')p.set('lang',lang);if(view!=='graph')p.set('view',view);if(mode!=='single')p.set('mode',mode);if(sel!==ROOT)p.set('unit',sel);const s=p.toString();return location.pathname+(s?'?'+s:'');}
function renderLeft(){$('#outline').style.display=view==='outline'?'':'none';$('#graph').style.display=view==='graph'?'':'none';
 document.querySelectorAll('[data-view]').forEach(b=>b.classList.toggle('on',b.dataset.view===view));
 $('#gtools').style.display=view==='graph'?'':'none';$('#otools').style.display=view==='outline'?'':'none';
 if(view==='outline')renderOutline();else{renderGraph();if(!G.fitted){fitGraph();G.scale=Math.max(G.scale,.8);centerOn(sel,true);G.fitted=1;}}}
function labels(){const L=t();document.querySelectorAll('[data-t]').forEach(e=>{e.textContent=L[e.dataset.t];});
 document.querySelectorAll('[data-mode]').forEach(b=>b.classList.toggle('on',b.dataset.mode===mode));
 const lg=$('.g-legend');if(lg)lg.innerHTML=L.legend+[0,1,2,3].map(d=>`<i style="background:var(--d${d}b);border:1.5px solid var(--d${d})"></i>${d}${d===3?'+':''}`).join('')+' · ○ ∝ √'+L.subs;}
function setLangR(l){lang=l;if(typeof setLang==='function')setLang(l);document.documentElement.lang=l==='zh'?'zh-CN':'en';labels();renderLeft();renderRight();history.replaceState(null,'',qs());}

function init(){const q=new URLSearchParams(location.search);
 lang=q.get('lang')||store.get('rh-lang')||'en';view=q.get('view')||store.get('rh-reader-view2')||'graph';mode=q.get('mode')||'single';
 const h=decodeURIComponent(location.hash.slice(1)),qu=q.get('unit');if(qu&&N[qu])sel=qu;else if(h&&N[h])sel=h;
 const lw=store.get('rh-reader-lw2');const def=Math.round(Math.min(760,Math.max(320,window.innerWidth*0.48)));
 document.documentElement.style.setProperty('--lw',(lw&&+lw>200&&+lw<window.innerWidth-300?lw:def)+'px');
 // default graph expansion: root + first level
 (N[ROOT].children||[]).forEach(c=>{});anc(sel).forEach(a=>gOpen.add(a));
 // outline: start with depth>=3 closed except along the selection path
 Object.values(N).forEach(n=>{if(n.depth>=2&&(n.children||[]).length)olClosed.add(n.id);});anc(sel).forEach(a=>olClosed.delete(a));
 document.querySelectorAll('button.lang').forEach(b=>b.addEventListener('click',()=>setLangR(b.dataset.l)));
 document.querySelectorAll('[data-view]').forEach(b=>b.addEventListener('click',()=>{view=b.dataset.view;store.set('rh-reader-view2',view);renderLeft();syncLeft(false);history.replaceState(null,'',qs());}));
 document.querySelectorAll('[data-mode]').forEach(b=>b.addEventListener('click',()=>{mode=b.dataset.mode;labels();renderRight();history.replaceState(null,'',qs());}));
 $('#oexp').onclick=()=>{olClosed.clear();renderOutline();};
 $('#ocol').onclick=()=>{Object.values(N).forEach(n=>{if(n.depth>=1&&(n.children||[]).length)olClosed.add(n.id);});anc(sel).forEach(a=>olClosed.delete(a));renderOutline();};
 $('#gexp').onclick=()=>{Object.keys(N).forEach(k=>gOpen.add(k));renderGraph();fitGraph();};
 $('#gcol').onclick=()=>{gOpen.clear();gOpen.add(ROOT);anc(sel).forEach(a=>gOpen.add(a));renderGraph();fitGraph();};
 $('#gfit').onclick=()=>fitGraph();
 $('#outline').addEventListener('click',e=>{const tg=e.target.closest('[data-tog]');if(tg){const id=tg.dataset.tog;olClosed.has(id)?olClosed.delete(id):olClosed.add(id);
   const nd=tg.closest('.ol-node');nd.classList.toggle('closed',olClosed.has(id));tg.textContent=olClosed.has(id)?'▸':'▾';return;}
  const r=e.target.closest('.ol-row');if(r)go(r.dataset.id,{from:'outline'});});
 document.addEventListener('click',e=>{const g=e.target.closest('[data-go]');if(g){e.preventDefault();go(g.dataset.go);}});
 $('#right').addEventListener('scroll',()=>{if(!onReadScroll.p){onReadScroll.p=1;requestAnimationFrame(()=>{onReadScroll.p=0;onReadScroll();});}});
 window.addEventListener('hashchange',()=>{const h=decodeURIComponent(location.hash.slice(1));if(h&&N[h]&&h!==sel)go(h);});
 // splitter
 const sp=$('#split');let sd=null;
 sp.addEventListener('pointerdown',e=>{sd={x:e.clientX,w:$('#left').getBoundingClientRect().width};sp.classList.add('drag');sp.setPointerCapture(e.pointerId);e.preventDefault();});
 sp.addEventListener('pointermove',e=>{if(!sd)return;const w=Math.max(220,Math.min(window.innerWidth-320,sd.w+e.clientX-sd.x));document.documentElement.style.setProperty('--lw',w+'px');$('#left').classList.toggle('narrow',w<300);});
 const se=()=>{if(!sd)return;sd=null;sp.classList.remove('drag');store.set('rh-reader-lw2',parseInt($('#left').getBoundingClientRect().width));if(view==='graph')centerOn(sel,false);};
 sp.addEventListener('pointerup',se);sp.addEventListener('pointercancel',se);
 sp.addEventListener('dblclick',()=>{document.documentElement.style.setProperty('--lw',def+'px');store.set('rh-reader-lw2',def);});
 initGraph();
 if(typeof setLang==='function')setLang(lang);document.documentElement.lang=lang==='zh'?'zh-CN':'en';
 labels();renderLeft();renderRight();if(view==='graph')centerOn(sel,false);
 if(mode==='read')requestAnimationFrame(()=>scrollToUnit(sel));
 history.replaceState(null,'',qs());
 window.__reader={go,state:()=>({lang,view,mode,sel})};}
init();
})();
