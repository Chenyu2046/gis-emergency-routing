"""Create offline Web Mercator display rasters from verified real 30m DSM and slope.
These PNGs are visualization-only artifacts. The projected UTM graph cost rasters
remain the analytical source, no map tiles or synthetic geographic data.
"""
from __future__ import annotations
import argparse,hashlib,json,math
from pathlib import Path
import numpy as np
import rasterio
from rasterio.warp import calculate_default_transform,reproject,Resampling,transform_bounds
from rasterio.transform import array_bounds
from PIL import Image

DST='EPSG:3857';SOURCE_EPSG=32648;NODATA=-9999.
HILL=np.array([[232,237,218],[185,209,183],[124,166,146],[56,113,106],[24,64,64]],float)
SLOPE_COLORS=np.array([[140,189,151],[225,207,137],[219,149,75],[163,65,59]],np.uint8)
SLOPE_BINS=[5.,15.,30.]


def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()


def reproject_band(path,transform,width,height):
    with rasterio.open(path) as src:
        if src.crs.to_epsg()!=SOURCE_EPSG:raise ValueError(f'{path.name}: expected UTM 48N source')
        out=np.full((height,width),NODATA,dtype='float32')
        reproject(source=rasterio.band(src,1),destination=out,src_transform=src.transform,src_crs=src.crs,src_nodata=src.nodata,dst_transform=transform,dst_crs=DST,dst_nodata=NODATA,resampling=Resampling.bilinear)
        return out


def create(raw:Path,dest:Path):
    dem=raw/'dem_30m_utm48n.tif';slope=raw/'slope_deg_utm48n.tif'
    with rasterio.open(dem) as src:
        if src.crs.to_epsg()!=SOURCE_EPSG:raise ValueError('DEM source is not EPSG:32648')
        transform,width,height=calculate_default_transform(src.crs,DST,src.width,src.height,*src.bounds)
    if not 1<=width<=3000 or not 1<=height<=3000:raise ValueError('unexpected terrain display dimensions')
    elevation=reproject_band(dem,transform,width,height);angle=reproject_band(slope,transform,width,height)
    dem_ok=np.isfinite(elevation)&(elevation!=NODATA);slope_ok=np.isfinite(angle)&(angle!=NODATA)&(angle>=0)&(angle<=90)
    if not dem_ok.any() or not slope_ok.any():raise ValueError('terrain display has no valid source pixels')
    vals=elevation[dem_ok];low=float(vals.min());high=float(np.percentile(vals,99))
    norm=np.clip((elevation-low)/max(1.,high-low),0.,1.)*(len(HILL)-1);base=np.empty((*norm.shape,3),np.float32)
    for c in range(3):base[:,:,c]=np.interp(norm,np.arange(len(HILL)),HILL[:,c])
    # Finite-difference hillshade for visual relief only. Do not write these gradients into network weights.
    filled=np.where(dem_ok,elevation,float(np.median(vals)));dy,dx=np.gradient(filled,abs(transform.e),abs(transform.a));normal=np.sqrt(1+dx*dx+dy*dy)
    az=math.radians(315);alt=math.radians(45);illum=np.clip((-dx*math.sin(az)*math.cos(alt)+dy*math.cos(az)*math.cos(alt)+math.sin(alt))/normal,0,1)
    rgb=np.clip(base*(.62+.60*illum[:,:,None]),0,255).astype('uint8')
    hill=np.dstack([rgb,np.where(dem_ok,220,0).astype('uint8')]);classes=np.digitize(np.where(slope_ok,angle,0),SLOPE_BINS,right=False);srgba=np.dstack([SLOPE_COLORS[classes],np.where(slope_ok,172,0).astype('uint8')])
    dest.mkdir(parents=True,exist_ok=True)
    for name,array in [('hillshade',hill),('slope',srgba)]:
        Image.fromarray(array).save(dest/(name+'.png'),optimize=True)
    b3857=tuple(array_bounds(height,width,transform));bounds=transform_bounds(DST,'EPSG:4326',*b3857,densify_pts=21)
    meta={'display_crs':DST,'source_crs':'EPSG:32648','source_resolution_m':30,'display_grid_shape':[height,width],'display_pixel_m':[float(transform.a),float(abs(transform.e))],
          'bounds_web_mercator':b3857,'bounds_wgs84':bounds,'source_sha256':{'dem_30m_utm48n.tif':sha(dem),'slope_deg_utm48n.tif':sha(slope)},'png_sha256':{n:sha(dest/(n+'.png')) for n in ('hillshade','slope')},
          'valid_dem_pixels':int(dem_ok.sum()),'valid_slope_pixels':int(slope_ok.sum()),'dem_value_range_m':[float(vals.min()),float(vals.max())],
          'slope_legend':[{'label':l,'color':'#'+''.join(f'{int(k):02x}' for k in c)} for l,c in zip(['0–<5°','5–<15°','15–<30°','≥30°'],SLOPE_COLORS)],
          'warning':'DSM地表坡度（非实测道路坡度）；EPSG:3857仅用于显示，不参与距离与风险计算。颜色分级不是灾害概率。'}
    (dest/'terrain_metadata.json').write_text(json.dumps(meta,ensure_ascii=False,indent=2)+'\n',encoding='utf8');return meta

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--raw',type=Path,default=Path('data/raw'));p.add_argument('--out',type=Path,default=Path('data/processed/terrain'));a=p.parse_args();print(json.dumps(create(a.raw,a.out),ensure_ascii=False,indent=2))
