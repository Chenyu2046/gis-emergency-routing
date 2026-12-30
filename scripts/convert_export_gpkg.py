"""Convert local WebGIS result GeoJSON into separate projected GeoPackage layers.
The original real geography stays on the same computer. No network; no data invention.
"""
from __future__ import annotations
from contextlib import closing
import argparse,collections,hashlib,json,os,re,sqlite3,tempfile
from pathlib import Path
import geopandas as gpd
from shapely.geometry import shape
from pyproj import CRS


def convert(source:Path,target:Path,overwrite=False):
    if target.exists() and not overwrite:raise FileExistsError(f'Output already exists: {target}')
    if target.suffix.lower()!='.gpkg':raise ValueError('output must end in .gpkg')
    doc=json.loads(source.read_text(encoding='utf-8'));meta=doc.get('metadata',{})
    if doc.get('type')!='FeatureCollection' or meta.get('format')!='gis-emergency-routing-geojson/1':raise ValueError('expected a local GIS analysis export')
    ref=meta.get('coordinate_reference',{})
    if not ref.get('geometry','').startswith('OGC:CRS84') or ref.get('analysis')!='EPSG:32648':raise ValueError('unexpected exported coordinate system')
    groups=collections.defaultdict(list)
    for f in doc.get('features',[]):
        props=dict(f.get('properties') or {})
        key=props.get('analysis_layer')
        if not isinstance(key,str) or not re.fullmatch(r'[a-z][a-z0-9_]{0,44}',key):raise ValueError('missing or invalid analysis layer name')
        if f.get('type')!='Feature' or not f.get('geometry'):raise ValueError('invalid feature geometry')
        g=shape(f['geometry'])
        if g.is_empty or not g.is_valid:raise ValueError(f'invalid geometry in {key}; not silently repaired')
        # Non-flat JSON attributes are retained as JSON strings for GIS column storage.
        props={k:json.dumps(v,ensure_ascii=False) if isinstance(v,(dict,list)) else v for k,v in props.items()}
        props['geometry']=g;groups[key].append(props)
    if not groups:raise ValueError('empty GeoJSON: no geometry to convert, original JSON may still contain unreachable result')
    target.parent.mkdir(parents=True,exist_ok=True)
    fd,tmpname=tempfile.mkstemp(suffix='.gpkg',dir=target.parent,prefix='.gis-analysis-');os.close(fd);tmp=Path(tmpname);tmp.unlink()
    counts={}
    try:
        for key,rows in sorted(groups.items()):
            g=gpd.GeoDataFrame(rows,geometry='geometry',crs='EPSG:4326').to_crs(32648)
            if not bool(g.geometry.is_valid.all()) or g.crs!=CRS.from_epsg(32648):raise ValueError(f'invalid after projected conversion: {key}')
            g.to_file(tmp,layer=key,driver='GPKG',engine='pyogrio',index=False)
            counts[key]=len(g)
        with closing(sqlite3.connect(tmp)) as c, c:
            assert c.execute('pragma quick_check').fetchone()[0]=='ok'
            cols=dict(c.execute('SELECT table_name,srs_id FROM gpkg_geometry_columns'))
            assert set(cols)==set(counts) and all(v==32648 for v in cols.values()),cols
            c.execute('CREATE TABLE gis_analysis_metadata(key TEXT PRIMARY KEY,value TEXT NOT NULL)')
            extra={'source_sha256':hashlib.sha256(source.read_bytes()).hexdigest(),'export_metadata':meta,'layer_counts':counts,'analysis_crs':'EPSG:32648','source_crs':'OGC:CRS84','scope':meta.get('scope')}
            c.executemany('INSERT INTO gis_analysis_metadata(key,value) VALUES (?,?)',[(k,json.dumps(v,ensure_ascii=False)) for k,v in extra.items()])
        # Reopen actual output spatial layers before replacing target.
        for key,n in counts.items():
            r=gpd.read_file(tmp,layer=key,engine='pyogrio');assert len(r)==n and r.crs.to_epsg()==32648,r
        os.replace(tmp,target)
    finally:
        if tmp.exists():tmp.unlink()
    return {'layers':counts,'features':sum(counts.values()),'analysis_crs':'EPSG:32648','source_sha256':hashlib.sha256(source.read_bytes()).hexdigest(),'target_sha256':hashlib.sha256(target.read_bytes()).hexdigest()}


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('source',type=Path);p.add_argument('output',type=Path);p.add_argument('--overwrite',action='store_true');a=p.parse_args();print(json.dumps(convert(a.source,a.output,a.overwrite),indent=2))
if __name__=='__main__':main()
