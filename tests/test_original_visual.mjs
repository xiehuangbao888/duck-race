import assert from 'node:assert/strict';
import {buildOriginalMeshes,makeOriginalDuck} from '../static/original-visual.mjs';
const data={meshes:{a:{vertices:[0,0,0,1,0,0,0,1,0],faces:[0,1,2]}},geoms:[{mesh:'a',color:[.1,.3,.8]},{mesh:'a',color:[1,.5,0]}]};
const meshes=buildOriginalMeshes(data),duck=makeOriginalDuck(data.geoms,meshes);
assert.deepEqual([...meshes.get('a').attributes.position.array],data.meshes.a.vertices);
assert.deepEqual([...meshes.get('a').index.array],data.meshes.a.faces);
assert.equal(duck.parts.length,2);
for(let i=0;i<duck.parts.length;i++){
 const part=duck.parts[i];assert.deepEqual(part.material.color.toArray(),data.geoms[i].color);
 assert.equal(part.geometry,meshes.get('a'));assert.equal(part.material.metalness,.15);assert.equal(part.material.roughness,.65);
 assert.equal(part.material.vertexColors,false);assert.equal(part.isBatchedMesh,undefined);
}
let disposed=0;meshes.get('a').addEventListener('dispose',()=>disposed++);
duck.dispose();assert.equal(disposed,0,'shared original geometry must survive player removal');
console.log('Original topology, part count, colors, material settings and shared geometry lifetime passed.');
