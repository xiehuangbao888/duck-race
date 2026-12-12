import argparse
import asyncio
import json
import math
import multiprocessing as mp
import os
import secrets
import time
from pathlib import Path
from urllib.parse import unquote
from aiohttp import web, WSMsgType
from simulation import worker
from wire import pack_state
from records import RecordBook

ROOT = Path(__file__).resolve().parent
COLORS = ['#d7ff5f', '#5ad5ff', '#ff8aaf']
MAX_PLAYERS = 3
SOLO_ROOM_COUNT = 25
ROOMS = (
    ('room-1', '3 人对战房 1', 3, 'versus'),
    ('room-2', '3 人对战房 2', 3, 'versus'),
    *tuple((f'solo-{i}', f'单人房 {i:02d}', 1, 'solo') for i in range(1, SOLO_ROOM_COUNT + 1)),
)
DEFAULT_ROOM = ROOMS[0][0]
ADMIN_PASSWORD = os.environ.get('DUCK_ADMIN_PASSWORD', '666666')
DT = .02
IDLE_TIMEOUT = 300.

class Runner:
    def __init__(self, runtime, path):
        ctx = mp.get_context('spawn')
        self.conn, child = ctx.Pipe()
        self.process = ctx.Process(target=worker, args=(child, runtime, str(path)), daemon=True)
        self.process.start()
        child.close()
    def receive(self, timeout=3):
        if not self.conn.poll(timeout):
            raise RuntimeError('模型执行超时')
        result = self.conn.recv()
        if 'error' in result:
            raise ValueError(result['error'])
        return result
    def call(self, command):
        self.conn.send(command)
        return self.receive()
    def close(self):
        if self.process.is_alive():
            self.process.terminate()
        self.process.join(timeout=2)
        if self.process.is_alive():
            self.process.kill()
            self.process.join()
        self.conn.close()

