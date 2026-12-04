"""Build browser-only LODs from exported render geometry; never edits MJCF."""
import argparse,gzip,json,hashlib
from pathlib import Path
import numpy as np
import fast_simplification

def normal_vectors(points,faces):
    normals=np.zeros_like(points)
    corners=points[faces]
    cross=np.cross(corners[:,1]-corners[:,0],corners[:,2]-corners[:,0])
    for i in range(3):np.add.at(normals,faces[:,i],cross)
    size=np.linalg.norm(normals,axis=1,keepdims=True)
    return np.divide(normals,size,out=np.zeros_like(normals),where=size>1e-12)

def build(source):
    levels=[]
    for name,ratio in [('near',.2),('middle',.07),('far',.02)]:
        meshes={}
        for key,mesh in source['meshes'].items():
            points=np.array(mesh['vertices'],dtype=np.float64).reshape(-1,3)
            faces=np.array(mesh['faces'],dtype=np.int32).reshape(-1,3)
            target=min(len(faces),max(64,int(len(faces)*ratio)))
            if target<len(faces):
                # Weld coincident STL vertices before quadric edge collapse.
                if name=='near':
                    unique,inverse=np.unique(points.round(6),axis=0,return_inverse=True)
                else:
                    # Distant parts tolerate sub-millimetre vertex clustering,
                    # which also joins tiny disconnected CAD tessellation islands.
                    cell=np.ptp(points,axis=0).max()/(96 if name=='middle' else 40)
                    _,inverse=np.unique(np.floor((points-points.min(axis=0))/max(cell,1e-9)),axis=0,return_inverse=True)
                    unique=np.zeros((inverse.max()+1,3));np.add.at(unique,inverse,points)
                    unique/=np.bincount(inverse)[:,None]
                faces=inverse[faces].astype(np.int32)
                faces=faces[(faces[:,0]!=faces[:,1])&(faces[:,1]!=faces[:,2])&(faces[:,0]!=faces[:,2])]
                _,first=np.unique(np.sort(faces,axis=1),axis=0,return_index=True)
                faces=faces[np.sort(first)]
                if len(faces)>target:
                    points,faces=fast_simplification.simplify(unique,faces,target_count=target,agg=7.)
                else:points=unique
            assert np.isfinite(points).all() and len(faces)>0
            assert faces.min()>=0 and faces.max()<len(points)
            meshes[key]={'vertices':points.round(6).ravel().tolist(),'faces':faces.ravel().tolist(),
                         'normals':normal_vectors(points,faces).round(5).ravel().tolist()}
        triangles=sum(len(meshes[g['mesh']]['faces'])//3 for g in source['geoms'])
        levels.append({'name':name,'meshes':meshes,'triangles':triangles})
    return {'version':1,'geoms':source['geoms'],'levels':levels,
            'original_triangles':sum(len(source['meshes'][g['mesh']]['faces'])//3 for g in source['geoms'])}

if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('source');parser.add_argument('output');args=parser.parse_args()
    raw=gzip.decompress(Path(args.source).read_bytes());source=json.loads(raw)
    output=build(source);output['source_sha256']=hashlib.sha256(raw).hexdigest()
    encoded=json.dumps(output,separators=(',',':')).encode()
    Path(args.output).write_bytes(gzip.compress(encoded,compresslevel=9,mtime=0))
    print(json.dumps({'original_triangles':output['original_triangles'],'levels':[{k:l[k] for k in ['name','triangles']} for l in output['levels']], 'json_bytes':len(encoded),'gzip_bytes':Path(args.output).stat().st_size}))
