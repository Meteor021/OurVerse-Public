(async()=>{'use strict';
const PROJECT=new URLSearchParams(location.search).get('project')==='demo'?'demo':'live';
const SESSION=await fetch('/api/v1/session').then(r=>{if(!r.ok){if(r.status===401)location.replace('/login');throw Error('服务暂时不可用')}return r.json()});
if(SESSION.cloud){const link=document.querySelector('.studio-link');if(link){link.href='/capture';link.textContent='＋ 记下一刻'}const label=document.querySelector('.prototype-note span');if(label)label.textContent='云端 · 私人记忆库'}
let FEED=await fetch('/api/v1/feed',{headers:{'X-OurVerse-Project':PROJECT}}).then(r=>{if(!r.ok)throw Error('记忆读取失败');return r.json()});
const ASSETS=FEED.assets;
'use strict';
const $=(s,el=document)=>el.querySelector(s), $$=(s,el=document)=>[...el.querySelectorAll(s)];
const esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const clamp=(x,a,b)=>Math.max(a,Math.min(b,x)), rad=x=>x*Math.PI/180;
const assetById=Object.fromEntries(ASSETS.map(a=>[a.id,a]));
const places=FEED.places;
let events=FEED.events;
const state={period:{year:'2026',mode:'year',month:'05',quarter:'2',from:'2026-05-01',to:'2026-08-31',type:'all'},selected:null,origin:'#world',scroll:0,route:'world',hover:null,
 world:{lon:110,lat:23,zoom:1,zoomTarget:1,lonTarget:110,latTarget:23,place:null,rotate:false},
 us:{yaw:-.2,pitch:.16,zoom:1,panX:0,panY:0,moving:true,panMode:false,layout:'heart-3d',spotlight:false,thread:false,focusPlace:null,focusEvent:null},time:{progress:0,target:0,velocity:0,playing:false,dragging:false,energy:0,waveClock:0,bendX:0,bendY:0,restore:false},draft:null,immersion:{active:false,native:false,returnHash:'#time',drawer:null}};
const reduced=matchMedia('(prefers-reduced-motion: reduce)').matches;
if(reduced)state.us.moving=false;
let seekTimeline=null,timeReview=null;
let cleanup=()=>{},toastTimer,photoSet=[],photoIndex=0,drawHits=[],canvasInfo=null,frameNo=0;
function toast(s){$('#toast').textContent=s;$('#toast').classList.remove('hidden');clearTimeout(toastTimer);toastTimer=setTimeout(()=>$('#toast').classList.add('hidden'),3500)}
function byId(id){return events.find(e=>e.id===id)}
function placeOf(id){return places.find(p=>p.id===id)}
function visiblePhotos(e){return e.photos.filter(p=>p.level!=='archive')}
function cover(e){return e?.photos.find(p=>p.level==='highlight')?.asset||visiblePhotos(e||{photos:[]})[0]?.asset||null}
function kindName(e){return (e.kind==='piece'?'日常碎片':'旅行事件')+(e.first?' · First':'')}
function colorOf(e){return e.kind==='piece'?'#a6d7ee':'#e4c78d'}
function tag(e){return `<span class="tag ${e.kind==='travel'?'travel':''}">${e.kind==='travel'?'旅行事件':'日常碎片'}</span>${e.first?' <span class="tag first">First</span>':''}${e.newCity?' <span class="tag new-city">首次到访</span>':''}${e.treasured?' <span class="tag travel">✧ 珍藏</span>':''}`}
function dateText(d){return d.replaceAll('-',' / ')}
function sorted(list){return [...list].sort((a,b)=>a.date.localeCompare(b.date)||events.indexOf(a)-events.indexOf(b))}
function filtered(){const p=state.period;return sorted(events.filter(e=>{
  if(p.year!=='all'&&e.date.slice(0,4)!==p.year)return false;
  if(p.mode==='month'&&e.date.slice(5,7)!==p.month)return false;
  if(p.mode==='quarter'&&Math.ceil(Number(e.date.slice(5,7))/3)!==Number(p.quarter))return false;
  if(p.mode==='custom'&&(e.date<p.from||e.date>p.to))return false;
  return p.type==='all'||(p.type==='first'?e.first:e.kind===p.type);
 }))}
function periodText(){const p=state.period;let s=p.year==='all'?'全部年份':p.year+' 年';if(p.mode==='month')s+=' · '+Number(p.month)+' 月';if(p.mode==='quarter')s+=' · 第 '+p.quarter+' 季度';if(p.mode==='custom')s=p.from+' — '+p.to;return s}
function shapeKey(){const p=state.period;return [p.year,p.mode,p.month,p.quarter,p.from,p.to,p.type].join('-')}
function shapeName(){const p=state.period;return p.mode==='month'?({'05':'弧光 · ARC','06':'花环 · HALO','08':'涡旋 · SPIRAL'}[p.month]||'轨道 · ORBIT'):p.mode==='quarter'?'流线 · STREAM':p.mode==='custom'?'片段 · FRAGMENT':'交汇 · INFINITY'}
function ensureSelection(){const list=filtered();if(!list.some(e=>e.id===state.selected))state.selected=list[0]?.id||null;state.time.progress=Math.max(0,list.findIndex(e=>e.id===state.selected));state.time.target=state.time.progress;state.time.velocity=0;state.time.playing=false;state.hover=null}
function selectEvent(id,preview=false){if(!byId(id))return;if(preview){state.hover=id;updatePanel(id,true);return}state.selected=id;state.hover=null;updatePanel(id,false);$$('.event-token').forEach(b=>b.classList.toggle('active',b.dataset.event===id));if(state.route==='time'){const i=filtered().findIndex(e=>e.id===id);if(i>=0){if(seekTimeline)seekTimeline(i);else state.time.target=state.time.progress=i;updateTimeCount()}}}
function goto(hash){if(location.hash===hash)render();else location.hash=hash}
function openMemory(id){if(state.immersion.active)closeSceneDrawer();state.origin=location.hash||'#world';state.scroll=scrollY;state.selected=id;if(state.route==='time'){state.time.velocity=0;state.time.target=state.time.progress;state.time.playing=false}goto('#memory/'+id)}
function locateMemory(id,route){const e=byId(id);if(!e)return;state.selected=id;const p=state.period;if(!filtered().some(x=>x.id===id)){p.year=e.date.slice(0,4);p.mode='year';p.type='all'}state.time.progress=filtered().findIndex(x=>x.id===id);if(sceneRoute(route)&&!state.immersion.active)enterImmersive(route);else goto('#'+route)}
function back(){if(state.origin==='#time')state.time.restore=true;goto(state.origin||'#world');requestAnimationFrame(()=>scrollTo(0,state.scroll))}
function periodToolbar(){const p=state.period,years=[...new Set(['2025','2026',...events.filter(e=>e.date).map(e=>e.date.slice(0,4))])].sort();return `<div class="period-bar"><div class="period-main">${years.map(y=>`<button class="year ${p.year===y?'active':''}" data-year="${y}">${y}</button>`).join('')}<button class="year ${p.year==='all'?'active':''}" data-year="all">全部</button><select id="periodMode" aria-label="时间范围"><option value="year" ${p.mode==='year'?'selected':''}>按年</option><option value="quarter" ${p.mode==='quarter'?'selected':''}>按季度</option><option value="month" ${p.mode==='month'?'selected':''}>按月</option><option value="custom" ${p.mode==='custom'?'selected':''}>自定义日期</option></select>${p.mode==='month'?`<select id="periodMonth" aria-label="月份">${Array.from({length:12},(_,i)=>`<option value="${String(i+1).padStart(2,'0')}" ${Number(p.month)===i+1?'selected':''}>${i+1} 月</option>`).join('')}</select>`:''}${p.mode==='quarter'?`<select id="periodQuarter" aria-label="季度">${[1,2,3,4].map(i=>`<option value="${i}" ${Number(p.quarter)===i?'selected':''}>第 ${i} 季度</option>`).join('')}</select>`:''}${p.mode==='custom'?`<input id="dateFrom" type="date" value="${p.from}" aria-label="开始日期"><span class="meta">至</span><input id="dateTo" type="date" value="${p.to}" aria-label="结束日期"><button class="btn" id="applyDates">应用</button>`:''}</div><div class="period-type" aria-label="事件类型">${[['all','全部事件'],['piece','日常碎片'],['travel','旅行'],['first','First']].map(([v,n])=>`<button class="pill ${p.type===v?'active':''}" data-type="${v}" aria-pressed="${p.type===v}">${n}</button>`).join('')}</div></div><div class="period-label"><strong>${esc(periodText())}</strong> · ${filtered().length} 个事件 · 与 ${state.route==='us'?'TIME':'US'} 同步</div>`}
function bindPeriod(){function change(f){f();ensureSelection();render()}
 $$('[data-year]').forEach(b=>b.onclick=()=>change(()=>state.period.year=b.dataset.year));$$('[data-type]').forEach(b=>b.onclick=()=>change(()=>state.period.type=b.dataset.type));$('#periodMode').onchange=e=>change(()=>{state.period.mode=e.target.value;if(e.target.value==='custom')state.period.year='all'});
 if($('#periodMonth'))$('#periodMonth').onchange=e=>change(()=>state.period.month=e.target.value);
 if($('#periodQuarter'))$('#periodQuarter').onchange=e=>change(()=>state.period.quarter=e.target.value);
 if($('#applyDates'))$('#applyDates').onclick=()=>{const f=$('#dateFrom').value,t=$('#dateTo').value;if(!f||!t||f>t){toast('请选择有效日期；开始日期不能晚于结束日期。');return}change(()=>{state.period.from=f;state.period.to=t;state.period.year='all'})};
}
function panelMarkup(e,preview=false){if(!e)return '';const a=cover(e);return `${a?`<img src="${a.thumb}" alt="${esc(e.title)}">`:`<div class="empty-photo">一句话，<br>也是一颗星。</div>`}<div class="event-content"><div class="preview-state">${preview?'悬停预览 · 点击星点锁定':'已聚焦 · 同一个 Memory'}</div>${tag(e)}<h2>${esc(e.title)}</h2><div class="meta">${dateText(e.date)}${e.demo?' · 示例日期':''}</div><p style="margin-top:10px">${esc(e.summary)}</p><button class="btn primary" id="openEvent" data-open="${esc(e.id)}">打开这段记忆 ↗</button></div>`}
function updatePanel(id,preview=false){const p=$('#eventPanel'),e=byId(id);if(p&&e){p.innerHTML=panelMarkup(e,preview);$('#openEvent').onclick=()=>{closeSceneDrawer();openMemory(id)}}if(state.immersion.active)previewPeek(e,preview)}
function emptyMarkup(){return filtered().length?'':`<div class="empty-space"><div class="eyebrow">THE NEXT STAR IS YOURS</div><h2>这一段，等一颗星。</h2><p>${esc(periodText())}暂无符合筛选的事件。一次夕阳，或一句想记住的话，都可以是开始。</p><button class="btn primary" id="return2026">查看 2026 年</button><button class="btn" id="newPiece">＋ 记日常碎片</button></div>`}
function bindEmpty(){if($('#return2026'))$('#return2026').onclick=()=>{state.period.year='2026';state.period.mode='year';state.period.type='all';ensureSelection();render()};if($('#newPiece'))$('#newPiece').onclick=()=>startDraft(true)}
function zoomMarkup(value){return `<div class="zoom-control"><button class="icon-btn" id="zoomOut" aria-label="缩小">−</button><output id="zoomValue">${value.toFixed(1)}×</output><button class="icon-btn" id="zoomIn" aria-label="放大">＋</button></div>`}
function initCanvas(draw,onMove,onClick,onDrag,onWheel,gesture={}){const canvas=$('#spaceCanvas'),section=$('.universe'),ctx=canvas.getContext('2d');let w,h,dpr,alive=true,raf,pointers=new Map(),dragged=false,downPoint=null,lastPoint=null,pinchDist=null;
 function resize(){const bar=$('.period-bar',section);if(bar&&!state.immersion.active){const end=bar.offsetTop+bar.offsetHeight,small=section.clientWidth<761;section.style.setProperty('--period-end',end+'px');section.style.minHeight=(small?(state.route==='time'?1080:state.route==='us'?1450:880)+Math.max(0,end-305):770+Math.max(0,end-212))+'px'}w=section.clientWidth;h=section.clientHeight;dpr=Math.min(devicePixelRatio||1,2);canvas.width=Math.round(w*dpr);canvas.height=Math.round(h*dpr);canvas.style.width=w+'px';canvas.style.height=h+'px';ctx.setTransform(dpr,0,0,dpr,0,0);canvasInfo={w,h,dpr,canvas};}
 const observer=new ResizeObserver(resize);observer.observe(section);resize();
 const pos=e=>{const r=canvas.getBoundingClientRect();return{x:e.clientX-r.left,y:e.clientY-r.top}};
 canvas.onpointerdown=e=>{canvas.setPointerCapture(e.pointerId);pointers.set(e.pointerId,pos(e));lastPoint=pos(e);downPoint=pos(e);dragged=false;canvas.style.cursor='grabbing';gesture.start?.(pos(e),e);if(pointers.size===2){const a=[...pointers.values()];pinchDist=Math.hypot(a[0].x-a[1].x,a[0].y-a[1].y)}};
 canvas.onpointermove=e=>{const p=pos(e);if(pointers.has(e.pointerId)){pointers.set(e.pointerId,p);if(pointers.size===2){const a=[...pointers.values()],d=Math.hypot(a[0].x-a[1].x,a[0].y-a[1].y);if(pinchDist&&onWheel)onWheel((pinchDist-d)*2);pinchDist=d;dragged=true}else if(lastPoint){const dx=p.x-lastPoint.x,dy=p.y-lastPoint.y;if(Math.hypot(p.x-downPoint.x,p.y-downPoint.y)>4)dragged=true;if(dragged&&onDrag)onDrag(dx,dy,e)}lastPoint=p}else if(onMove)onMove(p)};
 function release(e){if(!pointers.has(e.pointerId))return;gesture.end?.(dragged,e);if(!dragged&&onClick)onClick(pos(e));pointers.delete(e.pointerId);lastPoint=null;pinchDist=null;canvas.style.cursor='grab'}
 canvas.onpointerup=release;canvas.onpointercancel=e=>{gesture.end?.(true,e);pointers.delete(e.pointerId);lastPoint=null};canvas.onpointerleave=()=>{if(!pointers.size&&onMove)onMove(null)};
 canvas.addEventListener('wheel',e=>{e.preventDefault();if(onWheel)onWheel(e.deltaY)},{passive:false});
 let last=performance.now();function frame(now){if(!alive)return;const dt=Math.min(40,now-last);last=now;ctx.clearRect(0,0,w,h);draw(ctx,w,h,now,dt);frameNo++;raf=requestAnimationFrame(frame)}raf=requestAnimationFrame(frame);
 cleanup=()=>{alive=false;cancelAnimationFrame(raf);observer.disconnect();canvasInfo=null;drawHits=[]};return canvas;
}
function hitAt(p){if(!p)return null;return [...drawHits].sort((a,b)=>b.scale-a.scale).find(n=>Math.hypot(p.x-n.x,p.y-n.y)<(n.hit||17))||null}
function makeRandom(seed){let n=seed;return()=>{n=(n*1664525+1013904223)>>>0;return n/4294967296}}
const rng=makeRandom(84),dust=Array.from({length:180},()=>({x:rng(),y:rng(),r:.3+rng()*.85,a:.15+rng()*.37,t:rng()*9}));
function drawDust(ctx,w,h,now){dust.forEach(d=>{ctx.globalAlpha=d.a*(reduced?1:.75+Math.sin(now*.0005+d.t)*.25);ctx.fillStyle='#c9d9e6';ctx.beginPath();ctx.arc(d.x*w,d.y*h,d.r,0,Math.PI*2);ctx.fill()});ctx.globalAlpha=1}
function glowStar(ctx,x,y,r,color,now,selected=false){const pulse=reduced?1:1+Math.sin(now*.0015+x)*.10,g=ctx.createRadialGradient(x,y,0,x,y,r*9*pulse);g.addColorStop(0,color+'c0');g.addColorStop(.2,color+'57');g.addColorStop(.55,color+'13');g.addColorStop(1,color+'00');ctx.fillStyle=g;ctx.beginPath();ctx.arc(x,y,r*9*pulse,0,Math.PI*2);ctx.fill();ctx.strokeStyle=color+'66';ctx.lineWidth=.6;ctx.beginPath();ctx.moveTo(x-r*5,y);ctx.lineTo(x+r*5,y);ctx.moveTo(x,y-r*5);ctx.lineTo(x,y+r*5);ctx.stroke();ctx.fillStyle='#fff8e6';ctx.shadowColor=color;ctx.shadowBlur=15;ctx.beginPath();ctx.arc(x,y,r,0,Math.PI*2);ctx.fill();ctx.shadowBlur=0;if(selected){ctx.strokeStyle=color+'a0';ctx.lineWidth=1;ctx.beginPath();ctx.arc(x,y,r+11+(reduced?0:Math.sin(now*.001)*2),0,Math.PI*2);ctx.stroke();ctx.strokeStyle=color+'2e';ctx.beginPath();ctx.arc(x,y,r+19,0,Math.PI*2);ctx.stroke()}}
function worldMarkup(){return `<section class="universe world-universe"><canvas id="spaceCanvas" role="img" aria-label="可拖动、缩放的地球。中国视野显示省份轮廓，地点按钮提供键盘操作。"></canvas><div class="space-title"><div class="eyebrow">01 / THE PLACES WE KEEP</div><h1>走过的世界。</h1><p>地点是入口，每一段记忆在这里相遇。</p><div class="source-note">${ASSETS.length} 张照片 · ${events.length} 条已发布记忆</div></div><div class="space-controls">${zoomMarkup(state.world.zoomTarget)}<button class="btn" id="chinaView">中国视野 ↗</button><button class="btn" id="resetWorld">全球总览</button><button class="btn ${state.world.rotate?'active':''}" id="rotateWorld">${state.world.rotate?'Ⅱ 暂停转动':'▷ 自动转动'}</button></div><div class="surface-hint" id="worldHint">拖动转动 · 滚轮 / 双指缩放 · 点击聚合点拉近</div><div class="city-dock">${places.map(p=>`<button class="city-tile ${p.id===state.world.place?'active':''}" data-place="${p.id}"><img src="${(assetById[p.cover]||sceneCover()).thumb}" alt="${esc(p.name)}示例照片"><div class="tile-row">${esc(p.name)}<small>${events.filter(e=>e.place===p.id).length} 个事件 ↗</small></div></button>`).join('')}</div><aside class="world-preview" id="worldPreview"></aside></section>`}
function setWorldTarget(lon,lat,zoom){const s=state.world;s.rotate=false;s.lonTarget=lon;s.latTarget=lat;s.zoomTarget=clamp(zoom,1,14);if(reduced){s.lon=lon;s.lat=lat;s.zoom=s.zoomTarget}$('#zoomValue').textContent=s.zoomTarget.toFixed(1)+'×';if($('#rotateWorld')){$('#rotateWorld').textContent='▷ 自动转动';$('#rotateWorld').classList.remove('active')}}
function worldPreview(id){const p=placeOf(id),el=$('#worldPreview');if(!el)return;if(!p){el.innerHTML=`<img src="${sceneCover().thumb}" alt="群山前的合影"><div class="world-preview-content"><div class="eyebrow">A PLACE, MANY MOMENTS</div><h2>把地图拉近。</h2><p class="meta">省份、城市与同一地点的事件清单，逐层展开。</p><button class="btn primary" id="previewChina">查看中国省份 ↗</button></div>`;$('#previewChina').onclick=()=>setWorldTarget(105,34,2.6);return}el.innerHTML=`<img src="${(assetById[p.cover]||sceneCover()).thumb}" alt="${esc(p.name)}照片"><div class="world-preview-content"><div class="eyebrow">${p.en}</div><h2>${esc(p.name)}</h2><p class="meta">${p.note}</p><button class="btn primary" id="openCity">打开地点相册 ↗</button><div class="map-list" aria-label="该地点的事件">${events.filter(e=>e.place===id).map(e=>`<button data-map-event="${e.id}">${e.kind==='piece'?'✦':'◌'} ${esc(e.title)} <span class="meta">↗</span></button>`).join('')}</div></div>`;$('#openCity').onclick=()=>goto('#city/'+id);$$('[data-map-event]').forEach(b=>b.onclick=()=>openMemory(b.dataset.mapEvent))}
function focusPlace(id){const p=placeOf(id);state.world.place=id;setWorldTarget(p.lon,p.lat,5.5);$$('[data-place]').forEach(b=>b.classList.toggle('active',b.dataset.place===id));worldPreview(id)}
function bindWorld(){worldPreview(state.world.place);$('#chinaView').onclick=()=>setWorldTarget(105,34,2.6);$('#resetWorld').onclick=()=>{state.world.place=null;setWorldTarget(110,23,1);worldPreview(null);$$('[data-place]').forEach(b=>b.classList.remove('active'))};$('#rotateWorld').onclick=()=>{state.world.rotate=!state.world.rotate;$('#rotateWorld').textContent=state.world.rotate?'Ⅱ 暂停转动':'▷ 自动转动';$('#rotateWorld').classList.toggle('active',state.world.rotate)};$('#zoomIn').onclick=()=>setWorldTarget(state.world.lonTarget,state.world.latTarget,state.world.zoomTarget*1.35);$('#zoomOut').onclick=()=>setWorldTarget(state.world.lonTarget,state.world.latTarget,state.world.zoomTarget/1.35);$$('[data-place]').forEach(b=>b.onclick=()=>focusPlace(b.dataset.place));
 let hover=null;initCanvas(drawWorld,p=>{const hit=hitAt(p);hover=hit?.id||null;$('#spaceCanvas').style.cursor=hit?'pointer':'grab'},p=>{const hit=hitAt(p);if(!hit)return;if(hit.places.length>1){const ps=hit.places.map(placeOf);setWorldTarget(ps.reduce((s,x)=>s+x.lon,0)/ps.length,ps.reduce((s,x)=>s+x.lat,0)/ps.length,Math.min(14,state.world.zoomTarget*2.2));toast('已拉近相邻地点；同一地点的事件会在右侧展开。')}else focusPlace(hit.places[0])},(dx,dy)=>{const s=state.world;s.rotate=false;s.lonTarget=s.lon-=dx*.22/s.zoom;s.latTarget=s.lat=clamp(s.lat+dy*.22/s.zoom,-75,75)},dy=>setWorldTarget(state.world.lonTarget,state.world.latTarget,state.world.zoomTarget*Math.exp(-dy*.0015)));
 function drawWorld(ctx,w,h,now,dt){const s=state.world;s.zoom+=(s.zoomTarget-s.zoom)*.12;s.lon+=(s.lonTarget-s.lon)*.12;s.lat+=(s.latTarget-s.lat)*.12;if(s.rotate){s.lon+=dt*.0015;s.lonTarget=s.lon}drawDust(ctx,w,h,now);const small=w<761,R=Math.min(w*.30,h*.36)*(small?.88:1)*s.zoom,cx=w*(small?.50:.53),cy=h*(small?.42:.48);
  const lon0=rad(s.lon),lat0=rad(s.lat),sin0=Math.sin(lat0),cos0=Math.cos(lat0);
  function project(lon,lat){const dl=rad(lon)-lon0,la=rad(lat),cos=Math.cos(la),sin=Math.sin(la);return{x:cx+R*cos*Math.sin(dl),y:cy-R*(cos0*sin-sin0*cos*Math.cos(dl)),z:sin0*sin+cos0*cos*Math.cos(dl)}}
  ctx.save();const g=ctx.createRadialGradient(cx-R*.32,cy-R*.4,R*.12,cx,cy,R);g.addColorStop(0,'#142b3b');g.addColorStop(.7,'#0a1c2b');g.addColorStop(1,'#0a121c');ctx.fillStyle=g;ctx.shadowColor='#91c7e12e';ctx.shadowBlur=40;ctx.beginPath();ctx.arc(cx,cy,R,0,Math.PI*2);ctx.fill();ctx.shadowBlur=0;ctx.strokeStyle='#9eb9c14a';ctx.lineWidth=1.2;ctx.stroke();ctx.beginPath();ctx.arc(cx,cy,R,0,Math.PI*2);ctx.clip();
  function path(coords){let pen=false;ctx.beginPath();coords.forEach(c=>{const p=project(c[0],c[1]);if(p.z>0){if(pen)ctx.lineTo(p.x,p.y);else ctx.moveTo(p.x,p.y);pen=true}else pen=false});ctx.stroke()}
  ctx.strokeStyle='#afc2cb15';ctx.lineWidth=.65;for(let lat=-60;lat<=60;lat+=30)path(Array.from({length:181},(_,i)=>[-180+i*2,lat]));for(let lon=-180;lon<180;lon+=30)path(Array.from({length:91},(_,i)=>[lon,-90+i*2]));
  LAND_POINTS.forEach(([lon,lat])=>{const p=project(lon,lat);if(p.z<=0||p.x<-5||p.x>w+5||p.y<-5||p.y>h+5)return;ctx.globalAlpha=.17+.40*p.z;ctx.fillStyle='#aacaca';ctx.beginPath();ctx.arc(p.x,p.y,clamp(s.zoom*.75,.8,2.2),0,Math.PI*2);ctx.fill()});ctx.globalAlpha=1;
  ctx.strokeStyle='#9ec9d657';ctx.lineWidth=s.zoom>2?1.0:.7;GEO.land.features.forEach(f=>{const polys=f.geometry.type==='Polygon'?[f.geometry.coordinates]:f.geometry.coordinates;polys.forEach(p=>path(p[0]))});
  if(s.zoom>1.6){ctx.strokeStyle='#d9dabc80';ctx.lineWidth=1;GEO.provinces.features.forEach(f=>{const polys=f.geometry.type==='Polygon'?[f.geometry.coordinates]:f.geometry.coordinates;polys.forEach(p=>path(p[0]))});if(s.zoom>2.15){ctx.font=`${small?10:12}px 'Microsoft YaHei',sans-serif`;ctx.textAlign='center';const used=[];GEO.provinces.features.forEach(f=>{const name=f.properties.name,c=f.properties.centroid||f.properties.center;if(!name||!c)return;const p=project(...c);if(p.z<.25||p.x<15||p.x>w-20||p.y<(small?215:190)||p.y>h-(small?350:90))return;const label=name.replace('壮族自治区','').replace('回族自治区','').replace('维吾尔自治区','').replace('特别行政区','').replace('自治区','').replace(/省|市/g,'');if(used.some(q=>Math.hypot(q.x-p.x,q.y-p.y)<(small?48:65)))return;used.push(p);ctx.fillStyle='#d1d4caa8';ctx.strokeStyle='#081322';ctx.lineWidth=4;ctx.strokeText(label,p.x,p.y);ctx.fillText(label,p.x,p.y)})}}
  ctx.restore();const positions=places.filter(p=>p.mapVisible).map(p=>({p,q:project(p.lon,p.lat)})).filter(({q})=>q.z>.05&&q.x>15&&q.x<w-15&&q.y>20&&q.y<h-30),groups=[];
  positions.forEach(x=>{const g=groups.find(g=>Math.hypot(g.x-x.q.x,g.y-x.q.y)<(small?45:52));if(g){g.items.push(x);g.x=g.items.reduce((a,v)=>a+v.q.x,0)/g.items.length;g.y=g.items.reduce((a,v)=>a+v.q.y,0)/g.items.length}else groups.push({x:x.q.x,y:x.q.y,items:[x]})});drawHits=[];
  groups.forEach(g=>{const ids=g.items.map(x=>x.p.id),id=ids.join('|'),count=events.filter(e=>ids.includes(e.place)).length,multi=ids.length>1;const active=ids.includes(s.place),r=multi?14:5;glowStar(ctx,g.x,g.y,r*.5,multi?'#a6d7ee':'#e4c78d',now,active||hover===id);if(multi){ctx.fillStyle='#192c3d';ctx.beginPath();ctx.arc(g.x,g.y,14,0,Math.PI*2);ctx.fill();ctx.strokeStyle='#b1d0dba1';ctx.lineWidth=1;ctx.stroke();ctx.fillStyle='#eee6d3';ctx.font='12px sans-serif';ctx.textAlign='center';ctx.fillText(ids.length,g.x,g.y+4)}const label=multi?ids.length+' 处足迹 · 点击拉近':g.items[0].p.name;ctx.font=`${small?11:13}px 'Microsoft YaHei',sans-serif`;ctx.textAlign='left';ctx.fillStyle='#e7e8df';ctx.strokeStyle='#09121ae8';ctx.lineWidth=5;ctx.strokeText(label,g.x+20,g.y-4);ctx.fillText(label,g.x+20,g.y-4);ctx.fillStyle='#a1b6c9';ctx.font='10px sans-serif';ctx.fillText(count+' 个事件',g.x+20,g.y+13);drawHits.push({id,x:g.x,y:g.y,scale:1,hit:25,places:ids})});
  if($('#worldHint'))$('#worldHint').textContent=s.zoom>2.15?'省份轮廓已展开 · 同一地点点开事件清单 · 最大 14×':'拖动转动 · 滚轮 / 双指缩放 · 点击聚合点拉近';
 }
}
// 2.2: each event remains a star; place groups contain separate month orbits.
let usReview=null;
function starImportance(e){return (e.kind==='travel'?1:0)+(e.first?3:0)+(e.newCity?2:0)+(e.treasured?4:0)}
function starRadius(e){return (e.kind==='travel'?5.1:2.7)+(e.first?1.7:0)+(e.newCity?1:0)+(e.treasured?1.5:0)}
function starNotes(e){return [e.kind==='travel'?'旅行':'日常',e.first?'First':'',e.newCity?'首访':'',e.treasured?'珍藏':''].filter(Boolean).join(' · ')}
function eventStar(ctx,p,scale,now,active,hover,spotlight=false){
 const e=p.e,color=colorOf(e),r=starRadius(e)*scale,major=starImportance(e)>=3;
 ctx.save();if(spotlight&&!major)ctx.globalAlpha=.57;
 glowStar(ctx,p.x,p.y,r,color,now,active||hover);
 if(e.kind==='travel'){
  ctx.strokeStyle=color+'b3';ctx.lineWidth=1;ctx.beginPath();ctx.moveTo(p.x,p.y-r*2.1);ctx.lineTo(p.x+r*1.75,p.y);ctx.lineTo(p.x,p.y+r*2.1);ctx.lineTo(p.x-r*1.75,p.y);ctx.closePath();ctx.stroke();
 }
 if(e.first){ctx.strokeStyle='#f0c2b0c9';ctx.lineWidth=1.05;ctx.beginPath();ctx.arc(p.x,p.y,r+10*scale,0,Math.PI*2);ctx.stroke()}
 if(e.newCity){ctx.strokeStyle='#c3e5f0b3';ctx.lineWidth=.9;ctx.beginPath();ctx.ellipse(p.x,p.y,r+19*scale,(r+19*scale)*.34,-.5,0,Math.PI*2);ctx.stroke()}
 if(e.treasured){ctx.strokeStyle='#ffe6acb0';ctx.lineWidth=.7;for(let i=0;i<8;i++){const a=i*Math.PI/4;ctx.beginPath();ctx.moveTo(p.x+Math.cos(a)*(r+14*scale),p.y+Math.sin(a)*(r+14*scale));ctx.lineTo(p.x+Math.cos(a)*(r+19*scale),p.y+Math.sin(a)*(r+19*scale));ctx.stroke()}}
 if(major){const rr=r+24*scale,spin=reduced?0:now*.00015;ctx.strokeStyle='#e8d6aa40';ctx.lineWidth=.65;ctx.beginPath();ctx.ellipse(p.x,p.y,rr,rr*.66,-.35,0,Math.PI*2);ctx.stroke();ctx.fillStyle='#ffe9b5';ctx.beginPath();ctx.arc(p.x+Math.cos(spin)*rr,p.y+Math.sin(spin)*rr*.66,1.5*scale,0,Math.PI*2);ctx.fill()}
 ctx.restore();return r;
}
function drawEventLabels(ctx,points,bounds,small,occupied=[]){
 const result=[],boxes=[...occupied],font=small?10:11.5;
 // Labels are always drawn for visible stars, independent of selection.
 const order=[...points].sort((a,b)=>(Number(b.id===state.selected)-Number(a.id===state.selected))||(starImportance(b.e)-starImportance(a.e))||a.e.date.localeCompare(b.e.date)||a.id.localeCompare(b.id));
 function overlap(a,b){return Math.max(0,Math.min(a.x+a.w,b.x+b.w)-Math.max(a.x,b.x))*Math.max(0,Math.min(a.y+a.h,b.y+b.h)-Math.max(a.y,b.y))}
 for(const p of order){
  ctx.font=`${font}px 'Microsoft YaHei',sans-serif`;const title=p.e.title,detail=shortDate(p.e)+' · '+starNotes(p.e),maxWidth=Math.max(90,bounds.right-bounds.left-12);
  const tw=ctx.measureText(title).width;ctx.font=`${small?8.5:9.5}px 'Microsoft YaHei',sans-serif`;
  const ww=Math.min(maxWidth,Math.max(tw,ctx.measureText(detail).width)+18),hh=small?33:36,gap=Math.max(17,(p.r||5)+12);
  const candidates=[[p.x-ww/2,p.y+gap],[p.x-ww/2,p.y-gap-hh],[p.x+gap,p.y-hh/2],[p.x-gap-ww,p.y-hh/2],[p.x+gap,p.y+gap],[p.x-gap-ww,p.y+gap],[p.x+gap,p.y-gap-hh],[p.x-gap-ww,p.y-gap-hh]];
  for(const dy of [-hh*2.2,hh*2.2,-hh*3.6,hh*3.6])candidates.push([p.x-ww/2,p.y+dy],[p.x+gap,p.y+dy],[p.x-gap-ww,p.y+dy]);
  let best=null,cost=Infinity;
  candidates.forEach(([x,y],i)=>{const box={x:clamp(x,bounds.left+3,bounds.right-ww-3),y:clamp(y,bounds.top+3,bounds.bottom-hh-3),w:ww,h:hh};let score=i*35+Math.hypot(box.x+ww/2-p.x,box.y+hh/2-p.y)*.1;for(const b of boxes)score+=overlap({...box,x:box.x-3,y:box.y-2,w:ww+6,h:hh+4},b)*20;for(const q of points){if(q.id!==p.id&&q.x>box.x-8&&q.x<box.x+ww+8&&q.y>box.y-8&&q.y<box.y+hh+8)score+=1000}if(score<cost){cost=score;best=box}});
  boxes.push(best);const edgeX=clamp(p.x,best.x,best.x+ww),edgeY=clamp(p.y,best.y,best.y+hh);
  ctx.strokeStyle=colorOf(p.e)+'66';ctx.lineWidth=.65;ctx.beginPath();ctx.moveTo(p.x,p.y);ctx.lineTo(edgeX,edgeY);ctx.stroke();
  ctx.fillStyle='#09131fe8';ctx.beginPath();ctx.roundRect(best.x,best.y,ww,hh,4);ctx.fill();ctx.strokeStyle=colorOf(p.e)+(p.id===state.selected?'a3':'32');ctx.stroke();
  ctx.fillStyle=colorOf(p.e);ctx.textAlign='left';ctx.font=`${font}px 'Microsoft YaHei',sans-serif`;ctx.fillText(title,best.x+9,best.y+14,ww-18);
  ctx.fillStyle='#b0c2d0';ctx.font=`${small?8.5:9.5}px 'Microsoft YaHei',sans-serif`;ctx.fillText(detail,best.x+9,best.y+(small?27:29),ww-18);
  result.push({id:p.id,title,detail,...best});
 }
 return result;
}
function usGroups(list){
 const keys=[...new Set(list.map(e=>e.cityId||e.place||'unplaced'))];
 return keys.map(key=>({id:key,name:key==='unplaced'?'没有地点的瞬间':list.find(e=>e.cityId===key)?.cityName||placeOf(key)?.name||key,events:list.filter(e=>(e.cityId||e.place||'unplaced')===key),months:[...new Set(list.filter(e=>(e.cityId||e.place||'unplaced')===key).map(e=>e.date.slice(0,7)))].sort()}));
}
function cityConstellation(list){
 const groups=usGroups(list),n=groups.length,nodes=[];
 groups.forEach((g,i)=>{
  let x=0,y=0,z=0;
  if(n===2){x=(i-.5)*550;z=i?65:-65}
  else if(n===3){({x,y,z}=[{x:-285,y:-115,z:90},{x:285,y:-95,z:-80},{x:15,y:180,z:20}][i])}
  else if(n>3){const a=i*Math.PI*2/n;x=Math.cos(a)*340;y=Math.sin(a)*235;z=Math.sin(a*2)*90}
  Object.assign(g,{x,y,z,orbits:[]});
  g.months.forEach((key,mi)=>{
   const monthEvents=sorted(events.filter(e=>(e.cityId||e.place||'unplaced')===g.id&&e.date.slice(0,7)===key)),r=112+mi*42,tilt=-.22+mi*.16,zz=mi*46;
   g.orbits.push({key,r,tilt,z:zz,count:g.events.filter(e=>e.date.slice(0,7)===key).length});
   g.events.filter(e=>e.date.slice(0,7)===key).forEach(e=>{const j=monthEvents.findIndex(q=>q.id===e.id),a=(j+.25)*Math.PI*2/monthEvents.length-.7,xx=Math.cos(a)*r,yy=Math.sin(a)*r*.73;nodes.push({e,group:g.id,month:key,x:x+xx,y:y+yy*Math.cos(tilt),z:z+Math.sin(a)*75+zz+yy*Math.sin(tilt)})});
  });
 });
 return {nodes,groups};
}
function constellation(list){const p=state.period,n=list.length,closed=p.mode==='year'||(p.mode==='month'&&p.month==='06'),salt=[...shapeKey()].reduce((a,c)=>a+c.charCodeAt(0),0);return list.map((e,i)=>{const t=n===1?.42:i/(closed?n:n-1),a=t*Math.PI*2+.28;let x,y,z;if(p.mode==='month'&&p.month==='06'){x=Math.cos(a)*270;y=Math.sin(a)*170;z=Math.sin(a*2)*100}else if(p.mode==='month'&&p.month==='08'){const r=110+t*210;x=Math.cos(a*1.3)*r;y=Math.sin(a*1.3)*r*.60;z=(t-.5)*270}else if(p.mode==='month'){x=(t-.5)*620;y=Math.sin(t*Math.PI*1.3)*210-105;z=Math.cos(t*Math.PI)*180}else if(p.mode==='quarter'){x=(t-.5)*630;y=Math.sin(a*1.1)*140;z=Math.cos(a)*165}else if(p.mode==='custom'){x=Math.sin(a+.3)*280;y=(t-.5)*320;z=Math.cos(a)*200}else{x=Math.sin(a)*320;y=Math.sin(a*2)*150;z=Math.cos(a)*150}return{e,x,y,z:z+Math.sin(i*2.7+salt)*35}})}
function usMarkup(){return starView.markup()}
function bindUs(){starView.bind()}

const thumbImages=new Map();function thumbImage(a){if(!a)return null;if(!thumbImages.has(a.id)){const img=new Image();img.src=a.thumb;thumbImages.set(a.id,img)}return thumbImages.get(a.id)}
function catmull(points,t){const n=points.length-1,s=clamp(t,0,.999999)*n,i=Math.floor(s),u=s-i,a=points[Math.max(0,i-1)],b=points[i],c=points[Math.min(n,i+1)],d=points[Math.min(n,i+2)];return [0,1,2].map(k=>.5*((2*b[k])+(-a[k]+c[k])*u+(2*a[k]-5*b[k]+4*c[k]-d[k])*u*u+(-a[k]+3*b[k]-3*c[k]+d[k])*u*u*u))}
function drawPhoto(ctx,img,x,y,pw,ph,blur,angle=0){if(!img||!img.complete||!img.naturalWidth)return;ctx.save();ctx.translate(x,y);ctx.rotate(angle);ctx.shadowColor='#000';ctx.shadowBlur=18;ctx.fillStyle='#0c1723';ctx.fillRect(-pw/2-3,-ph/2-3,pw+6,ph+6);ctx.shadowBlur=0;ctx.beginPath();ctx.rect(-pw/2,-ph/2,pw,ph);ctx.clip();ctx.filter=blur?`blur(${blur}px)`:'none';const r=Math.max(pw/img.naturalWidth,ph/img.naturalHeight),iw=img.naturalWidth*r,ih=img.naturalHeight*r;ctx.drawImage(img,-iw/2,-ih/2,iw,ih);ctx.filter='none';ctx.restore();ctx.save();ctx.translate(x,y);ctx.rotate(angle);ctx.strokeStyle='#e4c78d7a';ctx.lineWidth=.7;ctx.strokeRect(-pw/2-3,-ph/2-3,pw+6,ph+6);ctx.restore()}
// TIME 2.2: a camera moves along a long ribbon; each event has one immutable
// curve coordinate. The curve, event stars and their photos share deformation.
function timeMarkup(){
 const list=filtered();
 return `<section class="universe time-universe"><div class="surface-backdrop" style="background-image:url('${sceneCover().display}')"></div><canvas id="spaceCanvas" role="img" aria-label="可拖动的长时间光轨。事件固定在线条上，拖动时整条光轨和照片一起移动并轻轻起伏；当前只显示一段。"></canvas><div class="surface-vignette"></div><div class="space-title"><div class="eyebrow">02 / FOLLOW THE RIVER OF TIME</div><h1>沿着时间，慢慢走。</h1><p>抓住光轨，回看从前，或走向后来。</p></div><div class="space-controls"><button class="btn" id="resetTime">回到第一颗星</button><button class="btn ${state.time.playing?'active':''}" id="playTime" aria-pressed="${state.time.playing}" ${list.length<2?'disabled':''}>${state.time.playing?'Ⅱ 暂停漫游':'▷ 漫游光轨'}</button><button class="btn primary" id="toUs">联动 US 星图 ↗</button></div>${periodToolbar()}<div class="time-tools"><button class="btn" id="prevEvent" aria-label="上一事件">← 更早</button><button class="btn" id="nextEvent" aria-label="下一事件">更晚 →</button></div><div class="time-node-legend"><span><i class="legend-dot travel"></i>大星 · 旅行</span><span><i class="legend-dot"></i>小星 · 日常</span></div><div class="time-window-meta" id="timeWindow" aria-live="off"></div><aside class="event-panel ${list.length?'':'hidden'}" id="eventPanel">${panelMarkup(byId(state.selected))}</aside><div class="surface-hint"><span class="drag-desktop">上下拖动，光轨跟手 · 左拉看更晚 / 右拉看更早</span><span class="drag-touch">左右拖动光轨浏览时间 · 上下滑动页面 · 点照片看记忆</span></div><div class="time-progress"><span>较早</span><input type="range" id="timeRange" min="0" max="${Math.max(0,list.length-1)}" step="0.01" value="${state.time.target}" aria-label="长光轨中的观看位置" ${list.length?'':'disabled'}><span>较晚</span><output id="timeCount"></output></div><div class="event-strip" aria-label="当前时间范围内的完整事件序列">${list.map(e=>`<button class="event-token ${e.kind} ${e.id===state.selected?'active':''}" data-event="${e.id}"><span class="token-star">✦</span><span>${esc(e.title)}<small>${shortDate(e)} · ${starNotes(e)}</small></span></button>`).join('')}</div>${emptyMarkup()}</section>`;
}
function updateTimeCount(){
 const list=filtered(),s=state.time,out=$('#timeCount');
 if(out)out.textContent=list.length?`${Math.round(s.progress)+1} / ${list.length}`:'0 / 0';
 if($('#prevEvent'))$('#prevEvent').disabled=list.length<2||s.target<.02;
 if($('#nextEvent'))$('#nextEvent').disabled=list.length<2||s.target>list.length-1.02;
 if($('#playTime'))$('#playTime').disabled=list.length<2||(s.target>list.length-1.002&&!s.playing);
}
function bindTime(){
 bindPeriod();bindEmpty();const list=filtered(),s=state.time,max=Math.max(0,list.length-1);
 s.target=clamp(Number.isFinite(s.target)?s.target:s.progress,0,max);s.progress=clamp(s.progress,0,max);
 s.velocity=0;s.dragging=false;s.energy=0;s.bendX=0;s.bendY=0;
 let axis=null,lastInput=0,pointer=null,hoverId=null,lastFocus=Math.round(s.progress),lastWindow='';
 let drive=0,dragSpeed=0,seekLock=false;
 const anchors=list.map((e,i)=>({id:e.id,u:i}));
 function playing(v){s.playing=v;const b=$('#playTime');if(b){b.textContent=v?'Ⅱ 暂停漫游':'▷ 漫游光轨';b.classList.toggle('active',v);b.setAttribute('aria-pressed',String(v))}}
 function restorePreview(){state.hover=null;hoverId=null;updatePanel(state.selected)}
 function setTarget(v,focused=false){
  const next=clamp(v,0,max);s.target=next;s.velocity=0;seekLock=focused;
  if(reduced)s.progress=next;
  if($('#timeRange'))$('#timeRange').value=next;updateTimeCount();
 }
 seekTimeline=(v)=>{playing(false);restorePreview();setTarget(v,true);drive=Math.max(drive,reduced?0:22)};
 function jump(v){if(!list.length)return;const i=clamp(Math.round(v),0,max);selectEvent(list[i].id)}
 $('#resetTime').onclick=()=>jump(0);$('#prevEvent').onclick=()=>jump(Math.round(s.target)-1);$('#nextEvent').onclick=()=>jump(Math.round(s.target)+1);
 $('#timeRange').oninput=e=>{playing(false);restorePreview();setTarget(Number(e.target.value));drive=Math.max(drive,reduced?0:18)};
 $('#toUs').onclick=()=>goto('#us');$('#playTime').onclick=()=>{s.velocity=0;seekLock=false;restorePreview();playing(!s.playing)};
 if($('#openEvent'))$('#openEvent').onclick=()=>openMemory(state.selected);
 $$('[data-event]').forEach(b=>{b.onmouseenter=()=>selectEvent(b.dataset.event,true);b.onmouseleave=restorePreview;b.onclick=()=>selectEvent(b.dataset.event)});
 function input(delta,dx=0,dy=0){
  if(!list.length)return;playing(false);seekLock=false;restorePreview();
  const now=performance.now(),elapsed=clamp(now-lastInput,12,80);lastInput=now;
  const next=clamp(s.target+delta,0,max),actual=next-s.target;s.target=next;
  dragSpeed=dragSpeed*.4+actual/elapsed*.6;
  drive=clamp(Math.max(drive,Math.abs(delta)*300+12),0,70);
  s.bendX=clamp(s.bendX+dx*.24,-65,65);s.bendY=clamp(s.bendY+dy*.07,-28,28);
  if(reduced){s.progress=next;s.bendX=s.bendY=0}
  $('#timeRange').value=next;updateTimeCount();
 }
 function pick(p){if(!p)return null;const b=timeReview?.bounds;if(b&&(p.x<b.left||p.x>b.right||p.y<b.top||p.y>b.bottom))return null;const label=[...drawHits].reverse().find(n=>n.label&&p.x>=n.label.x&&p.x<=n.label.x+n.label.w&&p.y>=n.label.y&&p.y<=n.label.y+n.label.h);if(label)return label;const photos=[...drawHits].reverse().find(n=>n.photo&&Math.abs(p.x-n.photo.x)<n.photo.w/2&&Math.abs(p.y-n.photo.y)<n.photo.h/2);return photos||hitAt(p)}
 function hover(p){pointer=p;const n=pick(p),id=n?.id||null;$('#spaceCanvas').style.cursor=n?'pointer':'grab';if(id!==hoverId){hoverId=id;if(id)selectEvent(id,true);else{state.hover=null;updatePanel(state.selected)}}}
 const canvas=initCanvas((ctx,w,h,now,dt)=>{
  const small=w<761,sec=$('.time-universe'),bar=$('.period-bar'),end=bar.offsetTop+bar.offsetHeight;
  // The same world coordinates are projected for every curve sample and node.
  // Moving the camera changes the path on screen rather than sliding nodes along it.
  if(s.playing&&list.length>1){s.target=clamp(s.target+dt*.00045,0,max);drive=Math.max(drive,reduced?0:7);if(s.target>=max)playing(false)}
  if(!s.dragging&&!seekLock&&!s.playing&&Math.abs(s.velocity)>.00001){const next=clamp(s.target+s.velocity*dt,0,max);if(next===0||next===max)s.velocity=0;s.target=next;s.velocity*=Math.exp(-dt/160)}
  const follow=reduced?1:1-Math.exp(-dt/(s.dragging?38:88));s.progress+=(s.target-s.progress)*follow;if(Math.abs(s.target-s.progress)<.0008)s.progress=s.target;
  if(seekLock&&Math.abs(s.target-s.progress)<.025)seekLock=false;
  drive*=Math.exp(-dt/(s.dragging?220:150));s.energy+=(drive-s.energy)*(1-Math.exp(-dt/65));
  s.bendX*=Math.exp(-dt/(s.dragging?500:210));s.bendY*=Math.exp(-dt/(s.dragging?500:210));
  if(reduced){s.energy=0;s.bendX=s.bendY=0}else s.waveClock+=dt*.004;
  const nearest=Math.round(s.progress);
  if(list.length&&!seekLock&&nearest!==lastFocus){lastFocus=nearest;state.selected=list[nearest].id;if(!state.hover)updatePanel(state.selected);$$('.event-token').forEach(b=>b.classList.toggle('active',b.dataset.event===state.selected))}
  $('#timeRange').value=s.target;updateTimeCount();drawDust(ctx,w,h,now);
  const panel=$('#eventPanel').getBoundingClientRect(),cr=canvas.getBoundingClientRect();
  const immersive=state.immersion.active;
  const left=immersive?(small?14:w*.045):(small?16:w*.15),right=immersive?w-left:(small?w-16:Math.max(w*.58,panel.left-cr.left-20));
  const top=immersive?(small?118:88):(small?end+115:end+65),bottom=h-(immersive?(small?115:92):(small?430:175)),height=Math.max(160,bottom-top),focusY=bottom-height*(immersive?.22:(small?.30:.18));
  const cx=(left+right)/2,amp=(right-left)*(immersive?.32:.40),rise=height*.29,phase=.4;
  const cameraX=amp*.25*Math.sin(s.progress*1.5+phase)+amp*.025*Math.sin(s.progress*.39);
  function project(u){
   const rel=u-s.progress,scale=750/(780+rel*140),envelope=Math.exp(-rel*rel/11);
   const wave=s.energy*(.70*Math.sin(u*2.05-s.waveClock)+.30*Math.sin(u*3.6+s.waveClock*.7))*envelope;
   const bx=amp*Math.sin(u*1.5+phase)+amp*.07*Math.sin(u*.39)-cameraX;
   const x=cx+(bx+wave+s.bendX*envelope)*scale;
   const y=focusY-rel*rise*scale+(wave*.20+s.bendY*envelope)*scale;
   return{u,x,y,scale,rel};
  }
  const minU=Math.max(-.55,s.progress-1.65),maxU=Math.min(max+.55,s.progress+6.1),samples=[];
  if(list.length)for(let k=Math.floor(minU*40);k<=Math.ceil(maxU*40);k++){const u=k/40;if(u>=minU-.026&&u<=maxU+.026)samples.push(project(u))}
  const haze=ctx.createRadialGradient(cx,focusY,10,cx,focusY,(right-left)*.6);haze.addColorStop(0,'#d5b27612');haze.addColorStop(.5,'#8aaece0b');haze.addColorStop(1,'#101a2a00');ctx.fillStyle=haze;ctx.fillRect(left,top,right-left,height);
  ctx.save();ctx.beginPath();ctx.rect(left,top,right-left,height);ctx.clip();
  for(let j=samples.length-2;j>=0;j--){
   const a=samples[j],b=samples[j+1];if((a.y<top-45&&b.y<top-45)||(a.y>bottom+45&&b.y>bottom+45))continue;
   const alpha=clamp(Math.min((a.y-top)/45,(bottom-a.y)/45),0,1);
   ctx.globalAlpha=alpha;ctx.lineCap='round';ctx.lineJoin='round';ctx.beginPath();ctx.moveTo(a.x,a.y);ctx.lineTo(b.x,b.y);
   ctx.strokeStyle='#d8b679';ctx.lineWidth=Math.max(.7,2.7*a.scale);ctx.shadowColor='#efd19a';ctx.shadowBlur=14*a.scale;ctx.stroke();
   ctx.shadowBlur=0;ctx.strokeStyle='#fff0c7';ctx.lineWidth=Math.max(.45,.9*a.scale);ctx.stroke();
   ctx.beginPath();ctx.moveTo(a.x+4*a.scale,a.y+3*a.scale);ctx.lineTo(b.x+4*b.scale,b.y+3*b.scale);ctx.strokeStyle='#a6d7ee31';ctx.lineWidth=.65;ctx.stroke();
  }
  ctx.globalAlpha=1;ctx.shadowBlur=0;ctx.lineCap='butt';drawHits=[];
  const nodes=anchors.filter(a=>a.u>=minU&&a.u<=maxU).map(a=>({...project(a.u),id:a.id,anchor:a.u,e:byId(a.id)}));
  const visible=[],labelTargets=[],photoRects=[];
  // Distant images are drawn first; focus uses the same curve position.
  nodes.sort((a,b)=>{if(a.id===state.selected)return -1;if(b.id===state.selected)return 1;return Math.abs(a.rel)-Math.abs(b.rel)}).forEach(p=>{
   const active=p.id===state.selected,preview=p.id===state.hover,starVisible=p.x>=left&&p.x<=right&&p.y>=top+8&&p.y<=bottom-8;
   const focus=Math.exp(-Math.pow((p.u-s.progress)/.74,2));
   const pw=(immersive?(small?128+28*focus:156+48*focus):(small?150+68*focus:218+92*focus))*p.scale,ph=pw*.63;
   const inward=(immersive?Math.cos(p.u*1.5+phase):Math.sin(p.u*1.5+phase))>0?-1:1;
   const a0=project(p.u-.04),a1=project(p.u+.04),len=Math.hypot(a1.x-a0.x,a1.y-a0.y)||1,nx=-(a1.y-a0.y)/len*inward,ny=(a1.x-a0.x)/len*inward,offset=Math.abs(nx)*pw*.5+Math.abs(ny)*ph*.5+28*p.scale;
   const px=clamp(immersive?p.x+nx*offset:p.x+inward*pw*.20,left+pw*.5+6,right-pw*.5-6),py=immersive?p.y+ny*offset:p.y-ph*.5-22*p.scale;
   const photoRect={x:px-pw/2,y:py-ph/2,w:pw,h:ph};
   const crowded=immersive&&photoRects.some(b=>Math.max(0,Math.min(photoRect.x+pw,b.x+b.w)-Math.max(photoRect.x,b.x))*Math.max(0,Math.min(photoRect.y+ph,b.y+b.h)-Math.max(photoRect.y,b.y))>Math.min(pw*ph,b.w*b.h)*.08);
   const a=cover(p.e),show=a&&(active||preview||!small||p.u%2===0),photoVisible=show&&!crowded&&(!immersive||starVisible)&&py+ph*.5>top+10&&py-ph*.5<bottom-10;
   if(photoVisible)photoRects.push(photoRect);
   if(photoVisible){ctx.globalAlpha=(preview?1:clamp(.82+focus*.18-Math.max(0,p.rel)*.065,.40,1))*(immersive?clamp(Math.min((p.y-top)/45,(bottom-p.y)/45),0,1):1);drawPhoto(ctx,thumbImage(a),px,py,pw,ph,preview?0:(1-focus)*(1+Math.max(0,p.rel)*.42),Math.sin(p.u*.8)*.035+s.bendX*.0003);ctx.globalAlpha=1;ctx.strokeStyle='#e4c78d62';ctx.lineWidth=.7;ctx.beginPath();ctx.moveTo(p.x,p.y-4);ctx.lineTo(immersive?clamp(p.x,px-pw/2,px+pw/2):px,immersive?clamp(p.y,py-ph/2,py+ph/2):py+ph*.5+3);ctx.stroke()}
   if(starVisible){visible.push(p);labelTargets.push(p)}
   if(starVisible||photoVisible)drawHits.push({...p,hit:starVisible?Math.max(16,19*p.scale):0,photo:photoVisible?{x:px,y:py,w:pw,h:ph}:null});
  });
  labelTargets.forEach(p=>{p.r=eventStar(ctx,p,Math.max(.5,p.scale),now,p.id===state.selected,p.id===state.hover);const hit=drawHits.find(h=>h.id===p.id);if(hit){hit.r=p.r;hit.hit=Math.max(16,p.r+12)}});
  const labels=drawEventLabels(ctx,labelTargets,{left,right,top,bottom},small,immersive?drawHits.filter(n=>n.photo).map(n=>({x:n.photo.x-n.photo.w/2,y:n.photo.y-n.photo.h/2,w:n.photo.w,h:n.photo.h})):[]);labels.forEach(l=>{const hit=drawHits.find(p=>p.id===l.id);if(hit)hit.label=l});
  // Soft edges make the limited view read as depth, rather than a cut-off image.
  const veil=ctx.createLinearGradient(0,top,0,bottom);veil.addColorStop(0,'#0000');veil.addColorStop(.10,'#000');veil.addColorStop(.87,'#000');veil.addColorStop(1,'#0000');ctx.globalCompositeOperation='destination-in';ctx.fillStyle=veil;ctx.fillRect(left,top,right-left,height);ctx.globalCompositeOperation='source-over';
  // The ribbon enters and leaves the clipped view; no event can run off its curve.
  ctx.restore();
  const seen=visible.map(p=>p.anchor).sort((a,b)=>a-b),windowText=seen.length?`视窗 ${seen[0]+1}—${seen.at(-1)+1} / ${list.length} · 拖动继续`:'这一段，等下一次记录';
  if(windowText!==lastWindow){$('#timeWindow').textContent=windowText;lastWindow=windowText}
  timeReview={anchors:anchors.map(a=>({...a})),samples:samples.map(p=>({u:p.u,x:p.x,y:p.y})),bounds:{left,right,top,bottom},visible:seen,labels,energy:s.energy,camera:s.progress,target:s.target,dragging:s.dragging};
  if(pointer&&!s.dragging&&Math.abs(s.velocity)<.00015&&Math.abs(s.target-s.progress)<.02)hover(pointer);
 },p=>hover(p),p=>{const n=pick(p);if(n)openMemory(n.id)},(dx,dy,e)=>{
  if(!axis)axis=Math.abs(dx)>Math.abs(dy)?'x':'y';const distance=axis==='x'?dx:dy,step=canvasInfo.w<761?112:165;
  if(e.pointerType==='touch'&&matchMedia('(pointer:coarse)').matches&&axis==='y'&&!state.immersion.active)return;
  input((axis==='y'?distance:-distance)/step,dx,dy);
 },dy=>{s.velocity=0;dragSpeed=0;input(dy/(canvasInfo.w<761?180:250));lastInput=performance.now()},
 {start:()=>{s.dragging=true;s.velocity=0;dragSpeed=0;axis=null;pointer=null;lastInput=performance.now();playing(false);restorePreview()},end:(dragged,e)=>{s.dragging=false;if(dragged&&!reduced&&e.type!=='pointercancel')s.velocity=clamp(dragSpeed,-.0035,.0035);else s.velocity=0;pointer=null}});
 const clearCanvas=cleanup;cleanup=()=>{s.dragging=false;s.velocity=0;seekTimeline=null;timeReview=null;clearCanvas()};
 updateTimeCount();
}

function memoryCard(e){const a=cover(e);return `<button class="memory-card" data-memory="${e.id}">${a?`<img src="${a.thumb}" alt="${esc(e.title)}" loading="lazy">`:`<div class="empty-photo" style="height:235px">${esc(e.summary)}</div>`}<div class="card-content">${tag(e)}<h3>${esc(e.title)}</h3><div class="meta">${dateText(e.date)}${e.demo?' · 示例':''}</div><span class="card-action">打开记忆 ↗</span></div></button>`}
function cityMarkup(id){const p=placeOf(id);if(!p)return missingMarkup();const list=sorted(events.filter(e=>e.place===id));return `<section class="page"><a href="#world" class="back">← 回到 WORLD</a><div class="city-cover"><img src="${(assetById[p.cover]||sceneCover()).display}" alt="${esc(p.name)}示例素材"><div class="cover-caption"><div class="eyebrow">${p.en} / ${list.length} MOMENTS</div><h1>${esc(p.name)}</h1><p>地点连接回忆，日常和旅途都留在这里。</p></div></div><p class="demo-note">地图位置：${p.note}。照片来自你提供的文件夹；以下日期、标题和分类用于演示。</p><div class="section-head"><h2>在这里发生的故事</h2><button class="btn" id="cityToUs">在 US 看这些事件 ↗</button></div><div class="memory-grid">${list.map(memoryCard).join('')}</div></section>`}
function memoryMarkup(id){const e=byId(id);if(!e)return missingMarkup();const a=cover(e),p=placeOf(e.place),high=e.photos.filter(p=>p.level==='highlight'),normal=e.photos.filter(p=>p.level==='memory'),archive=e.photos.filter(p=>p.level==='archive');return `<section><div class="memory-opening">${a?`<img src="${a.display}" alt="${esc(e.title)}">`:''}<button class="back" id="memoryBack">← 返回${state.origin.startsWith('#time')?'时间光轨':state.origin.startsWith('#us')?'事件星图':state.origin.startsWith('#city')?'地点相册':'上一个视图'}</button><div><div class="eyebrow">A MOMENT WE KEEP / ${e.photos.length} PHOTOS</div><h1 class="memory-title">${esc(e.title)}</h1>${tag(e)}<span class="meta" style="margin-left:18px">${dateText(e.date)}${e.demo?' · 示例日期':''}</span></div></div><div class="memory-body"><div class="story"><div class="eyebrow">${e.demo?'示例概括':'记下这一刻'}<br><span class="meta">${e.kind==='piece'?'DAILY PIECE':'OUR MEMORY'}</span></div><p>${esc(e.summary)}</p></div>${e.demo?`<p class="demo-note">这些是你的真实照片。此处的日期按文件夹月份安排，事件名称、概括、分类和 First 标记是原型演示，待你确认；图片没有精确 GPS。</p>`:''}${e.photos.length?`<div class="section-head"><h2>精选 · Highlight</h2><span class="meta">点击照片展开</span></div><div class="photo-grid">${high.map(p=>photoButton(p.asset,e)).join('')}</div>${normal.length?`<div class="section-head"><h2>记忆 · Memory</h2><span class="meta">${normal.length} 张</span></div><div class="photo-grid">${normal.map(p=>photoButton(p.asset,e)).join('')}</div>`:''}${archive.length?`<div class="section-head"><h2>存档 · Archive</h2><span class="meta">${archive.length} 张 · 不进入封面与星点预览</span></div><div class="film">${archive.map(p=>photoButton(p.asset,e)).join('')}</div>`:''}`:`<div class="empty-state"><div class="eyebrow">A STAR WITHOUT A PHOTO</div><p>只记下一句话，也是一条完整的日常碎片。</p></div>`}<div class="memory-facts"><div><label>事件类型</label>${kindName(e)}</div><div><label>地点</label>${p?p.name+' · '+p.note:'无地点 · 在 TIME 和 US 展示'}</div><div><label>星图归属</label>${e.date.slice(0,4)} 年 · ${Number(e.date.slice(5,7))} 月${e.chapter?'<br>'+esc(e.chapter):''}</div></div><div class="related-actions"><button class="btn primary" id="memoryToTime">在 TIME 定位 ↗</button><button class="btn" id="memoryToUs">在 US 点亮这颗星 ↗</button>${p?`<a class="btn" href="#city/${p.id}">打开地点相册 ↗</a>`:''}<button class="btn" id="editMemory">编辑这段记忆</button></div></div></section>`}
function photoButton(a,e){return `<button class="photo-button" data-photo="${esc(a.id)}" data-photo-event="${e.id}" aria-label="放大照片 ${esc(a.name)}"><img src="${a.display}" alt="${esc(e.title)} · ${esc(a.name)}" loading="lazy"><span>↗ 放大查看</span></button>`}
function openPhoto(e,id){photoSet=e.photos.map(p=>p.asset);photoIndex=photoSet.findIndex(a=>a.id===id);showPhoto();$('#photoDialog').showModal()}
function showPhoto(){const a=photoSet[photoIndex];if(!a)return;$('#largePhoto').src=a.display;$('#largePhoto').alt=a.name;$('#photoTitle').textContent=a.name;$('#photoCounter').textContent=`${photoIndex+1} / ${photoSet.length}`;$('#prevPhoto').disabled=photoIndex===0;$('#nextPhoto').disabled=photoIndex===photoSet.length-1}
function missingMarkup(){return `<section class="page"><h1>这段记忆暂时找不到。</h1><a class="btn" href="#world">回到 WORLD</a></section>`}
function studioMarkup(){const total=events.reduce((n,e)=>n+e.photos.length,0);return `<section class="page"><div class="page-head"><div><div class="eyebrow">MEMORY STUDIO / MAKE ROOM FOR LIFE</div><h1>把日常，留成星星。</h1><p class="muted">一次旅行，或者昨天的夕阳。每条记录都是独立事件。</p></div><button class="btn primary" id="newMemory">＋ 导入照片</button></div><div class="studio-grid"><div class="studio-card"><h2>已有的事件 <span class="meta">${events.length} 条 / ${total} 张照片</span></h2>${[...events].reverse().map(e=>{const a=cover(e);return `<div class="studio-row">${a?`<img src="${a.thumb}" alt="${esc(e.title)}">`:`<span class="gold" style="width:75px;text-align:center;font-size:28px">✦</span>`}<div><strong>${esc(e.title)}</strong><small>${e.date} · ${kindName(e)} · ${e.demo?'演示':'本次新增'}</small></div><button class="btn" data-edit="${e.id}">编辑</button><button class="btn" data-view="${e.id}">查看 ↗</button></div>`}).join('')}</div><aside><div class="studio-card"><div class="eyebrow">DAILY PIECES</div><h2 style="margin-top:15px">今天，也值得记。</h2><p class="muted" style="font-size:14px;margin-bottom:20px">无需选择地点或上传照片。记下一句话，它会直接出现在时间线和星图里。</p><button class="btn primary" id="newText">＋ 只记一句话</button></div><p class="demo-note">当前页面是离线交互原型。新增和编辑只在本次打开期间保留，刷新后清除；不上传照片。</p></aside></div></section>`}
function startDraft(text=false,editId=null){if(state.immersion.active)closeSceneDrawer();const e=byId(editId),year=state.period.year==='all'?'2026':state.period.year;state.draft=e?{editId:e.id,step:1,textOnly:!e.photos.length,title:e.title,date:e.date,kind:e.kind,place:e.place||'',summary:e.summary,first:e.first,newCity:!!e.newCity,treasured:!!e.treasured,chapter:e.chapter||'',demo:e.demo,photos:e.photos.map(p=>({...p}))}:{step:text?1:0,textOnly:text,title:'',date:year+'-'+(state.period.mode==='month'?state.period.month:'10')+'-03',kind:text?'piece':'travel',place:'',summary:'',first:false,newCity:false,treasured:false,chapter:'',demo:false,photos:[]};goto('#import')}
function importMarkup(){const d=state.draft;if(!d)return missingMarkup();let content='';if(d.step===0)content=`<div class="drop-area" id="dropArea"><div class="eyebrow">01 / CHOOSE YOUR PHOTOS</div><h2>把照片带进来。</h2><p>选择或拖入照片，也可以先用已有素材体验整理。</p><button class="btn primary" id="chooseFiles">选择照片 ↗</button><input id="fileInput" type="file" accept="image/*" multiple class="hidden"><button class="btn" id="useSamples">使用 3 张示例</button></div><div class="asset-list">${d.photos.map((p,i)=>`<div class="asset-choice"><img src="${p.asset.thumb}" alt="${esc(p.asset.name)}"><p>${esc(p.asset.name)}</p><button class="btn" data-remove="${i}" style="margin-top:10px">移除</button></div>`).join('')}</div><p class="meta">图片只在浏览器内读取；不自动认定拍摄时间、地点或人物。</p>`;
 if(d.step===1)content=`<div class="form-grid"><div class="field wide"><label for="draftTitle">事件名称 *</label><input id="draftTitle" maxlength="60" placeholder="例如：昨天一起看夕阳" value="${esc(d.title)}"></div><div class="field"><label for="draftDate">发生日期 *</label><input id="draftDate" type="date" value="${d.date}"></div><div class="field"><label for="draftKind">事件类型</label><select id="draftKind"><option value="piece" ${d.kind==='piece'?'selected':''}>日常碎片 · 小小的一刻</option><option value="travel" ${d.kind==='travel'?'selected':''}>旅行事件 · 一段旅程</option></select></div><div class="field"><label for="draftPlace">地点（可留空）</label><select id="draftPlace"><option value="">无地点 · 只进入 TIME / US</option>${places.map(p=>`<option value="${p.id}" ${d.place===p.id?'selected':''}>${esc(p.name)}（示意点）</option>`).join('')}</select></div><div class="field" style="align-self:end;padding-bottom:10px"><label class="check"><input id="draftFirst" type="checkbox" ${d.first?'checked':''} style="width:18px;height:18px">标记为 First · 人生节点</label></div><div class="field wide memory-markers"><label class="check"><input id="draftNewCity" type="checkbox" ${d.newCity?'checked':''}>第一次到访这个地点（由我确认）</label><label class="check"><input id="draftTreasured" type="checkbox" ${d.treasured?'checked':''}>✧ 特别珍藏 · 让这颗星更亮</label></div><div class="field wide"><label for="draftChapter">旅次 / 生活阶段（选填）</label><input id="draftChapter" maxlength="50" value="${esc(d.chapter)}" placeholder="例如：第二次去海边 / 城市里的夏天"><small class="meta">地点可以相同，事件与所属章节各自保留。月份形成星群的时间层。</small></div><div class="field wide"><label for="draftSummary">想记住的一句话 *</label><textarea id="draftSummary" maxlength="800" placeholder="不用写得很完整，先留下当时的感觉。">${esc(d.summary)}</textarea></div></div><p class="demo-note">日常碎片与旅行使用同一个 Memory。没有照片或地点，也会拥有自己的时间节点和星星。</p>`;
 if(d.step===2)content=`<div class="eyebrow">03 / KEEP THE RIGHT WEIGHT</div><h2 style="font:30px var(--serif);margin:12px 0">每张照片，各有位置。</h2><p class="muted" style="font-size:14px">Highlight 用作封面；Memory 进入正文；Archive 收在底部，不进入预览。</p>${d.photos.length?`<div class="asset-list">${d.photos.map((p,i)=>`<div class="asset-choice"><img src="${p.asset.thumb}" alt="${esc(p.asset.name)}"><p>${esc(p.asset.name)}</p><select data-level="${i}" aria-label="${esc(p.asset.name)}的展示级别">${[['highlight','Highlight · 精选封面'],['memory','Memory · 正文'],['archive','Archive · 仅存档']].map(([v,t])=>`<option value="${v}" ${p.level===v?'selected':''}>${t}</option>`).join('')}</select></div>`).join('')}</div>`:`<div class="empty-state" style="margin-top:25px">这是纯文字碎片。你的这句话就是封面。</div>`}`;
 if(d.step===3)content=`<div class="review-box"><div class="eyebrow">READY TO BECOME A STAR</div><h2>${esc(d.title)}</h2><p>${esc(d.summary)}</p><dl><dt>发生日期</dt><dd>${d.date}</dd><dt>事件类型</dt><dd>${d.kind==='piece'?'日常碎片':'旅行事件'}${d.first?' · First':''}${d.newCity?' · 首次到访':''}${d.treasured?' · 珍藏':''}</dd><dt>旅次 / 生活阶段</dt><dd>${esc(d.chapter)||'未指定'}</dd><dt>地点</dt><dd>${placeOf(d.place)?.name||'无地点'}</dd><dt>照片分级</dt><dd>${d.photos.filter(p=>p.level==='highlight').length} 精选 / ${d.photos.filter(p=>p.level==='memory').length} 正文 / ${d.photos.filter(p=>p.level==='archive').length} 存档</dd><dt>展示位置</dt><dd>TIME ＋ US${d.place?' ＋ WORLD 地点相册':''}</dd></dl><p class="demo-note">点击后会在本次打开的原型中${d.editId?'更新事件':'新增一颗星'}；刷新页面后清除。</p></div>`;
 return `<section class="page"><div class="import-panel"><button class="back" id="cancelDraft">← 返回 Studio</button><div class="eyebrow">MEMORY STUDIO</div><h1>${d.editId?'编辑这段记忆。':d.textOnly?'只记一句话。':'让记忆有自己的位置。'}</h1><div class="steps">${['选择照片','写下事件','分级照片','确认成星'].map((s,i)=>`<div class="step ${d.step===i?'active':''}"><strong>0${i+1}</strong>${s}</div>`).join('')}</div>${content}<p class="validation" id="draftError" role="alert"></p><div class="wizard-actions"><button class="btn" id="draftPrev" ${d.step<1?'disabled':''}>← 上一步</button><button class="btn primary" id="draftNext">${d.step===3?(d.editId?'确认更新 ↗':'保存为一颗星 ↗'):'下一步 →'}</button></div></div></section>`}
function bindImport(){const d=state.draft;if(!d)return;$('#cancelDraft').onclick=()=>goto('#studio');function readForm(){if(d.step!==1)return;Object.assign(d,{title:$('#draftTitle').value.trim(),date:$('#draftDate').value,kind:$('#draftKind').value,place:$('#draftPlace').value,first:$('#draftFirst').checked,newCity:$('#draftNewCity').checked,treasured:$('#draftTreasured').checked,chapter:$('#draftChapter').value.trim(),summary:$('#draftSummary').value.trim()})}
 $('#draftPrev').onclick=()=>{readForm();d.step=Math.max(d.textOnly?1:0,d.step-1);render()};if(d.textOnly&&d.step===1)$('#draftPrev').disabled=true;
 $('#draftNext').onclick=()=>{readForm();let error='';if(d.step===0&&!d.photos.length)error='先选择至少一张照片，或回到 Studio 只记一句话。';if(d.step===1&&(!d.title||!d.date||!d.summary))error='请填写事件名称、有效日期和一句概括。';if(d.step===1&&d.newCity&&!d.place)error='首次到访需要先选择一个地点。';if(d.step===2&&d.photos.length&&!d.photos.some(p=>p.level==='highlight'))error='请选择至少一张 Highlight 作为封面。';if(error){$('#draftError').textContent=error;return}if(d.step<3){d.step++;render();return}const e={id:d.editId||'local-'+Date.now(),title:d.title,date:d.date,kind:d.kind,place:d.place||null,summary:d.summary,first:d.first,newCity:d.newCity,treasured:d.treasured,chapter:d.chapter,demo:d.demo,photos:d.photos.map(p=>({...p}))};if(d.editId)events=events.map(x=>x.id===d.editId?e:x);else events.push(e);state.period={...state.period,year:e.date.slice(0,4),mode:'year',type:'all'};state.selected=e.id;state.time.progress=filtered().findIndex(x=>x.id===e.id);state.draft=null;goto('#us');toast(d.editId?'记忆已更新，TIME 与 US 已同步。':'这条记录已经成为一颗星。刷新后会清除。')};
 if(d.step===0){$('#useSamples').onclick=()=>{d.photos=['IMG_2583','IMG_2257','IMG_3454'].map((id,i)=>({asset:assetById[id],level:i?'memory':'highlight'}));render()};$$('[data-remove]').forEach(b=>b.onclick=()=>{d.photos.splice(Number(b.dataset.remove),1);render()});const input=$('#fileInput');$('#chooseFiles').onclick=()=>input.click();input.onchange=()=>addFiles(input.files);$('#dropArea').ondragover=e=>{e.preventDefault();e.currentTarget.style.borderColor='#a6d7ee'};$('#dropArea').ondrop=e=>{e.preventDefault();addFiles(e.dataTransfer.files)};async function addFiles(files){for(const f of [...files]){if(!f.type.startsWith('image/'))continue;const url=URL.createObjectURL(f);try{await new Promise((resolve,reject)=>{const im=new Image();im.onload=()=>{const c=document.createElement('canvas'),scale=Math.min(1,1500/im.naturalWidth,1500/im.naturalHeight);c.width=im.naturalWidth*scale;c.height=im.naturalHeight*scale;c.getContext('2d').drawImage(im,0,0,c.width,c.height);const display=c.toDataURL('image/jpeg',.88);d.photos.push({asset:{id:'upload-'+Date.now()+'-'+d.photos.length,name:f.name,thumb:display,display,width:im.naturalWidth,height:im.naturalHeight},level:d.photos.length?'memory':'highlight'});resolve()};im.onerror=reject;im.src=url})}catch{toast('这张图片暂时无法读取：'+f.name)}finally{URL.revokeObjectURL(url)}}render()}}
 if(d.step===2)$$('[data-level]').forEach(s=>s.onchange=()=>d.photos[Number(s.dataset.level)].level=s.value);
}
function render(){cleanup();cleanup=()=>{};drawHits=[];state.hover=null;const hash=location.hash.replace(/^#/,'')||'world',[route,id]=hash.split('/');if(route==='studio'||route==='import'){location.href=manageURL();return}state.route=route;if(state.immersion.active&&!['time','us','memory','studio','import'].includes(route)){state.immersion.active=false;state.immersion.drawer=null;if(document.fullscreenElement)document.exitFullscreen().catch(()=>{})}syncImmersiveShell();$$('[data-nav]').forEach(a=>a.classList.toggle('active',a.dataset.nav===route||(route==='city'&&a.dataset.nav==='world')));if(sceneRoute(route)&&!state.immersion.active){$('#app').innerHTML=landingMarkup(route);$('#enterScene').onclick=()=>enterImmersive(route);scrollTo(0,0);return}$('#app').innerHTML=route==='world'?worldMarkup():route==='us'?usMarkup():route==='time'?timeMarkup():route==='city'?cityMarkup(id):route==='memory'?memoryMarkup(id):route==='activity'?activityMarkup(id):route==='studio'?studioMarkup():route==='import'?importMarkup():missingMarkup();$$('[data-nav]').forEach(a=>a.classList.toggle('active',a.dataset.nav===route||(route==='city'&&a.dataset.nav==='world')));if(sceneRoute(route)&&state.immersion.active)prepareImmersive();if(route==='world')bindWorld();if(route==='us')bindUs();if(route==='time')bindTime();if(route==='city'){ $$('[data-memory]').forEach(b=>b.onclick=()=>openMemory(b.dataset.memory));if($('#cityToUs'))$('#cityToUs').onclick=()=>{state.period.year='2026';state.period.mode='month';state.period.month=id==='nanjing'?'05':id==='graduation'?'06':'08';state.period.type='all';ensureSelection();enterImmersive('us')}}if(route==='memory'){const e=byId(id);if(e){$('#memoryBack').onclick=back;$('#memoryToTime').onclick=()=>locateMemory(id,'time');$('#memoryToUs').onclick=()=>locateMemory(id,'us');$('#editMemory').onclick=()=>startDraft(false,id);$$('[data-photo]').forEach(b=>b.onclick=()=>openPhoto(e,b.dataset.photo))}}if(route==='studio'){ $('#newMemory').onclick=()=>startDraft(false);$('#newText').onclick=()=>startDraft(true);$$('[data-edit]').forEach(b=>b.onclick=()=>startDraft(false,b.dataset.edit));$$('[data-view]').forEach(b=>b.onclick=()=>openMemory(b.dataset.view))}if(route==='import')bindImport();if(sceneRoute(route)&&state.immersion.active)bindImmersive();if(state.immersion.active&&!sceneRoute(route)){$('#app').insertAdjacentHTML('beforeend','<button class="btn reader-exit" id="readerExit">退出沉浸</button>');$('#readerExit').onclick=()=>leaveImmersive()}scrollTo(0,0)}
$('#scopeBtn').onclick=()=>$('#scopeDialog').showModal();$$('[data-close]').forEach(b=>b.onclick=()=>b.closest('dialog').close());$('#prevPhoto').onclick=()=>{photoIndex--;showPhoto()};$('#nextPhoto').onclick=()=>{photoIndex++;showPhoto()};document.addEventListener('keydown',e=>{if($('#photoDialog').open){if(e.key==='ArrowLeft'&&photoIndex>0){photoIndex--;showPhoto()}if(e.key==='ArrowRight'&&photoIndex<photoSet.length-1){photoIndex++;showPhoto()}return}if($('dialog[open]')||['INPUT','TEXTAREA','SELECT'].includes(document.activeElement.tagName))return;if(state.route==='time'&&e.key==='ArrowRight')$('#nextEvent')?.click();if(state.route==='time'&&e.key==='ArrowLeft')$('#prevEvent')?.click()});addEventListener('hashchange',()=>{if(['time','us'].includes(location.hash.slice(1))){const list=filtered();if(!list.some(e=>e.id===state.selected))ensureSelection();if(location.hash==='#time'){if(!state.time.restore)state.time.target=state.time.progress=Math.max(0,list.findIndex(e=>e.id===state.selected));state.time.restore=false}}render()});
// Exposes read-only review information for the offline prototype's verification.
window.OurVerseReview={get state(){return JSON.parse(JSON.stringify({route:state.route,period:state.period,selected:state.selected,world:state.world,us:state.us,time:state.time,immersion:state.immersion}))},get events(){return events.map(e=>({...e,photos:e.photos.map(p=>({id:p.asset.id,level:p.level}))}))},get hits(){return drawHits.map(n=>({id:n.id,x:n.x,y:n.y,scale:n.scale,places:n.places,photo:n.photo,anchor:n.anchor,label:n.label,radius:n.r}))},get size(){return canvasInfo?{w:canvasInfo.w,h:canvasInfo.h}:null},get ribbon(){return timeReview?JSON.parse(JSON.stringify(timeReview)):null},get constellation(){return usReview?JSON.parse(JSON.stringify(usReview)):null},get frames(){return frameNo}};


// 2.3: enter from a deliberate click, then let the scene fill the viewport.
function sceneRoute(route=state.route){return route==='time'||route==='us'}
function requestSceneFullscreen(){
 if(document.fullscreenElement||!document.documentElement.requestFullscreen)return;
 try{document.documentElement.requestFullscreen().catch(()=>{});}catch{/* Viewport immersion also works offline and on phones. */}
}
function enterImmersive(route){
 const s=state.immersion;
 if(!s.active){s.returnHash=location.hash||'#world';s.active=true;s.drawer=null}
 requestSceneFullscreen(); // Keep the original click's browser activation.
 if(location.hash==='#'+route)render();else goto('#'+route);
}
function leaveImmersive(returnToEntry=true){
 const s=state.immersion,hash=s.returnHash||'#time';
 s.active=false;s.drawer=null;state.time.playing=false;state.time.velocity=0;
 if(document.fullscreenElement)document.exitFullscreen().catch(()=>{});
 if(returnToEntry)goto(hash);else render();
}
function landingMarkup(route){
 const time=route==='time',list=filtered(),ids=[...new Set(list.flatMap(e=>e.photos.filter(p=>p.level==='highlight').map(p=>p.asset.id)))].slice(0,3);
 return `<section class="scene-entry ${time?'entry-time':'entry-us'}"><div class="entry-haze"></div><div class="entry-copy"><div class="eyebrow">${time?'02 / FOLLOW THE RIVER OF TIME':'03 / A CONSTELLATION OF US'}</div><h1>${time?'沿着时间，慢慢走。':'日子，长成星群。'}</h1><p>${time?'抓住一束光，回看一起经过的日子。':'每一次重逢、每一个小瞬间，都有自己的星。'}</p><button class="btn primary entry-launch" id="enterScene"><span aria-hidden="true">⤢</span>进入全屏${time?'时间光轨':'事件星图'}<span aria-hidden="true">↗</span></button><div class="entry-meta">${esc(periodText())} · ${list.length} 段记忆<br>${time?'拖动光轨，前往更早或更晚的时间':'立体爱心 · 360° 旋转 · 点星星回看记忆'}</div></div><div class="entry-art" aria-hidden="true"><svg viewBox="0 0 700 600" preserveAspectRatio="xMidYMid meet"><defs><filter id="entryGlow"><feGaussianBlur stdDeviation="4"/></filter><linearGradient id="entryStroke" x2="1" y2="1"><stop stop-color="#d6e6f1"/><stop offset=".5" stop-color="#e4c78d"/><stop offset="1" stop-color="#9180bb"/></linearGradient></defs>${time?'<path class="entry-path halo" d="M320 625 C700 490 170 475 270 350 S650 160 360 35"/><path class="entry-path" d="M320 625 C700 490 170 475 270 350 S650 160 360 35"/>':'<g class="entry-orbits"><path d="M350 490 C305 435 100 315 130 200 C155 90 295 100 350 205 C405 100 545 90 570 200 C600 315 395 435 350 490"/></g>'}<g class="entry-stars"><circle cx="300" cy="342" r="4"/><circle cx="452" cy="480" r="6"/><circle cx="415" cy="155" r="5"/><circle cx="170" cy="215" r="3"/><circle cx="510" cy="255" r="3"/><circle cx="355" cy="420" r="4"/></g></svg>${ids.map((id,i)=>`<img class="entry-photo entry-photo-${i}" src="${assetById[id].thumb}" alt="">`).join('')}<div class="entry-art-note">${time?'A WINDOW INTO OUR DAYS':'ONE MOMENT. ONE STAR.'}</div></div></section>`;
}
function immersionMarkup(){
 const time=state.route==='time';
 return `<div class="scene-hud"><div class="hud-left"><button class="btn hud-exit" id="leaveScene" title="退出沉浸 · Esc">← 退出</button><div class="hud-caption"><strong>${time?'TIME / 时间光轨':'US / 事件星图'}</strong><span>${esc(periodText())} · ${filtered().length} 段记忆</span></div></div><div class="hud-actions"><div class="scene-switch" aria-label="切换沉浸视图"><button class="btn ${time?'active':''}" data-scene="time" aria-pressed="${time}">TIME</button><button class="btn ${!time?'active':''}" data-scene="us" aria-pressed="${!time}">US</button></div><button class="btn" id="openTools" aria-haspopup="dialog">${time?'筛选与列表':'筛选与玩法'}</button><button class="btn" id="openDetail" aria-haspopup="dialog" ${filtered().length?'':'disabled'}>记忆详情</button><button class="icon-btn native-fullscreen ${document.fullscreenElement?'hidden':''}" id="nativeFullscreen" aria-label="进入浏览器全屏" title="进入浏览器全屏">⤢</button></div></div><div class="scene-legend"><span><i class="legend-dot travel"></i>旅行</span><span><i class="legend-dot"></i>日常</span><span class="legend-first"><i class="legend-dot first"></i>重要时刻</span></div><div class="scene-bottom ${time?'bottom-time':'bottom-us'}" id="sceneBottom"></div><div class="scene-hint">${time?'拖动光轨 · 滚轮浏览 · 点标题看记忆':'拖动旋转 · 滚轮 / 双指缩放 · 点标题看记忆'}</div><div class="hover-peek hidden" id="hoverPeek" role="status"></div><dialog class="scene-drawer tools-drawer" id="toolsDrawer" aria-labelledby="toolsTitle"><div class="drawer-head"><div><h2 id="toolsTitle">${time?'找到想回看的日子':'选择一片星空'}</h2><p>筛选与 ${time?'US':'TIME'} 同步</p></div><button class="icon-btn" data-drawer-close aria-label="收起筛选与玩法">×</button></div><div class="drawer-body" id="toolsBody"></div></dialog><dialog class="scene-drawer detail-drawer" id="detailDrawer" aria-labelledby="detailTitle"><div class="drawer-head"><h2 id="detailTitle">这一段记忆</h2><button class="icon-btn" data-drawer-close aria-label="收起记忆详情">×</button></div><div class="drawer-body" id="detailBody"></div></dialog>`;
}
function prepareImmersive(){
 if(state.route==='us')return;
 const section=$('.universe');section.insertAdjacentHTML('beforeend',immersionMarkup());
 const body=$('#toolsBody'),bottom=$('#sceneBottom');
 function move(selector,target=body){const node=$(selector,section);if(node)target.append(node)}
 move('.period-bar');move('.period-label');
 if(state.route==='time'){
  move('.time-tools',bottom);move('.time-progress',bottom);move('#playTime',bottom);
  move('.space-controls');move('.event-strip');
 }else{
  move('.zoom-control',bottom);move('#resetUs',bottom);move('#moveUs',bottom);
  move('.us-playbar');move('.space-controls');move('.orbit-caption');move('.orbit-footer');
 }
 move('#eventPanel',$('#detailBody'));
 $('.space-title',section)?.remove();$('.surface-hint',section)?.remove();
}
function closeSceneDrawer(){
 state.immersion.drawer=null;$$('.scene-drawer[open]').forEach(d=>d.close());
}
function openSceneDrawer(which){
 closeSceneDrawer();state.immersion.drawer=which;
 $('#hoverPeek')?.classList.add('hidden');
 if(which==='detail')updatePanel(state.selected);
 $('#'+(which==='tools'?'toolsDrawer':'detailDrawer'))?.showModal();
}
function previewPeek(e,show){
 const el=$('#hoverPeek');if(!el)return;
 if(!show||!e||state.immersion.drawer){el.classList.add('hidden');return}
 const a=cover(e),hit=drawHits.find(n=>n.id===e.id);
 el.innerHTML=`${a?`<img src="${a.thumb}" alt="">`:''}<div><strong>${esc(e.title)}</strong><small>${dateText(e.date)}</small><p>${esc(e.summary)}</p></div>`;
 const w=canvasInfo?.w||innerWidth,h=canvasInfo?.h||innerHeight;
 el.style.left=clamp((hit?.x||w/2)+24,12,Math.max(12,w-272))+'px';
 el.style.top=clamp((hit?.y||h/2)-122,118,Math.max(118,h-194))+'px';el.classList.remove('hidden');
}
function bindImmersive(){
 if(state.route==='us')return;
 $('#leaveScene').onclick=()=>leaveImmersive();
 $$('[data-scene]').forEach(b=>b.onclick=()=>{if(b.dataset.scene===state.route)return;closeSceneDrawer();goto('#'+b.dataset.scene)});
 $('#openTools').onclick=()=>openSceneDrawer('tools');$('#openDetail').onclick=()=>openSceneDrawer('detail');$('#nativeFullscreen').onclick=requestSceneFullscreen;
 $$('.scene-drawer').forEach(d=>{
  $('[data-drawer-close]',d).onclick=()=>closeSceneDrawer();
  d.oncancel=()=>{state.immersion.drawer=null};
  d.onclick=e=>{if(e.target===d){const r=d.getBoundingClientRect();if(e.clientX<r.left||e.clientX>r.right||e.clientY<r.top||e.clientY>r.bottom)closeSceneDrawer()}};
 });
 if(state.immersion.drawer)$('#'+(state.immersion.drawer==='tools'?'toolsDrawer':'detailDrawer')).showModal();
}
function syncImmersiveShell(){
 const active=state.immersion.active;
 document.body.classList.toggle('immersive',active);document.body.classList.toggle('immersive-reader',active&&!sceneRoute());
}
function initializeImmersion(){
 $$('[data-nav]').filter(a=>sceneRoute(a.dataset.nav)).forEach(a=>a.onclick=e=>{if(e.button||e.metaKey||e.ctrlKey||e.shiftKey||e.altKey)return;e.preventDefault();enterImmersive(a.dataset.nav)});
 document.addEventListener('fullscreenchange',()=>{
  const was=state.immersion.native;state.immersion.native=!!document.fullscreenElement;
  $('#nativeFullscreen')?.classList.toggle('hidden',!!document.fullscreenElement);
  if(was&&!document.fullscreenElement&&state.immersion.active&&!$('dialog[open]'))leaveImmersive();
 });
 document.addEventListener('keydown',e=>{
  if(e.key==='Escape'&&state.immersion.active&&!$('dialog[open]')){e.preventDefault();leaveImmersive()}
 });
}

function manageURL(hash=''){return '/manage'+(PROJECT==='demo'?'?project=demo':'')+hash}
function sceneCover(){return ASSETS.find(a=>events.some(e=>e.photos.some(p=>p.asset.id===a.id&&p.cover)))||ASSETS[0]||{thumb:'/placeholder.svg',display:'/placeholder.svg'}}
function shortDate(e){if(e.dateEnd)return collectionDate(e.date)+' — '+collectionDate(e.dateEnd);if(!e.date)return '待补时间';if(e.datePrecision==='year')return e.date+'年';if(e.datePrecision==='month')return Number(e.date.slice(5))+'月';return e.date.slice(5).replace('T',' ').replace('-',' / ')}
dateText=d=>d?d.replace('T',' ').replaceAll('-',' / '):'时间待补';
cover=e=>e?.photos.find(p=>p.cover)?.asset||e?.photos.find(p=>p.level==='highlight')?.asset||e?.photos.find(p=>p.level!=='archive')?.asset||null;
startDraft=(text=false,id=null)=>{location.href=manageURL('#memories?'+(id?'edit='+id:'new=1'))};
function periodContains(e,p){
 if(!e.date)return state.route!=='time'&&p.year==='all'&&p.mode==='year';
 const start=Date.parse(e.rangeStart),end=Date.parse(e.rangeEnd);
 const edge=(year,month)=>Date.parse(String(year).padStart(4,'0')+'-'+String(month).padStart(2,'0')+'-01T00:00:00+08:00');
 const overlap=(lo,hi)=>start<hi&&end>lo;
 if(p.mode==='custom'){const hi=new Date(p.to+'T00:00:00+08:00');hi.setUTCDate(hi.getUTCDate()+1);return overlap(Date.parse(p.from+'T00:00:00+08:00'),hi.getTime())}
 if(p.mode==='year')return p.year==='all'||overlap(edge(Number(p.year),1),edge(Number(p.year)+1,1));
 const years=p.year==='all'?Array.from({length:Number((e.dateEnd||e.date).slice(0,4))-Number(e.date.slice(0,4))+3},(_,i)=>Number(e.date.slice(0,4))-1+i):[Number(p.year)];
 return years.some(year=>{const month=p.mode==='quarter'?(Number(p.quarter)-1)*3+1:Number(p.month),next=month+(p.mode==='quarter'?3:1);return overlap(edge(year,month),edge(year+(next>12?1:0),next>12?next-12:next))});
}
filtered=function(){const p=state.period;return sorted(events.filter(e=>{
 if(!periodContains(e,p))return false;
 if(p.person&&p.person!=='all'&&(p.person==='together'?!FEED.people.filter(p=>['me','partner'].includes(p.role)).every(p=>e.people.includes(p.id)):!e.people.includes(p.person)))return false;
 if(p.activity&&p.activity!=='all'&&e.activityId!==p.activity)return false;
 return p.type==='all'||(p.type==='first'?e.first:e.kind===p.type);
}))};
locateMemory=function(id,route){const e=byId(id);if(!e)return;state.selected=id;const p=state.period;if(!filtered().some(x=>x.id===id)){p.year=e.date?e.date.slice(0,4):'all';p.mode='year';p.type='all';p.person='all';p.activity='all';}state.time.progress=Math.max(0,filtered().filter(x=>route!=='time'||x.date).findIndex(x=>x.id===id));state.time.restore=false;if(sceneRoute(route)&&!state.immersion.active)enterImmersive(route);else goto('#'+route);};
const baseToolbar=periodToolbar;
periodToolbar=function(){return baseToolbar()+`<div class="v1-filters"><label>参与者<select id="viewerPerson"><option value="all">全部参与者</option><option value="together" ${state.period.person==='together'?'selected':''}>我们一起</option>${FEED.people.map(p=>`<option value="${p.id}" ${state.period.person===p.id?'selected':''}>${esc(p.display_name)}</option>`).join('')}</select></label><label>所属活动<select id="viewerActivity"><option value="all">全部活动</option>${FEED.activities.map(a=>`<option value="${a.id}" ${state.period.activity===a.id?'selected':''}>${esc(a.title)}</option>`).join('')}</select></label><span class="meta">${state.route==='time'?'未知时间可在 US 全部年份与后台查看。':'全部年份含待补时间；粗日期保持原精度。'}</span></div>`};
const baseBindPeriod=bindPeriod;
bindPeriod=function(){baseBindPeriod();$('#viewerPerson').onchange=e=>{state.period.person=e.target.value;ensureSelection();render()};$('#viewerActivity').onchange=e=>{state.period.activity=e.target.value;ensureSelection();render()}};
emptyMarkup=function(){return filtered().length?'':`<div class="empty-space"><div class="eyebrow">THE NEXT STAR IS YOURS</div><h2>这一段，等一颗星。</h2><p>当前范围没有已发布记忆。保存草稿后，在后台确认并发布。</p><button class="btn" id="showAllYears">查看全部年份</button><button class="btn primary" id="newPiece">＋ 记一条记忆</button></div>`};
bindEmpty=function(){if($('#showAllYears'))$('#showAllYears').onclick=()=>{state.period.year='all';state.period.mode='year';state.period.type='all';state.period.person='all';state.period.activity='all';ensureSelection();render()};if($('#newPiece'))$('#newPiece').onclick=()=>startDraft(true)};
worldPreview=function(id){const p=placeOf(id),el=$('#worldPreview');if(!el)return;const a=p?(assetById[p.cover]||sceneCover()):sceneCover();el.innerHTML=`<img src="${a.thumb}" alt="${esc(p?.name||'记忆封面')}"><div class="world-preview-content"><div class="eyebrow">A PLACE, MANY MOMENTS</div><h2>${esc(p?.name||'把地图拉近。')}</h2><p class="meta">${esc(p?.note||'已确认地点与坐标会出现在地图；未知地点仍可在 TIME / US 浏览。')}</p>${p?`<button class="btn primary" id="openCity">打开地点相册 ↗</button><div class="map-list">${events.filter(e=>e.place===id).map(e=>`<button data-map-event="${e.id}">${esc(e.title)} ↗</button>`).join('')}</div>`:'<button class="btn primary" id="previewChina">查看中国省份 ↗</button>'}</div>`;if($('#openCity'))$('#openCity').onclick=()=>goto('#city/'+id);if($('#previewChina'))$('#previewChina').onclick=()=>setWorldTarget(105,34,2.6);$$('[data-map-event]').forEach(b=>b.onclick=()=>openMemory(b.dataset.mapEvent))};
focusPlace=function(id){const p=placeOf(id);if(!p)return;state.world.place=id;if(p.mapVisible)setWorldTarget(p.lon,p.lat,5.5);else toast('地点或坐标尚待确认；右侧仍可打开记忆。');$$('[data-place]').forEach(b=>b.classList.toggle('active',b.dataset.place===id));worldPreview(id)};
cityMarkup=function(id){const p=placeOf(id);if(!p)return missingMarkup();const list=sorted(events.filter(e=>e.place===id)),a=assetById[p.cover]||sceneCover();return `<section class="page"><a class="back" href="#world">← 回到 WORLD</a><div class="city-cover"><img src="${a.display}" alt="${esc(p.name)}"><div class="cover-caption"><div class="eyebrow">${list.length} MOMENTS</div><h1>${esc(p.name)}</h1><p>同一个地点，留下不同的日子。</p></div></div><p class="demo-note">${esc(p.note)}</p><div class="section-head"><h2>在这里发生的故事</h2><button class="btn" id="cityToUsV1">在 US 聚焦 ↗</button></div><div class="memory-grid">${list.map(memoryCard).join('')}</div></section>`};
memoryMarkup=function(id){const e=byId(id);if(!e)return missingMarkup();const a=cover(e),p=placeOf(e.place),groups=[['highlight','精选'],['memory','照片与故事'],['archive','存档']];return `<section><div class="memory-opening">${a?`<img src="${a.display}" alt="${esc(e.title)}">`:''}<button class="back" id="memoryBack">← 返回上一个视图</button><div><div class="eyebrow">A MOMENT WE KEEP / ${e.photos.length} PHOTOS</div><h1 class="memory-title">${esc(e.title)}</h1>${tag(e)}<span class="meta">${esc(dateText(e.date))}${e.dateEnd?' — '+esc(dateText(e.dateEnd)):''}${e.datePrecision==='month'?' · 记到这个月':e.datePrecision==='year'?' · 记到这一年':''}</span></div></div><div class="memory-body">${e.notes.some(n=>n.is_primary)?'':`<div class="story"><div class="eyebrow">THIS MOMENT</div><p>${esc(e.summary)}</p></div>`}${e.demo?'<p class="demo-note">独立演示库：照片为缩小副本，日期、人物、故事和标记仅用于体验。</p>':''}${e.notes.map(n=>`<div class="v1-story-note"><span class="meta">${esc(FEED.people.find(p=>p.id===n.author_id)?.display_name||'一段感想')}${n.is_primary?' · 主故事':''}</span><p>${esc(n.body).replaceAll('\n','<br>')}</p></div>`).join('')}${groups.map(([level,title])=>{const photos=e.photos.filter(p=>p.level===level);return photos.length?`<div class="section-head"><h2>${title}</h2><span class="meta">${photos.length} 张</span></div><div class="photo-grid">${photos.map(p=>`<figure>${photoButton(p.asset,e)}${p.caption?`<figcaption>${esc(p.caption)}${p.captionAuthorId?'<small class="meta">'+esc(FEED.people.find(person=>person.id===p.captionAuthorId)?.display_name||'')+'</small>':''}</figcaption>`:''}</figure>`).join('')}</div>`:''}).join('')}${!e.photos.length?'<div class="empty-state"><p>一句话，也是一颗完整的星。</p></div>':''}<div class="memory-facts"><div><label>参与者</label>${esc(e.people.map(id=>FEED.people.find(p=>p.id===id)?.display_name).filter(Boolean).join('、')||'尚未记录')}</div><div><label>地点</label>${esc(p?.name||'地点待补')}${p&&!e.locationConfirmed?' · 待确认':''}</div><div><label>所属活动 / 阶段</label>${e.activityId?`<a class="v1-inline-link" href="#activity/${e.activityId}">${esc(e.chapter)} ↗</a>`:esc(e.chapter)}</div></div>${e.milestones.length?`<div class="v1-milestones">${e.milestones.map(m=>`<span class="tag">${esc(m.label)}</span>`).join(' ')}</div>`:''}<div class="related-actions"><button class="btn primary" id="memoryToTime" ${!e.date?'disabled':''}>在 TIME 定位 ↗</button><button class="btn" id="memoryToUs">在 US 点亮这颗星 ↗</button>${p?`<a class="btn" href="#city/${p.id}">地点相册 ↗</a>`:''}<button class="btn" id="editMemory">编辑记忆 ↗</button></div></div></section>`};
const activityMarkup=function(id){const a=FEED.activities.find(a=>a.id===id);if(!a)return missingMarkup();const list=sorted(events.filter(e=>e.activityId===id)),ids=new Set(list.flatMap(e=>e.photos.map(p=>p.asset.id)));return `<section class="page"><a class="back" href="#collection">← 回到照片集</a><div class="v1-album-hero">${collectionPhoto(assetById[a.cover_asset_id]||cover(list[0]),a.title,true)}<div><div class="eyebrow">ONE ALBUM, MANY MOMENTS</div><h1>${esc(a.title)}</h1></div></div><div class="page-head"><div><div class="eyebrow">ONE JOURNEY, MANY MOMENTS</div><h2>这段时光</h2><p>${esc(a.description)}</p></div><a class="btn" href="${manageURL('#activities')}">管理活动 ↗</a></div><p class="meta">${esc(dateText(a.time_start||''))}${a.time_end?' — '+esc(dateText(a.time_end)):''} · ${list.length} 条已发布记忆 · ${ids.size} 张照片原件</p>${a.stops.length?'<p class="meta">相册章节 · 仅记到月份的章节顺序，不代表已确认的旅行路线。</p>':''}<div class="v1-stop-route">${a.stops.map(s=>`<div><span>${s.sequence_no}</span><strong>${esc(FEED.placeDirectory.find(p=>p.id===s.place_id)?.name||s.title||'停留站')}</strong><small>${esc(dateText(s.time_start||''))}</small></div>`).join('')}</div><div class="section-head"><h2>整段旅程的记忆</h2></div><div class="memory-grid">${list.map(memoryCard).join('')}</div></section>`};
const baseRender=render;
render=function(){baseRender();if(['activity','city'].includes(state.route))$$('[data-memory]').forEach(b=>b.onclick=()=>openMemory(b.dataset.memory));if($('#cityToUsV1'))$('#cityToUsV1').onclick=()=>{state.period.year='all';state.period.mode='year';state.us.focusPlace=byId(events.find(e=>e.place===location.hash.split('/')[1])?.id)?.cityId||location.hash.split('/')[1];ensureSelection();enterImmersive('us')};
 if($('#toolsBody')){const filters=$('.v1-filters');if(filters)$('#toolsBody').prepend(filters)}
 const brand=$('.brand small');if(brand)brand.textContent='V1';$('.studio-link').href=(typeof SESSION!=='undefined'&&SESSION.cloud)?'/capture':manageURL();
 document.title=(FEED.settings.title||'OurVerse')+' · Our moments, in orbit.';
 if(FEED.settings.title&&FEED.settings.title!=='OurVerse'){const text=[...$('.brand').childNodes].find(n=>n.nodeType===3);if(text)text.textContent=FEED.settings.title+' ';}

 const note=$('.prototype-note span');if(note){note.textContent=PROJECT==='demo'?'V1 · 独立演示库':'V1 · 我的记忆';if(FEED.settings.relationship_start){const parts=new Intl.DateTimeFormat('en',{timeZone:FEED.settings.display_timezone||'Asia/Shanghai',year:'numeric',month:'2-digit',day:'2-digit'}).formatToParts(new Date()),v=k=>Number(parts.find(p=>p.type===k).value),start=FEED.settings.relationship_start.split('-').map(Number),days=Math.floor((Date.UTC(v('year'),v('month')-1,v('day'))-Date.UTC(start[0],start[1]-1,start[2]))/86400000)+1;note.textContent+=days>0?' · 一起第 '+days+' 天':' · 从 '+FEED.settings.relationship_start+' 开始';}}

 if(PROJECT==='demo'&&!document.getElementById('demoViewerBadge')){const b=document.createElement('a');b.id='demoViewerBadge';b.href='/manage';b.className='v1-demo-badge';b.textContent='演示库 · 切回我的记忆 ↗';document.body.append(b)}
};
async function reloadFeed(){if(document.hidden||$('dialog[open]'))return;try{const data=await fetch('/api/v1/feed',{headers:{'X-OurVerse-Project':PROJECT}}).then(r=>r.json());if(JSON.stringify(data)!==JSON.stringify(FEED)){FEED=data;events=data.events;places.splice(0,places.length,...data.places);ASSETS.splice(0,ASSETS.length,...data.assets);for(const id of Object.keys(assetById))delete assetById[id];for(const a of data.assets)assetById[a.id]=a;ensureSelection();render();toast('已读取最新保存的记忆。')}}catch{}}
addEventListener('focus',reloadFeed);addEventListener('hashchange',reloadFeed);document.addEventListener('visibilitychange',reloadFeed);

// Photo-first library; dates preserve their original precision.
const collectionState={year:'all',type:'all',query:''};
function collectionDate(d){if(!d)return '时间未详';const p=d.split('T')[0].split('-');return p[0]+'年'+(p[1]?Number(p[1])+'月':'')+(p[2]?Number(p[2])+'日':'')}
function collectionPhoto(a,alt,hero=false){return a?`<img src="${hero?a.display:a.thumb}" alt="${esc(alt)}" ${hero?'fetchpriority="high"':'loading="lazy"'} decoding="async">`:''}
function collectionCard(e){const a=cover(e);return `<button class="c-memory" data-memory="${e.id}"><div class="c-image">${collectionPhoto(a,e.title)}<span>${e.photos.length} 张</span></div><div class="c-card-copy"><small>${esc(collectionDate(e.date))}${e.dateEnd?' — '+esc(collectionDate(e.dateEnd)):''}${e.cityName?' · '+esc(e.cityName):''}</small><h3>${esc(e.title)}</h3><p>${esc(e.notes[0]?.body||e.summary)}</p></div></button>`}
function collectionMatches(e){const c=collectionState;return (c.year==='all'||(c.year==='unknown'?!e.date:e.date.startsWith(c.year)))&&(!c.query||[e.title,e.summary,e.chapter,e.cityName,...e.notes.map(n=>n.body)].join(' ').toLowerCase().includes(c.query.toLowerCase()))}
function collectionResults(){
 const c=collectionState,selected=events.filter(collectionMatches),albums=FEED.activities.map(a=>({a,ms:selected.filter(e=>e.activityId===a.id)})).filter(x=>x.ms.length).sort((x,y)=>(y.a.time_start||'').localeCompare(x.a.time_start||''));
 const memories=selected.filter(e=>c.type!=='daily'||!e.activityId).sort((a,b)=>(b.date||'').localeCompare(a.date||''));
 const albumHTML=albums.map(({a,ms})=>{const photo=assetById[a.cover_asset_id]||cover(ms[0]);const n=new Set(ms.flatMap(e=>e.photos.map(p=>p.asset.id))).size;return `<a class="c-album" href="#activity/${a.id}"><div class="c-image">${collectionPhoto(photo,a.title)}<span>打开相册 ↗</span></div><div class="c-card-copy"><small>${esc(collectionDate(a.time_start))}${a.time_end?' — '+esc(collectionDate(a.time_end)):''}</small><h3>${esc(a.title)}</h3><p>${ms.length} 段记忆 · ${n} 张照片</p></div></a>`}).join('');
 const showAlbums=c.type==='all'||c.type==='albums',showMemories=c.type!=='albums';
 return `${showAlbums?`<div class="c-section-title"><h2>走过的地方，经历的时光</h2><span>${albums.length} 本相册</span></div><div class="c-albums">${albumHTML||'<p class="c-empty">这个范围还没有相册。</p>'}</div>`:''}${showMemories?`<div class="c-section-title"><h2>${c.type==='daily'?'平凡日子里的喜欢':'每一个值得留下的片刻'}</h2><span>${memories.length} 段记忆</span></div><div class="c-memories">${memories.map(collectionCard).join('')||'<p class="c-empty">换个关键词，或看看全部年份。</p>'}</div>`:''}`;
}
function bindCollectionCards(){$$('[data-memory]').forEach(b=>b.onclick=()=>openMemory(b.dataset.memory))}
function collectionMarkup(){
 const albums=[...FEED.activities].filter(a=>a.cover_asset_id).sort((a,b)=>(b.time_start||'').localeCompare(a.time_start||''));
 const custom=assetById[FEED.settings.home_cover_asset_id],source=custom?events.find(e=>e.photos.some(p=>p.asset.id===custom.id)):null;
 const lead=custom?null:albums[0],a=custom||(lead?assetById[lead.cover_asset_id]:cover(events[0]));
 const heroTitle=custom?(source?.title||'我们的照片'):(lead?.title||'我们的记忆'),heroDate=custom?source?.date:lead?.time_start;
 const years=[...new Set(events.filter(e=>e.date).map(e=>e.date.slice(0,4)))].sort().reverse();
 return `<section class="collection"><div class="c-hero">${collectionPhoto(a,heroTitle,true)}<div class="c-hero-shade"></div><div class="c-hero-copy"><div class="c-eyebrow">OURVERSE / THE DAYS WE KEEP</div><h1>世界很大。<br>还好，我们记得。</h1><p>走过山海，也珍藏每一个平凡的日子。</p><div class="c-hero-actions">${source?`<a href="#memory/${source.id}" class="btn primary">回看「${esc(source.title)}」 ↗</a>`:lead?`<a href="#activity/${lead.id}" class="btn primary">翻开「${esc(lead.title)}」 ↗</a>`:''}<a class="btn" href="#us">走进我们的星图 ✧</a></div></div><div class="c-hero-caption">${esc(heroTitle)}<span>${esc(collectionDate(heroDate))}</span></div></div>
 <div class="c-intro"><div><span class="c-eyebrow">A PERSONAL ATLAS</span><h2>把日子，慢慢翻回来。</h2></div><div class="c-stats"><span><b>${FEED.activities.length}</b> 本相册</span><span><b>${events.length}</b> 段记忆</span><span><b>${ASSETS.length}</b> 张照片</span></div></div>
 <div class="c-controls"><div class="c-tabs" role="group" aria-label="内容类型">${[['all','全部收藏'],['albums','旅行与相册'],['daily','日常碎片']].map(([v,n])=>`<button data-collection-type="${v}" class="${collectionState.type===v?'active':''}">${n}</button>`).join('')}</div><div class="c-search"><select id="collectionYear" aria-label="选择年份"><option value="all">全部年份</option>${years.map(y=>`<option ${collectionState.year===y?'selected':''}>${y}</option>`).join('')}<option value="unknown" ${collectionState.year==='unknown'?'selected':''}>时间未详</option></select><input id="collectionSearch" type="search" placeholder="寻找地点、相册或一句话…" aria-label="搜索记忆" value="${esc(collectionState.query)}"></div></div><div id="collectionResults">${collectionResults()}</div><footer class="c-footer">有些日期记不清，但那一刻一直都在。<br><small>按已知的年、月或日收藏 · 不确定的时间，留白也很好。</small></footer></section>`;
}
const renderBeforeCollection=render;
render=function(){
 if(location.hash!=='#collection'){renderBeforeCollection();return}
 cleanup();cleanup=()=>{};state.route='collection';state.immersion.active=false;state.immersion.drawer=null;
 if(document.fullscreenElement)document.exitFullscreen().catch(()=>{});
 syncImmersiveShell();$$('[data-nav]').forEach(a=>a.classList.toggle('active',a.dataset.nav==='collection'));
 $('#app').innerHTML=collectionMarkup();$('.studio-link').href=(typeof SESSION!=='undefined'&&SESSION.cloud)?'/capture':manageURL();
 const refresh=()=>{$('#collectionResults').innerHTML=collectionResults();bindCollectionCards()};
 $('#collectionSearch').oninput=e=>{collectionState.query=e.target.value;refresh()};
 $('#collectionYear').onchange=e=>{collectionState.year=e.target.value;refresh()};
 $$('[data-collection-type]').forEach(b=>b.onclick=()=>{collectionState.type=b.dataset.collectionType;$$('[data-collection-type]').forEach(x=>x.classList.toggle('active',x===b));refresh()});
 bindCollectionCards();document.title='OurVerse · 我们珍藏的日子';scrollTo(0,0);
};

const starView=createOurVerseStarView({
 state,esc,$,$$,project:PROJECT,username:SESSION.username,reduced,
 events:()=>events,filtered:()=>filtered(),placeOf,byId,cover,shortDate,colorOf,
 periodToolbar:()=>periodToolbar(),bindPeriod:()=>bindPeriod(),ensureSelection,
 render:()=>render(),selectEvent,openMemory,panelMarkup,leaveImmersive,goto,toast,
 initCanvas,drawDust,hits:()=>drawHits,setHits:points=>{drawHits=points},
 size:()=>canvasInfo,getCleanup:()=>cleanup,setCleanup:fn=>{cleanup=fn},
 publishReview:value=>{usReview=value}
});
initializeImmersion();
state.period.year='all';state.period.person='all';state.period.activity='all';
state.selected=events.find(e=>e.date)?.id||events[0]?.id||null;
if(!location.hash)history.replaceState(null,'','#collection');ensureSelection();render();
})();
