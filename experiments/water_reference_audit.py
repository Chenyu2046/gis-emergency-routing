"""Independent JRC historical surface water reference against real OSM roads.

The source shows frequency of detected surface water, NOT flood susceptibility
or current road flooding. We compute geometric distances to true derived
water pixel areas and compare OSM hydrography; no changes to the routing GPKG.
All road feature measurements stay inside the authorized private bundle.
"""
from __future__ import annotations
from contextlib import closing
from pathlib import Path
import argparse,hashlib,json,math,sqlite3,time
import numpy as np
import geopandas as gpd
import rasterio
from rasterio.features import shapes
from shapely.geometry import shape
import shapely
from shapely.strtree import STRtree
from pipeline.collect_water_reference import EXPECTED_SHA,SOURCE_ATTR

def sha(p):
    with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def polygonize(mask,transform):
    # Pixel areas, not arbitrary points; use 4-connectivity to avoid merging
    # diagonally separate water cells into a forced topological connection.
    polygons=[];repaired=0
    for g,value in shapes(mask.astype(np.uint8),mask=mask,connectivity=4,transform=transform):
        assert value==1
        x=shape(g)
        if not x.is_valid:x=shapely.make_valid(x);repaired+=1
        if not x.is_empty:polygons.append(x)
    assert polygons and all(x.is_valid for x in polygons)
    return np.array(polygons,dtype=object),repaired
def nearest_dist(lines,reference):
    tree=STRtree(reference);idx=tree.nearest(lines);d=np.asarray(shapely.distance(lines,reference[idx]),float)
    assert len(d)==len(lines) and np.isfinite(d).all() and (d>=0).all()
    return d

def cross(a,b,t):
    A=a<=t;B=b<=t
    return {'both':int((A&B).sum()),'osm_only':int((A&~B).sum()),'jrc_only':int((~A&B).sum()),'neither':int((~A&~B).sum())}
def summary(d):
    return {'intersection_count':int((d<=1e-8).sum()),'within_50m':int((d<=50).sum()),'within_120m':int((d<=120).sum()),'median_m':float(np.median(d)),'p95_m':float(np.percentile(d,95))}
