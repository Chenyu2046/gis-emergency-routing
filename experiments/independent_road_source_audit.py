"""Independent raw OSM XML/GeoJSON -> graph topology audit.

Does not call pipeline.build_data or pipeline.rules. Reconstruct clipped
geographic pair geometry via GEOS intersection instead of Liang-Barsky; use
independent declarative access/direction policy and SciPy component counts.
Checks all possible source segments and all produced directed edges.
"""
from __future__ import annotations
from contextlib import closing
import argparse,collections,hashlib,json,math,re,sqlite3,time,xml.etree.ElementTree as ET
from pathlib import Path
import numpy as np
import geopandas as gpd
from shapely.geometry import Point,LineString,box
from scipy.sparse import csr_matrix
from scipy.sparse.csgraph import connected_components
from pyproj import Transformer

# Separate declarative statement of the documented conservative teaching rule.
SPEED={
'drive':{'motorway':80,'motorway_link':50,'trunk':60,'trunk_link':40,'primary':50,'primary_link':35,'secondary':40,'secondary_link':30,'tertiary':30,'tertiary_link':25,'residential':20,'unclassified':20,'living_street':20,'service':15,'track':12},
'walk':{**dict.fromkeys(['primary','primary_link','secondary','secondary_link','tertiary','tertiary_link','residential','unclassified','living_street','service','footway','pedestrian','cycleway','trunk','trunk_link','road'],4.5),'path':3.5,'track':3.5,'steps':2.5}}
ALLOW={'yes','permissive','designated','official'}
ACCESS={'drive':('motorcar','motor_vehicle','vehicle','access'),'walk':('foot','access')}
DIRKEY={'drive':('oneway:motorcar','oneway:motor_vehicle','oneway:vehicle','oneway'),'walk':('oneway:foot',)}
BLOCK={'drive':{'bollard','block','stile','cycle_barrier','gate','lift_gate','swing_gate','kissing_gate','chain','fence','wall'},'walk':{'fence','wall','gate','chain','block'}}
def get_tag(t,k):return str(t.get(k,'')).strip().lower()
def first_tag(t,keys):
    values=[get_tag(t,k) for k in keys];return next((v for v in values if v),'')
def way_access(tags,mode):
    h=get_tag(tags,'highway')
    if h not in SPEED[mode]:return False
    if any(get_tag(tags,k+':conditional') for k in ACCESS[mode]):return False
    val=first_tag(tags,ACCESS[mode])
    if val and val not in ALLOW:return False
    if mode=='drive' and h=='track':return val in ALLOW
    if mode=='walk' and h in {'trunk','trunk_link','cycleway','road'}:return get_tag(tags,'foot') in ALLOW
    return True
def node_access(tags,mode):
    if not get_tag(tags,'barrier'):return True
    v=first_tag(tags,ACCESS[mode])
    return (v in ALLOW) if v else get_tag(tags,'barrier') not in BLOCK[mode]
def dirs(tags,mode):
    val=first_tag(tags,DIRKEY[mode])
    explicit={'yes':(1,),'true':(1,),'1':(1,),'-1':(-1,),'no':(1,-1),'false':(1,-1),'0':(1,-1)}
    if val:return explicit.get(val,())
    if mode=='drive' and (get_tag(tags,'junction') in {'roundabout','circular'} or get_tag(tags,'highway')=='motorway'):return (1,)
    return (1,-1)
def speed(tags,mode):
    v=SPEED[mode][get_tag(tags,'highway')]
    if mode=='drive':
        match=re.fullmatch(r'(\d+(?:\.\d+)?)\s*(km/h|kph|mph)?',get_tag(tags,'maxspeed'))
        if match:
            vmax=float(match[1])*(1.609344 if match[2]=='mph' else 1.)
            if vmax>0:v=min(v,vmax)
    return v

def clip_geos(a,b,clip):
    # GEOS geometric clipping is independent of the production parametric clip.
    full=LineString([a,b]);cut=full.intersection(clip)
    if cut.geom_type!='LineString' or cut.is_empty or full.length<=0 or cut.length/full.length<1e-12:return None
    endpoints=[tuple(cut.coords[0]),tuple(cut.coords[-1])]
    if full.project(Point(endpoints[0]))>full.project(Point(endpoints[1])):endpoints.reverse()
    f=[full.project(Point(q))/full.length for q in endpoints]
    return endpoints[0],endpoints[1],f[0]<=1e-10,f[1]>=1-1e-10

