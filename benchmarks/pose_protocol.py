"""Isolated deterministic A/B replay. No room or persistent records touched."""
import argparse,copy,json,math,sys,time
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from server import Runner
from wire import pack_state,quaternion_pose

def main():
 parser=argparse.ArgumentParser();parser.add_argument('--runtime',required=True);parser.add_argument('--policy',action='append',required=True);args=parser.parse_args()
 reports=[]
 for path in args.policy:
  runners=[];max_error=0;counts=0;totals=[0,0];timings=[0.,0.]
  try:
   for _ in range(2):
    runner=Runner(args.runtime,path);runners.append(runner);runner.receive(30)
   for tick in range(200):
    vx=.4 if tick<80 else -.35 if tick<140 else 0.
    command={'op':'step','vx':vx,'yaw':0. if tick<140 else .5}
    before=runners[0].call(command)['state'];after=runners[1].call(command)['state']
    assert before==after,f'Physics diverged at step {tick}'
    original=copy.deepcopy(after)
    state={'type':'state','phase':'running','time':(tick+1)*.02,'race':1,'players':[
     {'id':str(i),'name':'test','lane':i,'model':Path(path).name,**after} for i in range(3)]}
    for version in (1,2):
     started=time.perf_counter();packet=pack_state(state,version);timings[version-1]+=time.perf_counter()-started;totals[version-1]+=len(packet)
    assert after==original,'Transport mutated simulation'
    for pose in after['transforms']:
     x,y,z,w=quaternion_pose(pose)[3:]
     reconstructed=[1-2*(y*y+z*z),2*(x*y-z*w),2*(x*z+y*w),2*(x*y+z*w),1-2*(x*x+z*z),2*(y*z-x*w),2*(x*z-y*w),2*(y*z+x*w),1-2*(x*x+y*y)]
     max_error=max(max_error,max(abs(a-b) for a,b in zip(pose[3:],reconstructed)));counts+=1
   report={'policy':Path(path).name,'steps':200,'snapshots_exactly_equal':True,'compared_part_poses':counts,'max_rotation_matrix_error':max_error,
           'three_duck_mean_bytes_v1':round(totals[0]/200),'three_duck_mean_bytes_v2':round(totals[1]/200),
           'packet_reduction_percent':round((1-totals[1]/totals[0])*100,2),'mean_encode_ms_v1':round(timings[0]*1000/200,3),'mean_encode_ms_v2':round(timings[1]*1000/200,3)}
   reports.append(report);print(json.dumps(report),flush=True)
  finally:
   for runner in runners:runner.close()
 return reports
if __name__=='__main__':main()
