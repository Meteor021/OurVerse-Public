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
 const lead=albums[0],a=lead?assetById[lead.cover_asset_id]:cover(events[0]);
 const years=[...new Set(events.filter(e=>e.date).map(e=>e.date.slice(0,4)))].sort().reverse();
 return `<section class="collection"><div class="c-hero">${collectionPhoto(a,lead?.title||'我们的照片',true)}<div class="c-hero-shade"></div><div class="c-hero-copy"><div class="c-eyebrow">OURVERSE / THE DAYS WE KEEP</div><h1>世界很大。<br>还好，我们记得。</h1><p>走过山海，也珍藏每一个平凡的日子。</p><div class="c-hero-actions">${lead?`<a href="#activity/${lead.id}" class="btn primary">翻开「${esc(lead.title)}」 ↗</a>`:''}<a class="btn" href="#us">走进我们的星图 ✧</a></div></div><div class="c-hero-caption">${esc(lead?.title||'我们的记忆')}<span>${esc(collectionDate(lead?.time_start))}</span></div></div>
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
