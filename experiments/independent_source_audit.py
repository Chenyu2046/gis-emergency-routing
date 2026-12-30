"""Direct source population/POI and nearest-node audit, independent of pipeline KDTree.

Reads raw WorldPop GeoTIFF, its CSV and processed GPKG. Chunked exhaustive
distance search checks all demand/POI points against every legal mode node
using direct Euclidean calculations, not a spatial tree built by Dataset.
"""
from __future__ import annotations
from contextlib import closing
from pathlib import Path
import argparse,csv,hashlib,json,math,sqlite3,time
import numpy as np
import pandas as pd
import geopandas as gpd
import rasterio
from scipy.spatial.distance import cdist
from pyproj import Transformer

def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def population(raw,path):
    with (raw/'population_cells.csv').open(encoding='utf-8-sig') as f:source={r['cell_id']:r for r in csv.DictReader(f)}
    demand=gpd.read_file(path,layer='demand_points');assert demand.crs.to_epsg()==32648
    stored={r.demand_id:r for r in demand.itertuples()};assert len(stored)==len(demand)==len(source)
    converter=Transformer.from_crs(4326,32648,always_xy=True)
    count=0;zeros=0;raw_weights=[];weight_error=0.;csv_coord_error=0.;utm_error=0.;missing=[]
    with rasterio.open(raw/'population_2025_100m.tif') as r:
        assert r.crs.to_epsg()==4326
        img=r.read(1,masked=True);mask=~np.ma.getmaskarray(img);ys,xs=np.nonzero(mask)
        ids={f'p{int(y)*r.width+int(x)}' for y,x in zip(ys,xs)}
        assert ids==set(source)==set(stored)
        matrix_count=r.width*r.height;nodata_count=matrix_count-int(mask.sum())
        for row,col in zip(ys,xs):
            cell=f'p{int(row)*r.width+int(col)}';weight=float(img[row,col]);assert math.isfinite(weight) and weight>=0
            lon,lat=r.xy(int(row),int(col));item=source[cell];db=stored[cell]
            csv_lon,csv_lat=float(item['lon']),float(item['lat'])
            mw=max(abs(weight-float(item['population_estimate'])),abs(weight-float(db.population)),abs(float(item['population_estimate'])-float(db.population)))
            weight_error=max(weight_error,mw);assert mw<1e-7
            q=converter.transform(lon,lat);cx=converter.transform(csv_lon,csv_lat)
            csv_coord_error=max(csv_coord_error,math.dist(q,cx));utm_error=max(utm_error,math.dist(q,(db.geometry.x,db.geometry.y)))
            assert math.dist(q,(db.geometry.x,db.geometry.y))<.0002
            raw_weights.append(weight);count+=1;zeros+=weight==0
    raw_total=math.fsum(raw_weights);db_total=math.fsum(float(v) for v in demand.population)
    assert math.isclose(raw_total,db_total,abs_tol=1e-6)
    return demand,{'raster_cells':matrix_count,'valid_cells':count,'nodata_cells':nodata_count,'zero_population_valid_cells':zeros,'positive_population_cells':count-zeros,'raster_population_total':raw_total,'gpkg_population_total':db_total,'total_absolute_rounding_difference':abs(raw_total-db_total),'max_cell_weight_absolute_difference':weight_error,'max_raster_center_vs_csv_metric_m':csv_coord_error,'max_raster_center_vs_gpkg_metric_m':utm_error,'all_valid_raster_cell_ids_match_csv_and_gpkg':True}

def facility_source(raw,path):
    f=gpd.read_file(path,layer='facilities');assert f.crs.to_epsg()==32648
    source={}
    for kind in ('hospitals','shelter_candidates'):
        j=json.loads((raw/(kind+'.geojson')).read_text(encoding='utf-8'))
        for g in j['features']:
            p=g['properties'];key=(str(p['osm_type']),int(p['osm_id']));assert key not in source and g['geometry']['type']=='Point';source[key]=(g,kind)
    assert len(source)==len(f)==47
    project=Transformer.from_crs(4326,32648,always_xy=True);maxerr=0.;counts={}
    for a in f.itertuples():
        g,k=source[(str(a.osm_type),int(a.osm_id))];pr=g['properties'];coord=project.transform(*g['geometry']['coordinates'])
        err=math.dist(coord,(a.geometry.x,a.geometry.y));maxerr=max(maxerr,err);assert err<.0002
        assert str(a.category)==str(pr['category'])
        e=(bool(pr.get('selection_eligible_default',False)) if k=='shelter_candidates' else False)
        assert bool(a.selection_eligible_default)==e
        assert not bool(a.verified_official) and pd.isna(a.capacity)
        assert bool(a.selection_eligible)==(e and a.walk_snap_status=='ok' and pd.isna(a.duplicate_of))
        counts[k]=counts.get(k,0)+1
    return f,{'actual_poi_entities':len(f),'source_counts':counts,'source_eligible_candidates':int(f.selection_eligible_default.sum()),'actual_eligible_candidates':int(f.selection_eligible.sum()),'candidate_duplicate_exclusions':int(f.duplicate_of.notna().sum()),'official_status_or_capacity_not_fabricated':True,'maximum_source_vs_gpkg_projected_difference_m':maxerr}

