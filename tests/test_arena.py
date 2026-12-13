import asyncio
import json
import os
import sys
import time
import unittest
import tempfile
from urllib.parse import quote
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from aiohttp.test_utils import TestClient, TestServer
from server import make_app

class ArenaTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.client = TestClient(TestServer(make_app(os.environ.get('MICRODUCK_RUNTIME',str(Path.home()/'microduck_rl')), data_dir=self.temp.name)))
        await self.client.start_server()
        self.arena = self.client.app['arena']
    async def asyncTearDown(self):
        await self.client.close()
        self.temp.cleanup()
    async def join(self,name):
        r = await self.client.post('/api/join',json={'name':name})
        self.assertEqual(r.status,200)
        p = await r.json()
        return p, {'Authorization':'Bearer '+p['token']}
    async def test_websocket_origin_behind_https_tunnel(self):
        host = self.client.make_url('/').authority
        p, _ = await self.join('origin-tester')
        # Unauthenticated spectator WS must be rejected.
        self.assertEqual((await self.client.get('/ws')).status, 403)
        for origin in (f'http://{host}', f'https://{host}'):
            async with self.client.ws_connect(f'/ws?token={p["token"]}', headers={'Origin':origin}) as ws:
                message = await ws.receive_json(timeout=2)
                self.assertEqual(message['type'], 'state')
        for origin in ('https://untrusted.example', 'null', f'https://{host}.evil.example'):
            response = await self.client.get(f'/ws?token={p["token"]}', headers={'Origin':origin})
            self.assertEqual(response.status, 403)
    async def test_packed_stream_and_latest_only_queue(self):
        import struct
        p, _ = await self.join('packed-tester')
        async with self.client.ws_connect(f'/ws?format=packed-v1&token={p["token"]}') as ws:
            message = await ws.receive(timeout=2)
            size = struct.unpack_from('<I', message.data)[0]
            state = json.loads(message.data[4:4+size])
            self.assertEqual(state['type'], 'state')
        queue = asyncio.Queue(maxsize=1)
        key = object()
        self.arena.outboxes[key] = (queue, False)
        try:
            for tick in range(20):
                self.arena.tick = tick
                await self.arena.broadcast()
            self.assertEqual(queue.qsize(), 1)
            self.assertEqual(json.loads(queue.get_nowait())['time'], .38)
        finally:
            self.arena.outboxes.pop(key)

    async def test_quaternion_protocol_and_legacy_side_by_side(self):
        import struct
        p1, _ = await self.join('quat-old')
        p2, _ = await self.join('quat-new')
        async with self.client.ws_connect(f'/ws?format=packed-v1&token={p1["token"]}') as old, self.client.ws_connect(f'/ws?format=packed-v2&token={p2["token"]}') as new:
            for connection,quaternion in [(old,False),(new,True)]:
                message=await connection.receive(timeout=2)
                size=struct.unpack_from('<I',message.data)[0]
                metadata=json.loads(message.data[4:4+size])
                self.assertEqual(metadata.get('pose_format')=='xyz-quat-xyzw',quaternion)

    async def test_application_ping(self):
        p, _ = await self.join('ping-tester')
        async with self.client.ws_connect(f'/ws?token={p["token"]}') as ws:
            await ws.send_json({'type':'ping','id':123.5})
            for _ in range(5):
                data=await ws.receive_json(timeout=2)
                if data['type']=='pong':
                    self.assertEqual(data['id'],123.5)
                    break
            else:
                self.fail('No application pong received')

    async def test_browser_visual_asset(self):
        r=await self.client.get('/static/duck-lod-v1.json')
        self.assertEqual(r.status,200)
        self.assertEqual(r.headers['Content-Encoding'],'gzip')
        data=await r.json()
        self.assertEqual(len(data['geoms']),70)
        self.assertEqual([x['name'] for x in data['levels']],['near','middle','far'])
        self.assertIn('immutable',r.headers['Cache-Control'])

    async def test_authority_and_room_limit(self):
        p,h = await self.join('host')
        q,j = await self.join('guest')
        r = await self.client.post('/api/action',headers=j,json={'op':'start'})
        self.assertEqual(r.status,403)
        r = await self.client.post('/api/action',headers=h,json={'op':'start'})
        self.assertEqual(r.status,409)
        r = await self.client.post('/api/action',json={'op':'reset'})
        self.assertEqual(r.status,401)
        await self.join('third')
        self.assertEqual({x['lane'] for x in self.arena.players.values()}, {0,1,2})
        r = await self.client.post('/api/join',json={'name':'fourth'})
        self.assertEqual(r.status,409)
        public = await (await self.client.get('/api/state')).text()
        self.assertNotIn(p['token'],public)
        r = await self.client.post('/api/action',headers=h,json={'op':'kick','id':q['id']})
        self.assertEqual(r.status,200)
        new,_=await self.join('replacement')
        self.assertEqual(self.arena.players[new['id']]['lane'],1)
    async def test_host_kick_in_all_phases(self):
        from aiohttp import WSMsgType
        host,h=await self.join('host')
        for phase in ('lobby','countdown','running','finished'):
            async with self.arena.lock:
                self.arena.phase='lobby'
            guest,g=await self.join('guest')
            ws=await self.client.ws_connect(f'/ws?token={guest["token"]}')
            await ws.send_json({'type':'ping','id':1})
            while (await ws.receive_json(timeout=2)).get('type')!='pong': pass
            self.arena.phase=phase
            self.arena.countdown=time.monotonic()+100
            r=await self.client.post('/api/action',headers=g,json={'op':'kick','id':host['id']})
            self.assertEqual(r.status,403)
            r=await self.client.post('/api/action',headers=h,json={'op':'kick','id':host['id']})
            self.assertEqual(r.status,400)
            request=asyncio.create_task(self.client.post('/api/action',headers=h,json={'op':'kick','id':guest['id']}))
            while True:
                message=await ws.receive(timeout=3)
                if message.type==WSMsgType.CLOSE:
                    self.assertEqual(message.data,4001)
                    break
            self.assertEqual((await request).status,200)
            self.assertNotIn(guest['id'],self.arena.players)
            self.assertEqual(self.arena.host,host['id'])
            r=await self.client.post('/api/action',headers=g,json={'op':'ready'})
            self.assertEqual(r.status,401)
            await ws.close()
        r=await self.client.post('/api/action',headers=h,json={'op':'kick','id':'missing'})
        self.assertEqual(r.status,404)

    async def test_idle_timeout_and_motion(self):
        from aiohttp import WSMsgType
        host,h=await self.join('idle-host')
        guest,g=await self.join('active-guest')
        a=self.arena.players[host['id']]
        b=self.arena.players[guest['id']]
        a['last_motion']=time.monotonic()-299
        await self.arena.expire_idle(time.monotonic())
        self.assertIn(host['id'],self.arena.players)
        ws=await self.client.ws_connect(f'/ws?token={host["token"]}')
        async def control(vx,yaw):
            await ws.send_json({'type':'control','vx':vx,'yaw':yaw})
            await ws.send_json({'type':'ping','id':9})
            while (await ws.receive_json(timeout=2)).get('type')!='pong': pass
        old=a['last_motion']
        await control(0,0)
        self.assertEqual(a['last_motion'],old)
        await control(0,1)
        self.assertGreater(a['last_motion'],old)
        # Pass a future monotonic time so the real loop cannot race this check.
        now=time.monotonic()
        b['last_motion']=now+299
        expire=asyncio.create_task(self.arena.expire_idle(now+301))
        while True:
            message=await ws.receive(timeout=3)
            if message.type==WSMsgType.CLOSE:
                self.assertEqual(message.data,4002)
                break
        await expire
        self.assertNotIn(host['id'],self.arena.players)
        self.assertEqual(self.arena.host,guest['id'])
        await ws.close()
        await self.arena.expire_idle(now+600)
        self.assertFalse(self.arena.players)
        self.assertEqual(self.arena.phase,'lobby')

    async def test_invalid_upload(self):
        p,h=await self.join('upload')
        r=await self.client.post('/api/model',headers=h,data=b'not onnx')
        self.assertEqual(r.status,400)
        r=await self.client.post('/api/model',headers=h|{'X-Policy-Contract':'microduck-61-v1'},data=b'not onnx')
        self.assertEqual(r.status,400)
        self.assertIsNone(self.arena.players[p['id']]['runner'])
        await self.client.post('/api/action',headers=h,json={'op':'leave'})
    async def test_finish_fall_and_timeout(self):
        class FakeRunner:
            def __init__(self, pos, fallen=False):
                self.pos, self.fallen, self.calls = pos, fallen, 0
            def call(self, command):
                self.calls += 1
                return {'state':{'pos':self.pos,'speed':0.,'fallen':self.fallen,'transforms':[]}}
            def close(self): pass
        p,h=await self.join('finish'); q,j=await self.join('fall')
        a,b=self.arena.players[p['id']],self.arena.players[q['id']]
        a.update(runner=FakeRunner([5.01,0,.12]),status='running')
        b.update(runner=FakeRunner([.5,0,.04],True),status='running')
        self.arena.phase='running'
        await asyncio.sleep(.08)
        self.assertEqual(a['finish'],.02)
        self.assertEqual(a['status'],'finished')
        self.assertEqual(b['status'],'running')
        self.assertTrue(b['state']['fallen'])
        self.assertEqual(self.arena.phase,'running')
        self.assertGreater(b['runner'].calls, 1)
        self.assertEqual([r['finish'] for r in self.arena.state()['records']], [.02])
        # Falling over the line does not finish; recovery does, including recovery time.
        b['runner'].pos = [5.01,0,.04]
        await asyncio.sleep(.06)
        self.assertIsNone(b['finish'])
        self.assertEqual(self.arena.phase,'running')
        recovery_tick = self.arena.tick
        b['runner'].fallen = False
        b['runner'].pos = [5.01,0,.12]
        await asyncio.sleep(.06)
        self.assertEqual(b['status'],'finished')
        self.assertGreater(b['finish'], recovery_tick*.02)
        self.assertEqual(self.arena.phase,'finished')
        self.assertEqual(len(self.arena.state()['records']),2)
        a.update(runner=FakeRunner([1,0,.12]),status='running',finish=None)
        b.update(runner=FakeRunner([1,.6,.12]),status='running')
        # Old lateral/backward boundary coordinates no longer terminate a racer.
        a['runner'].pos = [-.5, 0, .12]
        self.arena.phase='running'
        await asyncio.sleep(.06)
        self.assertEqual(a['status'],'running')
        self.assertEqual(b['status'],'running')
        self.arena.tick=2999
        self.arena.phase='running'
        await asyncio.sleep(.08)
        self.assertEqual(a['status'],'timeout')
        self.assertEqual(b['status'],'timeout')
        self.assertEqual(self.arena.tick,3000)

    async def test_two_real_models_controls_and_reset(self):
        p,h=await self.join('driver'); q,j=await self.join('idle')
        ws=await self.client.ws_connect(f'/ws?token={p["token"]}'); other=await self.client.ws_connect(f'/ws?token={q["token"]}')
        # A real browser consumes state frames and answers WebSocket heartbeats.
        async def consume(connection):
            async for message in connection: pass
        readers=[asyncio.create_task(consume(c)) for c in (ws,other)]
        for headers in (h,j):
            if headers is h:
                r=await self.client.post('/api/model?builtin=1',headers=headers,json={})
            else:
                model=Path(self.arena.runtime)/'models/official/velstand.onnx'
                r=await self.client.post('/api/model',headers=headers|{'X-Policy-Contract':'microduck-61-v1', 'X-Model-Name-Encoded':quote('自训 / 加速鸭🦆 +30%.onnx',safe='')},data=model.read_bytes())
            self.assertEqual(r.status,200,await r.text())
            r=await self.client.post('/api/action',headers=headers,json={'op':'ready'})
            self.assertEqual(r.status,200)
        self.assertEqual(self.arena.players[q['id']]['model'], '自训 / 加速鸭🦆 +30%.onnx')
        r=await self.client.post('/api/action',headers=h,json={'op':'speed','max_speed':.42})
        self.assertEqual(r.status,200)
        self.assertEqual(self.arena.players[p['id']]['max_speed'],.42)
        self.assertFalse(self.arena.players[p['id']]['ready'])
        for value in [0, 6, 'bad', 'nan']:
            r=await self.client.post('/api/action',headers=h,json={'op':'speed','max_speed':value})
            self.assertEqual(r.status,400)
        self.assertEqual(self.arena.players[p['id']]['reverse_speed'], .35)
        r=await self.client.post('/api/action',headers=h,json={'op':'reverse_speed','reverse_speed':.28})
        self.assertEqual(r.status,200)
        self.assertFalse(self.arena.players[p['id']]['ready'])
        self.assertEqual(self.arena.players[q['id']]['reverse_speed'], .35)
        public=await (await self.client.get('/api/state')).json()
        self.assertEqual(next(x for x in public['players'] if x['id']==p['id'])['reverse_speed'], .28)
        for value in [0, -1, 6, 'nan', 'bad']:
            r=await self.client.post('/api/action',headers=h,json={'op':'reverse_speed','reverse_speed':value})
            self.assertEqual(r.status,400)
        await ws.send_json({'type':'control','vx':-2,'yaw':0})
        await asyncio.sleep(.05)
        self.assertEqual(self.arena.players[p['id']]['target'][0],-.28)
        await ws.send_json({'type':'control','vx':.9,'yaw':0})
        await asyncio.sleep(.05)
        self.assertEqual(self.arena.players[p['id']]['target'][0],.42)
        await self.client.post('/api/action',headers=h,json={'op':'ready'})
        geo=await (await self.client.get('/api/geometry')).json()
        self.assertGreater(len(geo['geoms']),10)
        r=await self.client.post('/api/action',headers=h,json={'op':'start'})
        self.assertEqual(r.status,200)
        r=await self.client.post('/api/action',headers=h,json={'op':'speed','max_speed':.5})
        self.assertEqual(r.status,409)
        r=await self.client.post('/api/action',headers=h,json={'op':'reverse_speed','reverse_speed':.5})
        self.assertEqual(r.status,409)
        self.arena.countdown=time.monotonic()-1
        for _ in range(35):
            await ws.send_json({'type':'control','vx':.3,'yaw':0,'id':q['id']})
            await asyncio.sleep(.05)
        a,b=self.arena.players[p['id']],self.arena.players[q['id']]
        self.assertGreater(a['vx'],.25)
        self.assertEqual(b['vx'],0)
        self.assertGreater(a['state']['pos'][0],b['state']['pos'][0]+.01)
        # Reject non-finite input and decay on missing heartbeats.
        await ws.send_str('{"type":"control","vx":NaN,"yaw":0}')
        await ws.close()
        await asyncio.sleep(1.1)
        self.assertEqual(a['vx'],0)
        r=await self.client.post('/api/action',headers=h,json={'op':'reset'})
        self.assertEqual(r.status,200)
        self.assertEqual(self.arena.phase,'lobby')
        self.assertEqual(a['state']['pos'],[0.,0.,.125])
        self.assertFalse(a['ready'])
        await other.close()
        await self.client.post('/api/action',headers=j,json={'op':'leave'})
        await self.client.post('/api/action',headers=h,json={'op':'leave'})
        await asyncio.gather(*readers)
        print('Two real policies: independent controls, finite states, watchdog and reset passed.')

    async def test_solo_and_versus_rooms_no_spectators(self):
        rooms_resp = await self.client.get('/api/rooms')
        self.assertEqual(rooms_resp.status, 200)
        rooms_data = (await rooms_resp.json())['rooms']
        self.assertEqual(len(rooms_data), 27)
        versus = [r for r in rooms_data if r['mode'] == 'versus']
        solo = [r for r in rooms_data if r['mode'] == 'solo']
        self.assertEqual([r['id'] for r in versus], ['room-1', 'room-2'])
        self.assertTrue(all(r['max_players'] == 3 for r in versus))
        self.assertEqual(len(solo), 25)
        self.assertTrue(all(r['max_players'] == 1 for r in solo))
        self.assertEqual((await self.client.get('/api/state?room=room-99')).status, 404)
        # Versus rooms accept 3 players each.
        r1 = [await (await self.client.post('/api/join?room=room-1', json={'name': f'A{i}'})).json() for i in range(3)]
        self.assertEqual((await self.client.post('/api/join?room=room-1', json={'name': 'A4'})).status, 409)
        r2 = [await (await self.client.post('/api/join?room=room-2', json={'name': f'B{i}'})).json() for i in range(3)]
        self.assertEqual((await self.client.post('/api/join?room=room-2', json={'name': 'B4'})).status, 409)
        # Solo room accepts exactly 1 player.
        s_player = await (await self.client.post('/api/join?room=solo-1', json={'name': 'Solo1'})).json()
        self.assertEqual((await self.client.post('/api/join?room=solo-1', json={'name': 'Solo2'})).status, 409)
        # Cross-room token rejected.
        cross = await self.client.post('/api/action?room=room-2', headers={'Authorization': f"Bearer {r1[0]['token']}"}, json={'op': 'leave'})
        self.assertEqual(cross.status, 401)
        # No spectators allowed on WS.
        self.assertEqual((await self.client.get('/ws?room=solo-1')).status, 403)
        self.assertEqual((await self.client.get('/ws?room=solo-1&token=invalid')).status, 401)
        async with self.client.ws_connect(f'/ws?room=solo-1&token={s_player["token"]}') as ws:
            msg = await ws.receive_json(timeout=2)
            self.assertEqual(msg['room'], 'solo-1')
            self.assertEqual(msg['max_players'], 1)
        # Lobby and room routes.
        lobby_html = await (await self.client.get('/')).text()
        self.assertIn('一键进入空闲单人房', lobby_html)
        self.assertEqual((await self.client.get('/room/room-1')).status, 200)
        self.assertEqual((await self.client.get('/room/room-2')).status, 200)
        self.assertEqual((await self.client.get('/room/solo-1')).status, 200)
        self.assertEqual((await self.client.get('/room/solo-25')).status, 200)
        self.assertEqual((await self.client.get('/room/solo-26')).status, 404)
        # Admin login, unrestricted room WS entry, and kicking any player.
        self.assertEqual((await self.client.post('/api/admin/login', json={'password': 'wrong'})).status, 403)
        admin_resp = await self.client.post('/api/admin/login', json={'password': '666666'})
        self.assertEqual(admin_resp.status, 200)
        admin_token = (await admin_resp.json())['admin_token']
        self.assertEqual((await self.client.get('/api/admin/verify', headers={'X-Admin-Token': admin_token})).status, 200)
        # Admin can connect via WS even to a full solo room without joining.
        async with self.client.ws_connect(f'/ws?room=solo-1&admin_token={admin_token}') as admin_ws:
            msg = await admin_ws.receive_json(timeout=2)
            self.assertEqual(msg['room'], 'solo-1')
            self.assertEqual(len(msg['players']), 1)
        # Non-admin kick is forbidden; admin can kick the solo player out.
        self.assertEqual((await self.client.post('/api/admin/kick?room=solo-1', json={'id': s_player['id']})).status, 403)
        kick_resp = await self.client.post('/api/admin/kick?room=solo-1', headers={'X-Admin-Token': admin_token}, json={'id': s_player['id']})
        self.assertEqual(kick_resp.status, 200)
        s_after = await (await self.client.get('/api/state?room=solo-1')).json()
        self.assertEqual(s_after['players'], [])

    async def test_64_dim_policy_upload_and_inference(self):
        import numpy as np, onnx
        from onnx import helper, TensorProto
        w = np.zeros((64, 14), dtype=np.float32)
        w_init = helper.make_tensor('W', TensorProto.FLOAT, [64, 14], w.flatten().tolist())
        node = helper.make_node('MatMul', ['obs', 'W'], ['actions'])
        graph = helper.make_graph(
            [node], 'policy64',
            [helper.make_tensor_value_info('obs', TensorProto.FLOAT, [1, 64])],
            [helper.make_tensor_value_info('actions', TensorProto.FLOAT, [1, 14])],
            [w_init],
        )
        model = helper.make_model(graph, opset_imports=[helper.make_opsetid('', 17)])
        model.ir_version = 8
        p, h = await self.join('policy64-tester')
        r = await self.client.post(
            '/api/model',
            headers=h | {'X-Policy-Contract': 'microduck-61-v1', 'X-Model-Name-Encoded': quote('test_64d.onnx', safe='')},
            data=model.SerializeToString(),
        )
        self.assertEqual(r.status, 200, await r.text())
        self.assertEqual(self.arena.players[p['id']]['model'], 'test_64d.onnx')
        step_res = await asyncio.to_thread(self.arena.players[p['id']]['runner'].call, {'op': 'step', 'vx': 0.3, 'yaw': 0.0})
        self.assertIn('state', step_res)
        self.assertEqual(len(step_res['state']['pos']), 3)

if __name__=='__main__': unittest.main()
