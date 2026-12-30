"""Optional local historical satellite water frequency; never a routing input."""
from __future__ import annotations
import hashlib,json,math,re
from pathlib import Path
from PIL import Image
import rasterio

SOURCE_TILE_SHA='e95ed15fb336586f1bb5b966e95ebdf7873c8aca9a85650cff01b79f69bbfb6e'
SOURCE_ATTRIBUTION='Source: EC JRC/Google'
FILES=('occurrence_clip_wgs84.tif','occurrence_30m_utm48n.tif','occurrence.png')
def sha(p):
    with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()

def load_water_reference(directory:Path,bbox):
    if not directory.exists():return {'available':False},None
    f=directory/'source_metadata.json'
    if not f.is_file():raise ValueError('water reference manifest missing')
    m=json.loads(f.read_text(encoding='utf8'))
    if m.get('source_tile_sha256')!=SOURCE_TILE_SHA or m.get('source_attribution')!=SOURCE_ATTRIBUTION or m.get('risk_rule_use') is not False:raise ValueError('water reference provenance or use mismatch')
    if m.get('source_crs')!='EPSG:4326' or m.get('analysis_crs')!='EPSG:32648' or m.get('display_crs')!='EPSG:3857' or m.get('analysis_resolution_m')!=30:raise ValueError('water reference projection mismatch')
    b=m.get('display_bounds_wgs84',[]);grid=m.get('display_grid_shape',[])
    if len(b)!=4 or not all(isinstance(v,(int,float)) and math.isfinite(v) for v in b):raise ValueError('water reference bounds invalid')
    l,bot,r,t=b;al,ab,ar,at=bbox
    if not(-180<=l<=al<ar<=r<=180 and -90<=bot<=ab<at<=t<=90 and r-l<1 and t-bot<1):raise ValueError('water reference does not cover analysis area')
    if len(grid)!=2 or not all(isinstance(n,int) and 1<=n<=2000 for n in grid):raise ValueError('water reference display shape invalid')
    paths={n:directory/n for n in FILES};hashes=m.get('files_sha256',{})
    if set(hashes)!=set(FILES) or any(not p.is_file() or sha(p)!=hashes[n] for n,p in paths.items()):raise ValueError('water reference file SHA mismatch')
    for name,epsg,key in [('occurrence_clip_wgs84.tif',4326,'native_clip_statistics'),('occurrence_30m_utm48n.tif',32648,'utm_grid_statistics')]:
        with rasterio.open(paths[name]) as rds:
            if rds.crs is None or rds.crs.to_epsg()!=epsg or rds.count!=1 or rds.dtypes[0]!='uint8' or [rds.height,rds.width]!=m[key]['shape'] or rds.nodata!=255:raise ValueError('water reference raster metadata mismatch')
            if epsg==32648 and rds.res!=(30.,30.):raise ValueError('water reference UTM grid resolution mismatch')
    png=paths['occurrence.png']
    with Image.open(png) as im:
        if im.mode!='RGBA' or im.format!='PNG' or im.size!=(grid[1],grid[0]):raise ValueError('water reference PNG format mismatch')
    legend=m.get('legend',[])
    if [r.get('label') for r in legend]!=['1–9%','10–49%','≥50%'] or not all(re.fullmatch(r'#[0-9a-fA-F]{6}',r.get('color','')) for r in legend):raise ValueError('water reference legend invalid')
    public={k:m[k] for k in ('dataset','version','observations_period','source_attribution','source_crs','analysis_crs','analysis_resolution_m','display_crs','display_bounds_wgs84','display_grid_shape','legend','warning','risk_rule_use')}
    public.update(available=True,png_sha256=hashes['occurrence.png'],native_clip_positive_pixels=m['native_clip_statistics']['positive_occurrence_pixels'],source_tile_sha256=SOURCE_TILE_SHA)
    return public,png
