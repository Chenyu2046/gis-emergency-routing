"""Build the actual two-profile GIS database from the approved offline data package.
Run: python -m pipeline.build_data [--raw data/raw] [--output data/processed/emergency_data.gpkg]
No network; no synthetic fallback.
"""
from __future__ import annotations
from contextlib import closing
import argparse, csv, hashlib, json, math, sqlite3, xml.etree.ElementTree as ET
from collections import Counter, defaultdict
from pathlib import Path
import geopandas as gpd
import pandas as pd
import numpy as np
import rasterio
from pyproj import Transformer
from scipy.spatial import cKDTree
from shapely.geometry import Point, LineString, shape, box
from shapely.ops import unary_union
from shapely import transform
from shapely.prepared import prep
from pipeline.rules import access_mode, directions, base_speed, slope_factor, barrier_allows
from backend.app.core.topology import topology_views,audit_intersections

ROOT=Path(__file__).resolve().parents[1]
CFG=json.loads((ROOT/'config/model.json').read_text(encoding='utf-8'))
TX=Transformer.from_crs(4326,CFG['epsg'],always_xy=True)
EPSG=CFG['epsg']

def digest(p):
    h=hashlib.sha256()
    with p.open('rb') as f:
        for b in iter(lambda:f.read(1024*1024),b''):h.update(b)
    return h.hexdigest()

def read_features(p):
    j=json.loads(p.read_text(encoding='utf-8'))
    if j['type']!='FeatureCollection' or not j['features']:raise ValueError(f"Empty vector layer: {p}")
    return j['features']

def verify_raw(raw):
    names=['roads.geojson','roads_complete.osm','dem_30m_wgs84.tif','dem_30m_utm48n.tif','slope_deg_utm48n.tif','population_2025_100m.tif','population_cells.csv','hospitals.geojson','shelter_candidates.geojson','hazard_environment.geojson','aoi.geojson','metadata.md','source_manifest.json','validation.json']
    missing=[n for n in names if not (raw/n).is_file()]
    if missing:raise FileNotFoundError(f'Missing real data files: {missing}. Extract the authorized dataset package; no fake fallback.')
    v=json.loads((raw/'validation.json').read_text(encoding='utf-8'))
    if v.get('checks')!='PASS':raise ValueError('source dataset not validated')
    hashes={n:digest(raw/n) for n in names}
    checksum=raw/'PACKAGE_SHA256SUMS.txt'
    if not checksum.exists():
        raise FileNotFoundError('Copy SHA256SUMS.txt from delivered package as data/raw/PACKAGE_SHA256SUMS.txt.')
    source_hashes={}
    for line in checksum.read_text(encoding='utf-8').splitlines():
        h,n=line.split('  ',1)
        if n.startswith('prepared/'):source_hashes[n[len('prepared/'):]]=h
    for n,h in hashes.items():
        if source_hashes.get(n)!=h:raise ValueError(f'checksum mismatch or missing checksum: {n}')
    return hashes,v

def clip_segment(a,b,bounds):
    """Liang–Barsky in WGS84, deterministic artificial endpoints only."""
    x,y=a;dx=b[0]-x;dy=b[1]-y;l,bottom,r,t=bounds
    lo,hi=0.,1.
    for p,q in ((-dx,x-l),(dx,r-x),(-dy,y-bottom),(dy,t-y)):
        if not p:
            if q<0:return None
        else:
            z=q/p
            if p<0:lo=max(lo,z)
            else:hi=min(hi,z)
            if lo>hi:return None
    if hi-lo<1e-12:return None
    return lo,hi

def xml_source(raw):
    osm=ET.parse(raw/'roads_complete.osm').getroot()
    nodes={int(n.attrib['id']):((float(n.attrib['lon']),float(n.attrib['lat'])),{t.attrib['k']:t.attrib['v'] for t in n.findall('tag')}) for n in osm.findall('node')}
    refs={int(w.attrib['id']):[int(n.attrib['ref']) for n in w.findall('nd')] for w in osm.findall('way')}
    restricted=[r.attrib['id'] for r in osm.findall('relation') if any(t.attrib['k']=='type' and t.attrib['v']=='restriction' for t in r.findall('tag'))]
    if not all(n in nodes for xs in refs.values() for n in xs):raise ValueError('incomplete OSM way-node reference')
    return nodes,refs,restricted

