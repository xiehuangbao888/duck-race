import * as THREE from './vendor/three.module.js';
export function chooseLod(distance,current=0,detailed=false){
 const near=detailed?4:2.8,far=detailed?8:5.5,h=.25;
 if(current===0)return distance>far+h?2:distance>near+h?1:0;
 if(current===2)return distance<near-h?0:distance<far-h?1:2;
 return distance<near-h?0:distance>far+h?2:1;
}
export function buildVisualLevels(data){
 return data.levels.map(level=>{
  const meshes=new Map();let vertices=0,indices=0;
  for(const [key,m]of Object.entries(level.meshes)){
   const geo=new THREE.BufferGeometry();
   geo.setAttribute('position',new THREE.Float32BufferAttribute(m.vertices,3));
   geo.setAttribute('normal',new THREE.Float32BufferAttribute(m.normals,3));geo.setIndex(m.faces);
   vertices+=m.vertices.length/3;indices+=m.faces.length;meshes.set(key,geo);
  }
  return {...level,meshes,vertices,indices};
 });
}
export function makeDuckVisual(geoms,levels){
 const group=new THREE.Group(),parts=geoms.map(()=>new THREE.Object3D());
 const material=new THREE.MeshStandardMaterial({color:0xffffff,metalness:.15,roughness:.65});
 const batches=levels.map(level=>{
  const batch=new THREE.BatchedMesh(geoms.length,level.vertices,level.indices,material);
  batch.sortObjects=false;batch.perObjectFrustumCulled=false;batch.frustumCulled=false;batch.castShadow=true;
  const geometries=new Map();
  for(const [key,mesh]of level.meshes)geometries.set(key,batch.addGeometry(mesh));
  const ids=geoms.map(g=>{
   const id=batch.addInstance(geometries.get(g.mesh));batch.setColorAt(id,new THREE.Color(...g.color));return id;
  });
  batch.visible=false;group.add(batch);return {batch,ids};
 });
 return {group,parts,lod:0,batches,
  update(distance,detailed){
   this.lod=chooseLod(distance,this.lod,detailed);
   batches.forEach(({batch},i)=>batch.visible=i===this.lod);
   const {batch,ids}=batches[this.lod];
   parts.forEach((part,i)=>{part.updateMatrix();batch.setMatrixAt(ids[i],part.matrix)});
  },
  dispose(){batches.forEach(({batch})=>batch.dispose());material.dispose()}
 };
}