class Arena:
    def __init__(self, runtime, data_dir=None, *, record_book=None, room_id=DEFAULT_ROOM, room_name='3 人对战房 1', max_players=MAX_PLAYERS, mode='versus', on_record=None):
        self.runtime = runtime
        self.data_dir = Path(data_dir) if data_dir is not None else ROOT/'data'
        self.record_book = record_book if record_book is not None else RecordBook(self.data_dir/'records.sqlite3')
        self.records = self.record_book.top()
        self.room_id = room_id
        self.room_name = room_name
        self.max_players = max_players
        self.mode = mode
        self._on_record = on_record
        self.session_id = secrets.token_hex(16)
        self.players = {}
        self.host = None
        self.sockets = set()
        self.outboxes = {}
        self.last_broadcast = 0.
        self.last_broadcast_phase = None
        self.phase = 'lobby'
        self.tick = 0
        self.race = 0
        self.countdown = 0
        self.lock = asyncio.Lock()
        self._wake = asyncio.Event()
        self.geometry = None
        self.rtf = 1.
        self.host_missing_since = None
    def auth(self, request):
        token = request.headers.get('Authorization', '').removeprefix('Bearer ')
        for p in self.players.values():
            if secrets.compare_digest(p['token'], token):
                return p
        raise web.HTTPUnauthorized(text='请先加入比赛')
    def summary(self):
        return {
            'id': self.room_id,
            'name': self.room_name,
            'mode': self.mode,
            'players': len(self.players),
            'max_players': self.max_players,
            'phase': self.phase,
            'available': self.phase == 'lobby' and len(self.players) < self.max_players,
        }
    def state(self):
        players = []
        for p in self.players.values():
            s = p.get('state', {})
            players.append({k:p[k] for k in ('id','name','lane','color','ready','model','status','finish','connected','max_speed','reverse_speed','speed_source')} | s)
        players.sort(key=lambda p: (0 if p['finish'] is not None else 1, p['finish'] if p['finish'] is not None else -p.get('pos',[0])[0]))
        return {'type':'state', 'room':self.room_id, 'room_name':self.room_name, 'mode':self.mode, 'max_players':self.max_players,
                'phase':self.phase, 'time':round(self.tick*DT,2), 'race':self.race,
                'countdown':max(0, self.countdown-time.monotonic()), 'host':self.host, 'players':players,
                'rtf':round(self.rtf,2), 'distance':5, 'limit':60, 'records':self.records}
    async def broadcast(self):
        if not self.outboxes:
            return
        state = self.state()
        messages = {}
        for ws, (queue, packed) in tuple(self.outboxes.items()):
            if packed not in messages:
                messages[packed] = pack_state(state, version=int(packed)) if packed else json.dumps(state, allow_nan=False, separators=(',', ':'))
            if queue.full():
                queue.get_nowait()  # Replace stale pending state, never queue a replay.
            queue.put_nowait(messages[packed])

    async def send_states(self, ws, queue):
        try:
            while True:
                message = await queue.get()
                send = ws.send_bytes(message) if isinstance(message, bytes) else ws.send_str(message)
                await asyncio.wait_for(send, 2.)
        except (ConnectionError, RuntimeError, asyncio.TimeoutError):
            await ws.close()

    async def join(self, request):
        data = await request.json()
        if not isinstance(data, dict): raise web.HTTPBadRequest(text='请求需要 JSON 对象')
        name = str(data.get('name','')).strip()[:24]
        if not name:
            raise web.HTTPBadRequest(text='请输入昵称')
        async with self.lock:
            if self.phase != 'lobby' or len(self.players) >= self.max_players:
                raise web.HTTPConflict(text=f'比赛已开始或房间已满（最多 {self.max_players} 人）')
            pid, token = secrets.token_hex(6), secrets.token_urlsafe(24)
            lane = next(i for i in range(self.max_players) if all(p['lane'] != i for p in self.players.values()))
            self.players[pid] = dict(id=pid, token=token, name=name, lane=lane, color=COLORS[lane], ready=False,
                max_speed=.6, reverse_speed=.35, speed_source='default', model=None, status='waiting', finish=None, connected=False, runner=None, state={}, vx=0., yaw=0., last=0., target=[0.,0.], ws=None, last_motion=time.monotonic())
            self.host = self.host or pid
            self._wake.set()
        return web.json_response({'id':pid,'token':token})
    async def model(self, request):
        p = self.auth(request)
        async with self.lock:
            if self.phase != 'lobby':
                raise web.HTTPConflict(text='请先重置比赛')
            if request.query.get('builtin') == '1':
                path = Path(self.runtime)/'models/official/velstand.onnx'
                name = '官方 VelStand'
            else:
                if request.headers.get('X-Policy-Contract') != 'microduck-61-v1':
                    raise web.HTTPBadRequest(text='请确认模型遵循统一观测、关节顺序及内置归一化约定')
                content = await request.read()
                if not content:
                    raise web.HTTPBadRequest(text='模型文件为空')
                path = self.data_dir/f'{p["id"]}.onnx'
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(content)
                encoded_name = request.headers.get('X-Model-Name-Encoded')
                try:
                    name = (unquote(encoded_name, encoding='utf-8', errors='strict') if encoded_name is not None
                            else request.headers.get('X-Model-Name', '自训模型'))[:100]
                except UnicodeDecodeError:
                    raise web.HTTPBadRequest(text='模型名称编码无效，请刷新网页后重试')
            runner = Runner(self.runtime, path)
            try:
                result = await asyncio.to_thread(runner.receive, 25)
            except Exception as exc:
                await asyncio.to_thread(runner.close)
                raise web.HTTPBadRequest(text=f'模型检查失败：{exc}')
            if p['runner']:
                await asyncio.to_thread(p['runner'].close)
            detected_speed = result.get('max_speed')
            p.update(runner=runner, state=result['state'], model=name, ready=False, status='waiting',
                     max_speed=detected_speed if detected_speed is not None else .6,
                     speed_source='metadata' if detected_speed is not None else 'default')
            self.geometry = result['geometry']
        return web.json_response({'ok':True})
    async def action(self, request):
        p = self.auth(request)
        data = await request.json()
        if not isinstance(data, dict): raise web.HTTPBadRequest(text='请求需要 JSON 对象')
        op = data.get('op')
        async with self.lock:
            if op in ('speed', 'reverse_speed'):
                if self.phase != 'lobby' or not p['runner']:
                    raise web.HTTPConflict(text='请加载模型后，在比赛开始前设置速度')
                try:
                    speed = float(data.get('max_speed' if op == 'speed' else 'reverse_speed'))
                except (ValueError, TypeError):
                    raise web.HTTPBadRequest(text='请输入有效的最大指令速度')
                if not math.isfinite(speed) or not .05 <= speed <= 5:
                    raise web.HTTPBadRequest(text='最大指令速度范围为 0.05–5.00 m/s')
                if op == 'speed':
                    p.update(max_speed=round(speed,2), speed_source='manual', ready=False)
                else:
                    p.update(reverse_speed=round(speed,2), ready=False)
            elif op == 'ready':
                if self.phase != 'lobby' or not p['runner']:
                    raise web.HTTPConflict(text='请先在大厅加载模型')
                p['ready'] = not p['ready']
            elif op in ('start','reset','kick'):
                if p['id'] != self.host:
                    raise web.HTTPForbidden(text='仅房主可操作')
                if op == 'kick':
                    target_id = data.get('id')
                    if not isinstance(target_id, str):
                        raise web.HTTPBadRequest(text='请选择要踢出的玩家')
                    target = self.players.get(target_id)
                    if target is None:
                        raise web.HTTPNotFound(text='该玩家已离开')
                    if target is p:
                        raise web.HTTPBadRequest(text='不能踢出自己')
                    await self.remove(target, kicked=True)
                else:
                    if op == 'start' and (self.phase != 'lobby' or not self.players or not all(q['ready'] and q['connected'] for q in self.players.values())):
                        raise web.HTTPConflict(text='所有玩家加载模型、连接并准备后才能开始')
                    for q in self.players.values():
                        if q['runner']:
                            try:
                                q['state'] = (await asyncio.to_thread(q['runner'].call, {'op':'reset'}))['state']
                            except Exception:
                                q['ready'] = False
                                q['status'] = 'error'
                                self.phase = 'lobby'
                                raise web.HTTPBadRequest(text='模型重置失败，请重新加载模型')
                        q.update(recorded=False, finish=None, status='waiting', target=[0.,0.], vx=0., yaw=0.)
                        if op == 'reset': q['ready'] = False
                    self.tick = 0
                    self.phase = 'countdown' if op == 'start' else 'lobby'
                    if op == 'start':
                        self.race += 1
                        self.countdown = time.monotonic()+3
            elif op == 'leave':
                if self.phase not in ('lobby','finished'):
                    raise web.HTTPConflict(text='比赛结束后可以离开')
                await self.remove(p)
            else:
                raise web.HTTPBadRequest(text='未知操作')
        return web.json_response({'ok':True})
    async def remove(self, p, kicked=False, idle=False):
        self.players.pop(p['id'], None)
        if p['ws'] is not None:
            code = 4002 if idle else 4001 if kicked else 1000
            reason = '连续 5 分钟无运动操作，已自动退出房间' if idle else '你已被房主踢出比赛' if kicked else ''
            await p['ws'].close(code=code, message=reason.encode())
        if p['runner']: await asyncio.to_thread(p['runner'].close)
        (self.data_dir/f'{p["id"]}.onnx').unlink(missing_ok=True)
        if p['id'] == self.host: self.host = next(iter(self.players), None)
        if not self.players: self.phase = 'lobby'
    async def websocket(self, request, *, is_admin=False):
        origin = request.headers.get('Origin')
        # HTTPS may terminate at the tunnel while its origin hop uses HTTP.
        # Keep the exact host/port check; never trust arbitrary forwarded hosts.
        allowed_origins = {f'{request.scheme}://{request.host}', f'https://{request.host}'}
        if origin and origin not in allowed_origins:
            raise web.HTTPForbidden(text='不允许跨站连接')
        token = request.query.get('token', '')
        p = None
        if token:
            p = next((q for q in self.players.values() if secrets.compare_digest(q['token'], token)), None)
            if not p and not is_admin:
                raise web.HTTPUnauthorized(text='身份已失效，请重新加入房间')
        elif not is_admin:
            raise web.HTTPForbidden(text='本服暂不支持观战，请先加入房间')
        ws = web.WebSocketResponse(heartbeat=10, max_msg_size=2048)
        await ws.prepare(request)
        if p is not None:
            old = p['ws']
            p.update(ws=ws, connected=True)
            if old is not None and old is not ws:
                await old.close()
        self.sockets.add(ws)
        queue = asyncio.Queue(maxsize=1)
        self.outboxes[ws] = (queue, {"packed-v1":1,"packed-v2":2}.get(request.query.get("format"),0))
        self._wake.set()
        sender = asyncio.create_task(self.send_states(ws, queue))
        try:
            async for msg in ws:
                if msg.type != WSMsgType.TEXT: continue
                try:
                    data = json.loads(msg.data)
                    if data.get('type') == 'ping':
                        await ws.send_json({'type':'pong', 'id':data.get('id')})
                    elif data.get('type') == 'auth':
                        candidate = next((q for q in self.players.values() if secrets.compare_digest(q['token'],str(data.get('token','')))),None)
                        if not candidate: await ws.send_json({'type':'error','message':'身份已失效，请重新加入'}); continue
                        if candidate is not p: continue
                    elif data.get('type') == 'control' and p and p['ws'] is ws:
                        import math
                        vx, yaw = float(data.get('vx',0)), float(data.get('yaw',0))
                        if not math.isfinite(vx) or not math.isfinite(yaw): continue
                        p['target'] = [max(-p['reverse_speed'],min(p['max_speed'],vx)),max(-1.,min(1.,yaw))]
                        p['last'] = time.monotonic()
                        if abs(vx) > .001 or abs(yaw) > .001:
                            p['last_motion'] = p['last']
                except (ValueError, TypeError, AttributeError):
                    continue
        finally:
            self.sockets.discard(ws)
            self.outboxes.pop(ws, None)
            sender.cancel()
            try: await sender
            except asyncio.CancelledError: pass
            if p and p['ws'] is ws:
                p.update(connected=False, ws=None, target=[0.,0.])
        return ws
    async def expire_idle(self, now):
        for player in tuple(self.players.values()):
            if now-player['last_motion'] >= IDLE_TIMEOUT:
                await self.remove(player, idle=True)

    async def loop(self):
        while True:
            begin = time.monotonic()
            async with self.lock:
                await self.expire_idle(begin)
                host = self.players.get(self.host)
                if host and not host['connected']:
                    self.host_missing_since = self.host_missing_since or begin
                    successor = next((p for p in self.players.values() if p['connected']), None)
                    if successor and begin-self.host_missing_since > 10:
                        self.host = successor['id']
                        self.host_missing_since = None
                else:
                    self.host_missing_since = None
                if self.phase == 'countdown' and begin >= self.countdown:
                    self.phase = 'running'
                    for p in self.players.values(): p['status'] = 'running'
                if self.phase == 'running':
                    async def advance(p):
                        if p['status'] != 'running': return
                        target = p['target'] if begin-p['last'] < .5 and p['connected'] else [0.,0.]
                        p['vx'] += max(-.012,min(.012,target[0]-p['vx']))
                        p['yaw'] += max(-.06,min(.06,target[1]-p['yaw']))
                        try:
                            p['state'] = (await asyncio.to_thread(p['runner'].call, {'op':'step','vx':p['vx'],'yaw':p['yaw']}))['state']
                            s = p['state']
                            # A fall is a recoverable pose, not a terminal race state.
                            if s['pos'][0] >= 5 and not s['fallen']:
                                p['finish'] = round((self.tick+1)*DT,2)
                                p['status'] = 'finished'
                        except Exception:
                            p['status'] = 'error'
                            p['ready'] = False
                            await asyncio.to_thread(p['runner'].close)
                            p['runner'] = None
                    await asyncio.gather(*(advance(p) for p in self.players.values()))
                    # Persist at the finish line, before a reset or another racer can end the race.
                    for p in self.players.values():
                        if p['status'] == 'finished' and not p.get('recorded'):
                            self.record_book.add(f'{self.session_id}:{self.race}', p)
                            p['recorded'] = True
                            self.records = self.record_book.top()
                            if self._on_record:
                                self._on_record(self.records)
                    self.tick += 1
                    if self.tick >= 3000 or all(p['status'] != 'running' for p in self.players.values()):
                        for p in self.players.values():
                            if p['status'] == 'running': p['status'] = 'timeout'
                        self.phase = 'finished'
                        record = self.state()
                        for p in record['players']: p.pop('transforms',None)
                        folder = self.data_dir/'results'
                        folder.mkdir(parents=True,exist_ok=True)
                        (folder/f'{time.time_ns()}.json').write_text(json.dumps(record,ensure_ascii=False,indent=2))
            elapsed = time.monotonic()-begin
            self.rtf = min(1.,DT/max(elapsed,.0001))
            now = time.monotonic()
            interval = .04 if self.phase in ('running', 'countdown') else .2
            if now-self.last_broadcast >= interval or self.phase != self.last_broadcast_phase:
                await self.broadcast()
                self.last_broadcast = now
                self.last_broadcast_phase = self.phase
            if self.phase == 'lobby' and not self.players and not self.outboxes:
                self._wake.clear()
                try:
                    await asyncio.wait_for(self._wake.wait(), timeout=.2)
                except asyncio.TimeoutError:
                    pass
            else:
                await asyncio.sleep(max(.001, DT-(time.monotonic()-begin)))


