"""Independent measurements of GIS projection/weight assumptions and model sensitivity.

All inputs are the actual pinned researcher-authorized GeoPackage and source raster.
No output is a measured disaster, speed, population, or validated shelter capacity.
Public output contains only aggregate statistics. Private trace contains actual OD IDs.
"""
from __future__ import annotations
import argparse,collections,hashlib,json,math,statistics
from dataclasses import replace
from pathlib import Path
import geopandas as gpd
import numpy as np
import rasterio
from pyproj import Geod,Transformer
from shapely import transform
from shapely.strtree import STRtree
from backend.app.dataset import Dataset
from backend.app.core.graph import RoadGraph
from backend.app.core.dijkstra import dijkstra
from backend.app.core.astar import astar
from backend.app.core.mclp import Demand,Candidate,coverage_map,greedy
from experiments.benchmark_efficiency import stratify


def qstats(vals):
    a=np.asarray(vals,dtype=float)
    if not len(a):return {'n':0}
    return {'n':len(a),'min':float(np.min(a)),'median':float(np.median(a)),'p95':float(np.quantile(a,.95)),'max':float(np.max(a))}


def verify_projection_slope_risk(path,raw,ds,edges):
    physical=edges.drop_duplicates('segment_id').reset_index(drop=True)
    tx=Transformer.from_crs(32648,4326,always_xy=True);geod=Geod(ellps='WGS84')
    geo=transform(np.asarray(physical.geometry),tx.transform,interleaved=False)
    lengths=np.asarray(physical.length_m,dtype=float);geom_lengths=np.asarray(physical.geometry.length)
    geodesic=np.asarray([geod.geometry_length(line) for line in geo])
    assert np.all(geodesic>0)
    err=(lengths-geodesic)/geodesic*100
    max_geometry_error=float(np.max(np.abs(lengths-geom_lengths)));assert max_geometry_error<1e-6
    # Independent raster sample at the actual vector segment locations. Edges
    # are clipped consecutive raw OSM node pairs (straight in projected plane).
    with rasterio.open(raw/'slope_deg_utm48n.tif') as raster:
        assert raster.crs.to_epsg()==32648
        grid=raster.read(1,masked=True);inv=~raster.transform
        slope_mismatch=[];checked_valid=0;checked_missing=0
        for row in physical.itertuples():
            coords=list(row.geometry.coords);assert len(coords)==2
            steps=max(1,math.ceil(row.length_m/30));sample=np.linspace(0.,1.,steps+1)
            x=coords[0][0]+sample*(coords[1][0]-coords[0][0]);y=coords[0][1]+sample*(coords[1][1]-coords[0][1])
            col=np.floor(inv.a*x+inv.b*y+inv.c).astype(int);rr=np.floor(inv.d*x+inv.e*y+inv.f).astype(int)
            valid=(rr>=0)&(rr<grid.shape[0])&(col>=0)&(col<grid.shape[1]);vv=grid[rr[valid],col[valid]].compressed();vv=vv[np.isfinite(vv)]
            mean=float(np.mean(vv,dtype=np.float64)) if len(vv) else None
            mx=float(np.max(vv)) if len(vv) else None
            reported=float(row.terrain_slope_mean_deg) if not bool(row.slope_missing) else None
            reported_max=float(row.terrain_slope_max_deg) if not bool(row.slope_missing) else None
            if len(vv)!=row.slope_valid_samples or steps+1!=row.slope_total_samples or (mean is None)!=(reported is None) or (mean is not None and (abs(mean-reported)>1e-6 or abs(mx-reported_max)>1e-6)):
                slope_mismatch.append({'segment_id':int(row.segment_id),'independent_valid_n':len(vv),'reported_valid_n':int(row.slope_valid_samples),'independent_mean':mean,'reported_mean':reported})
            checked_missing+=mean is None;checked_valid+=mean is not None
    if slope_mismatch:raise RuntimeError(f'independent slope samples disagree: {len(slope_mismatch)}')
    # Exact distance (not polygon buffer approximations) is an independent
    # risk-threshold comparison. Keep discrepancies instead of changing graph.
    h=gpd.read_file(path,layer='hazard_environment',engine='pyogrio')
    fuel=h[h.category.str.startswith(('fuel','industrial'))]
    water=h[(h.category=='waterbody_reference')|((h.category=='waterway_reference')&h.source_tag.isin(['waterway=river','waterway=canal','waterway=riverbank']))]
    fgeom=list(fuel.geometry);wgeom=list(water.geometry);ft=STRtree(fgeom);wt=STRtree(wgeom)
    risk_mismatches=[];risk_counts=collections.Counter();causes=collections.Counter()
    for z in physical.itertuples():
        slope=z.terrain_slope_mean_deg if not z.slope_missing else -1.
        fd=z.geometry.distance(fgeom[int(ft.nearest(z.geometry))]);wd=z.geometry.distance(wgeom[int(wt.nearest(z.geometry))])
        high=(slope>=15,fd<=150,wd<=50);mid=(slope>=8,fd<=300,wd<=120)
        lev=2 if any(high) else 1 if any(mid) else 0
        risk_counts[int(z.risk_proxy_level)]+=1
        for i,k in enumerate(('slope','fuel_industry','water')):
            if high[i]:causes[k+'_high']+=1
            if mid[i]:causes[k+'_mid_or_high']+=1
        if lev!=z.risk_proxy_level:risk_mismatches.append({'segment_id':int(z.segment_id),'stored':int(z.risk_proxy_level),'exact_distance':int(lev),'slope_deg':None if z.slope_missing else float(slope),'fuel_industry_dist_m':fd,'major_water_dist_m':wd})
    near_threshold_m=[min(abs(r['fuel_industry_dist_m']-150),abs(r['fuel_industry_dist_m']-300),abs(r['major_water_dist_m']-50),abs(r['major_water_dist_m']-120)) for r in risk_mismatches]
    if any(d>1 for d in near_threshold_m):raise RuntimeError('risk buffer mismatch is farther than a one-meter diagnostic band')
    metrics={}
    for mode in ('drive','walk'):
        r=edges[edges.network_mode==mode]
        l=r.length_m.to_numpy(float);b=r.base_speed_kmh.to_numpy(float);s=r.terrain_slope_mean_deg.to_numpy(float)
        f=np.where(np.isfinite(s),np.maximum(.45,1-.035*np.maximum(0,s-5)),1.)
        time=l/(b*f/3.6);observed=r.weight_time_base_s.to_numpy(float)
        residual=float(np.max(np.abs(time-observed)))
        assert residual<1e-7 and np.max(np.abs(r.weight_dist_m.to_numpy(float)-l))<1e-9
        p=r.drop_duplicates('segment_id')
        metrics[mode]={'directed_edges_recomputed':len(r),'time_weight_max_abs_error_s':residual,'terrain_penalty_edges':int(np.sum(f<1)),'terrain_penalty_edge_share_pct':100*float(np.mean(f<1)),'terrain_factor':qstats(f),'slope_deg_unique_segments':qstats(p.terrain_slope_mean_deg.dropna().values),'missing_slope_unique_segments':int(p.slope_missing.sum()),'classes':p.road_class.value_counts().to_dict()}
    result={'actual_physical_segments':len(physical),'projected_vs_geodesic_differ_pct':qstats(err),'absolute_projected_vs_geodesic_differ_pct':qstats(np.abs(err)),'projected_geometry_vs_stored_length_max_abs_m':max_geometry_error,'independent_slope_raster_sampled':{'checked_unique_segments':len(physical),'valid_slope_segments':checked_valid,'missing_slope_segments':checked_missing,'mismatch_count':len(slope_mismatch)},'risk_proxy_independent_exact_distance_test':{'stored_risk_counts':dict(sorted(risk_counts.items())),'overlapping_reference_threshold_counts':dict(causes),'fuel_industry_entities':len(fuel),'major_water_entities':len(water),'exact_distance_vs_buffer_level_mismatch_count':len(risk_mismatches),'mismatch_max_nearest_threshold_margin_m':max(near_threshold_m,default=0),'interpretation':'Direct-distance threshold check, not real hazard observations; geometric buffer discretization can differ slightly at threshold.'},'by_mode':metrics}
    return result,{'slope_sample_mismatches':slope_mismatch,'risk_exact_distance_mismatches':risk_mismatches}


