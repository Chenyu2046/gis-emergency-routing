"""Validate optional private precomputed terrain display rasters, not routing inputs."""
import hashlib,json,math
from pathlib import Path
from types import MappingProxyType
from PIL import Image


def load_terrain(directory:Path,bbox,source_hashes):
    f=directory/'terrain_metadata.json'
    if not directory.exists():return {'available':False},MappingProxyType({})
    if not f.is_file():raise ValueError('terrain manifest missing')
    meta=json.loads(f.read_text(encoding='utf8'));bounds=meta.get('bounds_wgs84',[]);shape=meta.get('display_grid_shape',[])
    if meta.get('source_crs')!='EPSG:32648' or meta.get('display_crs')!='EPSG:3857':raise ValueError('terrain projection mismatch')
    if len(bounds)!=4 or not all(isinstance(v,(int,float)) and math.isfinite(v) for v in bounds):raise ValueError('invalid terrain geographic bounds')
    l,b,r,t=bounds;a,c,d,e=bbox
    if not (-180<=l<=a<d<=r<=180 and -90<=b<=c<e<=t<=90 and r-l<1 and t-b<1):raise ValueError('terrain overlay must cover study area')
    if len(shape)!=2 or not all(isinstance(v,int) and 1<=v<=3000 for v in shape):raise ValueError('bad terrain grid shape')
    for key in ('dem_30m_utm48n.tif','slope_deg_utm48n.tif'):
        if meta.get('source_sha256',{}).get(key)!=source_hashes.get(key):raise ValueError(f'terrain source differs from pinned graph: {key}')
    paths={}
    for name in ('hillshade','slope'):
        p=directory/(name+'.png')
        if not p.is_file() or hashlib.sha256(p.read_bytes()).hexdigest()!=meta.get('png_sha256',{}).get(name):raise ValueError('terrain PNG SHA mismatch')
        with Image.open(p) as im:
            if im.format!='PNG' or im.size!=(shape[1],shape[0]) or im.mode!='RGBA':raise ValueError('unexpected terrain PNG format/dimensions')
        paths[name]=p
    public={k:meta[k] for k in ('display_crs','source_crs','source_resolution_m','bounds_wgs84','display_grid_shape','slope_legend','warning','png_sha256')}
    public.update(available=True);return public,MappingProxyType(paths)
