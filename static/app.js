import {buildOriginalMeshes,makeOriginalDuck} from '/static/original-visual.mjs?v=20261202-original1';
import {reconnectDelay,ControlGate} from '/static/network.mjs?v=20261130-net1';
import * as THREE from '/static/vendor/three.module.js';
import {PoseBuffer,playbackRole} from '/static/motion.mjs?v=20261202-buffers1';
import {decodeState} from '/static/wire.mjs?v=20261202-quat2';
import {PoseStream} from '/static/pose-stream.mjs?v=20261202-quat2';
const elements=new Map();
const $=id=>{if(!elements.has(id))elements.set(id,document.getElementById(id));return elements.get(id)};
const VALID_ROOMS=['room-1','room-2',...Array.from({length:25},(_,i)=>`solo-${i+1}`)];
function roomInfo(id){
 if(id==='room-1')return {name:'3 人对战房 1',track:'VERSUS 01',max:3,solo:false};
 if(id==='room-2')return {name:'3 人对战房 2',track:'VERSUS 02',max:3,solo:false};
 const m=id.match(/^solo-(\d+)$/);
 const n=m?m[1].padStart(2,'0'):'01';
 return {name:`单人房 ${n}`,track:`SOLO ${n}`,max:1,solo:true};
}
function resolveRoom(){
 const m=location.pathname.match(/^\/room\/([^/]+)/);
 const r=(m&&m[1])||new URLSearchParams(location.search).get('room');
 return VALID_ROOMS.includes(r)?r:'room-1';
}
function identityKey(room){return 'duck-player:'+room}
function loadIdentity(room){const stored=sessionStorage.getItem(identityKey(room))||(room==='room-1'?sessionStorage.getItem('duck-player'):null);return JSON.parse(stored||'null')}
let currentRoom=resolveRoom(), currentMeta=roomInfo(currentRoom), identity=loadIdentity(currentRoom), adminToken=sessionStorage.getItem('duck-admin-token')||'', state=null, socket, view='follow', geometry=null;
const laneY=lane=>currentMeta.solo?0:(lane-1)*1.1;
const ducks=new Map(), keys=new Set(); let toastTimer;
function toast(message){$('toast').textContent=message;$('toast').hidden=false;clearTimeout(toastTimer);toastTimer=setTimeout(()=>$('toast').hidden=true,5000)}
function roomQuery(path){return path+(path.includes('?')?'&':'?')+'room='+encodeURIComponent(currentRoom)}
async function api(path,body,headers={}){const r=await fetch('/api/'+roomQuery(path),{method:'POST',headers:{...(identity?{'Authorization':'Bearer '+identity.token}:{}),...(body instanceof ArrayBuffer?{}:{'Content-Type':'application/json'}),...headers},body:body instanceof ArrayBuffer?body:JSON.stringify(body)});if(!r.ok)throw Error(await r.text());return r.json()}
async function adminKick(playerId){const r=await fetch('/api/'+roomQuery('admin/kick'),{method:'POST',headers:{'Content-Type':'application/json','X-Admin-Token':adminToken},body:JSON.stringify({id:playerId})});if(!r.ok)throw Error(await r.text());return r.json()}
function handle(fn){return async()=>{try{await fn()}catch(e){toast(e.message)}}}
function disconnect(){clearTimeout(reconnectTimer);const prev=socket;socket=null;if(prev)prev.close();$('dot').classList.remove('online');$('connection').textContent='加入房间后连接';}
function saveIdentity(value){identity=value;if(value)sessionStorage.setItem(identityKey(currentRoom),JSON.stringify(value));else{sessionStorage.removeItem(identityKey(currentRoom));if(currentRoom==='room-1')sessionStorage.removeItem('duck-player');if(!adminToken)disconnect()}updatePanels();updatePlayback()}
function updateAdminBar(){$('admin-bar').hidden=!adminToken}
async function verifyAdmin(){
 if(!adminToken){updateAdminBar();return}
 try{
  const r=await fetch('/api/admin/verify',{headers:{'X-Admin-Token':adminToken},cache:'no-store'});
  if(!r.ok){adminToken='';sessionStorage.removeItem('duck-admin-token')}
 }catch{}
 updateAdminBar();
}
$('admin-exit').onclick=()=>{
 adminToken='';sessionStorage.removeItem('duck-admin-token');updateAdminBar();
 if(!identity){disconnect();pollPreJoinState()}
 if(state)renderUI(state);
 toast('已退出管理员模式');
};
function updatePanels(){
 const full=state&&(state.phase!=='lobby'||state.players.length>=(state.max_players||currentMeta.max));
 const blocked=!identity&&!adminToken&&full;
 $('full-panel').hidden=!blocked;
 $('join-panel').hidden=!!identity||full;
 $('player-panel').hidden=!identity;
}
function updateRoomChrome(){
 $('room-title').textContent=currentMeta.name;
 $('track-room').textContent=currentMeta.track;
 $('count').textContent=`0 / ${currentMeta.max}`;
 document.title=`DUCK / RACE · ${currentMeta.name}`;
}
$('join').onclick=handle(async()=>{saveIdentity(await api('join',{name:$('nickname').value}));connect();});
$('nickname').onkeydown=e=>{if(e.key==='Enter')$('join').click()};
$('leave').onclick=handle(async()=>{await api('action',{op:'leave'});saveIdentity(null);pollPreJoinState()});
async function loadModel(builtin){if(!identity)return;const file=$('model-file').files[0];if(!builtin&&(!file||file.size>32*1024*1024))throw Error('请选择不超过 32 MB 的 ONNX 文件');$('model-status').textContent='正在检查模型并建立仿真，请稍候…';$('builtin').disabled=true;$('ready').disabled=true;try{await api('model'+(builtin?'?builtin=1':''),builtin?{}:await file.arrayBuffer(),builtin?{}:{'X-Policy-Contract':'microduck-61-v1','X-Model-Name-Encoded':encodeURIComponent('自训 / '+file.name)});await fetchGeometry();toast('模型已就绪，可以准备比赛')}finally{$('builtin').disabled=false;$('model-status').textContent='请查看选手列表中的模型状态'}}
$('builtin').onclick=handle(()=>loadModel(true));$('model-file').onchange=handle(async()=>{try{await loadModel(false)}finally{$('model-file').value=''}});
for(const op of ['ready','start','reset'])$(op).onclick=handle(()=>api('action',{op}));
$('share').onclick=handle(async()=>{const url=`${location.origin}/room/${currentRoom}`;try{await navigator.clipboard.writeText(url);toast(`已复制${currentMeta.name}邀请链接`)}catch{toast('将网址发送给朋友：'+url)}});
let speedKey='',reverseSpeedKey='';
$('save-model-speed').onclick=handle(async()=>{await api('action',{op:'speed',max_speed:Number($('model-max-speed').value)});toast('最大指令速度已更新')});
$('save-reverse-speed').onclick=handle(async()=>{await api('action',{op:'reverse_speed',reverse_speed:Number($('reverse-speed').value)});toast('后退速度已更新，需重新准备比赛')});
function syncModelSpeed(me,s){
 const reverse=me?.reverse_speed??.35;
 const reverseKey=JSON.stringify([me?.id,reverse]);
 if(reverseKey!==reverseSpeedKey){reverseSpeedKey=reverseKey;$('reverse-speed').value=reverse.toFixed(2)}
 $('reverse-speed').disabled=!me?.model||s.phase!=='lobby';
 $('save-reverse-speed').disabled=!me?.model||s.phase!=='lobby';
 const max=me?.max_speed??.6;
 const key=JSON.stringify([me?.id,me?.model,max,me?.speed_source]);
 if(key!==speedKey){speedKey=key;$('throttle').max=max;$('throttle').value=max;$('throttle-value').textContent=max.toFixed(2)+' m/s';$('model-max-speed').value=max.toFixed(2)}
 $('model-max-speed').disabled=!me?.model||s.phase!=='lobby';
 $('save-model-speed').disabled=!me?.model||s.phase!=='lobby';
 $('speed-source').textContent=me?.speed_source==='metadata'?'上限来自模型元数据':me?.speed_source==='manual'?'已使用手动设置的模型上限':'模型未提供上限，当前默认 0.60 m/s，可手动修改';
}
$('throttle').oninput=()=>$('throttle-value').textContent=Number($('throttle').value).toFixed(2)+' m/s';
const statusNames={waiting:'等待准备',running:'比赛中',finished:'已冲线',timeout:'超时',error:'模型执行异常'};
let podiumKey='';
function renderPodium(s){
 const key=JSON.stringify(s.records||[]);if(key===podiumKey)return;podiumKey=key;
 const records=s.records||[];
 $('podium-status').textContent=records.length?'历史最快完赛纪录 · 永久保存':'等待首个完赛纪录';
 for(let i=0;i<6;i++){
  const record=records[i];
  $('top-name-'+i).textContent=record?.name||'虚位以待';
  $('top-name-'+i).title=record?.name||'';
  $('top-score-'+i).textContent=record?record.finish.toFixed(2)+' s':'—';
  $('top-detail-'+i).textContent=record?'5 米全程 · 完赛用时':'暂无完赛纪录';
  $('top-progress-'+i).style.width=record?'100%':'0%';
 }
}
function renderUI(s){renderPodium(s);updatePanels();const maxP=s.max_players||currentMeta.max;const me=s.players.find(p=>p.id===identity?.id);syncModelSpeed(me,s);$('count').textContent=`${s.players.length} / ${maxP}`;$('phase').textContent=({lobby:'等待准备',countdown:'发车倒计时',running:'比赛进行中',finished:'比赛结束'})[s.phase];$('clock').textContent=`${Math.floor(s.time/60).toString().padStart(2,'0')}:${(s.time%60).toFixed(2).padStart(5,'0')}`;$('host-panel').hidden=!identity||s.host!==identity.id;$('start').disabled=s.phase!=='lobby'||!s.players.every(p=>p.ready&&p.connected);$('reset').disabled=s.phase==='lobby';$('ready').disabled=s.phase!=='lobby'||!me?.model;$('builtin').disabled=s.phase!=='lobby';$('model-file').disabled=s.phase!=='lobby';$('ready').textContent=me?.ready?'已准备 · 取消准备':'准备比赛';$('myname').textContent=me?.name||'';$('model-label').textContent=me?.model||'选择 .onnx 文件，最大 32 MB';$('speed').textContent=(me?.speed||0).toFixed(2);$('distance').textContent=Math.max(0,me?.pos?.[0]||0).toFixed(2);$('performance').textContent=s.rtf<.85?`仿真负载高 ×${s.rtf.toFixed(2)}`:'实时仿真';$('announcement').textContent=s.phase==='countdown'?`${Math.ceil(s.countdown)} · 准备出发`:s.phase==='finished'?'本轮结束 · 查看右侧成绩':s.phase==='running'?(me&&me.status!=='running'?statusNames[me.status]:me?.fallen?'摔倒 · 计时继续，可继续控制':''):s.players.length?'加载策略，准备起跑':'加入房间，唤醒你的鸭子';
 renderRoster(s);
}
const roster=new Map();
function renderRoster(s){
 const board=$('leaderboard');
 for(const [id,r]of roster){if(!s.players.some(p=>p.id===id)){r.row.remove();roster.delete(id)}}
 if(!s.players.length){if(!board.querySelector('.empty')){const e=document.createElement('p');e.className='empty';e.textContent='赛道已就绪，等待第一位选手。';board.append(e)}return}
 board.querySelector('.empty')?.remove();
 s.players.forEach((p,i)=>{
  let r=roster.get(p.id);
  if(!r){
   const node=(tag,cls)=>{const n=document.createElement(tag);n.className=cls;return n};
   r={row:node('div','player'),rank:node('span','rank'),avatar:node('span','avatar'),info:node('div','player-info'),name:node('div','player-name'),sub:node('div','player-status'),score:node('div','player-score'),value:node('span',''),label:node('small',''),kick:node('button','kick')};
   r.avatar.textContent='D';r.kick.textContent='踢出';r.kick.onclick=handle(async()=>{if(adminToken)await adminKick(p.id);else await api('action',{op:'kick',id:p.id});toast('已踢出该玩家')});r.info.append(r.name,r.sub);r.score.append(r.value,r.label);r.row.append(r.rank,r.avatar,r.info,r.score,r.kick);roster.set(p.id,r);
  }
  const put=(node,text)=>{if(node.textContent!==text)node.textContent=text};
  put(r.rank,String(i+1));r.avatar.style.background=p.color;
  put(r.name,p.name+(p.id===s.host?' · 房主':'')+(p.id===identity?.id?' · 你':''));
  put(r.sub,!p.connected?'已断线':s.phase==='lobby'?(p.ready?'已准备':p.model?'模型已加载':'待加载模型'):p.status==='running'&&p.fallen?'摔倒 · 继续比赛':statusNames[p.status]);
  put(r.value,p.finish!==null?p.finish.toFixed(2)+' s':Math.max(0,p.pos?.[0]||0).toFixed(2)+' m');put(r.label,`赛道 ${p.lane+1}`);
  r.kick.hidden=!(adminToken||(identity?.id===s.host&&p.id!==s.host));
  if(board.children[i]!==r.row)board.insertBefore(r.row,board.children[i]||null);
 });
}
let activePlayback='';
function updatePlayback(connected=socket?.readyState===1){
 const role=playbackRole(state,identity,connected);
 for(const duck of ducks.values())duck.buffer.setProfile(role);
 if(role!==activePlayback){
  activePlayback=role;$('playback-mode').textContent=role==='driver'?'驾驶 · 低延迟':'观战 · 平滑';
  $('playback-mode').title=role==='driver'?'画面缓冲约 40–90 ms，优先操作响应':'画面缓冲约 120–240 ms，优先吸收网络抖动';
 }
}
let lastUI=0,lastPhase='';
function renderState(s){
 state=s;
 const now=performance.now();
 if(now-lastUI>=100||s.phase!==lastPhase){renderUI(s);lastUI=now;lastPhase=s.phase}
 for(const [id,duck]of ducks){if(!s.players.some(p=>p.id===id&&p.model)){scene.remove(duck.group);duck.dispose();duck.ring.geometry.dispose();duck.ring.material.dispose();ducks.delete(id)}}
 if(s.players.some(p=>p.model)&&!geometry)fetchGeometry().catch(e=>toast(e.message));
 for(const p of s.players){if(!p.renderPose||!geometry)continue;let duck=ducks.get(p.id);if(!duck){duck=makeDuck(p);ducks.set(p.id,duck)}duck.buffer.push(p.renderPose,`${s.race}:${s.phase}`);duck.lane=p.lane;}
 updatePlayback();
}
const poseStream=new PoseStream(data=>{attempt=0;renderState(data)},{failed:()=>{socket?.close();toast('画面处理线程已恢复为兼容模式，正在重新同步')}});
const controlGate=new ControlGate();
let reconnectTimer=null,attempt=0,lastReceived=0,lastPing=0,pendingPing=null,rtt=null;
async function pollPreJoinState(){
 if(identity||adminToken)return;
 try{
  const r=await fetch('/api/'+roomQuery('state'),{cache:'no-store'});
  if(!r.ok)return;
  const s=await r.json();
  state=s;renderUI(s);
  const blocked=s.phase!=='lobby'||s.players.length>=(s.max_players||currentMeta.max);
  $('connection').textContent=blocked?'房间已满 · 不支持观战':'加入房间后连接';
 }catch{}
}
function connect(){
 clearTimeout(reconnectTimer);
 if(!identity?.token&&!adminToken){pollPreJoinState();return}
 if(!navigator.onLine)return;
 if(socket && (socket.readyState===0||socket.readyState===1))return;
 const qs=new URLSearchParams({room:currentRoom,format:'packed-v2'});
 if(identity?.token)qs.set('token',identity.token);
 if(adminToken)qs.set('admin_token',adminToken);
 const ws=new WebSocket(`${location.protocol==='https:'?'wss':'ws'}://${location.host}/ws?${qs}`);
 socket=ws;poseStream.reset();ws.binaryType='arraybuffer';
 const opening=setTimeout(()=>{if(ws.readyState===0)ws.close()},10000);
 ws.onopen=()=>{
  clearTimeout(opening);lastReceived=performance.now();lastPing=0;pendingPing=null;rtt=null;controlGate.reset();
  for(const duck of ducks.values())duck.buffer.clear();
  $('connection').textContent='正在同步比赛';$('dot').classList.add('online');
 };
 ws.onmessage=e=>{
  if(socket!==ws)return;
  const now=performance.now();lastReceived=now;
  if(e.data instanceof ArrayBuffer){poseStream.push(e.data,now);return}
  const data=decodeState(e.data);
  if(data.type==='state'){poseStream.push(e.data,now)}
  else if(data.type==='pong'&&data.id===pendingPing){rtt=now-pendingPing;pendingPing=null}
  else if(data.type==='error'){toast(data.message);saveIdentity(null);pollPreJoinState()}
 };
 ws.onclose=e=>{
  clearTimeout(opening);if(socket!==ws)return;socket=null;poseStream.reset();updatePlayback(false);
  if(e.code===4002){saveIdentity(null);toast('连续 5 分钟无运动操作，已自动退出房间');pollPreJoinState();return}
  if(e.code===4001){saveIdentity(null);toast('你已被房主踢出比赛');pollPreJoinState();return}
  if(e.code===1006&&attempt>=2){
   fetch('/api/'+roomQuery('state'),{cache:'no-store'}).then(r=>r.json()).then(s=>{
    if(!s.players.some(p=>p.id===identity?.id)){saveIdentity(null);toast('房间会话已失效，请重新加入');pollPreJoinState()}
   }).catch(()=>{});
  }
  $('connection').textContent=navigator.onLine?'断线重连中':'网络已断开';$('dot').classList.remove('online');
  $('podium-status').textContent='连接中断 · 显示最后收到的成绩';podiumKey='';keys.clear();controlGate.reset();
  if(navigator.onLine&&(identity?.token||adminToken))reconnectTimer=setTimeout(connect,reconnectDelay(attempt++));
 };
}
window.addEventListener('online',()=>{attempt=0;connect()});
window.addEventListener('offline',()=>{keys.clear();socket?.close()});
setInterval(()=>{
 if(socket?.readyState!==1)return;
 const now=performance.now(),age=now-lastReceived;
 if(age>12000 || (pendingPing!==null&&now-pendingPing>12000)){keys.clear();socket.close();return}
 $('connection').textContent=age>3000?'网络波动 · 等待同步':rtt===null?'实时连接正常':`网络 ${Math.round(rtt)} ms${rtt>400?' · 延迟偏高':''}`;
 if(pendingPing===null&&now-lastPing>=2000&&socket.bufferedAmount<1024){
  pendingPing=now;lastPing=now;socket.send(JSON.stringify({type:'ping',id:now}));
 }
},500);
function control(){if(socket?.readyState!==1||!identity)return;const vx=keys.has(' ')?0:keys.has('w')?Number($('throttle').value):keys.has('s')?-(state?.players.find(p=>p.id===identity.id)?.reverse_speed??.35):0;const yaw=keys.has(' ')?0:(keys.has('a')?1:0)-(keys.has('d')?1:0);const message=JSON.stringify({type:'control',vx,yaw});if(controlGate.shouldSend(message,performance.now(),socket.bufferedAmount))socket.send(message);document.querySelectorAll('[data-key]').forEach(b=>b.classList.toggle('pressed',keys.has(b.dataset.key)))}
window.addEventListener('keydown',e=>{if(['INPUT','TEXTAREA'].includes(e.target.tagName))return;const key=e.key.toLowerCase();if(['w','a','s','d',' '].includes(key)){e.preventDefault();keys.add(key);control()}});window.addEventListener('keyup',e=>{keys.delete(e.key.toLowerCase());control()});window.addEventListener('blur',()=>{keys.clear();control()});document.addEventListener('visibilitychange',()=>{if(document.hidden){keys.clear();control()}});document.querySelectorAll('[data-key]').forEach(b=>{b.onpointerdown=e=>{e.preventDefault();b.setPointerCapture(e.pointerId);keys.add(b.dataset.key);control()};b.onpointerup=b.onpointercancel=()=>{keys.delete(b.dataset.key);control()}});setInterval(control,50);
const viewport=$('viewport'),scene=new THREE.Scene();scene.background=new THREE.Color('#29392f');scene.fog=new THREE.Fog('#29392f',12,32);const camera=new THREE.PerspectiveCamera(45,1,.01,80);camera.up.set(0,0,1);const renderer=new THREE.WebGLRenderer({antialias:true});renderer.setPixelRatio(Math.min(devicePixelRatio,1));renderer.shadowMap.enabled=false;renderer.shadowMap.type=THREE.PCFSoftShadowMap;renderer.outputColorSpace=THREE.SRGBColorSpace;viewport.append(renderer.domElement);scene.add(new THREE.HemisphereLight(0xe7f3d4,0x48583a,2.2));const sun=new THREE.DirectionalLight(0xffffff,3);sun.position.set(1,-3,6);sun.castShadow=true;sun.shadow.mapSize.set(1024,1024);Object.assign(sun.shadow.camera,{left:-4,right:8,top:5,bottom:-5});sun.shadow.bias=-.0005;scene.add(sun);
const trackBatches=new Map();
function box(x,y,z,w,h,d,color){
 if(!trackBatches.has(color))trackBatches.set(color,[]);
 trackBatches.get(color).push({x,y,z,w,h,d});
}
function buildTrack(){
 const cube=new THREE.BoxGeometry(1,1,1),transform=new THREE.Object3D();
 for(const [color,items]of trackBatches){
  const mesh=new THREE.InstancedMesh(cube,new THREE.MeshStandardMaterial({color,roughness:.85}),items.length);
  items.forEach((v,i)=>{transform.position.set(v.x,v.y,v.z);transform.scale.set(v.w,v.h,v.d);transform.updateMatrix();mesh.setMatrixAt(i,transform.matrix)});
  mesh.instanceMatrix.needsUpdate=true;mesh.receiveShadow=true;scene.add(mesh);
 }
 trackBatches.clear();
}
box(2,0,-.045,16,12,.08,0x334633);box(2.4,0,-.015,6.4,currentMeta.solo?1.2:3.3,.02,0x505d50);for(let l=0;l<currentMeta.max;l++){let y=laneY(l);box(2.4,y,-.002,6.4,1.02,.01,l%2?0x647262:0x5d6a5b);for(let x=0;x<5;x+=.4)box(x,y+.53,.006,.2,.012,.005,0xd5e0c7);box(-.08,y,.008,.025,1,.006,0xd7ff5f);for(let i=0;i<8;i++)for(let j=0;j<2;j++)box(5+j*.08,y-.48+i*.12,.009,.08,.12,.006,(i+j)%2?0x1f2921:0xedf3df)}
buildTrack();
let originalMeshes=null,geometryRequest=null;
async function fetchGeometry(){
 if(geometry)return;
 if(geometryRequest)return geometryRequest;
 geometryRequest=(async()=>{
  const r=await fetch('/api/'+roomQuery('geometry'));
  if(!r.ok)throw Error('机器人显示网格加载失败');
  const data=await r.json();if(!data.geoms)throw Error('机器人显示网格尚未就绪');originalMeshes=buildOriginalMeshes(data);geometry=data;
 })();
 try{await geometryRequest}finally{geometryRequest=null}
}
function makeDuck(p){
 const visual=makeOriginalDuck(geometry.geoms,originalMeshes);
 const ring=new THREE.Mesh(new THREE.RingGeometry(.13,.145,48),new THREE.MeshBasicMaterial({color:p.color,side:THREE.DoubleSide}));
 ring.position.z=.012;visual.group.add(ring);scene.add(visual.group);
 return Object.assign(visual,{ring,buffer:new PoseBuffer(120,{adaptive:true,profile:'spectator'}),lane:p.lane,pos:new THREE.Vector3(0,0,.125)});
}
let zoom=1;renderer.domElement.addEventListener('wheel',e=>{e.preventDefault();zoom=Math.max(.4,Math.min(2.5,zoom+e.deltaY*.001))},{passive:false});document.querySelectorAll('[data-view]').forEach(b=>b.onclick=()=>{view=b.dataset.view;document.querySelectorAll('[data-view]').forEach(n=>n.classList.toggle('active',n===b))});new ResizeObserver(()=>{const w=viewport.clientWidth,h=viewport.clientHeight;renderer.setSize(w,h);camera.aspect=w/h;camera.updateProjectionMatrix()}).observe(viewport);
const qa=new THREE.Quaternion(),qb=new THREE.Quaternion();
const cameraTarget=new THREE.Vector3(),lookTarget=new THREE.Vector3();camera.position.set(-2,-5,4);
let previousFrame=performance.now(),viewportVisible=true,frameCount=0,fpsStart=performance.now();
new IntersectionObserver(entries=>{viewportVisible=entries[0].isIntersecting}).observe(viewport);
let smoothRatio=Math.min(devicePixelRatio,1),slowWindows=0,fastWindows=0;
$('quality').onchange=()=>{
 slowWindows=0;fastWindows=0;
 const detailed=$('quality').value==='detail';renderer.shadowMap.enabled=detailed;
 renderer.setPixelRatio(detailed?Math.min(devicePixelRatio,2):smoothRatio);
 renderer.setSize(viewport.clientWidth,viewport.clientHeight);
};
function animate(now){
 requestAnimationFrame(animate);
 const dt=Math.min(.1,Math.max(0,(now-previousFrame)/1000));previousFrame=now;
 if(document.hidden||!viewportVisible){frameCount=0;fpsStart=now;return;}
 for(const d of ducks.values()){
  const sample=d.buffer.sample(now);if(!sample)continue;
  const {a,b,alpha}=sample;
  d.parts.forEach((mesh,i)=>{
   const o=i*7;mesh.position.set(THREE.MathUtils.lerp(a.poses[o],b.poses[o],alpha),THREE.MathUtils.lerp(a.poses[o+1],b.poses[o+1],alpha)+laneY(d.lane),THREE.MathUtils.lerp(a.poses[o+2],b.poses[o+2],alpha));
   qa.fromArray(a.poses,o+3);qb.fromArray(b.poses,o+3);mesh.quaternion.slerpQuaternions(qa,qb,alpha);
  });
  d.pos.set(THREE.MathUtils.lerp(a.pos[0],b.pos[0],alpha),THREE.MathUtils.lerp(a.pos[1],b.pos[1],alpha),THREE.MathUtils.lerp(a.pos[2],b.pos[2],alpha));
  d.ring.position.x=d.pos.x;d.ring.position.y=d.pos.y+laneY(d.lane);
 }
 const followed=ducks.get(identity?.id)||ducks.values().next().value;
 if(view==='follow'&&followed){lookTarget.set(followed.pos.x+.25,followed.pos.y+laneY(followed.lane),.12);cameraTarget.set(lookTarget.x-1.1*zoom,lookTarget.y-1.5*zoom,lookTarget.z+zoom)}
 else{lookTarget.set(2,0,0);cameraTarget.set(-1.5,-5.6,5.4)}
 camera.position.lerp(cameraTarget,1-Math.exp(-5*dt));camera.lookAt(lookTarget);
 renderer.render(scene,camera);
 frameCount++;
 if(now-fpsStart>=1000){
  renderer.domElement.dataset.renderCalls=renderer.info.render.calls;
  renderer.domElement.dataset.renderTriangles=renderer.info.render.triangles;
  const fps=frameCount*1000/(now-fpsStart);
  $('render-fps').textContent=Math.round(fps)+' FPS';frameCount=0;fpsStart=now;
  if($('quality').value==='smooth'){
   slowWindows=fps<45?slowWindows+1:0;fastWindows=fps>57?fastWindows+1:0;
   let next=smoothRatio;
   if(slowWindows>=3){next=Math.max(.65,smoothRatio-.1);slowWindows=0}
   else if(fastWindows>=8){next=Math.min(devicePixelRatio,1,smoothRatio+.05);fastWindows=0}
   if(Math.abs(next-smoothRatio)>.001){smoothRatio=next;renderer.setPixelRatio(next);renderer.setSize(viewport.clientWidth,viewport.clientHeight)}
  }
 }

}
setInterval(pollPreJoinState,3000);
updateRoomChrome();verifyAdmin().then(()=>{updatePanels();connect()});requestAnimationFrame(animate);
