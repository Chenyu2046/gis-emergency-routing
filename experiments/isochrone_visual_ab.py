"""Paired independent process verification for exact network/near-equivalent buffered isochrone display.
Both implementations run against the same actual authorized source graph and center/thresholds.
The buffer is a display proxy; no route/coverage cost, edge IDs, or reachable-line geometry may change.
"""
from __future__ import annotations
import argparse,gzip,hashlib,importlib.util,json,math,resource,statistics,subprocess,sys,time
from pathlib import Path
import shapely
from backend.app.dataset import Dataset
from backend.app.core.graph import Scenario,EMPTY
from experiments.runtime_profile import rss


def digest(data):
    return hashlib.sha256(json.dumps(data,sort_keys=True,separators=(',',':'),allow_nan=False).encode()).hexdigest()


def load_impl(path):
    name='backend.app.core._isochrone_ab_module'
    spec=importlib.util.spec_from_file_location(name,path);mod=importlib.util.module_from_spec(spec)
    sys.modules[name]=mod;spec.loader.exec_module(mod);return mod.service_area


def case(ds,name):
    if name in ('six_out','three_out'):
        f=next(x['properties'] for x in ds.facilities_geojson['features'] if x['properties']['fac_type']=='hospital' and x['properties']['drive_node_id'] is not None)
        c=ds.facility_center(f['fac_id'],'drive');g=ds.graphs['drive'];thresholds=[300,600,900,1800,2700,3600] if name=='six_out' else [300,600,900]
        return g,c,thresholds,EMPTY,False
    if name=='walk_in_closure':
        ca=ds.candidates[0];c=ds.facility_center(ca.id,'walk');g=ds.graphs['walk'];sid=ds.demo['walk']['blocked_segment_id']
        return g,c,[180,300,600],Scenario(frozenset(g.segment_to_edges[sid])),True
    raise ValueError(name)


def arm(impl,name,output):
    output.mkdir(parents=True,exist_ok=True);p=Path('data/processed/emergency_data.gpkg')
    ds=Dataset(p);g,c,thresholds,scenario,inbound=case(ds,name);fn=load_impl(impl)
    initial=rss(__import__('os').getpid());t=time.perf_counter()
    levels=fn(g,c['node_id'],thresholds,scenario,inbound=inbound,center_access_s=c['access_time_s'],buffer_m=ds.cfg['isochrone_buffer_m'])
    elapsed_ms=(time.perf_counter()-t)*1000;ru=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss/1024.0
    results=[]
    for i,L in enumerate(levels):
        assert L.polygon.is_valid
        if i:assert L.polygon.covers(levels[i-1].polygon),f'invalid nesting {i}'
        line=hashlib.sha256()
        for eid,sid,frac,geo in sorted(L.reached_lines,key=lambda x:x[0]):
            line.update(json.dumps([eid,sid,frac],separators=(',',':')).encode())
            line.update(geo.wkb)
        cover=math.fsum(d.population for d in ds.demands if d.node is not None and d.node in L.distances and d.access_s is not None and L.distances[d.node]+c['access_time_s']+d.access_s<=L.threshold_s+1e-9) if g.mode=='walk' else None
        data={'threshold_s':L.threshold_s,'distances_sha256':digest(L.distances),'reached_nodes_sha256':digest(sorted(L.reached_nodes)),'raw_reachable_lines_sha256':line.hexdigest(),'reachable_node_count':len(L.reached_nodes),'reachable_edge_count':len(L.reached_lines),'complete_edge_count':sum(f==1 for _,_,f,_ in L.reached_lines),'covered_population':cover,'visual_area_m2':L.polygon.area,'visual_wkb_sha256':hashlib.sha256(L.polygon.wkb).hexdigest(),'visual_wkb_bytes':len(L.polygon.wkb),'visual_buffer_inputs':getattr(L,'visual_buffer_inputs',len(L.reached_lines)),'visual_padding_applied':getattr(L,'visual_nesting_padding_applied',i>0)}
        results.append(data)
        with gzip.open(output/f'level-{i}.wkb.gz','wb',compresslevel=3) as f:f.write(L.polygon.wkb)
    meta={'case':name,'implementation_sha256':hashlib.sha256(impl.read_bytes()).hexdigest(),'database_sha256':hashlib.sha256(p.read_bytes()).hexdigest(),'service_function_elapsed_ms':elapsed_ms,'rss_after_dataset_mib':initial,'peak_rss_before_serialization_mib':ru,'levels':results}
    (output/'arm.json').write_text(json.dumps(meta,indent=2)+'\n', encoding='utf-8');print(name,impl.name,'elapsed',round(elapsed_ms,2),'peak',round(ru,1),'visual inputs',sum(x['visual_buffer_inputs'] for x in results),flush=True)


