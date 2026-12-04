export function reconnectDelay(attempt,random=Math.random()){
  return Math.min(10000,500*2**Math.min(attempt,5))*(.8+.4*random);
}
export class ControlGate{
  constructor(){this.reset()}
  reset(){this.last='';this.sent=-Infinity}
  shouldSend(value,now,buffered){
    if(buffered>1024)return false;
    if(value===this.last && now-this.sent<100)return false;
    this.last=value;this.sent=now;return true;
  }
}
