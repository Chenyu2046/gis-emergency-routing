"""GeoPackage -> read-only in-memory graph, spatial indexes and map features."""
from __future__ import annotations
from contextlib import closing
import json,math,sqlite3
from pathlib import Path
from collections import defaultdict
from types import MappingProxyType
import geopandas as gpd
import pandas as pd
import numpy as np
from scipy.spatial import cKDTree
from shapely.geometry import mapping,LineString,Point,shape
from shapely import transform
from shapely.strtree import STRtree
from pyproj import Transformer
from .core.graph import RoadGraph,Edge
from .core.mclp import Demand,Candidate
from .historical import load_reference
from .terrain import load_terrain
from .water_reference import load_water_reference
from .ground_failure_reference import load_ground_failure_reference
from .candidate_review import load_candidate_review

PROJECT=Transformer.from_crs(4326,32648,always_xy=True)
DISPLAY=Transformer.from_crs(32648,4326,always_xy=True)
def project(g):return transform(g,PROJECT.transform,interleaved=False)
def display(g):return transform(g,DISPLAY.transform,interleaved=False)
def fc(features):return {'type':'FeatureCollection','features':list(features)}
def feature(g,properties):return {'type':'Feature','geometry':mapping(display(g)),'properties':properties}
def clean(v):
    if v is None:return None
    if hasattr(v,'item'):v=v.item()
    return None if pd.isna(v) else v
def oid(v):return None if clean(v) is None else int(v)
def frame(path,layer):
    g=gpd.read_file(path,layer=layer,engine='pyogrio')
    if not g.crs or g.crs.to_epsg()!=32648:raise ValueError(f'invalid CRS in {layer}')
    return g
