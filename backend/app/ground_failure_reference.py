"""Optional, pinned historical 2008 ground-failure inventory; no implicit graph mutation."""
from __future__ import annotations
from collections import Counter
from pathlib import Path
import hashlib
import json
import math
from shapely.geometry import shape

EVENT='2008-05-12'
ATTRIBUTION='USGS GFDB / Xu et al. (2014), Li et al. (2014), Gorum et al. (2011)'
SOURCE='https://services.arcgis.com/v01gqwM5QqNysAAi/arcgis/rest/services/GFDB_Version_5/FeatureServer'
PINNED={
    'points':('de7bfe3387a08babc3bdc913b4f1f6125850c16e236027eefa43f0d6f6eb804a','ba8b93909a0ae6bb8d73e882b4a98b8ed2fbddac195fcd8cdbb9d540c87276e1',82,1),
    'polygons':('9109bf6c589f778b0d3d206409ab4e7e11ad0920e6f3166ba71f49f2f4dc8c9d','cfa09b73bc2f0e62a48ed04336ec5758b45c56cf5e2cdda12c48ff679cda1915',354,2),
}
ROLES={
    'primary_xu':('Xu and others (2014a)',198,{'Polygon','MultiPolygon'}),
    'secondary_li':('Li and others (2014)',156,{'Polygon','MultiPolygon'}),
    'gorum_point':('Gorum and others (2011)',76,{'Point'}),
}
PRIMARY='F1_xu_polygon_intersection'
WARNING='2008历史地灾编目，非当前险情、官方实时隐患或实际封路。不同库存可能重复。默认不影响路权；只有显式选择教学模拟才施加阻断。'

def sha(p:Path):
    with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()

def read(p:Path):
    if not p.is_file():raise ValueError('ground-failure reference file missing: '+p.name)
    return json.loads(p.read_text(encoding='utf-8'))

def point_in(p,b):
    return isinstance(p,dict) and set(p)=={'lon','lat'} and all(type(p[k]) in (int,float) and math.isfinite(p[k]) for k in ('lon','lat')) and b[0]<=p['lon']<=b[2] and b[1]<=p['lat']<=b[3]

