// Pose playback follows simulation timestamps, so network bursts do not speed up
// or pause the gait. Adaptive playback trades a bounded delay for smoother motion.
export const PLAYBACK_PROFILES={
  driver:{delay:40,maxDelay:90,gapMultiplier:1,maxRate:1.25},
  spectator:{delay:120,maxDelay:240,gapMultiplier:2,maxRate:1.1}
};
export function playbackRole(state,identity,connected){
  const me=state?.players.find(p=>p.id===identity?.id);
  return connected&&me?.connected&&me.model&&
    ((state.phase==='running'&&me.status==='running')||state.phase==='countdown')?'driver':'spectator';
}
export class PoseBuffer {
  constructor(delay=80,{adaptive=false,profile=null}={}){
    this.delay=delay;this.baseDelay=delay;this.adaptive=adaptive;
    this.frames=[];this.epoch=null;this.cursor=null;this.lastNow=null;this.jitter=0;
    this.profile=null;this.maxDelay=240;this.gapMultiplier=2;this.maxRate=1.1;
    if(profile)this.setProfile(profile);
  }
  setProfile(name){
    if(name===this.profile)return;
    const profile=PLAYBACK_PROFILES[name];
    if(!profile)throw Error('Unknown playback profile');
    this.profile=name;this.baseDelay=profile.delay;this.maxDelay=profile.maxDelay;
    this.gapMultiplier=profile.gapMultiplier;this.maxRate=profile.maxRate;
    this.delay=Math.max(this.baseDelay,Math.min(this.maxDelay,this.delay));
    // Keep the playback cursor: changing roles must never rewind the scene.
  }
  clear(){this.frames=[];this.cursor=null;this.lastNow=null;this.epoch=null;this.jitter=0;this.delay=this.baseDelay}
  push(frame,epoch){
    if(epoch!==this.epoch){
      this.frames=[];this.epoch=epoch;this.cursor=null;this.lastNow=null;
      this.jitter=0;this.delay=this.baseDelay;
    }
    const previous=this.frames.at(-1);
    if(previous && frame.at<=previous.at)return;
    if(this.adaptive && previous){
      const gap=frame.at-previous.at;
      const arrivalGap=frame.arrived-previous.arrived;
      if(Number.isFinite(arrivalGap)){
        this.jitter=.9*this.jitter+.1*Math.abs(arrivalGap-gap);
        const desired=Math.min(this.maxDelay,Math.max(this.baseDelay,gap*this.gapMultiplier+this.jitter*2));
        this.delay+= (desired-this.delay)*(desired>this.delay?.3:.02);
      }
    }
    this.frames.push(frame);
    if(this.frames.length>32)this.frames.shift();
  }
  sample(now){
    if(!this.frames.length)return null;
    let target=now-this.delay;
    if(this.adaptive){
      const newest=this.frames.at(-1).at;
      if(this.cursor===null || now-this.lastNow>1000){
        const resumed=Math.max(this.frames[0].at,newest-this.delay);
        this.cursor=this.cursor===null?resumed:Math.max(this.cursor,resumed);
      }else{
        const elapsed=Math.max(0,now-this.lastNow);
        const lead=newest-this.cursor;
        const rate=Math.max(.9,Math.min(this.maxRate,1+(lead-this.delay)/(this.profile==='driver'?350:1000)));
        this.cursor=Math.min(newest,this.cursor+elapsed*rate);
      }
      this.lastNow=now;
      target=this.cursor;
    }
    while(this.frames.length>2 && this.frames[1].at<=target)this.frames.shift();
    const a=this.frames[0],b=this.frames[1]||a;
    return {a,b,alpha:b.at===a.at?0:Math.max(0,Math.min(1,(target-a.at)/(b.at-a.at)))};
  }
}
