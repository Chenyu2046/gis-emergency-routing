#!/usr/bin/env python3
"""Dujiangyan GIS course dataset collector.
Dependencies: Python 3.10+, pip install osmium shapely; GDAL command-line tools.
Downloads are pinned, original source files retained in sources/. No fabricated rows.
"""
import argparse,csv,hashlib,json,math,os,pathlib,subprocess,sys,urllib.request
from collections import Counter
from datetime import datetime,timezone
from shapely.geometry import Point,LineString,Polygon,box,shape,mapping
from shapely import make_valid
import osmium

BBOX=(103.58,30.96,103.70,31.05)
BUFFER=(103.565,30.950,103.715,31.060)
CORE=box(*BBOX)
ROUTE=box(*BUFFER)
OSM='sichuan-261201.osm.pbf'
POP='chn_pop_2025_CN_100m_R2025A_v1.tif'
OSM_BASE='https://download.geofabrik.de/asia/china/sichuan/'
POP_URL='https://worldpop-public-data.soton.ac.uk/GIS/Population/Global_2015_2030/R2025A/2025/CHN/v1/100m/constrained/'+POP
DEMS=[f'Copernicus_DSM_COG_10_N{lat}_00_E103_00_DEM' for lat in (30,31)]
SOURCES={
 OSM:(OSM_BASE+OSM,109528348,'2026-12-01'),
 OSM+'.md5':(OSM_BASE+OSM+'.md5',57,'2026-12-01'),
 POP:(POP_URL,922251437,'2025 population estimate; R2025A v1'),
 **{n+'.tif':(f'https://copernicus-dem-30m.s3.amazonaws.com/{n}/{n}.tif',size,'Copernicus DEM 2021 release') for n,size in zip(DEMS,(42734774,42291621))}
}

def utcnow():
 return datetime.now(timezone.utc).isoformat()
def digest(path,algorithm):
 h=hashlib.new(algorithm)
 with path.open('rb') as f:
  for b in iter(lambda:f.read(2**20),b''): h.update(b)
 return h.hexdigest()
def download(path,url,expected):
 if path.exists() and path.stat().st_size==expected:
  print('Verified expected size, existing:',path.name,flush=True);return
 if path.exists(): raise RuntimeError(f'Wrong size of {path}; move corrupted source before rerun')
 tmp=path.with_name(path.name+'.download.part')
 req=urllib.request.Request(url,headers={'User-Agent':'GIS-course-Dujiangyan/1.0'})
 with urllib.request.urlopen(req,timeout=120) as r,tmp.open('wb') as f:
  while True:
   b=r.read(2**20)
   if not b: break
   f.write(b)
 if tmp.stat().st_size!=expected: raise RuntimeError(f'{path.name} size mismatch: {tmp.stat().st_size} != {expected}')
 tmp.replace(path)

def js(path,x):
 path.write_text(json.dumps(x,ensure_ascii=False,indent=2),encoding='utf-8')
def csvout(path,rows,keys):
 with path.open('w',newline='',encoding='utf-8-sig') as f:
  w=csv.DictWriter(f,fieldnames=keys,extrasaction='ignore');w.writeheader();w.writerows(rows)
def geo(path,features):
 js(path,{'type':'FeatureCollection','features':features})
def feat(geom,p):
 return {'type':'Feature','geometry':mapping(geom),'properties':p}
def props(tags,typ,oid,category,tag,geomsource=None):
 p={'osm_type':typ,'osm_id':oid,'name':tags.get('name'),'name_zh':tags.get('name:zh'),'name_en':tags.get('name:en'),
    'category':category,'source_tag':tag,'source':'OpenStreetMap contributors / Geofabrik','tags':dict(tags)}
 if geomsource: p['geometry_source']=geomsource
 return p

