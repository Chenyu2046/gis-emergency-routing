"""USGS GFDB public-source snapshot and private historical geometry processing.

Public USGS dashboard exposes GFDB_Version_5 layers 1 (points) and 2
(polygons). The underlying item cites release v4 (2022); the service label is
not an asserted dataset version. Original independently published inventories
can overlap. Do not count them as unique events or call them current hazards.
"""
from __future__ import annotations
from contextlib import closing
import argparse,collections,csv,datetime,hashlib,json,math,shutil,sqlite3,time,urllib.parse,urllib.request
from pathlib import Path
import geopandas as gpd
import numpy as np
import shapely
from shapely.geometry import Point,box,mapping,shape
from shapely.ops import transform
from shapely.strtree import STRtree
from pyproj import Transformer
from scipy.sparse.csgraph import dijkstra as sp_dijkstra
from backend.app.dataset import Dataset
from backend.app.core.graph import Scenario
from backend.app.core.dijkstra import dijkstra
from backend.app.core.astar import astar
from backend.app.core.mclp import coverage_map,greedy,summarize
from experiments.independent_shortest_path_oracle import raw,sparse
from experiments.independent_coverage_oracle import read_tables,independent_times,independent_greedy

URL='https://services.arcgis.com/v01gqwM5QqNysAAi/arcgis/rest/services/GFDB_Version_5/FeatureServer'
ITEM='https://www.arcgis.com/sharing/rest/content/items/4dc590342b4d4bf192b7e1523e2072ae?f=json'
DASHBOARD='https://usgs.maps.arcgis.com/apps/dashboards/0f580d6af7144961b648c7ec33c61664'
CITATIONS={
 'Xu and others (2014a)':{'label':'Xu et al. (2014)','data_doi':'10.5066/F7RJ4H0P','article_doi':'10.1007/s10346-013-0404-6','source':'https://www.sciencebase.gov/catalog/item/586d7498e4b0f5ce109fc93b'},
 'Li and others (2014)':{'label':'Li et al. (2014)','data_doi':'10.5066/F7MS3R8Z','article_doi':'10.1002/2013GC005067','source':'https://www.sciencebase.gov/catalog/item/58d37d45e4b0236b68f98e8f'},
 'Gorum and others (2011)':{'label':'Gorum et al. (2011)','data_doi':'10.5066/F7W957Q0','article_doi':'10.1016/j.geomorph.2010.12.030','source':'https://www.sciencebase.gov/catalog/item/586d7483e4b0f5ce109fc938'},
 'Cao et al. (2010)':{'label':'Cao et al. (2010), liquefaction','source':'https://www.sciencebase.gov/catalog/item/5dc1afaae4b069579750e228'}
}
PRIMARY='Xu and others (2014a)';SECONDARY='Li and others (2014)';POINTS='Gorum and others (2011)';LIQUEFACTION='Cao et al. (2010)'
ATTRIBUTION='USGS GFDB / Xu et al. (2014), Li et al. (2014), Gorum et al. (2011)'
WARNING='2008历史地灾编目，非当前险情、官方实时隐患或实际封路。不同库存可能重复。默认不影响路权；只有显式选择教学模拟才施加阻断。'
EXPECTED_EVENT_DATE='2008-05-12'
FIELDS='OBJECTID,inventory_name,area,event_name,event_date,epicentral_country,type,source_link,event_link'
def sha(p):
 with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def dump(path,value):path.write_text(json.dumps(value,ensure_ascii=False,indent=2,allow_nan=False)+'\n',encoding='utf8')
def fetch(url,params):
 full=url+'?'+urllib.parse.urlencode(params)
 with urllib.request.urlopen(urllib.request.Request(full,headers={'User-Agent':'GIS-course-Dujiangyan/1.0'}),timeout=90) as r:
  b=r.read(50_000_001);assert len(b)<=50_000_000 and r.status==200
  h=dict(r.headers);j=json.loads(b);assert not j.get('error'),j.get('error')
 return j,b,full,h

