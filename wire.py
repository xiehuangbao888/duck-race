"""Optional WebSocket formats; the authoritative simulation state is read-only."""
import json
import math
import struct


def quaternion_pose(pose):
    """MuJoCo row-major rotation matrix -> normalized Three.js x,y,z,w."""
    a,b,c,d,e,f,g,h,i = pose[3:12]
    trace=a+e+i
    if trace>0:
        s=math.sqrt(trace+1)*2
        x,y,z,w=(h-f)/s,(c-g)/s,(d-b)/s,s/4
    elif a>e and a>i:
        s=math.sqrt(1+a-e-i)*2
        x,y,z,w=s/4,(b+d)/s,(c+g)/s,(h-f)/s
    elif e>i:
        s=math.sqrt(1+e-a-i)*2
        x,y,z,w=(b+d)/s,s/4,(f+h)/s,(c-g)/s
    else:
        s=math.sqrt(1+i-a-e)*2
        x,y,z,w=(c+g)/s,(f+h)/s,s/4,(d-b)/s
    norm=math.sqrt(x*x+y*y+z*z+w*w)
    return (*pose[:3],x/norm,y/norm,z/norm,w/norm)


def pack_state(state, version=1):
    if version not in (1,2):
        raise ValueError('Unsupported pose protocol')
    metadata = dict(state)
    metadata['players'] = []
    if version==2:
        metadata['pose_format']='xyz-quat-xyzw'
    values = []
    for player in state['players']:
        item = dict(player)
        poses = item.pop('transforms', [])
        item['pose_count'] = len(poses)
        metadata['players'].append(item)
        values.extend(value for pose in poses for value in (quaternion_pose(pose) if version==2 else pose))
    header = json.dumps(metadata, ensure_ascii=False, allow_nan=False, separators=(',', ':')).encode()
    return struct.pack('<I', len(header)) + header + struct.pack(f'<{len(values)}f', *values)
