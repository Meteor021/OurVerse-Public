const test=require('node:test'),assert=require('node:assert/strict');
const heart=require('../ourverse/web/heart_3d.js');
const memory=n=>Array.from({length:n},(_,i)=>({id:'memory-'+i}));
test('front and back share one stable heart',()=>{
  const field=heart.createField(),first=field.sync(memory(60));
  assert.equal(first.size,60);
  assert([...first.values()].some(p=>p.side===1));
  assert([...first.values()].some(p=>p.side===-1));
  const second=field.sync(memory(60));
  for(const [id,p] of first)assert.deepEqual(second.get(id),p);
});
test('new memories do not displace existing anchors',()=>{
  const field=heart.createField(),original=field.sync(memory(60)),added=field.sync(memory(500));
  assert.equal(added.size,500);
  for(const [id,p] of original){
    assert.equal(added.get(id).side,p.side);
    assert(Math.hypot(added.get(id).x-p.x,added.get(id).y-p.y,added.get(id).z-p.z)<.09);
  }
  assert.equal(field.sync(memory(60)).size,60);
});
test('turning halfway makes rear stars face the viewer',()=>{
  const front=heart.surface(.7,.6,1),back=heart.surface(.7,.6,-1);
  assert(heart.facing(front,0)>0);
  assert(heart.facing(back,Math.PI)>0);
  const bounds={left:0,right:800,top:0,bottom:600};
  for(const yaw of [0,Math.PI,2*Math.PI])for(const point of [front,back]){
    const p=heart.project(point,{yaw,pitch:0,zoom:1,bounds});
    assert(Number.isFinite(p.x)&&Number.isFinite(p.y));
  }
});