def classifications(t):
 a=t.get('amenity'); hc=t.get('healthcare'); l=t.get('leisure'); e=t.get('emergency')
 h=None;c=None;z=None
 if a=='hospital' or hc=='hospital': h=('hospital','amenity/healthcare=hospital')
 if e=='assembly_point': c=('osm_assembly_point','emergency=assembly_point')
 elif e=='shelter': c=('osm_emergency_shelter','emergency=shelter')
 elif a=='shelter': c=('generic_shelter_candidate','amenity=shelter')
 elif l=='park': c=('park_candidate','leisure=park')
 elif a in ('school','university','college'): c=(a+'_candidate','amenity='+a)
 elif l in ('stadium','sports_centre','sports_hall','recreation_ground'): c=(l+'_candidate','leisure='+l)
 elif t.get('landuse')=='recreation_ground': c=('recreation_ground_candidate','landuse=recreation_ground')
 elif t.get('place')=='square': c=('square_candidate','place=square')
 elif t.get('highway')=='pedestrian' and t.get('area')=='yes' and t.get('name'): c=('pedestrian_square_candidate','highway=pedestrian;area=yes')
 if a=='fuel': z=('fuel_station_reference','amenity=fuel')
 elif t.get('industrial'): z=('industrial_reference','industrial='+t['industrial'])
 elif t.get('landuse')=='industrial': z=('industrial_area_reference','landuse=industrial')
 elif t.get('waterway') in ('river','canal','stream','drain','ditch','riverbank'): z=('waterway_reference','waterway='+t['waterway'])
 elif t.get('natural')=='water' or t.get('water') in ('river','canal','reservoir','lake','pond'): z=('waterbody_reference','natural=water / water')
 return h,c,z

class DSU:
 def __init__(self):self.parent={};self.size={}
 def find(self,x):
  if x not in self.parent: self.parent[x]=x;self.size[x]=1
  while self.parent[x]!=x:
   self.parent[x]=self.parent[self.parent[x]];x=self.parent[x]
  return x
 def union(self,x,y):
  x=self.find(x);y=self.find(y)
  if x!=y:
   if self.size[x]<self.size[y]:x,y=y,x
   self.parent[y]=x;self.size[x]+=self.size[y]
 def stats(self):
  roots=Counter(self.find(n) for n in list(self.parent))
  return {'unique_way_nodes':len(self.parent),'weak_undirected_components':len(roots),
          'largest_component_nodes':max(roots.values(),default=0),'largest_component_share':max(roots.values(),default=0)/max(len(self.parent),1)}

class Extract(osmium.SimpleHandler):
 def __init__(self,writer):
  super().__init__();self.writer=writer;self.roads=[];self.ids=set();self.h={};self.c={};self.z={}
  self.dsu=DSU();self.restrictions=0;self.invalid=0;self.highways=Counter();self.oneways=Counter();self.segments=0
 def register(self,geom,tags,typ,oid):
  if geom.is_empty or not geom.intersects(CORE): return
  if not geom.is_valid: geom=make_valid(geom)
  clipped=geom.intersection(CORE)
  if clipped.is_empty: return
  h,c,z=classifications(tags)
  if h or c:
   p=clipped if geom.geom_type=='Point' else clipped.representative_point()
   for kind,store in [(h,self.h),(c,self.c)]:
    if not kind: continue
    cat,tag=kind
    prop=props(tags,typ,oid,cat,tag,'OSM point' if geom.geom_type=='Point' else 'representative point of OSM geometry intersecting AOI')
    prop.update(lon=round(p.x,9),lat=round(p.y,9))
    if kind==c:
     prop['official_shelter_status']='not independently confirmed'
     prop['candidate_only']=True
     # Ordinary mapped amenity=shelter may be only a rain/transport shelter.
     prop['selection_eligible_default']=cat!='generic_shelter_candidate'
    store[(typ,oid)]=feat(p,prop)
  if z:
   self.z[(typ,oid)]=feat(clipped,props(tags,typ,oid,z[0],z[1],'OSM geometry clipped to AOI'))
 def node(self,n):
  if not n.location.valid():return
  x,y=n.location.lon,n.location.lat
  if not (BBOX[0]<=x<=BBOX[2] and BBOX[1]<=y<=BBOX[3]):return
  t=dict(n.tags)
  if any(classifications(t)): self.register(Point(x,y),t,'node',n.id)
 def way(self,w):
  tags=dict(w.tags)
  isroad=bool(tags.get('highway')) and tags.get('area')!='yes'
  kinds=classifications(tags)
  if not isroad and not any(kinds):return
  coords=[]; ids=[]
  for n in w.nodes:
   if not n.location.valid():
    self.invalid+=1;return
   coords.append((n.location.lon,n.location.lat));ids.append(int(n.ref))
  if len(coords)<2:return
  xmin=min(x for x,y in coords);xmax=max(x for x,y in coords);ymin=min(y for x,y in coords);ymax=max(y for x,y in coords)
  if xmax<BUFFER[0] or xmin>BUFFER[2] or ymax<BUFFER[1] or ymin>BUFFER[3]:return
  line=LineString(coords)
  if isroad and line.intersects(ROUTE):
   self.writer.add(w);self.ids.add(w.id)
   for a,b in zip(ids,ids[1:]):self.dsu.union(a,b);self.segments+=1
   self.highways[tags['highway']]+=1;self.oneways[tags.get('oneway','(missing)')]+=1
   p=props(tags,'way',w.id,'road',f"highway={tags['highway']}",'complete original OSM way')
   for key in ('highway','oneway','junction','access','motor_vehicle','motorcar','foot','bicycle','maxspeed','bridge','tunnel','layer','surface','service','lanes'):
    p[key]=tags.get(key)
   p['node_ids']=ids
   self.roads.append(feat(line,p))
  if any(kinds):
   geom=line
   if coords[0]==coords[-1] and len(coords)>=4 and not tags.get('waterway'):
    geom=Polygon(coords)
   self.register(geom,tags,'way',w.id)
 def relation(self,r):
  if r.tags.get('type')=='restriction' and any(m.type=='w' and m.ref in self.ids for m in r.members):
   self.writer.add(r);self.restrictions+=1
 def area(self,a):
  tags=dict(a.tags)
  if not any(classifications(tags)):return
  try:
   geom=shape(json.loads(osmium.geom.GeoJSONFactory().create_multipolygon(a)))
  except (RuntimeError,ValueError,osmium.InvalidLocationError):return
  self.register(geom,tags,'way' if a.from_way() else 'relation',int(a.orig_id()))

