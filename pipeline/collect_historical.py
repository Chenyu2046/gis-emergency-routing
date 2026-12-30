"""Optional publicly queryable NASA COOLR report snapshot (authorized classroom only).
Historical nominal points are not current hazard locations; do not change route weights.
The default output stays under data/private_input (gitignored). No API key required.
"""
from __future__ import annotations
import argparse,datetime,hashlib,json
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import urlopen
SOURCE='https://gis.earthdata.nasa.gov/portal/rest/services/Landslides/COOLR_Reports_Points/FeatureServer/0'
FIELDS='event_id,event_date,event_import_source,location_accuracy,landslide_category,landslide_trigger,source_link,country_code'


def collect(bbox,out):
    params={'f':'json','where':'1=1','geometry':','.join(str(x) for x in bbox),'geometryType':'esriGeometryEnvelope','inSR':4326,'spatialRel':'esriSpatialRelIntersects','returnCountOnly':'true'}
    with urlopen(SOURCE+'/query?'+urlencode(params),timeout=45) as response:count=json.loads(response.read()).get('count')
    if not isinstance(count,int) or count<0 or count>2000:raise ValueError('missing count or beyond single-call limit; explicit pagination required')
    params.pop('returnCountOnly');params.update(f='geojson',outSR=4326,returnGeometry='true',outFields=FIELDS)
    query_url=SOURCE+'/query?'+urlencode(params)
    with urlopen(query_url,timeout=60) as response:payload=response.read();raw=json.loads(payload)
    if raw.get('type')!='FeatureCollection' or len(raw.get('features',[]))!=count:raise ValueError('incomplete feature response')
    l,b,e,t=bbox
    for item in raw['features']:
        if item['geometry']['type']!='Point':raise ValueError('not a point report')
        x,y=item['geometry']['coordinates']
        if not (l<=x<=e and b<=y<=t):raise ValueError('nominal point outside AOI')
        item['properties']['status']='historical_report_noncurrent_nonofficial_local_registry'
        item['properties']['risk_rule_use']=False
    out.mkdir(parents=True,exist_ok=True);p=out/'nasa_coolr_aoi_sanitized.geojson'
    p.write_text(json.dumps(raw,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    m={'provider':'NASA Goddard Space Flight Center / Cooperative Open Online Landslide Repository','source_layer':SOURCE,'query_url':query_url,'access_utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),'original_crs':'EPSG:4326','result_count':count,'raw_response_sha256':hashlib.sha256(payload).hexdigest(),'sanitized_file_sha256':hashlib.sha256(p.read_bytes()).hexdigest(),'scope':'historical report locations (not official local hazard register or current road damage); no automatic route weights; retained privately for authorized classroom reference','citation':'Kirschbaum et al. 2015 DOI 10.1016/j.geomorph.2015.03.016; Kirschbaum et al. 2010 DOI 10.1007/s11069-009-9401-4; Juang et al. 2019 DOI 10.1371/journal.pone.0218657'}
    (out/'source_metadata.json').write_text(json.dumps(m,ensure_ascii=False,indent=2)+'\n',encoding='utf-8');return count

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--config',type=Path,default=Path('config/model.json'));p.add_argument('--out',type=Path,required=True,help='use a new private output directory to retain frozen original snapshot');a=p.parse_args()
    if a.out.exists() and any(a.out.iterdir()):raise SystemExit('Refusing to overwrite historical snapshot; choose a new private directory')
    print('Retrieved',collect(json.loads(a.config.read_text(encoding='utf8'))['bbox'],a.out),'nominal historical report points')
