"""Isolated three-policy spectator benchmark; never touches live rooms/records."""
import argparse
import asyncio
import json
import multiprocessing as mp
import os
import re
from pathlib import Path
import sys
import tempfile
import time
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from aiohttp import ClientSession, TCPConnector, web, WSMsgType
from server import make_app


def serve(pipe, runtime):
    async def run():
        with tempfile.TemporaryDirectory(prefix='duck-race-benchmark-') as folder:
            app=make_app(runtime,folder)
            arena=app['arena']; original=arena.state
            def timed_state():
                result=original(); result['benchmark_sent_at']=time.monotonic(); return result
            arena.state=timed_state
            runner=web.AppRunner(app); await runner.setup()
            site=web.TCPSite(runner,'127.0.0.1',0); await site.start()
            pipe.send(site._server.sockets[0].getsockname()[1])
            try:
                while not pipe.poll(): await asyncio.sleep(.1)
                pipe.recv()
            finally: await runner.cleanup()
    asyncio.run(run())


def viewers(pipe,url,count,metadata_only=False):
    async def run():
        async with ClientSession(connector=TCPConnector(limit=0)) as session:
            sockets=await asyncio.gather(*(session.ws_connect(url+'/ws',heartbeat=10,max_msg_size=16*1024*1024) for _ in range(count)))
            pipe.send({'ready':count})
            window=pipe.recv(); start,end=window['start'],window['end']
            cpu_start=time.process_time()
            async def consume(ws):
                frames=0; size=0; latencies=[]; gaps=[]; previous=None; first_sim=None; last_sim=None; first_wall=None; last_wall=None; errors=0
                try:
                    while time.monotonic()<end:
                        msg=await asyncio.wait_for(ws.receive(),max(.01,end-time.monotonic()))
                        now=time.monotonic()
                        if msg.type!=WSMsgType.TEXT:
                            errors+=1; break
                        if metadata_only:
                            state = {'phase':re.search(r'"phase": "([^"]+)"',msg.data)[1],
                                     'time':float(re.search(r'"time": ([0-9.]+)',msg.data)[1]),
                                     'benchmark_sent_at':float(msg.data.rsplit('"benchmark_sent_at": ',1)[1].rstrip('}'))}
                        else:
                            state=json.loads(msg.data)
                        parsed=time.monotonic()
                        if now<start or state['phase']!='running': continue
                        frames+=1;size+=len(msg.data.encode());latencies.append((parsed-state['benchmark_sent_at'])*1000)
                        if previous is not None:gaps.append((now-previous)*1000)
                        previous=now
                        if first_sim is None:first_sim=state['time'];first_wall=now
                        last_sim=state['time'];last_wall=now
                except asyncio.TimeoutError: pass
                except Exception: errors+=1
                return dict(frames=frames,bytes=size,latencies=latencies,gaps=gaps,errors=errors,
                            sim_ratio=(last_sim-first_sim)/(last_wall-first_wall) if first_wall and last_wall>first_wall else 0)
            rows=await asyncio.gather(*(consume(ws) for ws in sockets))
            pipe.send({'rows':rows,'cpu_seconds':time.process_time()-cpu_start})
            await asyncio.gather(*(ws.close() for ws in sockets))
    try: asyncio.run(run())
    except Exception as exc: pipe.send({'error':str(exc)})


def percentile(values,p):
    if not values:return 0
    v=sorted(values);return v[min(len(v)-1,int((len(v)-1)*p))]

