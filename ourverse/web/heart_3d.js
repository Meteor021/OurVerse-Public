/* Display geometry only: these 3D coordinates are never photo locations. */
(function (root) {
  'use strict';
  const clamp=(v,a,b)=>Math.max(a,Math.min(b,v));
  const fraction=v=>v-Math.floor(v);
  function heartOutline(t) {
    const s=Math.sin(t),c=Math.cos(t);
    return [16*s*s*s/18,-(13*c-5*Math.cos(2*t)-2*Math.cos(3*t)-Math.cos(4*t))/18];
  }
  function surface(t,radius,side) {
    const [x,y]=heartOutline(t);
    return {x:x*radius,y:y*radius,z:side*.70*Math.sqrt(Math.max(0,1-radius*radius)),side};
  }
  function candidate(i) {
    const t=2*Math.PI*fraction((i+.5)*.61803398875);
    const radius=Math.sqrt(.015+.985*fraction((i+.5)*.75487766625));
    return surface(t,radius,i%2===0?1:-1);
  }
  function distance2(a,b) {
    const dx=a.x-b.x,dy=a.y-b.y,dz=(a.z-b.z)*.55;
    return dx*dx+dy*dy+dz*dz;
  }
  function randomGenerator(seed=20261109) {
    return () => {
      seed=(seed+0x6D2B79F5)|0;
      let t=Math.imul(seed^seed>>>15,1|seed);
      t^=t+Math.imul(t^t>>>7,61|t);
      return ((t^t>>>14)>>>0)/4294967296;
    };
  }
  const random=randomGenerator();
  const dust=Array.from({length:1150},(_,i)=>{
    const t=random()*2*Math.PI,r=Math.sqrt(.008+.992*random());
    return {...surface(t,r,i%5===0?1:-1),size:random(),glint:random(),phase:random()*2*Math.PI};
  });
  function projector({yaw,pitch,zoom,bounds}) {
    const sy=Math.sin(yaw),cy=Math.cos(yaw),sp=Math.sin(pitch),cp=Math.cos(pitch);
    const width=bounds.right-bounds.left,height=bounds.bottom-bounds.top;
    const scale=Math.min(width*.48,height*.49)*zoom;
    const cx=(bounds.left+bounds.right)/2,cyScreen=(bounds.top+bounds.bottom)/2;
    return point => {
      const x=point.x*cy+point.z*sy,z=-point.x*sy+point.z*cy;
      const y=point.y*cp-z*sp,depth=point.y*sp+z*cp;
      const perspective=3.35/(3.35-depth);
      return {x:cx+x*scale*perspective,y:cyScreen+y*scale*perspective,z:depth,p:perspective};
    };
  }
  const project=(point,options)=>projector(options)(point);
  function facing(point,yaw) {
    return point.side*Math.cos(yaw)-point.x*.85*Math.sin(yaw);
  }
  function createField() {
    const candidates=[],nearest=[],used=new Set(),assigned=new Map();
    function ensure(count) {
      const desired=Math.max(1500,count*3);
      for(let i=candidates.length;i<desired;i++) {
        const p=candidate(i);candidates.push(p);
        let distance=Infinity;
        for(const slot of assigned.values())distance=Math.min(distance,distance2(p,candidates[slot]));
        nearest.push(distance);
      }
    }
    function recompute() {
      for(let i=0;i<candidates.length;i++) {
        nearest[i]=Infinity;
        for(const slot of assigned.values())nearest[i]=Math.min(nearest[i],distance2(candidates[i],candidates[slot]));
      }
    }
    function allocate(id) {
      let best=-1,score=-1;
      for(let i=0;i<candidates.length;i++) {
        if(used.has(i))continue;
        const p=candidates[i],value=nearest[i]+.018*(p.x*p.x+p.y*p.y)+p.z*.002;
        if(value>score){score=value;best=i}
      }
      if(best<0)throw Error('Heart surface has no free candidate');
      assigned.set(id,best);used.add(best);
      for(let i=0;i<candidates.length;i++)nearest[i]=Math.min(nearest[i],distance2(candidates[i],candidates[best]));
    }
    function sync(events) {
      const ids=events.map(e=>e.id),current=new Set(ids);
      let removed=false;
      for(const [id,slot] of assigned)if(!current.has(id)){assigned.delete(id);used.delete(slot);removed=true}
      ensure(ids.length);
      if(removed)recompute();
      for(const id of ids)if(!assigned.has(id))allocate(id);
      const result=new Map();
      for(const id of ids) {
        const anchor=candidates[assigned.get(id)];let dx=0,dy=0,dz=0;
        for(const otherId of ids) {
          if(otherId===id)continue;
          const other=candidates[assigned.get(otherId)];
          const vx=anchor.x-other.x,vy=anchor.y-other.y,vz=(anchor.z-other.z)*.65;
          const distance=Math.hypot(vx,vy,vz);
          if(distance>.001&&distance<.28){const force=(.28-distance)/.28;dx+=vx/distance*force;dy+=vy/distance*force;dz+=vz/distance*force*.3}
        }
        const magnitude=Math.hypot(dx,dy,dz),amount=Math.min(.043,magnitude*.014);
        result.set(id,{x:anchor.x+(magnitude?dx/magnitude*amount:0),
          y:anchor.y+(magnitude?dy/magnitude*amount:0),
          z:anchor.z+(magnitude?dz/magnitude*amount:0),side:anchor.side});
      }
      return result;
    }
    return {sync,count:()=>assigned.size};
  }
  const api={heartOutline,surface,candidate,project,projector,facing,createField,dust,clamp};
  if(typeof module==='object'&&module.exports)module.exports=api;
  else root.OurVerseHeart3D=api;
})(typeof window==='object'?window:globalThis);
