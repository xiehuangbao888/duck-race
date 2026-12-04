import {prepareState} from './poses.mjs?v=20261202-quat2';
self.onmessage=({data:{packet,arrived,generation}})=>{
 try{
  const state=prepareState(packet,arrived);
  const buffers=(state.players||[]).flatMap(p=>p.renderPose?[p.renderPose.poses.buffer]:[]);
  self.postMessage({state,generation},buffers);
 }catch(error){self.postMessage({error:String(error),generation})}
};
