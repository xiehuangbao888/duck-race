import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {gunzipSync} from 'node:zlib';
import {Matrix4} from '../static/vendor/three.module.js';
import {chooseLod,buildVisualLevels,makeDuckVisual} from '../static/duck-visual.mjs';
const data=JSON.parse(gunzipSync(readFileSync(new URL('../static/duck-lod-v1.json.gz',import.meta.url))));
const levels=buildVisualLevels(data);
assert.equal(data.geoms.length,70);
for(let i=0;i<levels.length;i++){
 assert.ok(levels[i].triangles<data.original_triangles);
 if(i)assert.ok(levels[i].triangles<levels[i-1].triangles);
 for(const geo of levels[i].meshes.values()){
  const n=geo.attributes.position.count;
  assert.equal(geo.attributes.normal.count,n);
  for(const index of geo.index.array)assert.ok(index<n);
  for(const x of geo.attributes.position.array)assert.ok(Number.isFinite(x));
 }
}
assert.equal(chooseLod(2,0),0);
assert.equal(chooseLod(3.2,0),1);
assert.equal(chooseLod(2.7,1),1,'threshold hysteresis');
assert.equal(chooseLod(7,1),2);
const visual=makeDuckVisual(data.geoms,levels);
visual.parts[0].position.set(1,2,3);visual.parts[0].rotation.z=.7;
visual.update(2,false);
assert.equal(visual.batches.filter(x=>x.batch.visible).length,1);
let matrix=new Matrix4();visual.batches[0].batch.getMatrixAt(visual.batches[0].ids[0],matrix);
assert.ok(matrix.equals(visual.parts[0].matrix)||matrix.elements.every((v,i)=>Math.abs(v-visual.parts[0].matrix.elements[i])<1e-6));
visual.update(8,false);assert.equal(visual.lod,2);
visual.batches[2].batch.getMatrixAt(visual.batches[2].ids[0],matrix);
assert.ok(Math.abs(matrix.elements[12]-1)<1e-6);
assert.equal(visual.batches[0].batch.visible,false);
visual.dispose();
console.log('LOD indices/normals, distance hysteresis, batched transforms, visibility and disposal passed.');