def nodes_for_modes(path):
    with closing(sqlite3.connect(path.resolve().as_uri()+'?mode=ro',uri=True)) as c, c:
        coords={int(i):(float(x),float(y)) for i,x,y in c.execute('select node_id,x,y from nodes')}
        out={}
        for mode in ('drive','walk'):
            ids=sorted({int(v) for u,w in c.execute('select u,v from edges where network_mode=?',(mode,)) for v in (u,w)})
            out[mode]=(np.array(ids,dtype=np.int64),np.asarray([coords[i] for i in ids],dtype=float))
    return out

def nearest_exhaustive(points,node_ids,xy,stored_id,stored_dist,stored_access=None):
    all_xy=np.column_stack((points.geometry.x,points.geometry.y));node_count=len(node_ids)
    max_dist_error=0.;max_access_error=0.;tie_id_count=0;unsnappable=0;matches=0;actual_comparisons=0;near_limit_min=None
    positions={int(n):i for i,n in enumerate(node_ids)}
    for a in range(0,len(all_xy),128):
        distances=cdist(all_xy[a:a+128],xy,metric='euclidean');actual_comparisons+=distances.size
        nearest=np.argmin(distances,axis=1)
        for offset,j in enumerate(nearest):
            i=a+offset;d=float(distances[offset,j]);obs=float(stored_dist.iloc[i]);max_dist_error=max(max_dist_error,abs(d-obs));assert abs(d-obs)<1e-6
            margin=abs(d-300.);near_limit_min=margin if near_limit_min is None else min(margin,near_limit_min)
            observed_node=stored_id.iloc[i]
            if d<=300.:
                assert not pd.isna(observed_node) and int(observed_node) in positions
                chosen=positions[int(observed_node)]
                assert abs(float(distances[offset,chosen])-d)<1e-6
                if chosen!=j:tie_id_count+=1
                if stored_access is not None:
                    e=abs(float(stored_access.iloc[i])-d/(4.5/3.6));max_access_error=max(max_access_error,e);assert e<1e-6
                matches+=1
            else:
                assert pd.isna(observed_node)
                if stored_access is not None:assert pd.isna(stored_access.iloc[i])
                unsnappable+=1
    assert matches+unsnappable==len(points)
    return {'points':len(points),'all_mode_nodes':node_count,'actual_euclidean_distance_pairs':int(actual_comparisons),'snapped':matches,'not_snapped':unsnappable,'nearest_distance_max_abs_error_m':max_dist_error,'same_distance_nonidentical_nearest_id_ties':tie_id_count,'walk_access_time_max_abs_error_s':max_access_error if stored_access is not None else None,'minimum_distance_to_300m_cutoff_m':near_limit_min}

def main():
    p=argparse.ArgumentParser();p.add_argument('--data',type=Path,default=Path('data/processed/emergency_data.gpkg'));p.add_argument('--raw',type=Path,default=Path('data/raw'));p.add_argument('--out',type=Path,default=Path('experiments/published/independent_source_audit.json'));a=p.parse_args()
    start=time.perf_counter();d,rawpop=population(a.raw,a.data);f,fac=facility_source(a.raw,a.data);m=nodes_for_modes(a.data)
    w=nearest_exhaustive(d,*m['walk'],d.nearest_walk_node_id,d.walk_snap_dist_m,d.walk_access_time_s)
    fw=nearest_exhaustive(f,*m['walk'],f.walk_node_id,f.walk_snap_dist_m,f.walk_access_time_s)
    fd=nearest_exhaustive(f,*m['drive'],f.drive_node_id,f.drive_snap_dist_m)
    assert w['not_snapped']==109 and fw['not_snapped']==0 and fd['not_snapped']==1
    result={'status':'PASS','database_sha256':sha(a.data),'source_sha256':{n:sha(a.raw/n) for n in ('population_2025_100m.tif','population_cells.csv','hospitals.geojson','shelter_candidates.geojson')},'population_raw_to_gpkg':rawpop,'facility_raw_to_gpkg':fac,'brute_force_nearest':{'demand_walk':w,'facility_walk':fw,'facility_drive':fd},'all_actual_distance_pairs':sum(i['actual_euclidean_distance_pairs'] for i in (w,fw,fd)),'elapsed_s':time.perf_counter()-start,'claim_boundary':'Independent internal source/projection/snap arithmetic only. Modelled cells and OSM POIs do not verify actual population, shelter authorization, entrances or access routes.'}
    a.out.write_text(json.dumps(result,indent=2)+'\n', encoding='utf-8');print(json.dumps(result,indent=2),flush=True)
if __name__=='__main__':main()