def graph_stats(edges,nodes_by_id,raw_degree):
    nodes=sorted({u for _,a,b,_ in edges for u in (a,b)});ix={v:i for i,v in enumerate(nodes)}
    pairs={(ix[a],ix[b]) for _,a,b,_ in edges};row,col=zip(*pairs);m=csr_matrix((np.ones(len(pairs),dtype='uint8'),(row,col)),shape=(len(nodes),len(nodes)))
    W,w=connected_components(m,directed=True,connection='weak');S,s=connected_components(m,directed=True,connection='strong')
    phys={}
    for sid,a,b,_ in edges:phys.setdefault(sid,tuple(sorted((a,b))))
    degree=collections.Counter()
    for a,b in phys.values():degree[a]+=1;degree[b]+=1
    leaves=[n for n,d in degree.items() if d==1];boundary=sum(bool(nodes_by_id[n].is_boundary) for n in leaves)
    non_boundary=[n for n in leaves if not nodes_by_id[n].is_boundary]
    raw_terminal=sum(raw_degree[int(nodes_by_id[n].osm_node_id)]==1 for n in non_boundary)
    classifications={'clipped_boundary_endpoints':boundary,'raw_xml_adjacent_pair_degree_one':raw_terminal,'raw_xml_more_than_one_adjacent_pair_mode_filter_or_clipping':len(non_boundary)-raw_terminal}
    return {'directed_nodes':len(nodes),'directed_edges':len(edges),'undirected_physical_segments':len(phys),'weak_components':int(W),'largest_weak_component':int(np.bincount(w).max()),'strong_components':int(S),'largest_strong_component':int(np.bincount(s).max()),'degree_one_nodes':len(leaves),'boundary_degree_one_nodes':boundary,'non_boundary_degree_one_nodes':len(non_boundary),'dangling_physical_segments':sum(degree[a]==1 or degree[b]==1 for a,b in phys.values()),'isolated_single_segment_components':sum(degree[a]==1 and degree[b]==1 for a,b in phys.values()),'leaf_source_classification':classifications}