def make_app(runtime, data_dir=None):
    base_data = Path(data_dir) if data_dir is not None else ROOT/'data'
    shared_records = RecordBook(base_data/'records.sqlite3')
    rooms = {}
    def rooms_summary():
        return [r.summary() for r in rooms.values()]
    def sync_records(top):
        for r in rooms.values():
            r.records = top
    for rid, rname, max_p, mode in ROOMS:
        rooms[rid] = Arena(runtime, base_data, record_book=shared_records, room_id=rid, room_name=rname, max_players=max_p, mode=mode, on_record=sync_records)
    admin_tokens = set()
    def is_admin(request):
        token = request.headers.get('X-Admin-Token') or request.query.get('admin_token') or ''
        return bool(token) and any(secrets.compare_digest(t, token) for t in tuple(admin_tokens))
    def get_room(request):
        rid = request.query.get('room') or DEFAULT_ROOM
        room = rooms.get(rid)
        if room is None:
            raise web.HTTPNotFound(text='房间不存在')
        return room
    app = web.Application(client_max_size=32*1024*1024)
    app['arena'] = rooms[DEFAULT_ROOM]
    app['rooms'] = rooms
    async def admin_login(request):
        data = await request.json()
        if not isinstance(data, dict):
            raise web.HTTPBadRequest(text='请求需要 JSON 对象')
        password = str(data.get('password', ''))
        if not secrets.compare_digest(password, ADMIN_PASSWORD):
            raise web.HTTPForbidden(text='管理员密码错误')
        token = secrets.token_urlsafe(24)
        admin_tokens.add(token)
        return web.json_response({'ok': True, 'admin_token': token})
    async def admin_verify(request):
        if not is_admin(request):
            raise web.HTTPUnauthorized(text='管理员会话已失效')
        return web.json_response({'ok': True, 'admin': True})
    async def admin_kick(request):
        if not is_admin(request):
            raise web.HTTPForbidden(text='需要管理员权限')
        room = get_room(request)
        data = await request.json()
        if not isinstance(data, dict) or not isinstance(data.get('id'), str):
            raise web.HTTPBadRequest(text='请选择要踢出的玩家')
        async with room.lock:
            target = room.players.get(data['id'])
            if target is None:
                raise web.HTTPNotFound(text='该玩家已离开')
            await room.remove(target, kicked=True)
        return web.json_response({'ok': True})
    async def index(request):
        if request.query.get('room') in rooms:
            return web.FileResponse(ROOT/'static/index.html')
        return web.FileResponse(ROOT/'static/lobby.html')
    async def room_page(request):
        if request.match_info['room_id'] not in rooms:
            raise web.HTTPNotFound(text='房间不存在')
        return web.FileResponse(ROOT/'static/index.html')
    async def visual_geometry(request):
        return web.FileResponse(ROOT/"static/duck-lod-v1.json.gz", headers={
            "Content-Type":"application/json", "Content-Encoding":"gzip",
            "Cache-Control":"public, max-age=31536000, immutable"})
    async def geometry(request):
        room = get_room(request)
        geom = room.geometry or next((r.geometry for r in rooms.values() if r.geometry), None)
        response = web.json_response(geom or {}, headers={'Cache-Control':'no-store'})
        response.enable_compression()
        return response
    async def state(request): return web.json_response(get_room(request).state())
    async def list_rooms(request): return web.json_response({'rooms': rooms_summary(), 'records': rooms[DEFAULT_ROOM].records})
    async def join(request): return await get_room(request).join(request)
    async def model(request): return await get_room(request).model(request)
    async def action(request): return await get_room(request).action(request)
    async def websocket(request): return await get_room(request).websocket(request, is_admin=is_admin(request))
    async def lifecycle(app):
        tasks = [asyncio.create_task(r.loop()) for r in rooms.values()]
        yield
        for task in tasks:
            task.cancel()
        for task in tasks:
            try: await task
            except asyncio.CancelledError: pass
        for r in rooms.values():
            for p in r.players.values():
                if p['runner']: await asyncio.to_thread(p['runner'].close)
    async def shutdown(app):
        all_sockets = [ws for r in rooms.values() for ws in tuple(r.sockets)]
        await asyncio.gather(*(ws.close(code=1001, message=b'Server shutting down') for ws in all_sockets))
    app.on_shutdown.append(shutdown)
    app.cleanup_ctx.append(lifecycle)
    app.add_routes([web.get('/static/duck-lod-v1.json',visual_geometry),web.get('/',index), web.get('/room/{room_id}',room_page),
        web.get('/api/rooms',list_rooms),
        web.post('/api/admin/login',admin_login), web.get('/api/admin/verify',admin_verify), web.post('/api/admin/kick',admin_kick),
        web.get('/api/state',state),web.get('/api/geometry',geometry),
        web.post('/api/join',join),web.post('/api/model',model),web.post('/api/action',action),web.get('/ws',websocket)])
    app.router.add_static('/static',ROOT/'static')
    return app

if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--runtime',default=str(Path.home()/'microduck_rl'))
    parser.add_argument('--host',default='0.0.0.0')
    parser.add_argument('--port',type=int,default=8000)
    args = parser.parse_args()
    web.run_app(make_app(args.runtime),host=args.host,port=args.port)
