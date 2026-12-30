"""Real, seeded, repeatable experiments. Outputs are private; no manufactured results."""
from __future__ import annotations
from pathlib import Path
from collections import Counter,defaultdict
from dataclasses import asdict
import argparse,csv,hashlib,json,math,platform,random,statistics,time,os
import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from backend.app.dataset import Dataset,DISPLAY
from backend.app.core.astar import astar
from backend.app.core.dijkstra import dijkstra
from backend.app.core.graph import Scenario,EMPTY
from backend.app.core.mclp import coverage_map,greedy,summarize

def write_json(path,x):path.write_text(json.dumps(x,ensure_ascii=False,indent=2),encoding='utf8')
def pool(ds,mode):
    g=ds.graphs[mode];l,b,r,t=ds.cfg['bbox'];out=[]
    for n,p in sorted(g.nodes.items()):
        x,y=DISPLAY.transform(*p)
        if l+.00001<x<r-.00001 and b+.00001<y<t-.00001:out.append(n)
    return out
def stratify(ds,mode,n,seed):
    g=ds.graphs[mode];rng=random.Random(seed);nodes=pool(ds,mode);pairs=[];seen=set();targets=[n//3,n//3,n-2*(n//3)];counts=[0,0,0]
    for _ in range(n*100):
        u,v=rng.sample(nodes,2)
        if (u,v) in seen:continue
        d=math.dist(g.nodes[u],g.nodes[v]);i=0 if d<2000 else 1 if d<=5000 else 2
        if counts[i]>=targets[i]:continue
        pairs.append((u,v,i,d));seen.add((u,v));counts[i]+=1
        if len(pairs)>=n:break
    if len(pairs)!=n:raise RuntimeError('stratified sample incomplete')
    return pairs
def geo(ds,g,n):
    x,y=DISPLAY.transform(*g.nodes[n]);return {'lon':x,'lat':y}
def demo_pair(ds,mode,seed):
    g=ds.graphs[mode];rng=random.Random(seed);nodes=pool(ds,mode)
    for _ in range(120):
        u,v=rng.sample(nodes,2)
        a=astar(g,u,v)
        if not a.reachable or not (1200<a.network_distance_m<7000):continue
        sample=list(a.edge_ids[len(a.edge_ids)//4:3*len(a.edge_ids)//4]) or list(a.edge_ids)
        rng.shuffle(sample);sample.sort(key=lambda i:g.edges_by_id[i].risk_proxy_level,reverse=True)
        for eid in sample[:25]:
            seg=g.edges_by_id[eid].segment_id
            s=Scenario(frozenset(g.segment_to_edges[seg]))
            b=astar(g,u,v,'time',s)
            if b.reachable and b.cost>a.cost+.1:
                return {'origin':geo(ds,g,u),'destination':geo(ds,g,v),'source_node':u,'target_node':v,'blocked_segment_id':seg,
                        'baseline_time_s':a.network_time_s,'detour_time_s':b.network_time_s,'risk_proxy_level':g.edges_by_id[eid].risk_proxy_level}
    raise RuntimeError('cannot find actual alternative-route demonstration')
def scen(ds,ids,mode):
    g=ds.graphs[mode];return Scenario(frozenset(i for sid in ids for i in g.segment_to_edges.get(sid,())))
def aggregate(rows):
    out=[]
    for mode in ('drive','walk'):
        for case in ('A_baseline','B_closure'):
            for metric in ('time','distance'):
                sub=[r for r in rows if r['mode']==mode and r['scenario']==case and r['impedance']==metric]
                if not sub:continue
                d=[r['d_ms'] for r in sub];a=[r['a_ms'] for r in sub]
                out.append({'mode':mode,'scenario':case,'impedance':metric,'comparisons':len(sub),'unique_od':len({(r['u'],r['v']) for r in sub}),'reachable':sum(r['reachable'] for r in sub),'consistent':all(r['consistent'] for r in sub),
                            'dijkstra_ms_p50':float(np.percentile(d,50)),'dijkstra_ms_p95':float(np.percentile(d,95)),'astar_ms_p50':float(np.percentile(a,50)),'astar_ms_p95':float(np.percentile(a,95)),
                            'dijkstra_mean_expanded':statistics.mean(r['d_expanded'] for r in sub),'astar_mean_expanded':statistics.mean(r['a_expanded'] for r in sub),
                            'astar_expansion_reduction_pct':100*(sum(r['d_expanded'] for r in sub)-sum(r['a_expanded'] for r in sub))/max(1,sum(r['d_expanded'] for r in sub))})
    return out
def chart_eff(agg,output):
    sub=[x for x in agg if x['scenario']=='A_baseline']
    fig,ax=plt.subplots(figsize=(8.5,4.2),dpi=160);ticks=np.arange(len(sub));w=.36
    ax.bar(ticks-w/2,[x['dijkstra_mean_expanded'] for x in sub],w,label='Dijkstra',color='#7898a8')
    ax.bar(ticks+w/2,[x['astar_mean_expanded'] for x in sub],w,label='A*',color='#147b87')
    ax.set_xticks(ticks,[x['mode']+' / '+x['impedance'] for x in sub]);ax.set_ylabel('Mean expanded nodes');ax.set_title('Real network · baseline, seeded OD sample');ax.legend();ax.spines[['top','right']].set_visible(False);fig.tight_layout();fig.savefig(output/'efficiency.png');plt.close(fig)
def plot_coverage(curve,output):
    fig,ax=plt.subplots(figsize=(7.2,4.2),dpi=160)
    ax.plot([r['k'] for r in curve],[r['coverage_rate_pct'] for r in curve],marker='o',color='#147b87')
    ax.set(xlabel='Number of candidate facilities (k)',ylabel='Estimated population covered (%)',title='Inbound walking coverage · fixed model population denominator');ax.grid(alpha=.2);fig.tight_layout();fig.savefig(output/'coverage_curve.png');plt.close(fig)
def route_plot(ds,demo,output):
    from matplotlib.collections import LineCollection
    g=ds.graphs['drive'];u=demo['source_node'];v=demo['target_node'];sid=demo['blocked_segment_id']
    a=astar(g,u,v);b=astar(g,u,v,'time',scen(ds,[sid],'drive'))
    fig,ax=plt.subplots(figsize=(8,7),dpi=150)
    segs=[g.edges_by_id[ids[0]].coords for ids in g.segment_to_edges.values()]
    ax.add_collection(LineCollection(segs,colors='#c0cbd0',linewidths=.4,alpha=.8))
    ax.plot(*zip(*a.coords),color='#8797a0',linestyle='--',linewidth=2,label='Baseline route')
    ax.plot(*zip(*b.coords),color='#157c9d',linewidth=2.4,label='Simulated detour')
    closure=g.edges_by_id[g.segment_to_edges[sid][0]]
    ax.plot(*zip(*closure.coords),color='#ba4943',linewidth=3,label='Simulated closure')
    ax.scatter(*g.nodes[u],color='#247c68',s=36,zorder=5);ax.scatter(*g.nodes[v],color='#b24c49',s=36,zorder=5)
    ax.set_aspect('equal');ax.autoscale();ax.set_title('Dujiangyan teaching simulation · vehicle route');ax.legend(loc='upper right');ax.set_xlabel('UTM 48N easting (m)');ax.set_ylabel('UTM 48N northing (m)')
    fig.text(.5,.015,'© OpenStreetMap contributors · Geofabrik 2026-12-01 · not an actual disaster report',ha='center',fontsize=8)
    fig.tight_layout(rect=(0,.04,1,1));fig.savefig(output/'route_scenario.png');plt.close(fig)
def main():
    p=argparse.ArgumentParser();p.add_argument('--database',type=Path,default=Path('data/processed/emergency_data.gpkg'));p.add_argument('--out',type=Path,default=Path('experiments/outputs'));p.add_argument('--pairs',type=int,default=100);p.add_argument('--repeats',type=int,default=5);p.add_argument('--demo-only',action='store_true');a=p.parse_args()
    a.out.mkdir(parents=True,exist_ok=True);ds=Dataset(a.database);seed=20261230
    demo={m:demo_pair(ds,m,seed+i) for i,m in enumerate(('drive','walk'))}
    write_json(a.database.parent/'demo.json',demo);print('Validated demonstration OD (private):',[(m,z['baseline_time_s'],z['detour_time_s']) for m,z in demo.items()],flush=True)
    if a.demo_only:return
    B=list(dict.fromkeys(z['blocked_segment_id'] for z in demo.values()))
    walk=ds.graphs['walk']
    rows=[]
    for idx,mode in enumerate(('drive','walk')):
        g=ds.graphs[mode];pairs=stratify(ds,mode,a.pairs,seed+idx)
        for name,ids,repeats in [('A_baseline',[],a.repeats),('B_closure',B,1)]:
            sc=scen(ds,ids,mode)
            for metric in ('time','distance'):
                # identical fixed graph and OD; warm both algorithms first.
                for u,v,_,_ in pairs[:3]:dijkstra(g,u,v,metric,sc);astar(g,u,v,metric,sc)
                for u,v,bin_id,straight in pairs:
                    for rep in range(repeats):
                        if rep%2:d=astar(g,u,v,metric,sc);aa=dijkstra(g,u,v,metric,sc);d,aa=aa,d
                        else:d=dijkstra(g,u,v,metric,sc);aa=astar(g,u,v,metric,sc)
                        ok=d.reachable==aa.reachable and (not d.reachable or math.isclose(d.cost,aa.cost,rel_tol=1e-9,abs_tol=1e-6))
                        if not ok:raise RuntimeError(f'A* inconsistency {mode} {u} {v}')
                        for z in (d,aa):
                            if any(i in sc.blocked for i in z.edge_ids):raise RuntimeError('blocked path used')
                        rows.append({'mode':mode,'scenario':name,'impedance':metric,'u':u,'v':v,'straight_m':straight,'bin':bin_id,'repetition':rep,'reachable':d.reachable,'consistent':ok,'d_cost':d.cost,'a_cost':aa.cost,'d_expanded':d.expanded_nodes,'a_expanded':aa.expanded_nodes,'d_ms':d.elapsed_ms,'a_ms':aa.elapsed_ms})
                print(mode,name,metric,'complete',len(rows),flush=True)
    with (a.out/'benchmark.csv').open('w',newline='',encoding='utf8') as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
    agg=aggregate(rows);write_json(a.out/'benchmark_summary.json',agg)
    curves=[];threshold=600.
    cov0,t0=coverage_map(walk,ds.demands,ds.candidates,threshold)
    for k in range(1,min(6,len(ds.candidates))+1):
        r=greedy(ds.demands,cov0,t0,k);curves.append({'k':k,'coverage_rate_pct':r['coverage_rate_pct'],'covered_population':r['covered_population'],'selected':r['selected']})
    write_json(a.out/'coverage_curve.json',curves);b=greedy(ds.demands,cov0,t0,3)
    from experiments.scenario_blockage import run as run_scenarios
    run_scenarios(ds,demo,a.out)
    write_json(a.out/'environment.json',{'python':platform.python_version(),'platform':platform.platform(),'cpu_count':os.cpu_count(),'machine':platform.machine(),'dataset_version':ds.cfg['dataset_version'],'database_sha256':hashlib.sha256(a.database.read_bytes()).hexdigest(),'seed':seed,'pairs_per_mode':a.pairs,'baseline_repeats':a.repeats,'benchmark_comparisons':len(rows),'algorithm_runs':2*len(rows),'generated_utc':time.strftime('%Y-%m-%dT%H:%M:%SZ',time.gmtime()),'graph_stats':ds.qa['mode_stats'],'model':ds.cfg})
    chart_eff(agg,a.out);plot_coverage(curves,a.out);route_plot(ds,demo['drive'],a.out)
    print('Experiment completed',len(rows),'paired comparisons',flush=True)
if __name__=='__main__':main()
