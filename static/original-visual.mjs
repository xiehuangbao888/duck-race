import * as THREE from './vendor/three.module.js';
// Original MuJoCo render meshes, unchanged topology, one original-color material
// per part. This intentionally restores the pre-LOD visual path.
export function buildOriginalMeshes(data){
 const meshes=new Map();
 for(const [id,m]of Object.entries(data.meshes)){
  const geo=new THREE.BufferGeometry();
  geo.setAttribute('position',new THREE.Float32BufferAttribute(m.vertices,3));
  geo.setIndex(m.faces);geo.computeVertexNormals();meshes.set(id,geo);
 }
 return meshes;
}
export function makeOriginalDuck(geoms,meshes){
 const group=new THREE.Group(),parts=[];
 for(const g of geoms){
  const material=new THREE.MeshStandardMaterial({color:new THREE.Color(...g.color),metalness:.15,roughness:.65});
  const mesh=new THREE.Mesh(meshes.get(g.mesh),material);mesh.castShadow=true;
  group.add(mesh);parts.push(mesh);
 }
 return {group,parts,dispose(){parts.forEach(mesh=>mesh.material.dispose())}};
}
