import json
import subprocess
import sys
import unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from wire import pack_state

class WireTests(unittest.TestCase):
    def test_browser_decoder_and_size(self):
        poses = [[.123456, -.002345, .234567, 1., 0., 0., 0., 1., 0., 0., 0., 1.]]*30
        state = {'type':'state', 'players':[{'name':'测试鸭🦆', 'transforms':poses}, {'name':'waiting'}]}
        packed = pack_state(state)
        self.assertLess(len(packed), len(json.dumps(state).encode())*.7)
        script = """
import {decodeState} from './static/wire.mjs';
const chunks=[];for await(const c of process.stdin)chunks.push(c);
const b=Buffer.concat(chunks);
const s=decodeState(b.buffer.slice(b.byteOffset,b.byteOffset+b.byteLength));
if(s.players[0].name!=='测试鸭🦆'||s.players[0].transforms.length!==30)throw Error('metadata');
if(Math.abs(s.players[0].transforms[0][0]-.123456)>1e-7)throw Error('precision');
if(s.players[1].transforms)throw Error('empty pose');
if(decodeState('{"type":"error"}').type!=='error')throw Error('legacy');
"""
        subprocess.run(['node','--input-type=module','-e',script], input=packed, check=True, cwd=Path(__file__).resolve().parents[1])
        self.assertIn('transforms',state['players'][0])

    def test_quaternion_wire_matches_browser_matrix_path(self):
        import copy
        import math
        import random
        from wire import quaternion_pose
        def pose(q):
            x,y,z,w=q
            return [.12,-.05,.2,
                    1-2*(y*y+z*z),2*(x*y-z*w),2*(x*z+y*w),
                    2*(x*y+z*w),1-2*(x*x+z*z),2*(y*z-x*w),
                    2*(x*z-y*w),2*(y*z+x*w),1-2*(x*x+y*y)]
        rng=random.Random(42)
        rotations=[[0,0,0,1],[1,0,0,0],[0,1,0,0],[0,0,1,0]]
        for _ in range(512):
            q=[rng.gauss(0,1) for _ in range(4)];norm=math.sqrt(sum(x*x for x in q))
            rotations.append([x/norm for x in q])
        poses=[pose(q) for q in rotations]
        for t in poses:
            converted=quaternion_pose(t)
            self.assertAlmostEqual(sum(x*x for x in converted[3:]),1.,places=12)
        state={'type':'state','time':1.2,'phase':'running','players':[{'id':'duck','pos':[0,0,.12],'transforms':poses}]}
        original=copy.deepcopy(state)
        v1,v2=pack_state(state),pack_state(state,2)
        self.assertEqual(state,original,'Serialization cannot alter authoritative state')
        self.assertLess(len(v2),len(v1)*.61)
        import base64
        script="""
import assert from 'node:assert/strict';
import {prepareState} from './static/poses.mjs';
let text='';for await(const chunk of process.stdin)text+=chunk;
const input=JSON.parse(text);
const decode=x=>{const b=Buffer.from(x,'base64');return prepareState(b.buffer.slice(b.byteOffset,b.byteOffset+b.byteLength),100)};
const a=decode(input[0]).players[0].renderPose.poses,b=decode(input[1]).players[0].renderPose.poses;
assert.equal(a.length,b.length);
for(let i=0;i<a.length;i+=7){
 for(let j=0;j<3;j++)assert.equal(a[i+j],b[i+j]);
 let dot=0,na=0,nb=0;
 for(let j=3;j<7;j++){dot+=a[i+j]*b[i+j];na+=a[i+j]**2;nb+=b[i+j]**2}
 assert.ok(1-Math.abs(dot/Math.sqrt(na*nb))<1e-10,'same rotation up to quaternion sign');
 assert.ok(Math.abs(nb-1)<2e-7,'normalized quaternion');
}
console.log('516 identity/half-turn/random orientations: matrix and quaternion browser paths agree.');
"""
        subprocess.run(['node','--input-type=module','-e',script],input=json.dumps([base64.b64encode(v1).decode(),base64.b64encode(v2).decode()]).encode(),check=True,cwd=Path(__file__).resolve().parents[1])