def extract(src,prepared):
 output=prepared/'roads_complete.osm'
 with osmium.BackReferenceWriter(str(output),str(src),overwrite=True,remove_tags=False,relation_depth=1) as writer:
  h=Extract(writer);h.apply_file(str(src),locations=True,idx='flex_mem')
 with osmium.io.Reader(str(src)) as reader:
  stamp=reader.header().get('osmosis_replication_timestamp')
 geo(prepared/'roads.geojson',h.roads)
 keys=['osm_type','osm_id','name','name_zh','name_en','category','lon','lat','source_tag','candidate_only','selection_eligible_default','official_shelter_status','geometry_source']
 for filename,store in [('hospitals',h.h),('shelter_candidates',h.c),('hazard_environment',h.z)]:
  fs=sorted(store.values(),key=lambda f:(f['properties']['osm_type'],f['properties']['osm_id']))
  geo(prepared/(filename+'.geojson'),fs)
  if filename!='hazard_environment':csvout(prepared/(filename+'.csv'),[f['properties'] for f in fs],keys)
 return {'osm_snapshot_header':stamp,'road_ways':len(h.roads),'road_segments_ref_pairs':h.segments,'highway_counts':dict(h.highways),
         'oneway_raw_counts':dict(h.oneways),'turn_restriction_relations':h.restrictions,'invalid_tagged_ways_skipped_entire_source':h.invalid,
         **h.dsu.stats(),'hospital_features':len(h.h),'shelter_candidate_features':len(h.c),'hazard_environment_features':len(h.z),
         'named_hospitals':sum(bool(f['properties']['name']) for f in h.h.values()),
         'shelter_categories':dict(Counter(f['properties']['category'] for f in h.c.values())),
         'hazard_categories':dict(Counter(f['properties']['category'] for f in h.z.values()))}

def run(*args):
 subprocess.run([str(x) for x in args],check=True)
def info(path):
 raw=json.loads(subprocess.check_output(['gdalinfo','-json','-stats',str(path)],text=True))
 band=raw['bands'][0]
 return {'size':raw['size'],'geotransform':raw['geoTransform'],'wkt':raw['coordinateSystem']['wkt'],'bounds':raw['cornerCoordinates'],
         'band_min':band.get('minimum'),'band_max':band.get('maximum'),'nodata':band.get('noDataValue'),'band_metadata':band.get('metadata',{}),'dataset_metadata':raw.get('metadata',{}),'source_files':[pathlib.Path(x).name for x in raw.get('files',[])]}