def main():
    p=argparse.ArgumentParser();p.add_argument('--raw',type=Path,default=Path('data/raw'));p.add_argument('--database',type=Path,default=Path('data/processed/emergency_data.gpkg'));p.add_argument('--out',type=Path,default=Path('experiments/published/independent_road_source_audit.json'));a=p.parse_args()
    start=time.perf_counter();cfg=json.loads(Path('config/model.json').read_text(encoding='utf-8'));clip=box(*cfg['buffer']);tx=Transformer.from_crs(4326,32648,always_xy=True)
    xml=ET.parse(a.raw/'roads_complete.osm').getroot()
    source_nodes={int(n.attrib['id']):((float(n.attrib['lon']),float(n.attrib['lat'])),{t.attrib['k']:t.attrib['v'] for t in n.findall('tag')}) for n in xml.findall('node')}
    ways={int(w.attrib['id']):([int(n.attrib['ref']) for n in w.findall('nd')],{t.attrib['k']:t.attrib['v'] for t in w.findall('tag')}) for w in xml.findall('way')}
    features={int(f['properties']['osm_id']):f for f in json.loads((a.raw/'roads.geojson').read_text(encoding='utf-8'))['features']}
    assert len(ways)==len(features)==2717 and set(ways)==set(features) and len(source_nodes)==23442
    source_coord_error=0.;cond=collections.Counter();expected={};expected_nodes={};physical=0;rawpairs=0;geometry_counts=collections.Counter();direction_mode_counts=collections.Counter();eligible_physical={}
    segment_key={}
    for wid,(refs,tags) in sorted(ways.items()):
        feature=features[wid];assert tuple(map(int,feature['properties']['node_ids']))==tuple(refs) and feature['properties']['tags']==tags
        coords=feature['geometry']['coordinates'];assert len(coords)==len(refs)
        for vid,c in zip(refs,coords):
            source_coord_error=max(source_coord_error,math.dist(source_nodes[vid][0],c))
            assert math.dist(source_nodes[vid][0],c)<1e-6
        for k in tags:
            if ':conditional' in k:cond[k]+=1
        for index,(a_id,b_id) in enumerate(zip(refs,refs[1:])):
            rawpairs+=1;G=clip_geos(source_nodes[a_id][0],source_nodes[b_id][0],clip)
            if G is None:geometry_counts['outside_or_degenerate']+=1;continue
            aa,bb,orig_a,orig_b=G;xy1=tx.transform(*aa);xy2=tx.transform(*bb)
            length=math.dist(xy1,xy2)
            if length<.01:geometry_counts['zero_length']+=1;continue
            physical+=1;sid=physical;segment_key[(wid,index)]=sid
            if not(orig_a and orig_b):geometry_counts['boundary_segments']+=1
            ka=f'n:{a_id}' if orig_a else f'cut:{wid}:{index}:lo';kb=f'n:{b_id}' if orig_b else f'cut:{wid}:{index}:hi'
            for key,xy,geo,nid in [(ka,xy1,aa,a_id if orig_a else None),(kb,xy2,bb,b_id if orig_b else None)]:
                if key in expected_nodes:assert math.dist(xy,expected_nodes[key]['xy'])<1e-6
                else:expected_nodes[key]={'xy':xy,'geo':geo,'osm_id':nid}
            if ka==kb:geometry_counts['self_loop']+=1;continue
            for mode in ('drive','walk'):
                if not way_access(tags,mode) or (orig_a and not node_access(source_nodes[a_id][1],mode)) or (orig_b and not node_access(source_nodes[b_id][1],mode)):continue
                for direction in dirs(tags,mode):
                    key=(wid,index,mode,direction)
                    assert key not in expected
                    expected[key]={'sid':sid,'source_u':a_id,'source_v':b_id,'u_ref':ka if direction==1 else kb,'v_ref':kb if direction==1 else ka,'coords':[xy1,xy2] if direction==1 else [xy2,xy1],'road_class':tags['highway'],'tags':tags,'length_m':length,'speed_kmh':speed(tags,mode)}
                    direction_mode_counts[(mode,direction)]+=1;eligible_physical.setdefault(sid,[]).append(mode)
    assert rawpairs==25209
    graph_nodes=gpd.read_file(a.database,layer='nodes');edges=gpd.read_file(a.database,layer='edges')
    assert graph_nodes.crs.to_epsg()==edges.crs.to_epsg()==32648
    actual_nodes={r.source_ref:r for r in graph_nodes.itertuples()};assert len(actual_nodes)==len(graph_nodes)==len(expected_nodes) and set(actual_nodes)==set(expected_nodes)
    nodes_by_id={int(r.node_id):r for r in graph_nodes.itertuples()};assert sorted(nodes_by_id)==list(range(len(nodes_by_id)))
    max_node=0.;max_geo=0.;boundary_nodes=0
    for key,n in expected_nodes.items():
        r=actual_nodes[key]
        max_node=max(max_node,math.dist(n['xy'],(r.geometry.x,r.geometry.y)),math.dist(n['xy'],(r.x,r.y)));max_geo=max(max_geo,math.dist(n['geo'],(r.lon,r.lat)))
        assert math.dist(n['xy'],(r.x,r.y))<1e-6 and math.dist((r.geometry.x,r.geometry.y),(r.x,r.y))<1e-8
        assert bool(r.is_boundary)==(n['osm_id'] is None)
        if n['osm_id'] is None:assert np.isnan(r.osm_node_id);boundary_nodes+=1
        else:assert int(r.osm_node_id)==n['osm_id']
    actual_keys=set();max_geometry=0.;max_length=0.;max_speed=0.;mode_edges={'drive':[],'walk':[]};oneway_counts=collections.Counter()
    for row in edges.itertuples():
        mode=row.network_mode;direction=int(row.direction);key=(int(row.osm_way_id),int(row.source_index),mode,direction)
        assert key in expected and key not in actual_keys;actual_keys.add(key);wanted=expected[key]
        assert row.segment_id==wanted['sid'] and row.source_u==wanted['source_u'] and row.source_v==wanted['source_v'] and row.road_class==wanted['road_class']
        assert json.loads(row.tags_json)==wanted['tags']
        assert nodes_by_id[row.u].source_ref==wanted['u_ref'] and nodes_by_id[row.v].source_ref==wanted['v_ref']
        assert row.edge_id==row.segment_id*4+(0 if mode=='drive' else 2)+(0 if direction==1 else 1)
        g=list(row.geometry.coords);assert len(g)==2
        max_geometry=max(max_geometry,math.dist(g[0],wanted['coords'][0]),math.dist(g[1],wanted['coords'][1]))
        max_length=max(max_length,abs(row.length_m-wanted['length_m']));max_speed=max(max_speed,abs(row.base_speed_kmh-wanted['speed_kmh']))
        assert math.dist(g[0],wanted['coords'][0])<1e-6 and math.dist(g[1],wanted['coords'][1])<1e-6 and abs(row.length_m-wanted['length_m'])<1e-6 and row.base_speed_kmh==wanted['speed_kmh']
        assert not row.default_blocked
        mode_edges[mode].append((int(row.segment_id),int(row.u),int(row.v),direction))
        if len(dirs(wanted['tags'],mode))==1:oneway_counts[mode]+=1
    assert actual_keys==set(expected) and len(eligible_physical)==21423
    with closing(sqlite3.connect(a.database.resolve().as_uri()+'?mode=ro',uri=True)) as c, c:qa=json.loads(c.execute("select value from graph_meta where key='qa'").fetchone()[0])
    raw_degree=collections.Counter(n for refs,tags in ways.values() for a,b in zip(refs,refs[1:]) if a!=b for n in (a,b))
    stats={mode:graph_stats(items,nodes_by_id,raw_degree) for mode,items in mode_edges.items()}
    prior_topology=json.loads(Path('experiments/published/course_topology_audit.json').read_text(encoding='utf-8'))['mode_topology']
    for mode,got in stats.items():
        expected_stats=prior_topology[mode];q=qa['mode_stats'][mode]
        assert all(got[k]==expected_stats[k] for k in got if k!='leaf_source_classification'),(mode,got,expected_stats)
        assert (got['directed_nodes'],got['directed_edges'],got['undirected_physical_segments'],got['weak_components'],got['largest_weak_component'],got['strong_components'],got['largest_strong_component'])==(q['nodes'],q['edges'],q['segments'],q['wcc_count'],q['largest_wcc'],q['scc_count'],q['largest_scc'])
    assert physical==qa['physical_segments_clipped'] and geometry_counts['boundary_segments']==qa['geometry_diagnostics']['boundary_segments']
    result={'status':'PASS','base_database_sha256':hashlib.sha256(a.database.read_bytes()).hexdigest(),'source_osm_sha256':hashlib.sha256((a.raw/'roads_complete.osm').read_bytes()).hexdigest(),'source_ways':len(ways),'source_nodes':len(source_nodes),'source_adjacent_node_pairs':rawpairs,'xml_geojson_way_tags_and_references_exact':True,'max_source_coordinate_difference_degree':source_coord_error,'conditional_way_tag_counts':dict(cond),'independent_geos_geographic_clip':{'all_physical_clipped_segments_including_no_modes':physical,'geometry_counts':dict(geometry_counts),'valid_physical_segments_at_least_one_mode':len(eligible_physical),'excluded_from_both_modes':physical-len(eligible_physical),'source_and_artificial_boundary_nodes':len(expected_nodes),'artificial_boundary_nodes':boundary_nodes,'max_reconstructed_node_coordinate_error_m':max_node,'max_reconstructed_node_geographic_error_degree':max_geo,'max_directed_edge_endpoint_coordinate_error_m':max_geometry,'max_directed_edge_length_error_m':max_length},'all_directed_source_edges_including_omissions_equal':True,'directed_edges_verified':len(edges),'direction_count':{m:{str(d):direction_mode_counts[(m,d)] for d in (1,-1)} for m in ('drive','walk')},'one_direction_edges_by_mode':dict(oneway_counts),'base_speed_policy_max_abs_error_kmh':max_speed,'independent_scipy_topology':stats,'claim_boundary':'Exact source/processing/model agreement within FP geometry tolerance. Does not certify traffic legality, general turn/conditional support, geodetic field accuracy, or connect ambiguous bridge/underpass crossings. Source tags and teaching conservative policy only.','elapsed_s':time.perf_counter()-start}
    a.out.write_text(json.dumps(result,indent=2,ensure_ascii=False)+'\n',encoding='utf8');print(json.dumps(result,indent=2,ensure_ascii=False))
if __name__=='__main__':main()
