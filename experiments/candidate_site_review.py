"""Private source-footprint and model-sensitivity audit for shelter candidates.
Uses the same pinned OSM PBF, no invented site polygons or official capacities.
Actual mapped site footprint is not usable shelter area; exposed site points,
30m surface slope and historical water are review flags, not safety determinations.
The storage and routing baseline remain immutable. Public output is aggregate only.
"""
from __future__ import annotations
from contextlib import closing
import argparse,collections,csv,hashlib,json,math,sqlite3,time
from pathlib import Path
import geopandas as gpd
import numpy as np
import osmium
import rasterio
from rasterio.features import geometry_mask,geometry_window
from rasterio.errors import WindowError
from pyproj import Transformer
from shapely.geometry import Point,Polygon,LineString,box,shape,mapping
from shapely.ops import transform
from shapely import make_valid
from shapely.strtree import STRtree
from experiments.independent_coverage_oracle import read_tables,independent_times,independent_greedy
from backend.app.dataset import Dataset
from backend.app.core.mclp import coverage_map,greedy

def sha(path):
    with path.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()

class Footprints(osmium.SimpleHandler):
    def __init__(self,targets):
        super().__init__();self.targets=targets;self.geoms={};self.tags={}
    def retain(self,key,g,tags):
        if not g.is_valid:g=make_valid(g)
        self.geoms[key]=g;self.tags[key]=dict(tags)
    def node(self,n):
        k=('node',int(n.id))
        if k in self.targets:
            assert n.location.valid();self.retain(k,Point(n.location.lon,n.location.lat),n.tags)
    def way(self,w):
        k=('way',int(w.id))
        if k not in self.targets:return
        assert all(n.location.valid() for n in w.nodes)
        coords=[(n.location.lon,n.location.lat) for n in w.nodes]
        assert len(coords)>=2
        g=Polygon(coords) if len(coords)>=4 and coords[0]==coords[-1] and not w.tags.get('waterway') else LineString(coords)
        self.retain(k,g,w.tags)
    def area(self,a):
        k=('way' if a.from_way() else 'relation',int(a.orig_id()))
        if k not in self.targets:return
        # Osmium assembled actual multipolygon, overriding pre-area way
        # representation exactly as the documented data collection did.
        self.retain(k,shape(json.loads(osmium.geom.GeoJSONFactory().create_multipolygon(a))),a.tags)

def slope_value(raster,point):
    value=float(next(raster.sample([(point.x,point.y)]))[0])
    if not math.isfinite(value) or value==raster.nodata or not 0<=value<=90:return None
    return value

def footprint_slope(raster,geom):
    if geom.area<=0:return None
    try:w=geometry_window(raster,[mapping(geom)])
    except WindowError:return None
    if w.width<=0 or w.height<=0:return None
    z=raster.read(1,window=w);inside=geometry_mask([mapping(geom)],out_shape=z.shape,transform=raster.window_transform(w),invert=True,all_touched=False)
    valid=inside&np.isfinite(z)&(z!=raster.nodata)&(z>=0)&(z<=90)
    a=z[valid];n=int(len(a));in_count=int(inside.sum())
    return {'center_sampled_cells':in_count,'valid_slope_cells':n,'nodata_slope_cells':in_count-n,
      'median_deg':float(np.median(a)) if n else None,'p95_deg':float(np.percentile(a,95)) if n else None,
      'le5deg_fraction':float((a<=5).sum()/n) if n else None,'le10deg_fraction':float((a<=10).sum()/n) if n else None}

def metrics(r):
    valid=[x for x in r if x is not None]
    if not valid:return {'n':0,'missing':len(r)}
    a=np.array(valid,float);return {'n':len(a),'missing':len(r)-len(a),'min':float(a.min()),'p50':float(np.percentile(a,50)),'p95':float(np.percentile(a,95)),'max':float(a.max())}