def no_slope_routing(ds,edges,n):
    result={};detail=[]
    for i,mode in enumerate(('drive','walk')):
        g=ds.graphs[mode];rows=edges[edges.network_mode==mode];base={int(r.edge_id):float(r.base_speed_kmh) for r in rows.itertuples()}
        variant=RoadGraph(g.nodes,[replace(e,time_s=e.length_m/(base[e.edge_id]/3.6)) for e in g.edges_by_id.values()],mode)
        pairs=stratify(ds,mode,n,20261230+i)
        differences=[];route_changes=0;unreachable=0
        for idx,(u,v,bin_id,_) in enumerate(pairs):
            a=dijkstra(g,u,v,'time');b=astar(g,u,v,'time')
            c=dijkstra(variant,u,v,'time');d=astar(variant,u,v,'time')
            assert a.reachable==b.reachable==c.reachable==d.reachable
            if not a.reachable:
                unreachable+=1;continue
            assert math.isclose(a.cost,b.cost,abs_tol=1e-6,rel_tol=1e-9) and math.isclose(c.cost,d.cost,abs_tol=1e-6,rel_tol=1e-9) and c.cost<=a.cost+1e-6
            ratio=100*(a.cost-c.cost)/a.cost;differences.append(ratio)
            changed=a.edge_ids!=c.edge_ids;route_changes+=changed
            # Re-evaluate the flat-optimal route using original weighted graph;
            # real modeled optimum cannot be worse than that path.
            original_cost_of_flat=math.fsum(g.edges_by_id[eid].time_s for eid in c.edge_ids)
            assert a.cost<=original_cost_of_flat+1e-5
            detail.append({'mode':mode,'sample_id':idx,'source_node':u,'target_node':v,'distance_bin':bin_id,'terrain_weighted_time_s':a.cost,'neutral_slope_time_s':c.cost,'neutral_slope_route_under_terrain_weight_s':original_cost_of_flat,'route_changed':changed,'model_delta_pct':ratio})
        result[mode]={'actual_pairs':len(pairs),'reachable':len(differences),'unreachable':unreachable,'all_two_algorithm_results_match_under_both_models':True,'route_changed_count':route_changes,'time_reduction_pct_if_slope_neutralized':qstats(differences),'counterfactual_only':True}
        print('slope routing',mode,result[mode],flush=True)
    return result,detail