def components(edges):
    adj=defaultdict(set);rev=defaultdict(set);weak=defaultdict(set)
    for e in edges:
        u,v=e['u'],e['v'];adj[u].add(v);adj.setdefault(v,set());rev[v].add(u);rev.setdefault(u,set());weak[u].add(v);weak[v].add(u)
    nodes=set(adj)
    def walk(g,start,seen):
        stack=[start];seen.add(start);count=0
        while stack:
            u=stack.pop();count+=1
            for v in g[u]:
                if v not in seen:seen.add(v);stack.append(v)
        return count
    seen=set();wcc=[]
    for n in sorted(nodes):
        if n not in seen:wcc.append(walk(weak,n,seen))
    # Iterative Kosaraju, preserve disconnected components.
    seen=set();order=[]
    for n in sorted(nodes):
        if n in seen:continue
        seen.add(n);stack=[(n,iter(adj[n]))]
        while stack:
            u,children=stack[-1]
            try:
                v=next(children)
                if v not in seen:seen.add(v);stack.append((v,iter(adj[v])))
            except StopIteration:order.append(u);stack.pop()
    seen.clear();scc=[]
    for n in reversed(order):
        if n not in seen:scc.append(walk(rev,n,seen))
    return {'nodes':len(nodes),'edges':len(edges),'segments':len({e['segment_id'] for e in edges}),'wcc_count':len(wcc),'largest_wcc':max(wcc,default=0),'largest_wcc_share':max(wcc,default=0)/max(1,len(nodes)),
            'scc_count':len(scc),'largest_scc':max(scc,default=0),'largest_scc_share':max(scc,default=0)/max(1,len(nodes))}

def project(g):return transform(g,TX.transform,interleaved=False)

def risk_layers(raw):
    features=read_features(raw/'hazard_environment.geojson')
    records=[];high=[];mid=[]
    for k,f in enumerate(features,1):
        p=f['properties'];geo=project(shape(f['geometry']))
        if not geo.is_valid:geo=geo.buffer(0)
        if geo.is_empty:continue
        cat=p['category'];tags=p.get('tags',{})
        fuel=cat.startswith('fuel') or cat.startswith('industrial')
        water=cat=='waterbody_reference' or (cat=='waterway_reference' and tags.get('waterway') in ('river','canal','riverbank'))
        if fuel or water:
            radii=CFG['risk_fuel_industry_m'] if fuel else CFG['risk_water_m']
            high.append(geo.buffer(radii[0]));mid.append(geo.buffer(radii[1]))
        records.append({'hazard_id':k,'osm_type':p['osm_type'],'osm_id':int(p['osm_id']),'name':p.get('name'),'category':cat,'source_tag':p.get('source_tag'),'geometry':geo})
    return records,prep(unary_union(high)),prep(unary_union(mid))

class SlopeRaster:
    def __init__(self,p):
        with rasterio.open(p) as d:
            if d.crs.to_epsg()!=EPSG:raise ValueError('slope raster projection mismatch')
            self.a=d.read(1,masked=True);self.inv=~d.transform
    def stats(self,line):
        L=line.length;n=max(1,math.ceil(L/CFG['slope_sample_m']))
        pts=[line.interpolate(i/n,normalized=True) for i in range(n+1)]
        vals=[]
        for p in pts:
            col,row=self.inv*(p.x,p.y);row=math.floor(row);col=math.floor(col)
            if 0<=row<self.a.shape[0] and 0<=col<self.a.shape[1]:
                v=self.a[row,col]
                if not np.ma.is_masked(v) and math.isfinite(float(v)):vals.append(float(v))
        return (sum(vals)/len(vals) if vals else None,max(vals) if vals else None,len(vals),n+1)