class Dataset:
    def __init__(self,path:Path):
        self.path=path
        if not path.is_file():raise FileNotFoundError('authorized GeoPackage missing')
        demo_path=path.parent/'demo.json'
        self.demo=json.loads(demo_path.read_text(encoding='utf-8')) if demo_path.exists() else {}
        with closing(sqlite3.connect(path.resolve().as_uri()+'?mode=ro',uri=True)) as c, c:
            metadata={k:json.loads(v) for k,v in c.execute('SELECT key,value FROM graph_meta')}
        self.cfg=metadata['config'];self.qa=metadata['qa'];self.source_validation=metadata['source_validation']
        self.historical_reference=load_reference(path.parent.parent/'private_input/historical_hazards',self.cfg['bbox'])
        self.terrain,self.terrain_paths=load_terrain(path.parent/'terrain',self.cfg['bbox'],self.qa['source_hashes'])
        self.water_reference,self.water_reference_path=load_water_reference(path.parent.parent/'private_input/water_reference',self.cfg['bbox'])
        if self.cfg['epsg']!=32648 or self.source_validation['checks']!='PASS':raise ValueError('database version/CRS not verified')
        node_frame=frame(path,'nodes')
        nodes={int(r.node_id):(float(r.x),float(r.y)) for r in node_frame.itertuples()}
        boundary_nodes={int(r.node_id) for r in node_frame.itertuples() if r.is_boundary}
        modes=defaultdict(list);road_attributes={}
        for r in frame(path,'edges').itertuples():
            e=Edge(int(r.edge_id),int(r.segment_id),int(r.u),int(r.v),float(r.length_m),float(r.weight_time_base_s),tuple(tuple(c) for c in r.geometry.coords),
                   str(r.road_class),int(r.risk_proxy_level),clean(r.name),clean(r.terrain_slope_mean_deg),bool(r.default_blocked))
            modes[r.network_mode].append(e)
            road_attributes[e.edge_id]={'oneway_raw':clean(r.oneway_raw),'source_osm_way_id':int(r.osm_way_id),'direction':int(r.direction)}
        self.graphs=MappingProxyType({m:RoadGraph(nodes,es,m,boundary_nodes=boundary_nodes) for m,es in modes.items()})
        if set(self.graphs)!= {'drive','walk'}:raise ValueError('missing network mode')
        self.topology_summary={}
        for m,g in self.graphs.items():
            t=dict(g.topology_stats);q=self.qa['mode_stats'][m]
            expected={'directed_nodes':q['nodes'],'directed_edges':q['edges'],'undirected_physical_segments':q['segments'],
                      'weak_components':q['wcc_count'],'largest_weak_component':q['largest_wcc'],
                      'strong_components':q['scc_count'],'largest_strong_component':q['largest_scc']}
            if any(t[k]!=v for k,v in expected.items()):raise ValueError('NetworkX topology differs from original QA')
            self.topology_summary[m]=t
        self.snap_indexes={};self.segment_trees={};self.road_features={}
        self.all_segment_ids=set();self.all_edge_ids=set()
        for m,g in self.graphs.items():
            ids=tuple(sorted(g.nodes));tree=cKDTree([g.nodes[i] for i in ids]);self.snap_indexes[m]=(ids,tree)
            seg_ids=tuple(sorted(g.segment_to_edges))
            lines=[];features=[]
            for sid in seg_ids:
                ids2=g.segment_to_edges[sid];e=g.edges_by_id[ids2[0]]
                line=LineString(e.coords);lines.append(line)
                features.append(feature(line,{'segment_id':sid,'edge_ids':list(ids2),'network_mode':m,'road_class':e.road_class,'name':e.name,'length_m':e.length_m,'risk_proxy_level':e.risk_proxy_level,'directions':[road_attributes[k]['direction'] for k in ids2],'oneway_raw':road_attributes[e.edge_id]['oneway_raw']}))
            self.segment_trees[m]=(seg_ids,STRtree(lines));self.road_features[m]=fc(features)
            self.all_segment_ids.update(seg_ids);self.all_edge_ids.update(g.edges_by_id)
        self.ground_failure_reference,self.ground_failure_payload=load_ground_failure_reference(path.parent.parent/'private_input/ground_failure_inventory',self.cfg['bbox'],self.cfg['buffer'],self.all_segment_ids)
        self.demands=[];self.demand_geometry={}
        for r in frame(path,'demand_points').itertuples():
            d=Demand(str(r.demand_id),float(r.population),oid(r.nearest_walk_node_id),clean(r.walk_access_time_s),float(r.geometry.x),float(r.geometry.y))
            self.demands.append(d);self.demand_geometry[d.id]=mapping(display(r.geometry))
        self.demands=tuple(self.demands)
        if len(self.demands)!=self.qa['population_valid_cells'] or not math.isclose(math.fsum(d.population for d in self.demands),self.qa['population_total'],abs_tol=1e-6):raise ValueError('population denominator mismatch')
        facilities={};features=[]
        for r in frame(path,'facilities').itertuples():
            p={k:clean(getattr(r,k)) for k in ('fac_id','osm_type','osm_id','name','fac_type','category','selection_eligible_default','selection_eligible','duplicate_of','verified_official','capacity','walk_node_id','drive_node_id','walk_snap_dist_m','drive_snap_dist_m','walk_access_time_s','walk_snap_status','drive_snap_status')}
            p['fac_id']=int(p['fac_id']);p['walk_node_id']=oid(p['walk_node_id']);p['drive_node_id']=oid(p['drive_node_id'])
            facilities[p['fac_id']]=p;features.append(feature(r.geometry,p))
        self.facilities=MappingProxyType(facilities);self.facilities_geojson=fc(features)
        self.candidates=tuple(Candidate(p['fac_id'],p['walk_node_id'],p['walk_access_time_s']) for p in facilities.values() if p['selection_eligible'])
        self.candidate_review,self.candidate_review_payload=load_candidate_review(path.parent.parent/'private_input/candidate_review',path,self.facilities,self.cfg['bbox'])
        self.hazards_geojson=fc(feature(r.geometry,{'hazard_id':int(r.hazard_id),'category':r.category,'name':clean(r.name),'source_tag':r.source_tag}) for r in frame(path,'hazard_environment').itertuples())
        self.aoi_geojson=fc(feature(r.geometry,{'name':r.name}) for r in frame(path,'aoi').itertuples())
        self.population_geojson=fc({'type':'Feature','geometry':self.demand_geometry[d.id],'properties':{'demand_id':d.id,'population':d.population,'snap_status':'ok' if d.node is not None else 'unsnappable'}} for d in self.demands)
    def snap(self,lon,lat,mode):
        l,b,r,t=self.cfg['bbox']
        if not (math.isfinite(lon) and math.isfinite(lat) and l<=lon<=r and b<=lat<=t):raise ValueError('请在研究区边界内点选位置。')
        x,y=PROJECT.transform(lon,lat);ids,tree=self.snap_indexes[mode];dist,i=tree.query([x,y]);dist=float(dist)
        if dist>self.cfg['snap_max_m']:raise ValueError(f'点位 {self.cfg["snap_max_m"]} 米内没有合法网络节点；最近约 {dist:.1f} 米，请更靠近道路点选。')
        nid=ids[int(i)];p=self.graphs[mode].nodes[nid];a,b=DISPLAY.transform(*p)
        return {'node_id':nid,'lon':a,'lat':b,'origin_lon':lon,'origin_lat':lat,'snap_dist_m':dist,'access_time_s':dist/(self.cfg['walk_access_kmh']/3.6) if mode=='walk' else 0.}
    def pick_segment(self,lon,lat,mode,radius_m):
        l,b,r,t=self.cfg['buffer']
        if not (math.isfinite(lon) and math.isfinite(lat) and l<=lon<=r and b<=lat<=t):
            raise ValueError('位置超出路由缓冲范围，请在地图边界内点选道路。')
        point=Point(*PROJECT.transform(lon,lat))
        ids,tree=self.segment_trees[mode]
        i=int(tree.nearest(point))
        d=float(tree.geometries[i].distance(point))
        if d>radius_m:raise ValueError('点击位置附近没有当前模式可用道路，请放大地图重新点选。')
        return {'segment_id':ids[i],'distance_m':d,'edge_ids':list(self.graphs[mode].segment_to_edges[ids[i]])}
    def candidate_by_id(self,i):
        return next((c for c in self.candidates if c.id==i),None)
    def facility_center(self,id,mode):
        if id not in self.facilities:raise ValueError('设施编号不存在，请重新选择。')
        p=self.facilities[id]
        nid=p[mode+'_node_id']
        if nid is None:raise ValueError('该设施无法吸附到当前出行模式路网，请切换模式或选择其他设施。')
        x,y=self.graphs[mode].nodes[nid];a,b=DISPLAY.transform(x,y)
        return {'node_id':nid,'lon':a,'lat':b,'snap_dist_m':p[mode+'_snap_dist_m'],'access_time_s':p['walk_access_time_s'] if mode=='walk' else 0.}