def dem(sources,prepared):
 vrt=sources/'dem_mosaic.vrt'
 run('gdalbuildvrt','-q','-overwrite',vrt,*[sources/(n+'.tif') for n in DEMS])
 left,bottom,right,top=BUFFER
 raw=prepared/'dem_30m_wgs84.tif'
 run('gdal_translate','-q','-projwin',left,top,right,bottom,'-co','COMPRESS=DEFLATE','-co','TILED=YES',vrt,raw)
 proj=prepared/'dem_30m_utm48n.tif'
 run('gdalwarp','-q','-overwrite','-t_srs','EPSG:32648','-tr','30','30','-tap','-r','bilinear','-dstnodata','-9999','-co','COMPRESS=DEFLATE','-co','TILED=YES',raw,proj)
 slope=prepared/'slope_deg_utm48n.tif'
 run('gdaldem','slope',proj,slope,'-q','-compute_edges','-co','COMPRESS=DEFLATE','-co','TILED=YES')
 return {f.name:info(f) for f in (raw,proj,slope)}

def population(sources,prepared):
 src=sources/POP;out=prepared/'population_2025_100m.tif'
 l,b,r,t=BBOX
 run('gdal_translate','-q','-projwin',l,t,r,b,'-co','COMPRESS=DEFLATE','-co','TILED=YES',src,out)
 dat=info(out)
 xyz=sources/'population_aoi.xyz'
 run('gdal_translate','-q','-of','XYZ',out,xyz)
 rows=[]; nodata=0;outside=0;row_count=0
 with xyz.open(encoding="utf-8") as f:
  for i,line in enumerate(f):
   x,y,v=map(float,line.split());row_count+=1
   if not (l<=x<=r and b<=y<=t):
    outside+=1;continue
   if not math.isfinite(v) or v<0: nodata+=1;continue
   rows.append({'cell_id':f'p{i}','lon':f'{x:.9f}','lat':f'{y:.9f}','population_estimate':format(v,'.12g')})
 csvout(prepared/'population_cells.csv',rows,['cell_id','lon','lat','population_estimate'])
 dat.update(valid_aoi_cells=len(rows),valid_positive_cells=sum(float(r['population_estimate'])>0 for r in rows),
            excluded_nodata_cells=nodata,excluded_outside_centres=outside,xyz_rows=row_count,
            population_estimate_total=math.fsum(float(r['population_estimate']) for r in rows),
            unit='estimated people per native 3-arcsecond raster cell; no resampling')
 return dat