def build_roads(raw):
    features=read_features(raw/'roads.geojson');source_nodes,way_refs,restrictions=xml_source(raw)
    risks,high,mid=risk_layers(raw)
    slope=SlopeRaster(raw/'slope_deg_utm48n.tif')
    node_records=[];node_ids={};edges=[];qa_count=Counter();excluded=Counter();physical=0
    def get_node(key,coord,osm_id):
        if key in node_ids:return node_ids[key]
        x,y=TX.transform(*coord);i=len(node_records)
        node_records.append({'node_id':i,'osm_node_id':osm_id,'x':x,'y':y,'lon':coord[0],'lat':coord[1],'is_boundary':osm_id is None,'source_ref':key,'geometry':Point(x,y)})
        node_ids[key]=i;return i
    for f in sorted(features,key=lambda f:int(f['properties']['osm_id'])):
        p=f['properties'];way=int(p['osm_id']);ids=list(map(int,p['node_ids']));coords=f['geometry']['coordinates'];tags=p.get('tags',{})
        if ids!=way_refs.get(way) or len(ids)!=len(coords):raise ValueError(f'way refs mismatch {way}')
        for oid,c in zip(ids,coords):
            if any(abs(a-b)>1e-6 for a,b in zip(source_nodes[oid][0],c)):raise ValueError('OSM node coordinate mismatch')
        for idx,(oid1,oid2,a,b) in enumerate(zip(ids,ids[1:],coords,coords[1:])):
            interval=clip_segment(a,b,CFG['buffer'])
            if interval is None:qa_count['outside_or_degenerate']+=1;continue
            lo,hi=interval;cp=lambda t:(a[0]+(b[0]-a[0])*t,a[1]+(b[1]-a[1])*t)
            aa,bb=cp(lo),cp(hi)
            x1,y1=TX.transform(*aa);x2,y2=TX.transform(*bb);line=LineString([(x1,y1),(x2,y2)])
            if line.length<.01:qa_count['zero_length']+=1;continue
            clipped=lo>1e-10 or hi<1-1e-10
            if clipped:qa_count['boundary_segments']+=1
            physical+=1;sid=physical
            u=get_node(f'n:{oid1}' if lo<=1e-10 else f'cut:{way}:{idx}:lo',aa,oid1 if lo<=1e-10 else None)
            v=get_node(f'n:{oid2}' if hi>=1-1e-10 else f'cut:{way}:{idx}:hi',bb,oid2 if hi>=1-1e-10 else None)
            if u==v:qa_count['self_loop']+=1;continue
            mean,mx,valid,total=slope.stats(line)
            if valid<total:qa_count['slope_incomplete_segments']+=1
            if mean is None:qa_count['slope_missing_segments']+=1
            risk=2 if (mean is not None and mean>=CFG['terrain_slope_high']) or high.intersects(line) else 1 if (mean is not None and mean>=CFG['terrain_slope_low']) or mid.intersects(line) else 0
            for mi,mode in enumerate(('drive','walk')):
                ok,reason=access_mode(tags,mode)
                if not ok:excluded[f'{mode}:{reason}']+=1;continue
                if (lo<=1e-10 and not barrier_allows(source_nodes[oid1][1],mode)) or (hi>=1-1e-10 and not barrier_allows(source_nodes[oid2][1],mode)):
                    excluded[f'{mode}:barrier']+=1;continue
                ds=directions(tags,mode)
                if not ds:excluded[f'{mode}:direction_unparsed']+=1;continue
                speed=base_speed(tags,mode);eff=speed*slope_factor(mean)
                for d in ds:
                    e={'edge_id':sid*4+mi*2+(0 if d==1 else 1),'segment_id':sid,'osm_way_id':way,'source_u':oid1,'source_v':oid2,'source_index':idx,'u':u if d==1 else v,'v':v if d==1 else u,'network_mode':mode,'name':p.get('name'),'road_class':tags['highway'],'oneway_raw':tags.get('oneway'),'direction':d,'tags_json':json.dumps(tags,ensure_ascii=False),'length_m':line.length,'base_speed_kmh':speed,'terrain_slope_mean_deg':mean,'terrain_slope_max_deg':mx,'slope_valid_samples':valid,'slope_total_samples':total,'slope_missing':mean is None,'risk_proxy_level':risk,'eff_speed_base_kmh':eff,'weight_dist_m':line.length,'weight_time_base_s':line.length/(eff/3.6),'default_blocked':False,'geometry':line if d==1 else LineString(list(line.coords)[::-1])}
                    edges.append(e)
    modes={m:components([e for e in edges if e['network_mode']==m]) for m in ('drive','walk')}
    if any(not x['edges'] for x in modes.values()):raise ValueError('empty mode graph')
    topology_audit={}
    boundary={n['node_id'] for n in node_records if n['is_boundary']}
    for mode,q in modes.items():
        _,_,t=topology_views(((e['edge_id'],e['segment_id'],e['u'],e['v'],e['length_m'],e['weight_time_base_s']) for e in edges if e['network_mode']==mode),boundary_nodes=boundary)
        assert (t['directed_nodes'],t['directed_edges'],t['undirected_physical_segments'],t['weak_components'],t['strong_components'])==(q['nodes'],q['edges'],q['segments'],q['wcc_count'],q['scc_count'])
        topology_audit[mode]=t
    crossing_audit=audit_intersections(edges)
    qa={'source_way_count':len(features),'source_osm_node_count':len(source_nodes),'source_ref_pairs':sum(len(x)-1 for x in way_refs.values()),'physical_segments_clipped':physical,'mode_stats':modes,'topology_audit_by_mode':topology_audit,'geometry_intersection_audit':crossing_audit,
        'geometry_diagnostics':dict(qa_count),'segment_exclusion_reasons':dict(excluded),'source_turn_restriction_count':len(restrictions),'turn_restrictions_enforced':False,
        'routing_limitations':'P0 conservative edge-based access/oneway/barrier checks; source turn/conditional rules not fully modeled; teaching only.'}
    return node_records,edges,risks,qa

