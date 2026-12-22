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
 const time=route==='time',list=filtered(),ids=time?['IMG_2583','IMG_2257','IMG_3454']:['IMG_2626','IMG_2257','IMG_3183'];
 return `<section class="scene-entry ${time?'entry-time':'entry-us'}"><div class="entry-haze"></div><div class="entry-copy"><div class="eyebrow">${time?'02 / FOLLOW THE RIVER OF TIME':'03 / A CONSTELLATION OF US'}</div><h1>${time?'沿着时间，慢慢走。':'日子，长成星群。'}</h1><p>${time?'抓住一束光，回看一起经过的日子。':'每一次重逢、每一个小瞬间，都有自己的星。'}</p><button class="btn primary entry-launch" id="enterScene"><span aria-hidden="true">⤢</span>进入全屏${time?'时间光轨':'事件星图'}<span aria-hidden="true">↗</span></button><div class="entry-meta">${esc(periodText())} · ${list.length} 段记忆<br>${time?'拖动光轨，前往更早或更晚的时间':'拖动旋转 · 缩放星群 · 标题默认可见'}</div></div><div class="entry-art" aria-hidden="true"><svg viewBox="0 0 700 600" preserveAspectRatio="xMidYMid meet"><defs><filter id="entryGlow"><feGaussianBlur stdDeviation="4"/></filter><linearGradient id="entryStroke" x2="1" y2="1"><stop stop-color="#d6e6f1"/><stop offset=".5" stop-color="#e4c78d"/><stop offset="1" stop-color="#9180bb"/></linearGradient></defs>${time?'<path class="entry-path halo" d="M320 625 C700 490 170 475 270 350 S650 160 360 35"/><path class="entry-path" d="M320 625 C700 490 170 475 270 350 S650 160 360 35"/>':'<g class="entry-orbits"><ellipse cx="225" cy="225" rx="130" ry="82" transform="rotate(-22 225 225)"/><ellipse cx="470" cy="220" rx="125" ry="78" transform="rotate(22 470 220)"/><ellipse cx="350" cy="410" rx="133" ry="80" transform="rotate(-10 350 410)"/><path d="M120 250 Q260 130 310 225 M400 200 Q480 140 550 275 M240 430 Q360 300 455 430"/></g>'}<g class="entry-stars"><circle cx="300" cy="342" r="4"/><circle cx="452" cy="480" r="6"/><circle cx="415" cy="155" r="5"/><circle cx="170" cy="215" r="3"/><circle cx="510" cy="255" r="3"/><circle cx="355" cy="420" r="4"/></g></svg>${ids.map((id,i)=>`<img class="entry-photo entry-photo-${i}" src="${assetById[id].thumb}" alt="">`).join('')}<div class="entry-art-note">${time?'A WINDOW INTO OUR DAYS':'ONE MOMENT. ONE STAR.'}</div></div></section>`;
}
function immersionMarkup(){
 const time=state.route==='time';
 return `<div class="scene-hud"><div class="hud-left"><button class="btn hud-exit" id="leaveScene" title="退出沉浸 · Esc">← 退出</button><div class="hud-caption"><strong>${time?'TIME / 时间光轨':'US / 事件星图'}</strong><span>${esc(periodText())} · ${filtered().length} 段记忆</span></div></div><div class="hud-actions"><div class="scene-switch" aria-label="切换沉浸视图"><button class="btn ${time?'active':''}" data-scene="time" aria-pressed="${time}">TIME</button><button class="btn ${!time?'active':''}" data-scene="us" aria-pressed="${!time}">US</button></div><button class="btn" id="openTools" aria-haspopup="dialog">${time?'筛选与列表':'筛选与玩法'}</button><button class="btn" id="openDetail" aria-haspopup="dialog" ${filtered().length?'':'disabled'}>记忆详情</button><button class="icon-btn native-fullscreen ${document.fullscreenElement?'hidden':''}" id="nativeFullscreen" aria-label="进入浏览器全屏" title="进入浏览器全屏">⤢</button></div></div><div class="scene-legend"><span><i class="legend-dot travel"></i>旅行</span><span><i class="legend-dot"></i>日常</span><span class="legend-first"><i class="legend-dot first"></i>重要时刻</span></div><div class="scene-bottom ${time?'bottom-time':'bottom-us'}" id="sceneBottom"></div><div class="scene-hint">${time?'拖动光轨 · 滚轮浏览 · 点标题看记忆':'拖动旋转 · 滚轮 / 双指缩放 · 点标题看记忆'}</div><div class="hover-peek hidden" id="hoverPeek" role="status"></div><dialog class="scene-drawer tools-drawer" id="toolsDrawer" aria-labelledby="toolsTitle"><div class="drawer-head"><div><h2 id="toolsTitle">${time?'找到想回看的日子':'选择一片星空'}</h2><p>筛选与 ${time?'US':'TIME'} 同步</p></div><button class="icon-btn" data-drawer-close aria-label="收起筛选与玩法">×</button></div><div class="drawer-body" id="toolsBody"></div></dialog><dialog class="scene-drawer detail-drawer" id="detailDrawer" aria-labelledby="detailTitle"><div class="drawer-head"><h2 id="detailTitle">这一段记忆</h2><button class="icon-btn" data-drawer-close aria-label="收起记忆详情">×</button></div><div class="drawer-body" id="detailBody"></div></dialog>`;
}
function prepareImmersive(){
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
