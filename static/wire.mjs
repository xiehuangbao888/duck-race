const decoder = new TextDecoder();
export function decodeState(packet){
  if(typeof packet==='string')return JSON.parse(packet);
  const data=new DataView(packet),size=data.getUint32(0,true);
  const state=JSON.parse(decoder.decode(new Uint8Array(packet,4,size)));
  const quaternions=state.pose_format==='xyz-quat-xyzw';
  const stride=quaternions?7:12;
  let offset=4+size;
  for(const p of state.players){
    const count=p.pose_count||0;
    if(!Number.isSafeInteger(count)||count<0||count*stride*4>data.byteLength-offset)throw Error('Invalid pose payload');
    if(count){
      if(quaternions){
        p.pose_quaternions=new Float32Array(count*7);
        for(let i=0;i<count*7;i++,offset+=4)p.pose_quaternions[i]=data.getFloat32(offset,true);
      }else{
        p.transforms=Array.from({length:count},()=>{
          const pose=new Float32Array(12);
          for(let i=0;i<12;i++,offset+=4)pose[i]=data.getFloat32(offset,true);
          return pose;
        });
      }
    }
    delete p.pose_count;
  }
  return state;
}