def main():
    p=argparse.ArgumentParser();p.add_argument('--database',type=Path,default=Path('data/processed/emergency_data.gpkg'));p.add_argument('--source-dir',type=Path,default=Path('data/private_input/water_reference'));p.add_argument('--out',type=Path,default=Path('experiments/published/water_reference_audit.json'));p.add_argument('--private-out',type=Path,default=Path('data/private_input/water_reference/road_water_reference.gpkg'));a=p.parse_args()
    before=sha(a.database);began=time.perf_counter();meta=json.loads((a.source_dir/'source_metadata.json').read_text(encoding='utf-8'))
    assert meta['source_tile_sha256']==EXPECTED_SHA and meta['risk_rule_use'] is False
    for f,h in meta['files_sha256'].items():assert sha(a.source_dir/f)==h
    roads=gpd.read_file(a.database,layer='edges');assert roads.crs.to_epsg()==32648
    roads=roads.drop_duplicates('segment_id').copy().sort_values('segment_id');assert len(roads)==21423
    hazards=gpd.read_file(a.database,layer='hazard_environment');assert hazards.crs.to_epsg()==32648
    water=hazards[(hazards.category=='waterbody_reference')|((hazards.category=='waterway_reference')&hazards.source_tag.isin(['waterway=river','waterway=canal','waterway=riverbank']))]
    assert len(water)==75
    with rasterio.open(a.source_dir/'occurrence_30m_utm48n.tif') as src:
        assert src.crs.to_epsg()==32648 and src.res==(30.,30.) and src.nodata==255
        z=src.read(1);valid=z<=100;assert valid.any()
        anywater=(z>0)&valid;more=(z>=50)&valid
        pm,rep_any=polygonize(anywater,src.transform);ph,rep_high=polygonize(more,src.transform)
        assert math.fsum(x.area for x in pm)==float(anywater.sum())*900
        assert math.fsum(x.area for x in ph)==float(more.sum())*900
    lines=np.asarray(roads.geometry.to_numpy(),dtype=object)
    d_osm=nearest_dist(lines,np.asarray(water.geometry.to_numpy(),dtype=object));d_any=nearest_dist(lines,pm);d_high=nearest_dist(lines,ph)
    assert np.all(d_any<=d_high+1e-7)
    q={'status':'PASS','database_sha256_before_after':before,'source_tile_sha256':meta['source_tile_sha256'],'source_attribution':SOURCE_ATTR,'source_version':meta['version'],'observation_period':meta['observations_period'],'native_clip_statistics':meta['native_clip_statistics'],'utm_grid_statistics':meta['utm_grid_statistics'],'water_geometry_from_pixel_areas':{'connected_polygons_positive_occurrence':len(pm),'connected_polygons_50pct_or_more':len(ph),'invalid_polygons_repaired':rep_any+rep_high,'positive_occurrence_total_grid_area_m2':float(anywater.sum())*900,'50pct_or_more_total_grid_area_m2':float(more.sum())*900},'physical_road_segments_analyzed':len(roads),'osm_major_water_entities':len(water),'distance_summary':{'osm_reference':summary(d_osm),'jrc_positive_occurrence_pixel_areas':summary(d_any),'jrc_50pct_or_more_pixel_areas':summary(d_high)},'threshold_cross_comparison':{str(t)+'m':cross(d_osm,d_any,t) for t in (50,120)},'jrc_positive_within_120m_and_original_risk_proxy_0_count':int(((d_any<=120)&(roads.risk_proxy_level.to_numpy()==0)).sum()),'claim_boundary':'Historical satellite-observed surface water frequency and geometric proximity only. Positive pixels can be normal rivers, lakes or reservoirs; road intersection may be a bridge. Differences may reflect era, sensing resolution, missing or linear OSM features. No hazard probability, actual road flooding, passability, hydraulic model or real closure claim. No changes to baseline graph or weights; manual field review only.'}
    result=roads[['segment_id','road_class','length_m','risk_proxy_level','geometry']].copy()
    result['distance_osm_water_m']=d_osm;result['distance_jrc_positive_m']=d_any;result['distance_jrc_ge50pct_m']=d_high
    result['jrc_positive_within_50m']=d_any<=50;result['jrc_positive_within_120m']=d_any<=120
    result['reference_only']=True
    if a.private_out.exists():raise FileExistsError('choose a fresh output path, do not overwrite private evidence silently')
    result.to_file(a.private_out,layer='road_water_reference',driver='GPKG',index=False)
    with closing(sqlite3.connect(a.private_out.resolve().as_uri()+'?mode=ro',uri=True)) as c, c:
        assert c.execute('pragma quick_check').fetchone()[0]=='ok'
        assert c.execute("select srs_id from gpkg_geometry_columns where table_name='road_water_reference'").fetchone()[0]==32648
    reopened=gpd.read_file(a.private_out,layer='road_water_reference')
    assert len(reopened)==len(roads) and np.array_equal(reopened.segment_id.to_numpy(),result.segment_id.to_numpy())
    for field in ('distance_osm_water_m','distance_jrc_positive_m','distance_jrc_ge50pct_m'):assert np.allclose(reopened[field],result[field],rtol=0,atol=1e-9)
    assert sha(a.database)==before
    q.update(private_reference_gpkg_sha256=sha(a.private_out),private_gpkg_quick_check=True,elapsed_s=time.perf_counter()-began)
    a.out.write_text(json.dumps(q,indent=2,ensure_ascii=False)+'\n',encoding='utf8');print(json.dumps(q,indent=2,ensure_ascii=False),flush=True)
if __name__=='__main__':main()