def metadata(root,stats,manifest):
 p=root/'prepared';s=stats['osm'];pop=stats['population']
 d=stats['dem']['dem_30m_wgs84.tif']
 lines=[
 '# 都江堰 GIS 应急疏散与救援课程数据集', '',
 f'生成记录（本机 UTC）：{utcnow()}；下载校验记录见 source_manifest.json。',
 f'研究区 BBox（经度、纬度顺序）：{BBOX}，路网/DEM 缓冲提取范围：{BUFFER}。',
 '工作投影 EPSG:32648（WGS84 / UTM 48N，米）；QGIS 中原始图层 EPSG:4326，GeoJSON 坐标为 lon,lat；均非 GCJ-02/BD-09。',
 '',
 '## 真实数据来源及许可','',
 '| 类型 | 原始来源 | 源文件时点 | 原始 CRS/分辨率 | 登录 |',
 '|---|---|---|---|---|',
 f'| 道路、医疗、候选避难点、水系、工业用地等 | [Geofabrik Sichuan]({OSM_BASE})；[{OSM}]({SOURCES[OSM][0]}) | 2026-12-01 日期快照；PBF header: {s.get("osm_snapshot_header")} | WGS84 / EPSG:4326；矢量无固定分辨率 | 否 |',
 f'| 高程 | [Copernicus GLO-30 AWS](https://registry.opendata.aws/copernicus-dem/)；[{DEMS[0]}]({SOURCES[DEMS[0]+".tif"][0]})；[{DEMS[1]}]({SOURCES[DEMS[1]+".tif"][0]}) | 2021 release，2022-05-09 AWS 对象时间；非2026实测高程 | WGS84 / EPSG:4326、1弧秒，垂向 EGM2008 geoid | 否 |',
 f'| 人口估计 | [WorldPop 2025 constrained]({POP_URL})；[产品 DOI](https://doi.org/10.5258/SOTON/WP00839) | 2025 模型估计，R2025A v1，非实时普查 | WGS84 / EPSG:4326、3弧秒（约100m，纬度影响经向大小）；人/格 | 否 |',
 '',
 'OSM © OpenStreetMap contributors, ODbL 1.0: https://www.openstreetmap.org/copyright ; https://opendatacommons.org/licenses/odbl/1-0/ . OSM-derived vector datasets preserve source tags and IDs, and are distributed under ODbL 1.0. Source processed by Geofabrik GmbH.',
 'Copernicus DEM GLO-30 Public (DSM, includes vegetation/buildings), 2021 release, access: https://registry.opendata.aws/copernicus-dem/ ; license: https://dataspace.copernicus.eu/explore-data/data-collections/copernicus-contributing-missions/collections-description/COP-DEM .',
 'produced using Copernicus WorldDEM-30 © DLR e.V. 2010-2014 and © Airbus Defence and Space GmbH 2014-2018 provided under COPERNICUS by the European Union and ESA; all rights reserved. Derived DEM and slope involve cropping, resampling and calculation.',
 'WorldPop, School of Geography and Environmental Science, University of Southampton. Bondarenko et al. (2025), constrained estimates of 2015–2030 population count at 3 arcseconds, R2025A v1, DOI 10.5258/SOTON/WP00839. License details: https://hub.worldpop.org/geodata/summary?id=72922 ; Exact population TIFF copyright metadata is CC-BY-4.0 (https://creativecommons.org/licenses/by/4.0/); retain attribution and separate from OSM vector data. This release is an alpha model estimate.',
 '',
 '## 已加工文件与实际检查（非人工编造）','',
 f'- roads_complete.osm：保留相交于缓冲区的原始道路 way、完整节点引用/全部几何与相关限制关系。roads.geojson：原始 way 几何及 node_ids、高速等级、oneway 等原始 tag。统计 {s["road_ways"]} ways、{s["unique_way_nodes"]} nodes、{s["road_segments_ref_pairs"]} consecutive node pairs；弱连通最大组件 {s["largest_component_nodes"]} nodes（仅形态校验，不代表机动车均可达）。缺省 oneway 未擅自填 yes/no；后续按道路类型、access、junction、oneway=-1、桥隧及 mode 解析。',
 f'- hospitals.geojson/.csv：{s["hospital_features"]} 个 OSM 医院实体（非官方医院名录，入口、重复实体、名称需现场校核）。',
 f'- shelter_candidates.geojson/.csv：{s["shelter_candidate_features"]} 个真实 OSM 候选实体；公园、学校、体育场、广场以及 OSM emergency/assembly 等标签均为选址参考，未经当地主管部门确认；普通 amenity=shelter 可能仅是遮雨棚，selection_eligible_default=false，不默认参与最大覆盖选址；其余候选也须人工核验准入、容量、安全性。不要标为官方避难所或宣称容量。',
 f'- hazard_environment.geojson：{s["hazard_environment_features"]} 个实际环境参考实体。河流、水面、工业区、燃油站不等于实测隐患点，禁止由此直接判定现实危险性。',
 f'- dem_30m_wgs84.tif：缓冲范围原生分辨率裁剪，像元 {d["geotransform"][1]:.10f}°；有效高程范围 {d["band_min"]}–{d["band_max"]} m。dem_30m_utm48n.tif：米制 30m 双线性投影；slope_deg_utm48n.tif：从该投影 DSM 派生坡度（度）。勿对经纬度高程直接算米制坡度。',
 f'- population_2025_100m.tif：AOI 原生格网裁剪。population_cells.csv：格心位于研究区、数值≥0的 {pop["valid_aoi_cells"]} 个原生像元（正值 {pop["valid_positive_cells"]}；排除 NoData {pop["excluded_nodata_cells"]}，格心出界 {pop["excluded_outside_centres"]}）。总估计约 {pop["population_estimate_total"]:,.2f} 人；不要四舍五入每格或误用平均/双线性重采样作为人口总量。',
 '- aoi.geojson：分析范围和路网缓冲范围（研究配置，不是行政界线）。stats.json：机器实际统计和 CRS；source_manifest.json：下载地址、源文件字节数和 SHA256。',
 '',
 '## 实操注意点',
 '- 用 QGIS 读取各图层或自行解析；EPSG:32648 计算距离、面积、路网边坡度和权重，原生经纬度仅用于地图显示/源数据保真。',
 '- roads_complete.osm 保留完整相交道路，因此部分 way 可能延伸至缓冲界外；限制路网分析到缓冲范围并检查节点吸附；不要将几何相交但无共同 OSM 节点的桥隧错误打断/相连。路线边坡度在 DEM 采样缺失时应标记缺失，不能填假值；再扩展 DEM/路网缓冲。',
 '- 医院/公园等面对象以其真实几何在 AOI 内的代表点输出，非实际入口；同一场所可能被 OSM 同时记录为 node/way/relation，保留原始 ID 便于核实去重。',
 '- 最大覆盖以同一人口格心需求总数作为分母，并记录无法入网/无法到达需求，不把人口格网数值当作实际疏散人数。',
 '- 所有公共数据仅供课程探索；没有认证的官方避难所容量、实时灾情、道路实时拥堵或真实滑坡洪涝分布，不应作为现实行动指挥依据。',
 '- 原始 OSM 和其他数据许可分别保留；公开展示或发布前需遵守数据许可、地图合规与学校要求，不直接发布面向公众的实测地图。不要批量缓存 OSM 公共底图瓦片。',
 ]
 (p/'metadata.md').write_text('\n'.join(lines)+'\n',encoding='utf-8')