def compare_pair(adir,bdir,deep,proximity=.01):
    a=json.loads((adir/'arm.json').read_text(encoding='utf-8'));b=json.loads((bdir/'arm.json').read_text(encoding='utf-8'));assert a['database_sha256']==b['database_sha256'] and a['case']==b['case']
    assert len(a['levels'])==len(b['levels'])
    comparisons=[]
    for i,(u,v) in enumerate(zip(a['levels'],b['levels'])):
        for key in ('threshold_s','distances_sha256','reached_nodes_sha256','raw_reachable_lines_sha256','reachable_node_count','reachable_edge_count','complete_edge_count','covered_population'):
            assert u[key]==v[key],(a['case'],i,key,u[key],v[key])
        # Both visual polygon sets are approximate 80m buffers. Demand coverage
        # and network distances above are exact-equality, independent of area.
        # Quantify set difference and independently check both sets are within
        # the declared small proximity of each other, far below the 30m terrain resolution.
        with gzip.open(adir/f'level-{i}.wkb.gz','rb') as f:pa=shapely.from_wkb(f.read())
        with gzip.open(bdir/f'level-{i}.wkb.gz','rb') as f:pb=shapely.from_wkb(f.read())
        sd=pa.symmetric_difference(pb).area
        rel=sd/max(pa.area,pb.area,1.0)
        assert rel<=5e-6,(a['case'],i,'visual symmetric-difference fraction exceeded',rel)
        # Exact mutual proximity of polygon regions by buffered containment.
        bounded=None
        if deep:
            bounded=pa.buffer(proximity).covers(pb) and pb.buffer(proximity).covers(pa)
            assert bounded,(a['case'],i,f'visual sets differ over {proximity}m')
        comparisons.append({'threshold_s':u['threshold_s'],'exact_graph_outputs_equal':True,'symmetric_difference_m2':sd,'symmetric_difference_fraction':rel,'visual_mutual_containment':bounded,'visual_containment_tolerance_m':proximity,'old_wkb_bytes':u['visual_wkb_bytes'],'new_wkb_bytes':v['visual_wkb_bytes'],'old_buffer_inputs':u['visual_buffer_inputs'],'new_buffer_inputs':v['visual_buffer_inputs']})
    return {'baseline':a,'candidate':b,'comparison':comparisons,'elapsed_ratio_B_over_A':b['service_function_elapsed_ms']/a['service_function_elapsed_ms']}