def load_ground_failure_reference(directory:Path,bbox,buffer,all_segment_ids):
    if not directory.exists():return {'available':False},None
    m=read(directory/'display_metadata.json')
    required={'event_date':EVENT,'source_service':SOURCE,'source_attribution':ATTRIBUTION,'source_native_crs':'EPSG:3857','query_geojson_crs':'EPSG:4326','analysis_crs':'EPSG:32648','display_crs':'EPSG:4326','risk_rule_use':False,'warning':WARNING,'display_count':430,'primary_intersection_segment_count':90}
    if any(m.get(k)!=v for k,v in required.items()) or m.get('risk_rule_use') is not False or m.get('routing_buffer_wgs84')!=list(buffer):raise ValueError('ground-failure inventory provenance, scope or use invalid')
    source=directory/'source';raw=read(source/'source_metadata.json')
    if not isinstance(raw,list) or len(raw)!=2 or {r.get('name') for r in raw}!=set(PINNED):raise ValueError('ground-failure source manifest invalid')
    source_ids={}
    for item in raw:
        name=item['name'];h,ih,n,layer=PINNED[name];geo=source/(name+'.geojson');ids=source/(name+'_ids.json')
        if (item.get('sha256'),item.get('ids_sha256'),item.get('count'),item.get('layer_id'),item.get('query_out_sr'),item.get('layer_native_sr'))!=(h,ih,n,layer,4326,3857) or not geo.is_file() or not ids.is_file() or sha(geo)!=h or sha(ids)!=ih:raise ValueError('ground-failure pinned source hash/metadata mismatch')
        features=read(geo)['features'];ids_actual=read(ids)['objectIds']
        actual={f['properties']['OBJECTID']:f['properties']['inventory_name'] for f in features}
        if len(features)!=n or len(actual)!=n or set(actual)!=set(ids_actual):raise ValueError('ground-failure source IDs incomplete')
        source_ids.update({(name,k):v for k,v in actual.items()})
    paths={'display_sha256':directory/'display_features.geojson','scenario_sha256':directory/'scenario_segments.json','reference_gpkg_sha256':directory/'ground_failure_reference.gpkg'}
    if any(not p.is_file() or sha(p)!=m.get(k) for k,p in paths.items()):raise ValueError('ground-failure local derived SHA mismatch')
    fc=read(paths['display_sha256'])
    fs=fc.get('features',[])
    if fc.get('type')!='FeatureCollection' or len(fs)!=430:raise ValueError('ground-failure display count mismatch')
    counts=Counter();seen=set()
    for f in fs:
        p=f['properties'];role=p.get('role')
        if role not in ROLES:raise ValueError('ground-failure display role invalid')
        name,n,types=ROLES[role];key=('points' if role=='gorum_point' else 'polygons',p.get('source_object_id'))
        if key in seen or source_ids.get(key)!=name or p.get('inventory_name')!=name or p.get('event_date')!=EVENT or p.get('source_type')!='Landslide' or p.get('historical_reference_only') is not True or p.get('risk_rule_use') is not False:raise ValueError('ground-failure feature provenance invalid')
        g=shape(f['geometry'])
        if g.is_empty or not g.is_valid or g.geom_type not in types:raise ValueError('ground-failure geometry invalid')
        l,b,r,t=g.bounds
        if not all(math.isfinite(x) for x in g.bounds) or not(buffer[0]-1e-8<=l<=r<=buffer[2]+1e-8 and buffer[1]-1e-8<=b<=t<=buffer[3]+1e-8):raise ValueError('ground-failure display outside buffer')
        counts[role]+=1;seen.add(key)
    if counts!={role:v[1] for role,v in ROLES.items()}:raise ValueError('ground-failure inventory role counts mismatch')
    scenarios=read(paths['scenario_sha256']);scenarios_map=scenarios.get('scenarios',{})
    if set(scenarios_map)!={PRIMARY,'F2_xu_polygon_within_30m','F3_li_polygon_intersection'}:raise ValueError('ground-failure teaching cases invalid')
    for key,n in [(PRIMARY,90),('F2_xu_polygon_within_30m',286),('F3_li_polygon_intersection',71)]:
        edges=scenarios_map[key]
        if len(edges)!=n or len(set(edges))!=n or not all(type(x) is int and x in all_segment_ids for x in edges):raise ValueError('ground-failure scenario segment identity mismatch')
    if not set(scenarios_map[PRIMARY])<=set(scenarios_map['F2_xu_polygon_within_30m']):raise ValueError('ground-failure scenario proximity mismatch')
    demo=scenarios.get('demo_drive')
    if not isinstance(demo,dict) or demo.get('mode')!='drive' or not all(point_in(demo.get(k),bbox) for k in ('origin','destination')):raise ValueError('ground-failure demo outside core')
    baseline,blocked=demo.get('baseline_time_s'),demo.get('blocked_time_s')
    if not all(type(v) in (float,int) and math.isfinite(v) and v>0 for v in (baseline,blocked)) or blocked<=baseline:raise ValueError('ground-failure demo expected times invalid')
    info={k:m[k] for k in ('dataset','release_citation','source_attribution','source_service','event_date','source_native_crs','query_geojson_crs','analysis_crs','display_crs','inventory_counts','core_inventory_counts','display_count','display_sha256','primary_intersection_segment_count','risk_rule_use','warning')}
    info.update(available=True,demo_available=True)
    # Do not send private raw OD traces, original source URLs/IDs beyond display features, or all alternative scenarios.
    safe_demo={k:demo[k] for k in ('mode','origin','destination','baseline_time_s','blocked_time_s','baseline_edge_count','blocked_edge_count')}
    safe_demo.update(scenario_id=PRIMARY,blocked_segment_ids=scenarios_map[PRIMARY],simulation_only=True)
    return info,{'feature_collection':fc,'demo':safe_demo}
