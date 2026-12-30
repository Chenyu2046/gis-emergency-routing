"""Optional real OSM footprint inspection and explicit teaching screening policies."""
from __future__ import annotations
import hashlib,json,math
from pathlib import Path
import geopandas as gpd
import pandas as pd
from pyproj import Transformer
from shapely import transform
from shapely.geometry import mapping

PINNED_PBF='d1f33034c3165c9a5f535af30e7c6dc938ecf723b49d812a663d7ce127fe6d57'
PINNED_DATABASE='117b132866f88d29255f7593661a05b225edae0bec975d92d55641848b6585a7'
FILES={'candidate_review.csv':'b893eb601838a18e5c0c427293f994093103e55d1f26fb85729b361d69994d42','candidate_review.json':'2d96813414da71d0a694cc9cc1d06485ec7bad24cf317ea7e3d0297573b4e724','candidate_review.gpkg':'cf9b916cc2967ba1dd3146dda4b5b211ce2b0ebe3d61d901dcb2dc63c90ed61f'}
POLICY=[
    ('baseline_all','全部初筛候选',37),
    ('mapped_footprint_gt1000m2','已映射面积 >1000 m²',32),
    ('point_slope_le10deg','代表点地表坡度 ≤10°',36),
    ('mapped_footprint_gt1000m2_and_80pct_sampled_slope_le10deg','面积 >1000 m² + 80%有效坡度≤10°',29),
]
WARNING='基于真实OSM映射轮廓、30m DSM的教学筛选，不是官方避难资格、可用面积、容量、实际坡度或安全评定；仅主动改变候选范围，不改变人口分母。'

def digest(p):
    with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()

def finite(x):
    return type(x) in (float,int) and math.isfinite(x)

def policies_from_rows(rows):
    eligible=[r for r in rows if r['baseline_eligible']]
    def area(r):return finite(r['mapped_area_inside_aoi_m2']) and r['mapped_area_inside_aoi_m2']>1000
    def point(r):return finite(r['point_slope_deg']) and r['point_slope_deg']<=10
    def combined(r):
        return area(r) and type(r['footprint_valid_slope_cells']) is int and r['footprint_valid_slope_cells']>=4 and r['footprint_nodata_slope_cells']==0 and finite(r['footprint_le10deg_fraction']) and r['footprint_le10deg_fraction']>=.8
    return {POLICY[i][0]:[r['fac_id'] for r in eligible if predicate(r)] for i,predicate in enumerate((lambda _:True,area,point,combined))}

def load_candidate_review(directory:Path,database:Path,facilities,bbox):
    if not directory.exists():return {'available':False},None
    if any(not (directory/n).is_file() or digest(directory/n)!=h for n,h in FILES.items()) or digest(database)!=PINNED_DATABASE:raise ValueError('candidate review pinned source/database hash mismatch')
    d=json.loads((directory/'candidate_review.json').read_text(encoding='utf8'))
    rows=d.get('rows',[])
    ids=[r['fac_id'] for r in rows];expected={i for i,p in facilities.items() if p['fac_type']!='hospital'}
    if len(ids)!=44 or len(set(ids))!=44 or set(ids)!=expected:raise ValueError('candidate review source identity or count mismatch')
    for r in rows:
        p=facilities[r['fac_id']]
        if any(r[k]!=p[k] for k in ('osm_type','osm_id','name','category')) or r['baseline_eligible']!=p['selection_eligible'] or r['source_geometry_verified'] is not True or r['official_status_verified'] is not False or r['capacity_people'] is not None or r['usable_shelter_area_m2'] is not None:
            raise ValueError('candidate review site provenance/eligibility mismatch')
    policies=policies_from_rows(rows)
    if policies!=d.get('scenario_facility_ids') or any(len(policies[key])!=n for key,_,n in POLICY):raise ValueError('candidate review policy mismatch')
    frame=gpd.read_file(directory/'candidate_review.gpkg',layer='mapped_site_reference',engine='pyogrio')
    if frame.crs is None or frame.crs.to_epsg()!=32648 or len(frame)!=44 or set(map(int,frame.fac_id))!=expected:raise ValueError('candidate review projected layer mismatch')
    def clean(v):
        if v is None:return None
        if hasattr(v,'item'):v=v.item()
        return None if pd.isna(v) else v
    lookup={int(row.fac_id):row for row in frame.itertuples()};projection=Transformer.from_crs(32648,4326,always_xy=True)
    features=[]
    for row in rows:
        i=row['fac_id'];g=lookup[i].geometry
        for k,v in row.items():
            got=clean(getattr(lookup[i],k))
            if (finite(v) and finite(got) and not math.isclose(v,got,rel_tol=1e-12,abs_tol=1e-10)) or (not (finite(v) and finite(got)) and got!=v):raise ValueError('candidate review field readback mismatch: '+k)
        if not g.is_valid or g.is_empty:raise ValueError('candidate review geometry invalid')
        area=row['mapped_area_inside_aoi_m2'];kind='point_only' if area is None else 'mapped_footprint'
        if kind=='point_only':
            if g.geom_type!='Point':raise ValueError('candidate review point-only geometry invalid')
        elif g.geom_type not in ('Polygon','MultiPolygon') or not math.isclose(g.area,area,abs_tol=.001):raise ValueError('candidate review footprint area mismatch')
        wgs=transform(g,projection.transform,interleaved=False);l,b,r,t=wgs.bounds
        if not(bbox[0]-1e-7<=l<=r<=bbox[2]+1e-7 and bbox[1]-1e-7<=b<=t<=bbox[3]+1e-7):raise ValueError('candidate review geometry out of AOI')
        # Property fields are local, authorized inspection information only; no capacity or safety claim.
        p={k:row[k] for k in ('fac_id','name','category','baseline_eligible','mapped_area_inside_aoi_m2','point_slope_deg','point_distance_osm_major_water_m','footprint_valid_slope_cells','footprint_nodata_slope_cells','footprint_le10deg_fraction')}
        p.update(geometry_kind=kind,official_status_verified=False,capacity_people=None,usable_shelter_area_m2=None)
        features.append({'type':'Feature','geometry':mapping(wgs),'properties':p})
    eligible=[f for f in features if f['properties']['baseline_eligible']]
    count=sum(f['properties']['geometry_kind']=='mapped_footprint' for f in eligible)
    if count!=33 or len(eligible)-count!=4:raise ValueError('candidate review area count mismatch')
    info={'available':True,'source_attribution':'© OpenStreetMap contributors / Copernicus DSM','source_pbf_sha256':PINNED_PBF,'analysis_crs':'EPSG:32648','display_crs':'EPSG:4326','source_reference_count':44,'baseline_eligible_count':37,'mapped_footprint_count':33,'point_only_count':4,'warning':WARNING,
          'policies':[{'id':key,'label':label,'count':n,'candidate_ids':policies[key]} for key,label,n in POLICY]}
    return info,{'feature_collection':{'type':'FeatureCollection','features':features}}