def main():
 parser=argparse.ArgumentParser()
 parser.add_argument('--out',type=pathlib.Path,default=pathlib.Path(__file__).parent)
 parser.add_argument('--stage',choices=['all','vectors','dem','population','finalize'],default='all')
 parser.add_argument('--offline',action='store_true',help='Only process already downloaded sources.')
 a=parser.parse_args();root=a.out.resolve();sources=root/'sources';p=root/'prepared'
 sources.mkdir(parents=True,exist_ok=True);p.mkdir(parents=True,exist_ok=True)
 if a.stage=='all':
  if not a.offline:
   for name,(url,size,t) in SOURCES.items():download(sources/name,url,size)
  for name,(url,size,t) in SOURCES.items():
   assert (sources/name).stat().st_size==size,f'wrong source size: {name}'
  expected=(sources/(OSM+'.md5')).read_text(encoding='utf-8').split()[0]
  assert digest(sources/OSM,'md5')==expected,'OSM MD5 mismatch'
 stages=('vectors','dem','population') if a.stage=='all' else (a.stage,)
 for stage in stages:
  if stage=='vectors':
   assert digest(sources/OSM,'md5')==(sources/(OSM+'.md5')).read_text(encoding='utf-8').split()[0]
   s=extract(sources/OSM,p);js(p/'osm_stats.json',s);print(json.dumps(s,ensure_ascii=False),flush=True)
  elif stage=='dem':
   s=dem(sources,p);js(p/'dem_stats.json',s);print('DEM done',flush=True)
  elif stage=='population':
   s=population(sources,p);js(p/'population_stats.json',s);print('Population done',s['valid_aoi_cells'],s['population_estimate_total'],flush=True)
 if a.stage in ('all','finalize'):
  stats={name:json.loads((p/(file+'_stats.json')).read_text(encoding='utf-8')) for name,file in [('osm','osm'),('dem','dem'),('population','population')]}
  manifests={}
  for name,(url,size,version) in SOURCES.items():
   src=sources/name
   assert src.stat().st_size==size
   manifests[name]={'url':url,'size_bytes':size,'version':version,'sha256':digest(src,'sha256'),
                    'source_file_local_mtime_utc':datetime.fromtimestamp(src.stat().st_mtime,timezone.utc).isoformat()}
  manifests[OSM]['official_md5']=(sources/(OSM+'.md5')).read_text(encoding='utf-8').split()[0]
  js(p/'source_manifest.json',{'validation_date_utc':utcnow(),'sources':manifests})
  geo(p/'aoi.geojson',[feat(CORE,{'name':'analysis_bbox','coordinates_order':'min_lon,min_lat,max_lon,max_lat'}),feat(ROUTE,{'name':'routing_buffer'})])
  js(p/'stats.json',stats);metadata(root,stats,manifests)
  for x in ['osm_stats.json','dem_stats.json','population_stats.json']: (p/x).unlink()
  print('Complete metadata and validation summaries',flush=True)
if __name__=='__main__':main()
