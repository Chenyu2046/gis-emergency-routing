"""Diagnose actual non-boundary degree-one endpoints near non-incident roads.
No snapping/connecting automatically. Exact locations and road IDs stay private.
"""
from __future__ import annotations
import argparse,collections,hashlib,json
from pathlib import Path
import geopandas as gpd
from shapely.strtree import STRtree
from shapely.geometry import box


def run(path):
    edges=gpd.read_file(path,layer='edges');nodes=gpd.read_file(path,layer='nodes').set_index('node_id')
    if edges.crs.to_epsg()!=32648 or nodes.crs.to_epsg()!=32648:raise ValueError('gap diagnostics must be metric')
    result={};details=[]
    for mode in ('drive','walk'):
        rows=edges[edges.network_mode==mode].drop_duplicates('segment_id').reset_index(drop=True)
        coords=list(rows.geometry);tree=STRtree(coords);degree=collections.Counter();incident={}
        for r in rows.itertuples():
            for n in (int(r.u),int(r.v)):
                degree[n]+=1;incident.setdefault(n,[]).append(int(r.segment_id))
        leaves=[n for n,d in degree.items() if d==1];nonboundary=[n for n in leaves if not nodes.loc[n].is_boundary];tags={int(r.segment_id):json.loads(r.tags_json) for r in rows.itertuples()}
        count={str(r):0 for r in (.5,1,3,5)};grade_count=0;unnamed=0;rows_checked=0
        for n in nonboundary:
            point=nodes.loc[n].geometry;matches=tree.query(box(point.x-5,point.y-5,point.x+5,point.y+5),predicate='intersects');possible=[]
            for i in map(int,matches):
                r=rows.iloc[i];sid=int(r.segment_id)
                if sid in incident[n]:continue
                dist=point.distance(r.geometry)
                if dist<=5+1e-9:possible.append((dist,sid,i))
            if not possible:continue
            dist,sid,i=min(possible);r=rows.iloc[i];first=incident[n][0];a,b=tags[first],tags[sid]
            def grade(t):return any(str(t.get(k,'')).lower() not in ('','no','false','0') for k in ('bridge','tunnel'))
            separation=grade(a) or grade(b) or str(a.get('layer','0'))!=str(b.get('layer','0'))
            grade_count+=separation;unnamed+=(not a.get('name') or not b.get('name'));rows_checked+=1
            for radius in (.5,1,3,5):
                if dist<=radius+1e-9:count[str(radius)]+=1
            details.append({'mode':mode,'endpoint_node_id':n,'incident_segment_id':first,'nearest_nonincident_segment_id':sid,'nearest_distance_m':dist,'nearest_grade_tagged':bool(separation),'incident_road_class':a.get('highway'),'other_road_class':b.get('highway'),'endpoint_utm_wkt':point.wkt,'decision':'needs verified same-level legal access before any connection; no automatic snapping'})
        result[mode]={'all_degree_one_nodes':len(leaves),'non_boundary_degree_one_nodes':len(nonboundary),'nearest_nonincident_within_m':count,'within_5m_grade_tagged_count':grade_count,'within_5m_unresolved_count':rows_checked-grade_count,'at_least_one_unnamed_road_count_within_5m':unnamed}
    return {'database_sha256':hashlib.sha256(path.read_bytes()).hexdigest(),'crs':'EPSG:32648','policy':'diagnostic radii only, non-boundary degree-one endpoints; no invented joins, not verified ground truth','by_mode':result},details

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--database',type=Path,default=Path('data/processed/emergency_data.gpkg'));p.add_argument('--public',type=Path,default=Path('experiments/published/endpoint_gap_summary.json'));p.add_argument('--private',type=Path,default=Path('docs/private/endpoint_gap_review.json'));a=p.parse_args();result,details=run(a.database);a.public.write_text(json.dumps(result,indent=2)+'\n', encoding='utf-8');a.private.write_text(json.dumps(details,indent=2)+'\n', encoding='utf-8');print(json.dumps(result,indent=2))