def snap_build(nodes,edges):
    lookup={n['node_id']:n for n in nodes};indexes={}
    for mode in ('drive','walk'):
        ids=sorted({e[k] for e in edges if e['network_mode']==mode for k in ('u','v')})
        xy=np.array([(lookup[i]['x'],lookup[i]['y']) for i in ids])
        indexes[mode]=(ids,cKDTree(xy))
    def snap(x,y,mode):
        ids,tree=indexes[mode];d,j=tree.query([x,y]);dist=float(d)
        if dist>CFG['snap_max_m']:return None,dist,'too_far'
        return ids[int(j)],dist,'ok'
    return snap

def points(raw,snap):
    demand=[]
    with (raw/'population_cells.csv').open(encoding='utf-8-sig') as f:
        for row in csv.DictReader(f):
            x,y=TX.transform(float(row['lon']),float(row['lat']));p=float(row['population_estimate'])
            if not math.isfinite(p) or p<0:raise ValueError('bad population value')
            node,d,st=snap(x,y,'walk')
            demand.append({'demand_id':row['cell_id'],'population':p,'nearest_walk_node_id':node,'walk_snap_dist_m':d,'walk_access_time_s':d/(CFG['walk_access_kmh']/3.6) if node is not None else None,'snap_status':st,'geometry':Point(x,y)})
    total=math.fsum(r['population'] for r in demand)
    if len(demand)!=11096 or not math.isclose(total,464947.5310048092,abs_tol=1e-4):raise ValueError('pinned source population mismatch')
    fac=[];previous=[]
    for name in ('hospitals','shelter_candidates'):
        fs=sorted(read_features(raw/(name+'.geojson')),key=lambda f:(str(f['properties']['osm_type']),int(f['properties']['osm_id'])))
        for f in fs:
            p=f['properties'];pt=project(shape(f['geometry']))
            n_w,d_w,wstat=snap(pt.x,pt.y,'walk');n_d,d_d,dstat=snap(pt.x,pt.y,'drive')
            init=bool(p.get('selection_eligible_default',False)) if name=='shelter_candidates' else False
            nm=(p.get('name') or '').strip()
            # Cap obvious same-name, same-category nearby duplicates; retain both source entities.
            duplicate_of=None
            if init and nm:
                for q in previous:
                    if q['name']==nm and q['category']==p['category'] and pt.distance(q['geometry'])<100 and q['selection_eligible']:
                        duplicate_of=q['fac_id'];break
            elig=init and wstat=='ok' and duplicate_of is None
            row={'fac_id':len(fac)+1,'osm_type':p['osm_type'],'osm_id':int(p['osm_id']),'name':p.get('name'),'fac_type':'hospital' if name=='hospitals' else ('shelter_candidate' if init else 'shelter_reference'),'category':p['category'],'selection_eligible_default':init,'selection_eligible':elig,'duplicate_of':duplicate_of,'verified_official':False,'capacity':None,'walk_node_id':n_w,'drive_node_id':n_d,'walk_snap_dist_m':d_w,'drive_snap_dist_m':d_d,'walk_access_time_s':d_w/(CFG['walk_access_kmh']/3.6) if n_w is not None else None,'walk_snap_status':wstat,'drive_snap_status':dstat,'geometry':pt}
            fac.append(row)
            if name=='shelter_candidates':previous.append(row)
    if len(fac)!=47 or sum(r['selection_eligible_default'] for r in fac)!=37:raise ValueError('source POI/candidate validation mismatch')
    qa={'population_total':total,'population_valid_cells':len(demand),'population_positive_cells':sum(d['population']>0 for d in demand),'population_nodata_cells':4456,'population_unsnappable':math.fsum(d['population'] for d in demand if d['nearest_walk_node_id'] is None),'population_unsnappable_cells':sum(d['nearest_walk_node_id'] is None for d in demand),'facility_count':len(fac),'hospital_count':sum(f['fac_type']=='hospital' for f in fac),'source_candidates_eligible_default':sum(f['selection_eligible_default'] for f in fac),'actual_eligible_candidates':sum(f['selection_eligible'] for f in fac),'duplicate_source_candidates':sum(f['duplicate_of'] is not None for f in fac)}
    return demand,fac,qa

