"""Fresh-process comparison: frozen P11 baseline vs P13 production search.
Run as python -m experiments.search_kernel_ab baseline|candidate PAIR OUT.json.
Alternate arm order and identical pair seed; no runtime promise, true private GIS data required."""
import csv,hashlib,importlib.util,json,math,random,statistics,sys,time
from pathlib import Path
from collections import defaultdict
from backend.app.dataset import Dataset
from backend.app.core.graph import Scenario
def load_variant(name):
 p=Path('experiments/baselines/search_kernel_p11.py') if name=='baseline' else Path('backend/app/core/search.py')
 if name not in ('baseline','candidate'):raise ValueError('expected baseline or candidate')
 modname='backend.app.core._search_ab_'+name
 spec=importlib.util.spec_from_file_location(modname,p)
 m=importlib.util.module_from_spec(spec);sys.modules[modname]=m;spec.loader.exec_module(m);return m
def pct(a,p):
 a=sorted(a);q=(len(a)-1)*p;i=int(q);return a[i]*(1-q+i)+a[min(i+1,len(a)-1)]*(q-i)
def main(variant,pair,output):
 module=load_variant(variant);ds=Dataset(Path('data/processed/emergency_data.gpkg'))
 B={v['blocked_segment_id'] for v in ds.demo.values()};sets={}
 for mode,graph in ds.graphs.items():
  d=ds.demo[mode];b={e.edge_id for e in graph.edges_by_id.values() if e.segment_id in B};z=module.path(graph,d['source_node'],d['target_node'],use_astar=True);mid=len(z.edge_ids)//2
  sets[mode]={'A_baseline':Scenario(),'B_closure':Scenario(frozenset(b)),'E_directed_and_damage':Scenario(frozenset([z.edge_ids[mid]]),{z.edge_ids[mid-1]:.45,z.edge_ids[mid+1]:.75})}
 with open('experiments/outputs/benchmark.csv') as f:rows=list(csv.DictReader(f))
 cases={(r['mode'],r['impedance'],r['scenario'],int(r['u']),int(r['v'])) for r in rows}
 for mode in ('drive','walk'):
  for kind in ('time','distance'):
   base=sorted((s,t) for m,i,n,s,t in cases if m==mode and i==kind and n=='A_baseline')
   d=ds.demo[mode];cases.update((mode,kind,'E_directed_and_damage',s,t) for s,t in set(base[::5]+[(d['source_node'],d['target_node'])]))
 cases=sorted(cases)
 # Exactly same seeded order within each independent pair. Each both arm
 # includes same warmup; elapsed excludes initialization and digest.
 tasks=[(*c,alg) for c in cases for alg in (False,True)]
 random.Random(20261230+pair).shuffle(tasks)
 for mode in ('drive','walk'):
  d=ds.demo[mode]
  for alg in (False,True):module.path(ds.graphs[mode],d['source_node'],d['target_node'],use_astar=alg)
 timings=defaultdict(list);all_time=[];digest=hashlib.sha256();n=0
 for mode,kind,name,u,v,alg in tasks:
  started=time.perf_counter();z=module.path(ds.graphs[mode],u,v,kind,sets[mode][name],use_astar=alg);elapsed=(time.perf_counter()-started)*1000
  timings[(mode,kind,name,('astar' if alg else 'dijkstra'))].append(elapsed);all_time.append(elapsed)
  # Raw deterministic semantic fields all checked; elapsed excluded.
  value=(mode,kind,name,u,v,alg,z.reachable,z.cost,z.network_time_s,z.network_distance_m,z.expanded_nodes,z.nodes,z.edge_ids,z.coords)
  digest.update(json.dumps(value,ensure_ascii=False,separators=(',',':'),allow_nan=False).encode()+b'\n')
  n+=1
 # Compare full reverse and forward threshold distances/predecessor order at all
 # common plus maximum service thresholds; include simulated direction damage.
 threshold_hash=hashlib.sha256();threshold_ms=[];threshold_count=0
 for mode,scenes in sets.items():
  graph=ds.graphs[mode];d=ds.demo[mode]
  for kind in ('time','distance'):
   limits=(300,600,900,3600) if kind=='time' else (300,1000,3000,10000)
   for name,scene in scenes.items():
    for reverse in (False,True):
     for limit in limits:
      r=module.search(graph,d['source_node'],impedance=kind,scenario=scene,reverse=reverse,cutoff=limit)
      assert r.expanded==len(r.distances)
      threshold_hash.update(json.dumps([mode,kind,name,reverse,limit,list(r.distances.items()),list(r.previous.items()),r.expanded],separators=(',',':'),allow_nan=False).encode()+b'\n')
      threshold_ms.append(r.elapsed_ms);threshold_count+=1
 def measure(a):return {'n':len(a),'total_ms':sum(a),'mean_ms':statistics.mean(a),'p50_ms':statistics.median(a),'p95_ms':pct(a,.95),'max_ms':max(a)}
 out={'variant':variant,'pair':pair,'case_count':len(cases),'route_searches':n,'semantic_sha256':digest.hexdigest(),'threshold_searches':threshold_count,'threshold_semantic_sha256':threshold_hash.hexdigest(),'route_timings':measure(all_time),'threshold_timings':measure(threshold_ms),'groups':{'/'.join(k):measure(v) for k,v in sorted(timings.items())}}
 Path(output).write_text(json.dumps(out,indent=2)+'\n', encoding='utf-8');print(variant,pair,len(tasks),out['route_timings'],out['threshold_timings'],digest.hexdigest()[:16],flush=True)
if __name__=='__main__':main(sys.argv[1],int(sys.argv[2]),sys.argv[3])