def main():
    p=argparse.ArgumentParser();p.add_argument('--pbf',type=Path,required=True);p.add_argument('--raw',type=Path,default=Path('data/raw'));p.add_argument('--database',type=Path,default=Path('data/processed/emergency_data.gpkg'));p.add_argument('--private-dir',type=Path,default=Path('data/private_input/candidate_review'));p.add_argument('--out',type=Path,default=Path('experiments/published/candidate_site_review.json'));a=p.parse_args()
    before=sha(a.database);began=time.perf_counter()
    manifest=json.loads((a.raw/'source_manifest.json').read_text(encoding='utf-8'));expected=manifest['sources']['sichuan-261201.osm.pbf']
    assert a.pbf.stat().st_size==expected['size_bytes'] and sha(a.pbf)==expected['sha256']
    raw=json.loads((a.raw/'shelter_candidates.geojson').read_text(encoding='utf-8'))['features']
    f=gpd.read_file(a.database,layer='facilities');f=f[f.fac_type!='hospital'].copy().sort_values('fac_id');assert len(f)==44 and int(f.selection_eligible.sum())==37 and f.crs.to_epsg()==32648
    src={(z['properties']['osm_type'],int(z['properties']['osm_id'])):z for z in raw};assert len(src)==len(f)
    get=Footprints(set(src));get.apply_file(str(a.pbf),locations=True,idx='flex_mem')
    assert set(get.geoms)==set(src),(set(src)-set(get.geoms));aoi_g=shape(json.loads((a.raw/'aoi.geojson').read_text(encoding='utf-8'))['features'][0]['geometry'])
    assert aoi_g.is_valid
    tx=Transformer.from_crs(4326,32648,always_xy=True).transform
    hazard=gpd.read_file(a.database,layer='hazard_environment');water=hazard[(hazard.category=='waterbody_reference')|((hazard.category=='waterway_reference')&hazard.source_tag.isin(['waterway=river','waterway=canal','waterway=riverbank']))]
    industrial=hazard[hazard.category.isin(['fuel_station_reference','industrial_reference','industrial_area_reference'])]
    assert len(water)==75 and len(industrial)>0
    tw=STRtree(water.geometry.to_numpy());ti=STRtree(industrial.geometry.to_numpy())
    rows=[];grows=[];max_point_error=0.;max_db_error=0.
    with rasterio.open(a.raw/'slope_deg_utm48n.tif') as slope:
        assert slope.crs.to_epsg()==32648 and slope.res==(30.,30.)
        for row in f.itertuples():
            key=(row.osm_type,int(row.osm_id));source=src[key];props=source['properties'];g=get.geoms[key]
            assert get.tags[key]==props['tags'],key
            clipped=g.intersection(aoi_g);assert not clipped.is_empty
            ref=clipped if g.geom_type=='Point' else clipped.representative_point()
            original=shape(source['geometry']);ref_p=transform(tx,ref);old_p=transform(tx,original)
            err=ref_p.distance(old_p);dberr=old_p.distance(row.geometry);max_point_error=max(err,max_point_error);max_db_error=max(dberr,max_db_error)
            assert err<1e-6 and dberr<1e-6,(key,err,dberr)
            proj=transform(tx,clipped);full=transform(tx,g)
            area=float(proj.area) if proj.area>0 else None;full_area=float(full.area) if full.area>0 else None
            review=footprint_slope(slope,proj) if area else None
            p_slope=slope_value(slope,old_p)
            dwater=float(old_p.distance(water.geometry.iloc[int(tw.nearest(old_p))]));dindustrial=float(old_p.distance(industrial.geometry.iloc[int(ti.nearest(old_p))]))
            q={'fac_id':int(row.fac_id),'osm_type':key[0],'osm_id':key[1],'name':row.name,'category':row.category,'baseline_eligible':bool(row.selection_eligible),'source_geometry_type':g.geom_type,
              'mapped_area_inside_aoi_m2':area,'mapped_full_area_m2':full_area,'footprint_clipped_by_aoi':bool(area and not math.isclose(area,full_area,rel_tol=1e-9,abs_tol=.001)),
              'point_slope_deg':p_slope,'point_distance_osm_major_water_m':dwater,'point_distance_osm_industry_fuel_m':dindustrial,
              'source_access_tag':props['tags'].get('access'),'source_opening_hours':props['tags'].get('opening_hours'),
              'source_geometry_verified':True,'official_status_verified':False,'usable_shelter_area_m2':None,'capacity_people':None}
            q.update({'footprint_'+k:v for k,v in review.items()} if review else {'footprint_center_sampled_cells':None,'footprint_valid_slope_cells':None,'footprint_nodata_slope_cells':None,'footprint_median_deg':None,'footprint_p95_deg':None,'footprint_le5deg_fraction':None,'footprint_le10deg_fraction':None})
            rows.append(q);grows.append({**q,'geometry':proj})
    eligible=[r for r in rows if r['baseline_eligible']];assert len(eligible)==37
    # Strict mapped footprint and terrain screen are explicitly alternative
    # model assumptions, NOT a recommendation to shelter or a safety code.
    selections={'baseline_all':[r['fac_id'] for r in eligible],
      'mapped_footprint_gt1000m2':[r['fac_id'] for r in eligible if r['mapped_area_inside_aoi_m2'] is not None and r['mapped_area_inside_aoi_m2']>1000],
      'point_slope_le10deg':[r['fac_id'] for r in eligible if r['point_slope_deg'] is not None and r['point_slope_deg']<=10],
      'mapped_footprint_gt1000m2_and_80pct_sampled_slope_le10deg':[r['fac_id'] for r in eligible if r['mapped_area_inside_aoi_m2'] is not None and r['mapped_area_inside_aoi_m2']>1000 and r['footprint_valid_slope_cells'] is not None and r['footprint_valid_slope_cells']>=4 and r['footprint_nodata_slope_cells']==0 and r['footprint_le10deg_fraction']>=.8]}
    edges,demands,facilities=read_tables(a.database);assert [x[0] for x in facilities]==[r['fac_id'] for r in eligible]
    travel,_=independent_times(edges,demands,facilities,[],[],{});ids=[f[0] for f in facilities];weights=np.array([d[1] for d in demands]);den=math.fsum(weights)
    ds=Dataset(a.database);summ=[];trace=[]
    for threshold in (300,600,900):
        mask=travel<=threshold+1e-9;production_cov,production_times=coverage_map(ds.graphs['walk'],ds.demands,ds.candidates,threshold)
        for name,fids in selections.items():
            if not fids:continue
            imask=mask[[ids.index(fid) for fid in fids]]
            order,gains,cums=independent_greedy(imask,weights,fids)
            for k in (1,3,6):
                if k>len(fids):continue
                prod=greedy(ds.demands,{i:production_cov[i] for i in fids},{i:production_times[i] for i in fids},k)
                assert prod['selected']==[fids[i] for i in order[:k]],(name,threshold,k)
                assert math.isclose(prod['covered_population'],cums[k-1],abs_tol=1e-7) and math.isclose(prod['total_population'],den,abs_tol=1e-7)
                if name=='baseline_all' and threshold==600 and k==3:assert math.isclose(prod['coverage_rate_pct'],7.269676972088221,abs_tol=1e-9)
                summ.append({'scenario':name,'eligible_candidate_count':len(fids),'threshold_s':threshold,'k':k,'covered_population':cums[k-1],'coverage_rate_pct':100*cums[k-1]/den})
                trace.append({**summ[-1],'picked_fac_ids':prod['selected'],'marginal_population':gains[:k]})
    if a.private_dir.exists():raise FileExistsError('Use a new private output directory; no evidence silently overwritten')
    a.private_dir.mkdir(parents=True)
    (a.private_dir/'candidate_review.json').write_text(json.dumps({'rows':rows,'scenario_facility_ids':selections,'scenario_results':trace},ensure_ascii=False,indent=2)+'\n', encoding='utf-8')
    with (a.private_dir/'candidate_review.csv').open('w',encoding='utf-8-sig',newline='') as out:
        w=csv.DictWriter(out,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
    out=a.private_dir/'candidate_review.gpkg';gpd.GeoDataFrame(grows,crs=32648).to_file(out,layer='mapped_site_reference',driver='GPKG',index=False)
    with closing(sqlite3.connect(out.resolve().as_uri()+'?mode=ro',uri=True)) as c, c:
        assert c.execute('pragma quick_check').fetchone()[0]=='ok';assert c.execute('select srs_id from gpkg_geometry_columns').fetchone()[0]==32648
    rb=gpd.read_file(out,layer='mapped_site_reference');assert len(rb)==44 and rb.fac_id.tolist()==[r['fac_id'] for r in rows]
    assert sha(a.database)==before
    summary={'status':'PASS','database_sha256':before,'pbf_sha256':expected['sha256'],'all_raw_candidate_tags_and_reference_points_verified':True,
     'all_44_candidate_source_entities':len(rows),'max_source_reference_point_error_m':max_point_error,'max_database_point_error_m':max_db_error,
     'baseline_eligible_count':len(eligible),'mapped_polygon_or_surface_count':sum(r['mapped_area_inside_aoi_m2'] is not None for r in eligible),
     'point_or_line_without_polygon_area_count':sum(r['mapped_area_inside_aoi_m2'] is None for r in eligible),'clipped_footprint_count':sum(r['footprint_clipped_by_aoi'] for r in eligible),
     'eligible_source_geometry_types':dict(collections.Counter(r['source_geometry_type'] for r in eligible)),
     'area_m2_distribution':metrics([r['mapped_area_inside_aoi_m2'] for r in eligible]),'point_slope_deg_distribution':metrics([r['point_slope_deg'] for r in eligible]),
     'footprint_slope_p50_deg_distribution':metrics([r['footprint_median_deg'] for r in eligible]),
     'point_water_within_120m_count':sum(r['point_distance_osm_major_water_m']<=120 for r in eligible),'point_industry_fuel_within_100m_count':sum(r['point_distance_osm_industry_fuel_m']<=100 for r in eligible),
     'explicit_source_access_tag_count':sum(bool(r['source_access_tag']) for r in eligible),'explicit_source_opening_hours_count':sum(bool(r['source_opening_hours']) for r in eligible),
     'scenario_eligible_counts':{k:len(v) for k,v in selections.items()},'fixed_population_denominator':den,'scenario_results':summ,'private_utm_gpkg_quick_check':True,
     'claim_boundary':'Mapped total area includes buildings, vegetation and inaccessible terrain; DSM center-sampled 30m slope and point proximity are screening proxies, NOT usable shelter area, capacity or safety. Unknown geometry is retained as unknown, not zero. Alternative >1000 m2 and slope filters are illustrative sensitivity only, not a universally applicable regulation or recommendation. No official site authorization confirmed. No changes to baseline database or application.','elapsed_s':time.perf_counter()-began}
    a.out.write_text(json.dumps(summary,ensure_ascii=False,indent=2)+'\n', encoding='utf-8');print(json.dumps(summary,ensure_ascii=False,indent=2),flush=True)
if __name__=='__main__':main()