def access_sensitivity(ds,path):
    g=ds.graphs['walk'];ids,tree=ds.snap_indexes['walk'];p=ds.demands;x=np.array([(d.x,d.y) for d in p]);dist,idx=tree.query(x)
    f=gpd.read_file(path,layer='facilities',engine='pyogrio');candidate_rows=f[f.selection_eligible];fd,fi=tree.query(np.column_stack([candidate_rows.geometry.x,candidate_rows.geometry.y]))
    rows=[];details=[];baseline=None
    original={d.id:(d.node,d.access_s) for d in p}
    for maxdist,access_kmh in [(100,4.5),(200,4.5),(300,3.5),(300,4.5),(300,5.5),(500,4.5)]:
        dem=tuple(Demand(d.id,d.population,int(ids[int(j)]) if di<=maxdist else None,float(di)/(access_kmh/3.6) if di<=maxdist else None,d.x,d.y) for d,di,j in zip(p,dist,idx))
        fac=tuple(Candidate(int(r.fac_id),int(ids[int(j)]),float(di)/(access_kmh/3.6)) for r,di,j in zip(candidate_rows.itertuples(),fd,fi) if di<=maxdist)
        assert len(fac)>=3
        if maxdist==300 and access_kmh==4.5:
            assert all(d.node==original[d.id][0] and (d.access_s is None or math.isclose(d.access_s,original[d.id][1],abs_tol=1e-6)) for d in dem)
            assert {c.id for c in fac}=={c.id for c in ds.candidates}
        cov,times=coverage_map(g,dem,fac,600.);r=greedy(dem,cov,times,3)
        out={'input_snap_limit_m':maxdist,'access_only_speed_kmh':access_kmh,'candidate_count':len(fac),'unsnappable_cells':sum(d.node is None for d in dem),'unsnappable_population':r['unsnappable_population'],'total_population':r['total_population'],'coverage_rate_pct':r['coverage_rate_pct'],'covered_population':r['covered_population']}
        assert math.isclose(out['total_population'],ds.qa['population_total'],abs_tol=1e-7)
        if maxdist==300 and access_kmh==4.5:
            baseline=r;assert math.isclose(out['coverage_rate_pct'],7.269676972088221,abs_tol=1e-9)
        rows.append(out);details.append({**out,'selected_candidate_ids':r['selected']});print('snap sensitivity',out,flush=True)
    assert baseline is not None
    return rows,details


def main():
    p=argparse.ArgumentParser();p.add_argument('--data',type=Path,default=Path('data/processed/emergency_data.gpkg'));p.add_argument('--raw',type=Path,default=Path('data/raw'));p.add_argument('--pairs',type=int,default=120);p.add_argument('--public',type=Path,default=Path('experiments/published/model_uncertainty.json'));p.add_argument('--private',type=Path,default=Path('docs/private/model_uncertainty_trace.json'));a=p.parse_args()
    ds=Dataset(a.data);edges=gpd.read_file(a.data,layer='edges',engine='pyogrio');assert edges.crs.to_epsg()==32648
    verify,detail=verify_projection_slope_risk(a.data,a.raw,ds,edges);print('weight QA',verify,flush=True)
    route,route_tr=no_slope_routing(ds,edges,a.pairs);sens,sens_tr=access_sensitivity(ds,a.data)
    result={'database_sha256':hashlib.sha256(a.data.read_bytes()).hexdigest(),'status':'PASS','validity_scope':'Quantified internal model sensitivity and geographic computational uncertainty only; no field-observed speed, hazard, population or shelter capacity claims.','projection_weight_and_risk':verify,'counterfactual_neutral_slope_routing':route,'snap_access_only_sensitivity_k3_10min':sens,'snap_notes':'Fixed population denominator and the existing candidate eligibility; nearest node independently recomputed. Access speed affects only two straight-line connectors, not road walking speed.'}
    a.public.write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n', encoding='utf-8')
    detail.update(slope_route_pairs=route_tr,snap_sensitivity_candidate_ids=sens_tr)
    a.private.write_text(json.dumps(detail,ensure_ascii=False,indent=2)+'\n', encoding='utf-8')
    print('PASS model uncertainty verification',flush=True)

if __name__=='__main__':main()
