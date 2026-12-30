"""Independent readback of pinned historical inventory rebuild and genuine browser result."""
import argparse
import hashlib
import json
import math
from pathlib import Path
import geopandas as gpd
from geopandas.testing import assert_geodataframe_equal
from shapely.geometry import shape
from shapely import transform
from pyproj import Transformer

def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def load(p):return json.loads(p.read_text(encoding='utf8'))
def write(p,v):p.write_text(json.dumps(v,indent=2)+'\n', encoding='utf-8');print(json.dumps(v,indent=2))

def rebuild(original,recreated,original_summary,recreated_summary,out):
    s0=load(original_summary);s1=load(recreated_summary)
    t0=s0.pop('elapsed_s');t1=s1.pop('elapsed_s');assert s0==s1
    hashes={}
    for f in ['display_features.geojson','scenario_segments.json','source/points.geojson','source/polygons.geojson','source/points_ids.json','source/polygons_ids.json']:
        assert sha(original/f)==sha(recreated/f),f;hashes[f]=sha(original/f)
    layers={}
    for name in ['xu2008_polygons','li2008_polygons','gorum2008_points','cao2008_liquefaction_points','road_historical_reference']:
        x=gpd.read_file(original/'ground_failure_reference.gpkg',layer=name);y=gpd.read_file(recreated/'ground_failure_reference.gpkg',layer=name)
        assert_geodataframe_equal(x,y,check_like=False,check_less_precise=False)
        assert x.crs.to_epsg()==32648 and all(u.wkb==v.wkb for u,v in zip(x.geometry,y.geometry))
        layers[name]=len(x)
    write(out,{'status':'PASS','all_non_time_aggregate_fields_exact':True,'source_and_derived_exact_sha256':hashes,'projected_gpkg_all_fields_geometry_wkb_equality':layers,'rebuild_elapsed_s':t1,'original_elapsed_s':t0,'claim_boundary':'Intentionally no claim that separately created SQLite container bytes match metadata timestamps; spatial/field readback and original GPKG hash match.'})

def exported(download,inventory,out):
    d=load(download);t=load(inventory/'scenario_segments.json')
    demo=t['demo_drive'];b=d['baseline'];o=d['output'];assert d['input']['blocked_segment_ids']==t['scenarios']['F1_xu_polygon_intersection']
    tx=Transformer.from_crs(4326,32648,always_xy=True)
    lengths={}
    for k,res,ids,expected in [('baseline',b,demo['baseline_edge_ids'],demo['baseline_time_s']),('simulated',o,demo['detour_edge_ids'],demo['blocked_time_s'])]:
        assert res['summary']['edge_ids']==ids
        assert math.isclose(res['summary']['network_time_s'],expected,abs_tol=1e-8)
        obj=res['route_geojson'];g=obj['geometry'] if obj['type']=='Feature' else obj
        geom=transform(shape(g),tx.transform,interleaved=False)
        assert math.isclose(geom.length,res['summary']['network_distance_m'],abs_tol=1e-4)
        lengths[k]={'time_s':res['summary']['network_time_s'],'length_m':geom.length,'edge_count':len(ids)}
    assert not set(o['summary']['edge_ids'])&set(o['affected_blocked_edges'])
    write(out,{'status':'PASS','actual_download_sha256':sha(download),'explicit_physical_segment_count':len(d['input']['blocked_segment_ids']),'mode_directed_blocked_edge_count':len(o['affected_blocked_edges']),'baseline_and_scenario_path_ids_exact_against_independent_trace':True,'projected_geometry_length_equals_route_summary':True,'route_stats':lengths,'privacy':'No geometry or segment IDs in public receipt; private exact download retained.'})

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--inventory',type=Path,default=Path('data/private_input/ground_failure_inventory'));p.add_argument('--recreated',type=Path);p.add_argument('--original-summary',type=Path,default=Path('experiments/published/ground_failure_inventory_audit.json'));p.add_argument('--recreated-summary',type=Path);p.add_argument('--download',type=Path);p.add_argument('--out',type=Path,required=True);a=p.parse_args()
    if a.recreated:
        assert a.recreated_summary and not a.download
        rebuild(a.inventory,a.recreated,a.original_summary,a.recreated_summary,a.out)
    else:
        assert a.download
        exported(a.download,a.inventory,a.out)
