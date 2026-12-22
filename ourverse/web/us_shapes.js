/* One 3D heart for US. Memory facts remain read-only; stars are display positions. */
(function () {
  'use strict';
  const G=window.OurVerseHeart3D;
  const clamp=(v,a,b)=>Math.max(a,Math.min(b,v));
  window.createOurVerseStarView=function(c) {
    const {state,esc,$,$$}=c,field=G.createField();
    // Retire the old local portrait preference; the new US has one shape.
    try{localStorage.removeItem('ourverse:constellation:v1:'+c.project+':'+(c.username||'local'))}catch{}
    const u={query:'',city:'all',treasured:false,showLabels:false,lines:true,
      moving:!c.reduced,positions:new Map()};
    let review=null;
    function matches(){
      const q=u.query.trim().toLocaleLowerCase();
      return c.filtered().filter(e=>(u.city==='all'||(e.cityId||e.place||'unplaced')===u.city)&&
        (!u.treasured||e.treasured)&&(!q||[e.title,e.summary,e.cityName,e.chapter,e.date,...(e.notes||[]).map(n=>n.body)].join(' ').toLocaleLowerCase().includes(q)));
    }
    function filterCount(){const p=state.period;return Number(p.year!=='all'||p.mode!=='year')+Number(p.type!=='all')+
      Number(p.person&&p.person!=='all')+Number(p.activity&&p.activity!=='all')+Number(u.city!=='all')+Number(u.treasured)+Number(!!u.query.trim())}
    function quickActive(id){const p=state.period;
      return id==='together'?p.person==='together':id==='treasured'?u.treasured:id==='all'?p.type==='all'&&p.person==='all'&&!u.treasured:p.type===id}
    function markup(){
      const p=state.period,all=c.events(),years=[...new Set(all.filter(e=>e.date).map(e=>e.date.slice(0,4)))].sort().reverse();
      const groups=new Map(all.map(e=>[e.cityId||e.place||'unplaced',e.cityName||c.placeOf(e.place)?.name||'地点未详']));
      return `<section class="universe us-universe us-shaped">
        <canvas id="spaceCanvas" role="img" aria-label="立体爱心星图，可拖动旋转 360 度。正反两面的亮星均可点开记忆。"></canvas>
        <div class="us-top"><div class="us-head"><div class="us-brand"><button class="us-back" id="leaveScene" aria-label="退出星图">←</button><span>OURVERSE <small>CONSTELLATIONS / US</small></span></div><div class="us-head-actions"><button class="us-text-button" data-scene="time">时间光轨 ↗</button><button class="us-icon-button" id="usFilters" aria-label="更多筛选" aria-haspopup="dialog">☷ <span>筛选</span><b id="usFilterCount">${filterCount()||''}</b></button></div></div>
        <div class="us-find"><label class="us-search"><span aria-hidden="true">⌕</span><input id="usQuery" type="search" value="${esc(u.query)}" placeholder="寻找一个瞬间、地点或一句话" aria-label="搜索星图记忆" autocomplete="off"></label><select id="usYear" aria-label="星图年份"><option value="all">所有年份</option>${years.map(y=>`<option value="${y}" ${p.year===y?'selected':''}>${y} 年</option>`).join('')}</select></div>
        <div class="us-quick" role="group" aria-label="快速筛选">${[['all','全部'],['together','我们一起'],['travel','旅行'],['piece','日常'],['treasured','珍藏']].map(([id,label])=>`<button data-us-filter="${id}" class="${quickActive(id)?'active':''}" aria-pressed="${quickActive(id)}">${label}</button>`).join('')}<button class="us-clear" id="usClear" ${filterCount()?'':'hidden'}>重置筛选 ×</button></div></div>
        <div class="us-heading"><span class="us-eyebrow">THE SHAPE OF OUR DAYS</span><h1>让回忆，有了心跳的形状。</h1><p id="usSummary" role="status"></p></div>
        <div class="us-spin-hint">拖动旋转 360° <span>·</span> 正反两面都能点亮记忆 <span>·</span> 滚轮或双指缩放</div>
        <div class="us-empty" id="usEmpty" hidden><h2>换个范围，找回那一刻。</h2><p>这里还没有符合筛选的已发布记忆。</p><button class="btn" id="usEmptyReset">查看全部记忆</button></div>
        <div id="usPeek" class="us-peek" hidden></div><div class="us-moment" id="usMoment"></div>
        <div class="us-bottom"><div class="us-heart-bar"><span class="us-heart-icon">♡</span><span class="us-heart-name">心动<small>3D NEBULA HEART</small></span><div class="us-heart-controls"><button id="usZoomOut" aria-label="缩小星图">−</button><output id="usZoomValue">1.0×</output><button id="usZoomIn" aria-label="放大星图">＋</button><button id="usFlip" aria-label="翻转爱心到另一面" title="翻转到另一面">↻</button><button id="usMotion" aria-label="切换星光动态" aria-pressed="${u.moving}" title="星光动态">✧</button><button id="usReset" aria-label="回到正面视角" title="回到正面视角">⌖</button></div></div><div class="us-footnote"><span><i class="us-dot gold"></i>旅行 <i class="us-dot blue"></i>日常 · 每颗亮星都是一段记忆</span><button id="usList" aria-haspopup="dialog">记忆清单 ↗</button></div></div>
        <dialog id="toolsDrawer" class="scene-drawer us-filter-drawer" aria-labelledby="toolsTitle"><div class="drawer-head"><div><h2 id="toolsTitle">回看哪一段时光？</h2><p>时间、类型和参与者与 TIME 同步</p></div><button class="icon-btn" data-us-close aria-label="关闭筛选">×</button></div><div class="drawer-body" id="toolsBody">${c.periodToolbar()}<label class="us-field">地点<select id="usCity"><option value="all">所有地点</option>${[...groups].map(([id,name])=>`<option value="${esc(id)}" ${u.city===id?'selected':''}>${esc(name)}</option>`).join('')}</select></label><div class="us-display-options"><label><input id="usLines" type="checkbox" ${u.lines?'checked':''}> 显示造型连线</label><label><input id="usLabels" type="checkbox" ${u.showLabels?'checked':''}> 显示记忆标题</label></div><div class="us-list-head"><h3>记忆清单</h3><small id="usListCount"></small></div><div id="usListItems"></div></div></dialog>
        <dialog id="detailDrawer" class="scene-drawer detail-drawer" aria-labelledby="detailTitle"><div class="drawer-head"><h2 id="detailTitle">这一段记忆</h2><button class="icon-btn" data-us-close aria-label="关闭记忆详情">×</button></div><div class="drawer-body"><aside class="event-panel" id="eventPanel"></aside></div></dialog>
      </section>`;
    }
    function bind(){
      const s=state.us;Object.assign(s,{layout:'heart-3d',moving:u.moving,zoom:1,yaw:.18,pitch:-.08});
      let list=[],targets=new Map(),from=new Map(),started=performance.now(),zoom=1,yaw=.18,pitch=-.08,spin=null,hovered=null,disposed=false;
      const scene=$('.us-shaped');
      function closeDialogs(){$$('dialog[open]',scene).forEach(d=>d.close());state.immersion.drawer=null}
      function open(which){closeDialogs();state.immersion.drawer=which;$('#'+(which==='tools'?'toolsDrawer':'detailDrawer')).showModal()}
      function openDetail(id){if(!list.some(e=>e.id===id))return;state.selected=id;c.selectEvent(id);$('#eventPanel').innerHTML=c.panelMarkup(c.byId(id));$('#openEvent').onclick=()=>c.openMemory(id);updateMoment();open('detail')}
      function updateMoment(){
        const e=list.find(e=>e.id===state.selected)||list[0];$('#usMoment').hidden=!e;
        if(!e){$('#usMoment').innerHTML='';return}state.selected=e.id;
        const photo=c.cover(e);
        $('#usMoment').innerHTML=`<button class="us-step" id="usPrevious" aria-label="上一段记忆">‹</button><button class="us-current" id="usCurrent">${photo?`<img src="${esc(photo.thumb)}" alt="" loading="lazy">`:'<span class="us-memory-mark">✦</span>'}<span><small>${esc(c.shortDate(e))}${e.cityName?' · '+esc(e.cityName):''}</small><strong>${esc(e.title)}</strong></span><i aria-hidden="true">↗</i></button><button class="us-step" id="usNext" aria-label="下一段记忆">›</button>`;
        $('#usCurrent').onclick=()=>openDetail(e.id);
        for(const [selector,delta] of [['#usPrevious',-1],['#usNext',1]])$(selector).onclick=()=>{const index=list.findIndex(e=>e.id===state.selected);state.selected=list[(index+delta+list.length)%list.length].id;updateMoment()};
      }
      function updateList(){
        $('#usListCount').textContent=list.length+' 段';
        $('#usListItems').innerHTML=list.map(e=>`<button class="us-list-item" data-us-memory="${esc(e.id)}"><i class="us-dot ${e.kind==='travel'?'gold':'blue'}"></i><span>${esc(e.title)}<small>${esc(c.shortDate(e))}${e.cityName?' · '+esc(e.cityName):''}</small></span><span>↗</span></button>`).join('')||'<p class="meta">没有符合筛选的记忆。</p>';
        $$('[data-us-memory]').forEach(b=>b.onclick=()=>openDetail(b.dataset.usMemory));
      }
      function manualYaw(now){if(!spin)return yaw;const t=clamp((now-spin.started)/850,0,1),ease=t*t*(3-2*t),value=spin.from+(spin.to-spin.from)*ease;if(t===1){yaw=spin.to;spin=null}return value}
      function rebuild(){
        list=matches();targets=field.sync(c.events());from=new Map(u.positions);started=performance.now();
        if(!list.some(e=>e.id===state.selected))state.selected=list[0]?.id||null;
        if(list.length<=3&&list.length){const side=targets.get(list[0].id)?.side;if(side===-1&&Math.cos(yaw)>.25){const now=performance.now();spin={from:manualYaw(now),to:manualYaw(now)+Math.PI,started:now}}}
        $('#usSummary').textContent=list.length+' 段记忆 · 立体心动';
        $('#usEmpty').hidden=!!list.length;$('#usFilterCount').textContent=filterCount()||'';$('#usClear').hidden=!filterCount();
        updateMoment();updateList();s.layout='heart-3d';
      }
      function clearFilters(){Object.assign(state.period,{year:'all',mode:'year',type:'all',person:'all',activity:'all'});u.query='';u.city='all';u.treasured=false;c.ensureSelection();c.render()}
      $('#leaveScene').onclick=()=>c.leaveImmersive();$('[data-scene="time"]').onclick=()=>{closeDialogs();c.goto('#time')};
      $('#usFilters').onclick=()=>open('tools');$('#usList').onclick=()=>{open('tools');$('#usListItems').scrollIntoView({block:'start',behavior:c.reduced?'instant':'smooth'})};
      $$('[data-us-close]').forEach(b=>b.onclick=()=>b.closest('dialog').close());
      $$('.scene-drawer',scene).forEach(d=>{d.onclose=()=>{if(!$('#toolsDrawer').open&&!$('#detailDrawer').open)state.immersion.drawer=null};d.onclick=e=>{if(e.target===d){const r=d.getBoundingClientRect();if(e.clientX<r.left||e.clientX>r.right||e.clientY<r.top||e.clientY>r.bottom)d.close()}}});
      c.bindPeriod();
      $('#usQuery').oninput=e=>{u.query=e.target.value;rebuild()};$('#usQuery').onkeydown=e=>{if(e.key==='Escape'&&u.query){u.query='';e.target.value='';rebuild()}};
      $('#usYear').onchange=e=>{state.period.year=e.target.value;state.period.mode='year';c.ensureSelection();c.render()};
      $$('[data-us-filter]').forEach(b=>b.onclick=()=>{const id=b.dataset.usFilter,p=state.period;
        if(id==='all'){p.type='all';p.person='all';u.treasured=false}else if(id==='together')p.person=p.person==='together'?'all':'together';
        else if(id==='treasured')u.treasured=!u.treasured;else p.type=p.type===id?'all':id;c.ensureSelection();c.render()});
      $('#usClear').onclick=clearFilters;$('#usEmptyReset').onclick=clearFilters;
      $('#usCity').onchange=e=>{u.city=e.target.value;rebuild()};$('#usLabels').onchange=e=>u.showLabels=e.target.checked;$('#usLines').onchange=e=>u.lines=e.target.checked;
      function setZoom(value){zoom=clamp(value,.65,2.2);s.zoom=zoom;$('#usZoomValue').textContent=zoom.toFixed(1)+'×'}
      $('#usZoomIn').onclick=()=>setZoom(zoom*1.15);$('#usZoomOut').onclick=()=>setZoom(zoom/1.15);
      $('#usReset').onclick=()=>{spin=null;yaw=.18;pitch=-.08;setZoom(1)};
      $('#usFlip').onclick=()=>{const now=performance.now(),value=manualYaw(now);yaw=value;spin={from:value,to:value+Math.PI,started:now}};
      $('#usMotion').onclick=()=>{u.moving=!u.moving;s.moving=u.moving;$('#usMotion').setAttribute('aria-pressed',u.moving)};
      rebuild();
      function pick(p){return p?[...c.hits()].sort((a,b)=>Math.hypot(p.x-a.x,p.y-a.y)-Math.hypot(p.x-b.x,p.y-b.y)).find(n=>Math.hypot(p.x-n.x,p.y-n.y)<=Math.max(n.r+9,13)):null}
      c.initCanvas((ctx,w,h,now)=>{
        c.drawDust(ctx,w,h,u.moving?now:0);
        const small=w<700,cr=$('#spaceCanvas').getBoundingClientRect(),head=$('.us-heading').getBoundingClientRect();
        const bottom=($('#usMoment').hidden||!$('#usMoment').getClientRects().length)?$('.us-bottom').getBoundingClientRect():$('#usMoment').getBoundingClientRect();
        const bounds={left:small?20:76,right:w-(small?20:76),top:head.bottom-cr.top+18,bottom:bottom.top-cr.top-24};
        const actualYaw=manualYaw(now)+(u.moving&&!c.reduced?Math.sin(now*.00024)*.13:0),actualPitch=pitch+(u.moving&&!c.reduced?Math.sin(now*.00017)*.035:0);
        s.yaw=actualYaw;s.pitch=actualPitch;
        const project=G.projector({yaw:actualYaw,pitch:actualPitch,zoom,bounds});
        const cx=(bounds.left+bounds.right)/2,cy=(bounds.top+bounds.bottom)/2,scale=Math.min(bounds.right-bounds.left,bounds.bottom-bounds.top)*.7;
        const haze=ctx.createRadialGradient(cx,cy,8,cx,cy,Math.max(1,scale));haze.addColorStop(0,'#a1648b20');haze.addColorStop(.38,'#84527513');haze.addColorStop(1,'#080e1900');ctx.fillStyle=haze;ctx.fillRect(0,0,w,h);
        ctx.save();ctx.beginPath();ctx.rect(0,bounds.top-8,w,Math.max(1,bounds.bottom-bounds.top+16));ctx.clip();
        if(u.lines)for(const side of [-1,1])for(const radius of [.28,.54,.77,.98]){
          ctx.beginPath();for(let i=0;i<=180;i++){const p=project(G.surface(i/180*Math.PI*2,radius,side));i?ctx.lineTo(p.x,p.y):ctx.moveTo(p.x,p.y)}
          ctx.strokeStyle=side*Math.cos(actualYaw)>0?'#f0bccb20':'#9ba7cd12';ctx.lineWidth=radius>.9?1:.6;ctx.stroke();
        }
        const dustStep=list.length>280?2:1,dust=[];
        for(let i=0;i<G.dust.length;i+=dustStep)dust.push({point:G.dust[i],screen:project(G.dust[i])});
        dust.sort((a,b)=>a.screen.z-b.screen.z);
        for(const {point,screen} of dust){const near=clamp((screen.z+.7)/1.4,0,1),pulse=u.moving&&!c.reduced?.90+.10*Math.sin(now*.0012+point.phase):1;
          const alpha=(.16+near*.57)*pulse,radius=(.4+point.size*.8+near*.3)*screen.p;
          ctx.fillStyle=point.glint>.93?`rgba(255,225,213,${alpha})`:near>.52?`rgba(239,186,199,${alpha})`:`rgba(161,177,210,${alpha})`;
          ctx.beginPath();ctx.arc(screen.x,screen.y,radius,0,Math.PI*2);ctx.fill()}
        const t=c.reduced?1:clamp((now-started)/900,0,1),ease=1-(1-t)**3;
        const points=list.map(e=>{const target=targets.get(e.id),old=from.get(e.id)||{x:target.x*.82,y:target.y*.82,z:target.z-.12};
          const p={x:old.x+(target.x-old.x)*ease,y:old.y+(target.y-old.y)*ease,z:old.z+(target.z-old.z)*ease,side:target.side};
          u.positions.set(e.id,p);const screen=project(p),face=G.facing(target,actualYaw);
          return {e,id:e.id,x:screen.x,y:screen.y,z:screen.z,p:screen.p,side:target.side,face,r:e.kind==='travel'?3.2:2.65}}).sort((a,b)=>a.z-b.z);
        const visible=points.filter(p=>p.face>.15);
        if(u.lines&&visible.length<=140)for(let i=0;i<visible.length;i++){
          const a=visible[i],near=visible.slice(i+1).map(b=>({b,d:Math.hypot(a.x-b.x,a.y-b.y)})).sort((x,y)=>x.d-y.d).slice(0,2);
          for(const {b,d} of near)if(d<70){ctx.strokeStyle=`rgba(234,184,198,${.04+(70-d)*.001})`;ctx.lineWidth=.65;ctx.beginPath();ctx.moveTo(a.x,a.y);ctx.lineTo(b.x,b.y);ctx.stroke()}
        }
        for(const point of points){const active=point.id===state.selected||point.id===hovered,visibility=clamp((point.face+.15)/.9,.07,1),r=(active?4.2:point.r)*point.p;
          const color=point.e.kind==='piece'?[184,205,241]:[255,217,203],glow=ctx.createRadialGradient(point.x,point.y,0,point.x,point.y,r*(active?9:7));
          glow.addColorStop(0,`rgba(${color.join(',')},${active?.58:.40})`);glow.addColorStop(.3,`rgba(${color.join(',')},${active?.19:.11})`);glow.addColorStop(1,'rgba(255,205,205,0)');
          ctx.globalAlpha=visibility;ctx.fillStyle=glow;ctx.beginPath();ctx.arc(point.x,point.y,r*(active?9:7),0,Math.PI*2);ctx.fill();
          ctx.globalAlpha=visibility*(u.moving&&!c.reduced?.91+.09*Math.sin(now*.0015+point.x):1);ctx.fillStyle=active?'#fffaf5':'#ffe8de';ctx.beginPath();ctx.arc(point.x,point.y,r,0,Math.PI*2);ctx.fill();ctx.globalAlpha=1;
          if(active&&visibility>.4){ctx.strokeStyle='#f8d6d5aa';ctx.lineWidth=.9;ctx.beginPath();ctx.arc(point.x,point.y,r+8,0,Math.PI*2);ctx.stroke()}
        }
        const labels=[];for(const p of u.showLabels?visible:visible.filter(p=>p.id===hovered)){
          ctx.font=`${small?10:11}px 'Microsoft YaHei',sans-serif`;ctx.textAlign='center';const title=p.e.title.length>20?p.e.title.slice(0,19)+'…':p.e.title;
          const tw=ctx.measureText(title).width,x=clamp(p.x,tw/2+12,w-tw/2-12),y=p.y+(p.y>cy?24:-20);
          ctx.fillStyle='#0a131fe6';ctx.fillRect(x-tw/2-7,y-12,tw+14,19);ctx.fillStyle='#d9d6cd';ctx.fillText(title,x,y+1);labels.push({id:p.id,title:p.e.title,x:x-tw/2-7,y:y-12,w:tw+14,h:19})}
        ctx.restore();c.setHits(visible.filter(p=>p.x>=bounds.left&&p.x<=bounds.right&&p.y>=bounds.top&&p.y<=bounds.bottom));
        review={layout:'heart-3d',bounds,labels,nodes:points.map(p=>({id:p.id,x:p.x,y:p.y,side:p.side,face:p.face})),
          visible:visible.map(p=>p.id),guidePoints:dust.length,query:u.query,city:u.city,yaw:actualYaw,front:points.filter(p=>p.side===1).length,back:points.filter(p=>p.side===-1).length};
        c.publishReview(review);
      },p=>{const point=pick(p);hovered=point?.id||null;$('#spaceCanvas').style.cursor=point?'pointer':'grab';const peek=$('#usPeek');peek.hidden=!point;
        if(point){peek.textContent=point.e.title+' · '+c.shortDate(point.e);peek.style.left=clamp(point.x,120,(c.size()?.w||innerWidth)-120)+'px';peek.style.top=(point.y-48)+'px'}
      },p=>{const point=pick(p);if(point)openDetail(point.id)},(dx,dy)=>{yaw+=dx*.007;pitch=clamp(pitch+dy*.005,-.42,.38);s.yaw=yaw;s.pitch=pitch},dy=>setZoom(zoom*Math.exp(-dy*.001)),
      {start:()=>{yaw=manualYaw(performance.now());spin=null}});
      const canvasCleanup=c.getCleanup();c.setCleanup(()=>{disposed=true;review=null;c.publishReview(null);canvasCleanup()});
      if(state.immersion.drawer==='tools')$('#toolsDrawer').showModal();else if(state.immersion.drawer==='detail'&&state.selected)openDetail(state.selected);
    }
    return {markup,bind,get review(){return review}};
  };
})();
