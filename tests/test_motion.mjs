import assert from 'node:assert/strict';
import {PoseBuffer} from '../static/motion.mjs';
const buffer=new PoseBuffer(80);
buffer.push({at:100,pos:[0]},'race1');buffer.push({at:150,pos:[1]},'race1');
assert.equal(buffer.sample(205).alpha,.5);
// A new packet doesn't restart interpolation from an old endpoint.
buffer.push({at:210,pos:[2]},'race1');
assert.equal(buffer.sample(205).alpha,.5);
assert.equal(buffer.sample(260).alpha,.5);
assert.equal(buffer.sample(1000).alpha,1);
buffer.push({at:1001,pos:[0]},'lobby');
assert.equal(buffer.frames.length,1);assert.equal(buffer.sample(1001).a.pos[0],0);
for(let i=0;i<100;i++)buffer.push({at:1100+i},'race2');
assert.ok(buffer.frames.length<=32);
console.log('Pose interpolation passed: jitter, packet arrivals, stalls, reset, bounded memory.');

const adaptive=new PoseBuffer(100,{adaptive:true});
let last=-Infinity;
for(let now=0;now<=2000;now+=10){
 // Deliver groups of three frames every 120 ms, as a jittery connection can.
 if(now%120===0){
  for(let j=0;j<3;j++)adaptive.push({at:now+j*40,arrived:now,pos:[now+j*40]},'run');
 }
 const {a,b,alpha}=adaptive.sample(now);
 const position=a.pos[0]+(b.pos[0]-a.pos[0])*alpha;
 assert.ok(position>=last,'playback must never rewind');last=position;
 assert.ok(alpha>=0&&alpha<=1,'never extrapolate joints');
}
assert.ok(adaptive.delay>=100&&adaptive.delay<=240);
const count=adaptive.frames.length;
adaptive.push({at:0,arrived:2100,pos:[0]},'run');
assert.equal(adaptive.frames.length,count,'ignore stale timestamps');
adaptive.push({at:0,arrived:2200,pos:[0]},'reset');
assert.equal(adaptive.sample(2200).a.pos[0],0);
console.log('Adaptive playback passed: burst delivery, monotonic playback, bounded delay, stale frames and reset.');

// Same network timeline, two playback roles: driving stays closer to live state.
const {playbackRole}=await import('../static/motion.mjs');
const room={phase:'running',players:[{id:'me',connected:true,model:'policy',status:'running'}]};
assert.equal(playbackRole(room,{id:'me'},true),'driver');
assert.equal(playbackRole(room,null,true),'spectator');
assert.equal(playbackRole(room,{id:'other'},true),'spectator');
assert.equal(playbackRole(room,{id:'me'},false),'spectator');
room.players[0].status='finished';assert.equal(playbackRole(room,{id:'me'},true),'spectator');
room.phase='countdown';assert.equal(playbackRole(room,{id:'me'},true),'driver');
room.phase='lobby';assert.equal(playbackRole(room,{id:'me'},true),'spectator');
const driver=new PoseBuffer(40,{adaptive:true,profile:'driver'});
const spectator=new PoseBuffer(120,{adaptive:true,profile:'spectator'});
let driverLag=[],spectatorLag=[];
const position=sample=>sample.a.pos[0]+(sample.b.pos[0]-sample.a.pos[0])*sample.alpha;
for(let now=0;now<=10000;now+=10){
 if(now%40===0){for(const b of [driver,spectator])b.push({at:now,arrived:now+30,pos:[now]},'race')}
 const x=position(driver.sample(now)),y=position(spectator.sample(now));
 if(now>8000){driverLag.push(now-x);spectatorLag.push(now-y)}
}
const mean=a=>a.reduce((x,y)=>x+y)/a.length;
assert.ok(mean(driverLag)<mean(spectatorLag)-50,'driving is measurably nearer live state');
assert.ok(driver.delay>=40&&driver.delay<=90);
assert.ok(spectator.delay>=120&&spectator.delay<=240);
// Mode changes preserve the cursor, and long gaps never extrapolate a pose.
let lastPosition=position(driver.sample(10000));
for(let now=10010;now<=14000;now+=10){
 if(now===10500)driver.setProfile('spectator');
 if(now===11500)driver.setProfile('driver');
 if(now%40===0&&!(now>12000&&now<13000))driver.push({at:now,arrived:now,pos:[now]},'race');
 const current=position(driver.sample(now));assert.ok(current>=lastPosition);assert.ok(current<=driver.frames.at(-1).at);lastPosition=current;
}
driver.clear();assert.equal(driver.sample(15000),null);
driver.push({at:50000,arrived:15000,pos:[50000]},'race');assert.equal(position(driver.sample(15000)),50000);
console.log(`Role profiles passed: steady driver lag ${mean(driverLag).toFixed(1)} ms vs spectator ${mean(spectatorLag).toFixed(1)} ms; role changes, reconnect reset, stall bounds.`);

const hidden=new PoseBuffer(40,{adaptive:true,profile:'driver'});
hidden.push({at:0,arrived:0,pos:[0]},'r');hidden.push({at:40,arrived:40,pos:[40]},'r');
hidden.sample(0);hidden.sample(100);const pausedPosition=position(hidden.sample(200));
assert.ok(position(hidden.sample(5000))>=pausedPosition,'returning from hidden tab without data must not rewind');