def main():
    p=argparse.ArgumentParser();p.add_argument('--baseline',type=Path);p.add_argument('--candidate',type=Path);p.add_argument('--impl',type=Path);p.add_argument('--arm',action='store_true');p.add_argument('--case',choices=('six_out','three_out','walk_in_closure'),default='six_out');p.add_argument('--outdir',type=Path,required=True);p.add_argument('--pairs',type=int,default=3);p.add_argument('--summary',type=Path);p.add_argument('--all-cases',action='store_true');p.add_argument('--visual-proximity-m',type=float,default=.01);args=p.parse_args()
    if not 0<args.visual_proximity_m<=.05:raise ValueError('verification visual bound must be within 0.05m')
    if args.arm:
        arm(args.impl,args.case,args.outdir);return
    args.outdir.mkdir(parents=True,exist_ok=True);runs=[]
    case_names=('six_out','three_out','walk_in_closure') if args.all_cases else (args.case,)
    for name in case_names:
        n=args.pairs if name=='six_out' else min(2,args.pairs)
        for i in range(n):
            order='AB' if i%2==0 else 'BA';dirs={}
            for label in order:
                dr=(args.outdir/f'{name}-{i+1}-{label}').resolve();dirs[label]=dr
                src=args.baseline if label=='A' else args.candidate
                subprocess.run([sys.executable,'-m','experiments.isochrone_visual_ab','--arm','--impl',str(src.resolve()),'--case',name,'--outdir',str(dr)],check=True)
            # Compare every polygon's set area every pair; full tolerance test at
            # the first pair of each case. A/B result digests of exact data checked every pair.
            v=compare_pair(dirs['A'],dirs['B'],deep=i==0,proximity=args.visual_proximity_m);v.update(case=name,pair=i+1,order=order);runs.append(v)
            print('paired',name,i+1,'ratio',v['elapsed_ratio_B_over_A'],'max sym diff frac',max(x['symmetric_difference_fraction'] for x in v['comparison']),flush=True)
            # WKB includes precise spatial geometry; keep only aggregate proof and
            # private per-arm fingerprints, avoid multiplying temp GIS copies.
            for dr in dirs.values():
                for f in dr.glob('*.wkb.gz'):f.unlink()
    by={}
    for name in case_names:
        rr=[r for r in runs if r['case']==name]
        by[name]={'pairs':len(rr),'median_ratio_B_over_A':statistics.median(r['elapsed_ratio_B_over_A'] for r in rr),'median_baseline_ms':statistics.median(r['baseline']['service_function_elapsed_ms'] for r in rr),'median_candidate_ms':statistics.median(r['candidate']['service_function_elapsed_ms'] for r in rr),'median_peak_baseline_mib':statistics.median(r['baseline']['peak_rss_before_serialization_mib'] for r in rr),'median_peak_candidate_mib':statistics.median(r['candidate']['peak_rss_before_serialization_mib'] for r in rr),'max_visual_symmetric_difference_fraction':max(x['symmetric_difference_fraction'] for r in rr for x in r['comparison']),'all_exact_graph_outputs_equal':True,'first_pair_all_levels_mutual_containment':all(x['visual_mutual_containment'] for x in rr[0]['comparison']),'median_baseline_wkb_bytes':statistics.median(sum(x['old_wkb_bytes'] for x in r['comparison']) for r in rr),'median_candidate_wkb_bytes':statistics.median(sum(x['new_wkb_bytes'] for x in r['comparison']) for r in rr),'median_baseline_buffer_inputs':statistics.median(sum(x['old_buffer_inputs'] for x in r['comparison']) for r in rr),'median_candidate_buffer_inputs':statistics.median(sum(x['new_buffer_inputs'] for x in r['comparison']) for r in rr)}
    result={'status':'PASS','database_sha256':runs[0]['baseline']['database_sha256'],'baseline_source_sha256':runs[0]['baseline']['implementation_sha256'],'candidate_source_sha256':runs[0]['candidate']['implementation_sha256'],'fresh_process_order_alternated':True,'all_reachable_distances_nodes_raw_lines_and_coverage_equal':True,'visual_acceptance_relative_symmetric_difference_max':5e-6,'visual_region_proximity_m':args.visual_proximity_m,'by_case':by,'pair_summaries':runs,'claim_boundary':'Real model graph and service function; exact network cost and accessible lines/coverage; visual polygon is approximate with measured bounded difference. Not an actual field reachability or production SLA.'}
    args.summary.write_text(json.dumps(result,indent=2)+'\n', encoding='utf-8');print(json.dumps(by,indent=2))
if __name__=='__main__':main()