def acquire(out,bounds):
 if out.exists():raise FileExistsError('choose a new source directory')
 out.mkdir(parents=True);metadata=[]
 for l in (1,2):
  common={'where':'1=1','geometry':','.join(map(str,bounds)),'geometryType':'esriGeometryEnvelope','inSR':4326,'spatialRel':'esriSpatialRelIntersects'}
  n,_,cu,_=fetch(f'{URL}/{l}/query',{**common,'f':'json','returnCountOnly':'true'})
  ids,ib,iu,_=fetch(f'{URL}/{l}/query',{**common,'f':'json','returnIdsOnly':'true'})
  j,b,url,h=fetch(f'{URL}/{l}/query',{**common,'f':'geojson','outSR':4326,'outFields':FIELDS,'returnGeometry':'true','orderByFields':'OBJECTID ASC','resultRecordCount':2000})
  fs=j['features'];assert n['count']==len(fs)==len(ids['objectIds']) and {z['properties']['OBJECTID'] for z in fs}==set(ids['objectIds'])
  name='points' if l==1 else 'polygons';(out/f'{name}.geojson').write_bytes(b);(out/f'{name}_ids.json').write_bytes(ib)
  g=collections.Counter((z['properties']['inventory_name'],z['properties']['event_name'],str(z['properties']['event_date']),z['properties']['type'],z['properties']['source_link']) for z in fs)
  metadata.append({'name':name,'layer_id':l,'count':len(fs),'fetch_url':url,'count_url':cu,'id_url':iu,'query_out_sr':4326,'layer_native_sr':3857,'sha256':hashlib.sha256(b).hexdigest(),'bytes':len(b),'ids_sha256':hashlib.sha256(ib).hexdigest(),'response_etag':h.get('ETag'),'response_last_modified':h.get('Last-Modified'),'retrieved_utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),'inventory_counts':[{'inventory_name':k[0],'event_name':k[1],'event_date':k[2],'type':k[3],'original_source_link':k[4],'count':v} for k,v in g.items()]})
 dump(out/'source_metadata.json',metadata)

def polygonal(g):
 if g.geom_type in ('Polygon','MultiPolygon'):return g
 if hasattr(g,'geoms'):
  polys=[y for x in g.geoms for y in shapely.get_parts(polygonal(x)) if not y.is_empty]
  return shapely.union_all(polys) if polys else shapely.Polygon()
 return shapely.Polygon()
def nearest(lines,shapes):
 t=STRtree(shapes);return np.asarray(shapely.distance(lines,shapes[t.nearest(lines)]),float)
def counts(ds):
 return {'intersecting_segments':int((ds<=1e-8).sum()),'within_30m':int((ds<=30).sum()),'within_120m':int((ds<=120).sum())}
def compare(a,b):
 return {'both':int((a&b).sum()),'xu_only':int((a&~b).sum()),'li_only':int((~a&b).sum()),'neither':int((~a&~b).sum())}
def checked_nonnegative(v):
 assert np.isfinite(v).all() and (v>=0).all()
 return v

def main():
 p=argparse.ArgumentParser();p.add_argument('--source-dir',required=True,type=Path);p.add_argument('--fetch',action='store_true');p.add_argument('--database',type=Path,default=Path('data/processed/emergency_data.gpkg'));p.add_argument('--out-dir',type=Path,default=Path('data/private_input/ground_failure_inventory'));p.add_argument('--summary',type=Path,default=Path('experiments/published/ground_failure_inventory_audit.json'));a=p.parse_args()
 start=time.perf_counter();before=sha(a.database);ds=Dataset(a.database)
 aoi=box(*ds.cfg['bbox']);buffer=box(*ds.cfg['buffer']);tx=Transformer.from_crs(4326,32648,always_xy=True).transform;inv=Transformer.from_crs(32648,4326,always_xy=True).transform
 if a.fetch:acquire(a.source_dir,ds.cfg['buffer'])
 source=json.loads((a.source_dir/'source_metadata.json').read_text(encoding='utf-8'));assert {x['layer_id'] for x in source}=={1,2}
 records=collections.defaultdict(list);geo=[];repair=0;invalid_after=0;core_counts=collections.Counter()
 for m in source:
  name=m['name'];f=a.source_dir/f'{name}.geojson';idf=a.source_dir/f'{name}_ids.json';assert sha(f)==m['sha256'] and sha(idf)==m['ids_sha256'] and m['query_out_sr']==4326 and m['layer_native_sr']==3857
  data=json.loads(f.read_text(encoding='utf-8'));ids=json.loads(idf.read_text(encoding='utf-8'))['objectIds'];assert data['type']=='FeatureCollection' and len(data['features'])==m['count']==len(ids)
  assert {r['properties']['OBJECTID'] for r in data['features']}==set(ids)
  for row in data['features']:
   props=row['properties'];g=shape(row['geometry']);n=props['inventory_name'];assert n in CITATIONS and props['source_link']==CITATIONS[n]['source']
   date=datetime.datetime.fromtimestamp(int(props['event_date'])/1000,tz=datetime.timezone.utc).date().isoformat();assert date==EXPECTED_EVENT_DATE
   assert not g.is_empty and g.intersects(buffer)
   if g.geom_type in ('Polygon','MultiPolygon'):
    assert n in (PRIMARY,SECONDARY) and props['type']=='Landslide'
    if not g.is_valid:g=polygonal(shapely.make_valid(g));repair+=1
    clipped=polygonal(g.intersection(buffer));assert not clipped.is_empty and clipped.area>0
    if not clipped.is_valid:clipped=polygonal(shapely.make_valid(clipped));invalid_after+=1
    core_counts[n]+=int(polygonal(clipped.intersection(aoi)).area>0)
   else:
    assert g.geom_type=='Point' and n in (POINTS,LIQUEFACTION);clipped=g
    assert props['type']==('Landslide' if n==POINTS else 'Liquefaction')
    core_counts[n]+=int(aoi.covers(g))
   proj=transform(tx,clipped);assert proj.is_valid and not proj.is_empty
   role='primary_xu' if n==PRIMARY else 'secondary_li' if n==SECONDARY else 'gorum_point' if n==POINTS else 'liquefaction_point'
   safe={'source_object_id':int(props['OBJECTID']),'inventory_name':n,'event_date':date,'source_type':props['type'],'source_link':props['source_link'],'source_inventory_area_m2':props.get('area'),'clipped_area_m2':float(proj.area) if proj.area>0 else None,'role':role,'historical_reference_only':True,'risk_rule_use':False}
   records[n].append({**safe,'geometry':proj})
   if n!=LIQUEFACTION:geo.append({'type':'Feature','geometry':mapping(clipped),'properties':{k:safe[k] for k in ('source_object_id','inventory_name','event_date','source_type','role','historical_reference_only','risk_rule_use')}})
 assert sum(len(v) for v in records.values())==sum(m['count'] for m in source)
 groups={q:gpd.GeoDataFrame(r,crs=32648) for q,r in records.items()};xu=np.asarray(groups[PRIMARY].geometry.to_numpy(),dtype=object);li=np.asarray(groups[SECONDARY].geometry.to_numpy(),dtype=object);gorum=np.asarray(groups[POINTS].geometry.to_numpy(),dtype=object)
 core=transform(tx,aoi);ux=shapely.union_all(xu);ul=shapely.union_all(li)
 ix=ux.intersection(ul);un=ux.union(ul)
 area={'xu_buffer_union_m2':ux.area,'li_buffer_union_m2':ul.area,'overlap_buffer_m2':ix.area,'union_buffer_m2':un.area,'overlap_fraction_of_union':ix.area/un.area,'xu_analysis_core_union_m2':ux.intersection(core).area,'li_analysis_core_union_m2':ul.intersection(core).area,'overlap_analysis_core_m2':ix.intersection(core).area}
 roads=gpd.read_file(a.database,layer='edges').drop_duplicates('segment_id').sort_values('segment_id');assert roads.crs.to_epsg()==32648 and len(roads)==21423
 lines=np.asarray(roads.geometry.to_numpy(),object)
 dx=checked_nonnegative(nearest(lines,xu));dl=checked_nonnegative(nearest(lines,li));dg=checked_nonnegative(nearest(lines,gorum))
 actual_intersects=np.asarray(shapely.intersects(lines,ux),bool);actual_li=np.asarray(shapely.intersects(lines,ul),bool)
 assert np.array_equal(actual_intersects,dx<=1e-8) and np.array_equal(actual_li,dl<=1e-8)
 risk=roads.risk_proxy_level.to_numpy();risk_cross={str(k):{'xu_intersecting':int((actual_intersects&(risk==k)).sum()),'xu_within_30m':int(((dx<=30)&(risk==k)).sum()),'li_intersecting':int((actual_li&(risk==k)).sum())} for k in sorted(set(risk))}
 srcpoints={'gorum_point_in_xu_area':int(shapely.intersects(gorum,ux).sum()),'gorum_point_in_li_area':int(shapely.intersects(gorum,ul).sum()),'gorum_point_within_30m_xu':int((shapely.distance(gorum,ux)<=30).sum()),'gorum_point_within_30m_li':int((shapely.distance(gorum,ul)<=30).sum())}
 sids=roads.segment_id.to_numpy();scenes={'F1_xu_polygon_intersection':set(map(int,sids[actual_intersects])),'F2_xu_polygon_within_30m':set(map(int,sids[dx<=30])),'F3_li_polygon_intersection':set(map(int,sids[actual_li]))}
 assert scenes['F1_xu_polygon_intersection']<=scenes['F2_xu_polygon_within_30m']
 assert scenes['F1_xu_polygon_intersection'] and len(scenes['F1_xu_polygon_intersection'])<=2000
 # Existing route reference sample, not constructed to maximize a result.
 raw_nodes,raw_rows,_=raw(a.database);history=list(csv.DictReader(Path('experiments/outputs/benchmark.csv').open(encoding='utf-8',newline='')))
 comparisons=[];private=[];demo=None
 for mode in ('drive','walk'):
  graph=ds.graphs[mode];pairs=sorted({(int(r['u']),int(r['v'])) for r in history if r['mode']==mode and r['impedance']=='time' and r['scenario']=='A_baseline'});assert len(pairs)==100
  def check_scene(segments):
   block={r[0] for r in raw_rows[mode] if r[1] in segments};sc=Scenario(frozenset(block));m,ix,xy,vm,act=sparse(raw_rows[mode],raw_nodes,'time',block,{})
   sources=sorted({u for u,v in pairs});si={n:i for i,n in enumerate(sources)};dist=sp_dijkstra(m,directed=True,indices=[ix[n] for n in sources],return_predecessors=False);ans={}
   for u,v in pairs:
    expected=float(dist[si[u],ix[v]]);x=dijkstra(graph,u,v,'time',sc);y=astar(graph,u,v,'time',sc)
    assert x.reachable==y.reachable==math.isfinite(expected)
    if x.reachable:
     assert math.isclose(x.cost,expected,abs_tol=1e-6) and math.isclose(y.cost,expected,abs_tol=1e-6)
     assert not (set(x.edge_ids)&block or set(y.edge_ids)&block)
    ans[(u,v)]=(x,y,expected)
   return ans,len(block)
  base,_=check_scene(set())
  for name,segments in scenes.items():
   result,nblocked=check_scene(segments)
   reachable0=reachable1=lost=changed=unchanged=0;inc=[]
   for od,(x,y,c) in result.items():
    b,bast,bv=base[od];reachable0+=b.reachable;reachable1+=x.reachable
    assert b.reachable or not x.reachable
    if b.reachable and not x.reachable:lost+=1
    if x.reachable:
     assert x.cost>=b.cost-1e-7
     if x.cost>b.cost+1e-7:
      changed+=1;inc.append(x.cost-b.cost)
      if demo is None and name=='F1_xu_polygon_intersection' and mode=='drive':
       u,v=od;coords=[inv(*graph.nodes[q]) for q in (u,v)]
       if all(aoi.covers(Point(q)) for q in coords):demo={'mode':mode,'selection_policy':'first sorted original 100 drive/time pairs with positive finite F1 increase and both endpoints within core AOI','origin':{'lon':coords[0][0],'lat':coords[0][1]},'destination':{'lon':coords[1][0],'lat':coords[1][1]},'source_node':u,'target_node':v,'baseline_time_s':b.cost,'blocked_time_s':x.cost,'baseline_edge_count':len(b.edge_ids),'blocked_edge_count':len(x.edge_ids),'baseline_edge_ids':list(b.edge_ids),'detour_edge_ids':list(x.edge_ids),'baseline_coords':list(b.coords),'detour_coords':list(x.coords)}
     else:unchanged+=1
    private.append({'mode':mode,'scenario':name,'u':od[0],'v':od[1],'before_time_s':b.cost,'after_time_s':x.cost,'before_reachable':b.reachable,'after_reachable':x.reachable})
   assert reachable1==changed+unchanged and reachable0==reachable1+lost
   comparisons.append({'mode':mode,'scenario':name,'original_real_baseline_od_count':len(pairs),'actual_blocked_directed_edges':nblocked,'baseline_reachable':reachable0,'scenario_reachable':reachable1,'became_unreachable':lost,'reachable_cost_increased':changed,'reachable_unchanged':unchanged,'positive_time_increase_median_s':float(np.median(inc)) if inc else None,'positive_time_increase_max_s':max(inc) if inc else None,'all_scipy_dijkstra_astar_costs_equal_and_no_decrease':True})
 # Fixed denominator, original k=3 and three F scenarios independently compared.
 e,d,f=read_tables(a.database);weights=np.array([x[1] for x in d]);fids=[x[0] for x in f];den=math.fsum(weights)
 travel,_=independent_times(e,d,f,[],[],{});mask=travel<=600+1e-9;o,ga,cu=independent_greedy(mask,weights,fids);base_fids=[fids[k] for k in o[:3]];base_expected=100*cu[2]/den;assert math.isclose(base_expected,7.269676972088221,abs_tol=1e-9)
 sit=[]
 for name,segments in scenes.items():
  t,_=independent_times(e,d,f,segments,[],{});mask=t<=600+1e-9;o,ga,cu=independent_greedy(mask,weights,fids)
  sc=Scenario(frozenset(r[0] for r in e if r[1] in segments));co,ti=coverage_map(ds.graphs['walk'],ds.demands,ds.candidates,600,sc);prod=greedy(ds.demands,co,ti,3);fixed=summarize(ds.demands,co,ti,base_fids)
  expected=100*cu[2]/den;fixed_expected=100*math.fsum(weights[mask[[fids.index(q) for q in base_fids]].any(axis=0)])/den
  assert prod['selected']==[fids[k] for k in o[:3]] and math.isclose(prod['coverage_rate_pct'],expected,abs_tol=1e-9) and math.isclose(fixed['coverage_rate_pct'],fixed_expected,abs_tol=1e-9)
  assert expected<=base_expected+1e-9 and fixed_expected<=expected+1e-9
  sit.append({'scenario':name,'k':3,'threshold_s':600,'baseline_pct':base_expected,'fixed_pct':fixed_expected,'reselected_pct':expected,'baseline_population_denominator':den})
 if a.out_dir.exists():raise FileExistsError('fresh output directory required')
 a.out_dir.mkdir(parents=True);source_dir=a.out_dir/'source';source_dir.mkdir()
 for n in ('source_metadata.json','points.geojson','points_ids.json','polygons.geojson','polygons_ids.json'):shutil.copyfile(a.source_dir/n,source_dir/n)
 display=a.out_dir/'display_features.geojson';dump(display,{'type':'FeatureCollection','features':geo})
 scenario=a.out_dir/'scenario_segments.json';dump(scenario,{'scenario_definition':'Explicit teaching closure on current static OSM lines selected by 2008 inventory intersection/30m proximity; not actual closures or hazard forecast.','scenarios':{k:sorted(v) for k,v in scenes.items()},'baseline_selected_shelter_ids':base_fids,'demo_drive':demo,'route_comparison_private':private})
 gpkg=a.out_dir/'ground_failure_reference.gpkg'
 for key,layer in [(PRIMARY,'xu2008_polygons'),(SECONDARY,'li2008_polygons'),(POINTS,'gorum2008_points'),(LIQUEFACTION,'cao2008_liquefaction_points')]:
  groups[key].to_file(gpkg,layer=layer,driver='GPKG',index=False)
 r=roads[['segment_id','road_class','length_m','risk_proxy_level','geometry']].copy();r['distance_xu_polygon_m']=dx;r['distance_li_polygon_m']=dl;r['distance_gorum_point_m']=dg;r['xu_intersects']=actual_intersects;r['li_intersects']=actual_li;r['reference_only']=True
 r.to_file(gpkg,layer='road_historical_reference',driver='GPKG',index=False)
 with closing(sqlite3.connect(gpkg.resolve().as_uri()+'?mode=ro',uri=True)) as c, c:
  assert c.execute('pragma quick_check').fetchone()[0]=='ok';assert set(x[0] for x in c.execute('select srs_id from gpkg_geometry_columns'))=={32648}
 rr=gpd.read_file(gpkg,layer='road_historical_reference');assert rr.segment_id.equals(r.segment_id.reset_index(drop=True)) and np.array_equal(rr.distance_xu_polygon_m.to_numpy(),dx) and np.array_equal(rr.distance_li_polygon_m.to_numpy(),dl)
 assert sha(a.database)==before
 meta={'available':True,'dataset':'USGS publicly aggregated 2008 Wenchuan ground-failure inventories','service_name':'GFDB_Version_5','release_citation':'Schmitt et al., 2017 (ver 4.0, October 2022), DOI 10.5066/F7H70DB4; service name observed GFDB_Version_5, no attribution of original data to USGS authors.','source_service':URL,'source_item':ITEM,'official_dashboard':DASHBOARD,'source_attribution':ATTRIBUTION,'citations':CITATIONS,'source_native_crs':'EPSG:3857','query_geojson_crs':'EPSG:4326','analysis_crs':'EPSG:32648','display_crs':'EPSG:4326','event_date':EXPECTED_EVENT_DATE,'routing_buffer_wgs84':ds.cfg['buffer'],'inventory_counts':{k:len(v) for k,v in records.items()},'core_inventory_counts':dict(core_counts),'display_count':len(geo),'display_sha256':sha(display),'scenario_sha256':sha(scenario),'reference_gpkg_sha256':sha(gpkg),'primary_intersection_segment_count':len(scenes['F1_xu_polygon_intersection']),'risk_rule_use':False,'warning':WARNING}
 dump(a.out_dir/'display_metadata.json',meta)
 summary={'status':'PASS','base_database_sha256':before,'source_files':[{'name':m['name'],'count':m['count'],'bytes':m['bytes'],'sha256':m['sha256'],'ids_sha256':m['ids_sha256']} for m in source],'source_service':URL,'source_attribution':ATTRIBUTION,'source_native_crs':'EPSG:3857','query_geojson_crs':'EPSG:4326','analysis_crs':'EPSG:32648','event_date':EXPECTED_EVENT_DATE,'source_inventory_counts':meta['inventory_counts'],'analysis_core_inventory_counts':meta['core_inventory_counts'],'invalid_source_geometry_repairs':repair,'invalid_after_clip_repairs':invalid_after,'all_inventory_areas':area,'cross_inventory_point_polygon_proximity':srcpoints,'physical_segments_analyzed':len(roads),'road_distances':{'xu':counts(dx),'li':counts(dl),'gorum_point':counts(dg)},'xu_li_segment_cross_comparison':{'intersection':compare(actual_intersects,actual_li),'30m':compare(dx<=30,dl<=30),'120m':compare(dx<=120,dl<=120)},'existing_risk_proxy_cross_check':risk_cross,'scenario_segment_counts':{name:len(v) for name,v in scenes.items()},'route_scenario_comparisons':comparisons,'siting_scenario_comparisons':sit,'demo_drive_available':demo is not None,'demo_drive_aggregate':{k:demo[k] for k in ('baseline_time_s','blocked_time_s','baseline_edge_count','blocked_edge_count')} if demo else None,'actual_private_projected_gpkg_readback_pass':True,'claim_boundary':'Historic published inventory geometries, not unique disaster counts, current hazard, modern roadway damage, verified passability or official local operational records. Xu/Li are distinct source inventories of the same earthquake; overlaps/disagreements are mapping differences. F1/F2/F3 explicitly simulate closure of present-day OSM segments based on historical geometrical proximity. Baseline graph/weights unchanged, optional display only. No live closure implication.','elapsed_s':time.perf_counter()-start}
 dump(a.summary,summary);print(json.dumps(summary,ensure_ascii=False,indent=2),flush=True)
if __name__=='__main__':main()
