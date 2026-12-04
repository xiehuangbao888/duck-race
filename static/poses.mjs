import {Matrix4,Quaternion} from './vendor/three.module.js';
import {decodeState} from './wire.mjs?v=20261202-quat2';
const matrix=new Matrix4(),rotation=new Quaternion();
export function prepareState(packet,arrived){
 const state=decodeState(packet);
 if(state.type!=='state')return state;
 for(const p of state.players){
  if(p.pose_quaternions){
   p.renderPose={at:state.phase==='running'?state.time*1000:arrived,arrived,poses:p.pose_quaternions,pos:p.pos};
   delete p.pose_quaternions;continue;
  }
  if(!p.transforms)continue;
  const poses=new Float32Array(p.transforms.length*7);
  p.transforms.forEach((t,i)=>{
   matrix.set(t[3],t[4],t[5],0,t[6],t[7],t[8],0,t[9],t[10],t[11],0,0,0,0,1);
   rotation.setFromRotationMatrix(matrix);
   const o=i*7;poses[o]=t[0];poses[o+1]=t[1];poses[o+2]=t[2];rotation.toArray(poses,o+3);
  });
  p.renderPose={at:state.phase==='running'?state.time*1000:arrived,arrived,poses,pos:p.pos};
  delete p.transforms;
 }
 return state;
}