def frame(records,nullable=()):
    g=gpd.GeoDataFrame(records,geometry='geometry',crs=f'EPSG:{EPSG}')
    for c in nullable:
        if c in g:g[c]=pd.array(g[c],dtype='Int64')
    return g

def build(raw,output):
    hashes,source_qa=verify_raw(raw)
    for file,epsg in [('dem_30m_wgs84.tif',4326),('dem_30m_utm48n.tif',EPSG),('population_2025_100m.tif',4326)]:
        with rasterio.open(raw/file) as ds:
            if ds.crs.to_epsg()!=epsg:raise ValueError(f'wrong CRS {file}')
    nodes,edges,risks,qa=build_roads(raw)
    demand,fac,pqa=points(raw,snap_build(nodes,edges));qa.update(pqa)
    qa.update({'dataset_version':CFG['dataset_version'],'processing_crs':EPSG,'source_hashes':hashes})
    output.parent.mkdir(parents=True,exist_ok=True);tmp=output.with_name(output.stem+'.tmp.gpkg')
    if tmp.exists():tmp.unlink()
    layers=[('nodes',frame(nodes,['osm_node_id'])),('edges',frame(edges)),('demand_points',frame(demand,['nearest_walk_node_id'])),('facilities',frame(fac,['walk_node_id','drive_node_id','duplicate_of','capacity'])),('hazard_environment',frame(risks)),('aoi',frame([{'name':f['properties']['name'],'geometry':project(shape(f['geometry']))} for f in read_features(raw/'aoi.geojson')]))]
    for name,g in layers:g.to_file(tmp,layer=name,driver='GPKG',engine='pyogrio',index=False,mode='w')
    with closing(sqlite3.connect(tmp)) as con, con:
        con.execute('CREATE TABLE graph_meta(key TEXT PRIMARY KEY,value TEXT NOT NULL)')
        con.executemany('INSERT INTO graph_meta VALUES (?,?)',[(k,json.dumps(v,ensure_ascii=False)) for k,v in [('config',CFG),('qa',qa),('source_validation',source_qa)]])
        con.commit()
    check_layers={x[0]:len(gpd.read_file(tmp,layer=x[0])) for x in layers}
    assert check_layers['edges']==len(edges) and check_layers['demand_points']==len(demand)
    qa['layer_counts']=check_layers
    with closing(sqlite3.connect(tmp)) as con, con:con.execute('UPDATE graph_meta SET value=? WHERE key=?',(json.dumps(qa,ensure_ascii=False),'qa'));con.commit()
    tmp.replace(output)
    (output.parent/'graph_qa.json').write_text(json.dumps(qa,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({k:v for k,v in qa.items() if k!='source_hashes'},ensure_ascii=False,indent=2))
    return qa

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--raw',type=Path,default=ROOT/'data/raw');p.add_argument('--output',type=Path,default=ROOT/'data/processed/emergency_data.gpkg')
    a=p.parse_args();build(a.raw,a.output)
    from pipeline.terrain_overlay import create
    create(a.raw,a.output.parent/'terrain')
