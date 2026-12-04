"""Isolated snapshot microbenchmark, not an end-to-end FPS benchmark."""
import json
import timeit
import numpy as np
rng=np.random.default_rng(42)
x=rng.normal(size=(80,3));r=rng.normal(size=(80,9));ids=list(range(64))
def previous():
    return [np.concatenate((x[i],r[i])).round(6).tolist() for i in ids]
def batched():
    return np.concatenate((x[ids],r[ids]),axis=1).round(6).tolist()
assert previous()==batched()
old=min(timeit.repeat(previous,number=3000,repeat=3))/3000
new=min(timeit.repeat(batched,number=3000,repeat=3))/3000
print(json.dumps({'geoms':len(ids),'previous_us':round(old*1e6,2),'batched_us':round(new*1e6,2),'speedup':round(old/new,2),'identical_output':True}))
