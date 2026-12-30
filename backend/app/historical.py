"""Optional NASA historical reference overlay isolated from the routing dataset."""
import datetime,hashlib,json,math
from pathlib import Path


def load_reference(directory:Path,bbox):
    result={'available':False,'report_count':0,'displayable_count':0,'coarse_hidden_count':0,'accuracy_distribution':{},'features':{'type':'FeatureCollection','features':[]},'attribution':'NASA Goddard Space Flight Center / COOLR (GLC historical reports)','warnings':['历史报告名义点位不等于当前灾情，不参与任何权重或阻断。仅展示定位精度至1km的参考点及误差范围，较粗报告只计数。']}
    source=directory/'source_metadata.json';file=directory/'nasa_coolr_aoi_sanitized.geojson'
    if not source.exists() and not file.exists():return result
    if not source.is_file() or not file.is_file():raise ValueError('historical reference snapshot incomplete')
    meta=json.loads(source.read_text(encoding='utf-8'));raw=file.read_bytes()
    if hashlib.sha256(raw).hexdigest()!=meta.get('sanitized_file_sha256') or meta.get('original_crs')!='EPSG:4326':raise ValueError('historical reference SHA or CRS mismatch')
    data=json.loads(raw);features=data.get('features',[])
    if data.get('type')!='FeatureCollection' or len(features)!=meta.get('result_count'):raise ValueError('historical reference count mismatch')
    l,b,r,t=bbox;out=[];dist={}
    allowed={'exact':0.,'1km':1000.,'5km':5000.,'10km':10000.,'25km':25000.,'50km':50000.,'100km':100000.}
    for f in features:
        p=f.get('properties',{});g=f.get('geometry',{});coords=g.get('coordinates',[])
        if g.get('type')!='Point' or len(coords)!=2 or not all(map(math.isfinite,coords)) or not (l<=coords[0]<=r and b<=coords[1]<=t):raise ValueError('invalid historical reference geometry')
        if p.get('risk_rule_use') is not False:raise ValueError('historical reference cannot affect weights')
        quality=p.get('location_accuracy') or 'unknown';dist[quality]=dist.get(quality,0)+1
        radius=allowed.get(quality,math.inf)
        if radius>1000:continue
        ms=p.get('event_date');date=datetime.datetime.fromtimestamp(ms/1000,tz=datetime.timezone.utc).date().isoformat() if isinstance(ms,(int,float)) else None
        safe={'date':date,'accuracy':quality,'uncertainty_m':radius,'category':p.get('landslide_category'),'trigger':p.get('landslide_trigger'),'status':'historical_reference_only'}
        out.append({'type':'Feature','geometry':g,'properties':safe})
    result.update(available=True,report_count=len(features),displayable_count=len(out),coarse_hidden_count=len(features)-len(out),accuracy_distribution=dist,features={'type':'FeatureCollection','features':out},source_layer=meta.get('source_layer'),access_utc=meta.get('access_utc'))
    return result
