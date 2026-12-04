import {prepareState} from './poses.mjs?v=20261202-quat2';
// One in-flight job and one newest pending frame. Bursts must not build latency.
export class PoseStream{
 constructor(deliver,{factory=()=>new Worker(new URL('./pose-worker.mjs?v=20261202-quat2',import.meta.url),{type:'module'}),failed=()=>{}}={}){
  this.deliver=deliver;this.failed=failed;this.generation=0;this.busy=false;this.pending=null;this.worker=null;
  try{
   this.worker=factory();
   this.worker.onmessage=({data})=>{
    clearTimeout(this.timer);this.busy=false;
    if(data.error){this.fail();return}
    if(data.generation===this.generation)this.deliver(data.state);
    this.drain();
   };
   this.worker.onerror=event=>{event.preventDefault?.();this.fail()};
   this.worker.onmessageerror=()=>this.fail();
  }catch{this.worker=null}
 }
 reset(){this.generation++;this.pending=null}
 fail(){clearTimeout(this.timer);this.worker?.terminate();this.worker=null;this.busy=false;this.pending=null;this.failed()}
 push(packet,arrived){
  if(!this.worker){this.deliver(prepareState(packet,arrived));return}
  this.pending={packet,arrived,generation:this.generation};this.drain();
 }
 drain(){
  if(this.busy||!this.pending||!this.worker)return;
  const job=this.pending;this.pending=null;this.busy=true;
  this.timer=setTimeout(()=>this.fail(),3000);
  try{this.worker.postMessage(job,job.packet instanceof ArrayBuffer?[job.packet]:[])}catch{this.fail()}
 }
}