async def main(args):
    ctx=mp.get_context('spawn');parent,child=ctx.Pipe();server=ctx.Process(target=serve,args=(child,args.runtime));server.start();port=await asyncio.to_thread(parent.recv);url=f'http://127.0.0.1:{port}'
    results=[];players=[];sockets=[];readers=[];drivers=[]
    try:
        async with ClientSession(connector=TCPConnector(limit=0)) as session:
            async def post(route,headers=None,body=None):
                async with session.post(url+route,headers=headers,json=body or {}) as response:
                    if response.status!=200:raise RuntimeError(await response.text())
                    return await response.json()
            for i in range(3):
                identity=await post('/api/join',body={'name':f'压测鸭{i+1}'})
                headers={'Authorization':'Bearer '+identity['token']};players.append(headers)
                ws=await session.ws_connect(url+'/ws',heartbeat=10);sockets.append(ws)
                await ws.send_json({'type':'auth','token':identity['token']})
                async def drain(ws):
                    async for _ in ws:pass
                readers.append(asyncio.create_task(drain(ws)))
                await post('/api/model?builtin=1',headers)
            async def drive(ws):
                while True:
                    await ws.send_json({'type':'control','vx':.1,'yaw':0})
                    await asyncio.sleep(.05)
            drivers=[asyncio.create_task(drive(ws)) for ws in sockets]
            for number in args.counts:
                await post('/api/action',players[0],{'op':'reset'})
                for h in players:await post('/api/action',h,{'op':'ready'})
                await post('/api/action',players[0],{'op':'start'})
                groups=[]
                try:
                    for i in range(min(args.client_workers,number)):
                        count=number//min(args.client_workers,number)+(i<number%min(args.client_workers,number))
                        a,b=ctx.Pipe();proc=ctx.Process(target=viewers,args=(b,url,count,args.metadata_only));proc.start();groups.append((proc,a))
                    for proc,pipe in groups:
                        ready=await asyncio.wait_for(asyncio.to_thread(pipe.recv),30)
                        if 'error' in ready:raise RuntimeError(ready)
                    start=time.monotonic()+3.2;end=start+args.seconds
                    for proc,pipe in groups:pipe.send(dict(start=start,end=end))
                    outputs=await asyncio.gather(*(asyncio.wait_for(asyncio.to_thread(pipe.recv),args.seconds+20) for proc,pipe in groups))
                    for output in outputs:
                        if 'error' in output:raise RuntimeError(output)
                    rows=[row for output in outputs for row in output['rows']]
                    lats=[v for row in rows for v in row['latencies']];gaps=[v for row in rows for v in row['gaps']]
                    async with session.get(url+'/api/state') as response:state=await response.json()
                    result=dict(metadata_only=args.metadata_only,client_workers=args.client_workers,viewers=number,seconds=args.seconds,received_fps_min=round(min(row['frames']/args.seconds for row in rows),2),received_fps_avg=round(sum(row['frames'] for row in rows)/number/args.seconds,2),
                        simulation_ratio=round(percentile([row['sim_ratio'] for row in rows],.5),3),latency_p95_ms=round(percentile(lats,.95),2),gap_p95_ms=round(percentile(gaps,.95),2),
                        errors=sum(row['errors'] for row in rows),outbound_mbps=round(sum(row['bytes'] for row in rows)*8/args.seconds/1e6,2),client_cpu_cores=round(sum(o['cpu_seconds'] for o in outputs)/args.seconds,2),
                        active_policies=sum(p['status']=='running' for p in state['players']))
                    result['pass']=result['simulation_ratio']>=.9 and result['received_fps_min']>=22 and result['latency_p95_ms']<=150 and result['errors']==0 and result['active_policies']==3
                    results.append(result);print(json.dumps(result),flush=True)
                    Path(args.output).write_text(json.dumps(results,ensure_ascii=False,indent=2))
                finally:
                    for proc,pipe in groups:
                        await asyncio.to_thread(proc.join,2)
                        if proc.is_alive():proc.terminate();await asyncio.to_thread(proc.join,2)
                        pipe.close()
                if len(results)>=2 and not results[-1]['pass'] and not results[-2]['pass']:break
    finally:
        for task in drivers+readers:task.cancel()
        await asyncio.gather(*(ws.close() for ws in sockets),return_exceptions=True)
        parent.send('stop');await asyncio.to_thread(server.join,5)
        if server.is_alive():server.terminate();await asyncio.to_thread(server.join,3)
    return results

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--runtime',default=str(Path.home()/'microduck_rl'));p.add_argument('--seconds',type=int,default=15);p.add_argument('--client-workers',type=int,default=4);p.add_argument('--metadata-only',action='store_true');p.add_argument('--counts',type=int,nargs='+',default=[1,10,25,50,100,200,400]);p.add_argument('--output',default=str(Path(__file__).with_name('spectator-results.json')))
    asyncio.run(main(p.parse_args()))
