"""Pinned EC JRC/Google 2024 Global Surface Water occurrence supplemental reference.

Download is explicit (never during startup). The 10-degree original tile is
verified before clipping to the routing buffer. Native area cells are converted
to UTM 48N for analysis, and Web Mercator only for a local display PNG.
Does not modify the production GeoPackage, road weights, or simulation.
"""
from __future__ import annotations
import argparse,hashlib,json,math,shutil,tempfile,datetime,urllib.request
from pathlib import Path
import numpy as np
import rasterio
from rasterio.windows import from_bounds
from rasterio.warp import calculate_default_transform,reproject,Resampling,transform_bounds
from rasterio.transform import array_bounds
from PIL import Image

URL='https://s3.waw4-1.cloudferro.com/swift/v1/global-surface-water/download2024/Aggregated/VER1-5/occurrence/occurrence_100E_40N_v1_5_2024.tif'
EXPECTED_SHA='e95ed15fb336586f1bb5b966e95ebdf7873c8aca9a85650cff01b79f69bbfb6e'
EXPECTED_BYTES=22047692
SOURCE_DOC='https://global-surface-water.appspot.com/gsw/Download_Instructions.html'
LICENSE_DOC='https://global-surface-water.appspot.com/faq'
SOURCE_ATTR='Source: EC JRC/Google'
NODATA=255
COLORS=((103,181,204,170),(42,137,185,200),(33,89,153,220))
LABELS=('1–9%','10–49%','≥50%')
WARNING='1984–2024年遥感水体出现频率参考，不是洪水概率、积水深度、实时灾情或实际封路；历史水体可能为河流、水库或正常桥下水面，不参与路权与阻断。'
def sha(p):
    with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def grid_summary(a):
    ok=a<=100
    return {'shape':[int(v) for v in a.shape],'valid_pixels':int(ok.sum()),'nodata_or_outside_pixels':int((~ok).sum()),'zero_occurrence_pixels':int((a==0).sum()),'positive_occurrence_pixels':int(((a>0)&ok).sum()),'one_to_nine_percent_pixels':int(((a>=1)&(a<=9)).sum()),'ten_to_49_percent_pixels':int(((a>=10)&(a<=49)).sum()),'at_least_50_percent_pixels':int(((a>=50)&ok).sum()),'valid_value_range':[int(a[ok].min()),int(a[ok].max())]}
def save_raster(path,a,transform,crs):
    with rasterio.open(path,'w',driver='GTiff',height=a.shape[0],width=a.shape[1],count=1,dtype='uint8',crs=crs,transform=transform,nodata=NODATA,compress='deflate',predictor=2) as f:
        f.write(a,1);f.update_tags(SOURCE_ATTRIBUTION=SOURCE_ATTR,PRODUCT='JRC Global Surface Water occurrence, v1.5 2024',USE='environmental reference only, not current or predicted disaster')
def warp(a,transform,src_crs,dst_crs,resolution=None):
    bounds=array_bounds(a.shape[0],a.shape[1],transform)
    dst,w,h=calculate_default_transform(src_crs,dst_crs,a.shape[1],a.shape[0],*bounds,**({'resolution':resolution} if resolution else {}))
    assert 1<=w<=2000 and 1<=h<=2000
    out=np.full((h,w),NODATA,np.uint8)
    reproject(a,out,src_transform=transform,src_crs=src_crs,dst_transform=dst,dst_crs=dst_crs,src_nodata=NODATA,dst_nodata=NODATA,resampling=Resampling.nearest)
    return out,dst

def collect(source,out,bbox,download_headers=None):
    assert source.is_file() and source.stat().st_size==EXPECTED_BYTES and sha(source)==EXPECTED_SHA,'unexpected source (pinned tile bytes/SHA)'
    if out.exists():raise FileExistsError('output exists: use a new directory for independently collected evidence')
    with rasterio.open(source) as r:
        assert r.crs.to_epsg()==4326 and r.width==r.height==40000 and r.dtypes[0]=='uint8'
        l,b,e,t=bbox;assert r.bounds.left<=l<e<=r.bounds.right and r.bounds.bottom<=b<t<=r.bounds.top
        win=from_bounds(*bbox,r.transform).round_offsets().round_lengths()
        a=r.read(1,window=win);mask=r.read_masks(1,window=win);bounds=r.window_bounds(win);transform=r.window_transform(win)
        assert all(abs(x-y)<1e-8 for x,y in zip(bounds,bbox))
        assert np.all(mask==255) and np.all(a<=100),'unexpected out-of-range/nodata source values in actual research window'
        source_bounds=list(r.bounds);source_res=list(r.res)
    # No fabricated cell values. Reprojection uses nearest neighbour and
    # explicit 255 outside source coverage; source clipped geographic pixels
    # remain unmodified except for the tagged nodata convention (none present).
    out.mkdir(parents=True)
    native=out/'occurrence_clip_wgs84.tif';save_raster(native,a,transform,'EPSG:4326')
    metr,met_t=warp(a,transform,'EPSG:4326','EPSG:32648',30)
    assert ((metr>0)&(metr<=100)).any();save_raster(out/'occurrence_30m_utm48n.tif',metr,met_t,'EPSG:32648')
    web,web_t=warp(a,transform,'EPSG:4326','EPSG:3857')
    rgba=np.zeros((*web.shape,4),dtype=np.uint8)
    for category,color in zip(((web>=1)&(web<=9),(web>=10)&(web<=49),(web>=50)&(web<=100)),COLORS):rgba[category]=color
    png=out/'occurrence.png';Image.fromarray(rgba).save(png,optimize=True)
    web_bounds=tuple(array_bounds(web.shape[0],web.shape[1],web_t));geo_bounds=transform_bounds('EPSG:3857','EPSG:4326',*web_bounds,densify_pts=21)
    files={f.name:sha(f) for f in (native,out/'occurrence_30m_utm48n.tif',png)}
    meta={'dataset':'JRC Global Surface Water occurrence','version':'v1.5 2024','observations_period':'1984–2024','source_url':URL,'source_doc':SOURCE_DOC,'license_doc':LICENSE_DOC,'source_attribution':SOURCE_ATTR,'source_tile_filename':source.name,'source_tile_sha256':EXPECTED_SHA,'source_tile_bytes':EXPECTED_BYTES,'source_crs':'EPSG:4326','source_tile_bounds':source_bounds,'source_pixel_degree':source_res,'nominal_landsat_resolution_m':30,'analysis_crs':'EPSG:32648','analysis_resolution_m':30,'display_crs':'EPSG:3857','display_bounds_wgs84':geo_bounds,'display_grid_shape':[int(v) for v in web.shape],'clip_bounds_wgs84':bounds,'source_window':{'col_off':int(win.col_off),'row_off':int(win.row_off),'width':int(win.width),'height':int(win.height)},'native_clip_statistics':grid_summary(a),'utm_grid_statistics':grid_summary(metr),'display_grid_statistics':grid_summary(web),'legend':[{'label':l,'color':'#' + ''.join(f'{v:02x}' for v in c[:3])} for l,c in zip(LABELS,COLORS)],'files_sha256':files,'risk_rule_use':False,'source_arrival_verification_utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),'warning':WARNING}
    if download_headers:meta['observed_http_metadata']=download_headers
    (out/'source_metadata.json').write_text(json.dumps(meta,ensure_ascii=False,indent=2)+'\n',encoding='utf8')
    return meta

def main():
    p=argparse.ArgumentParser();p.add_argument('--source',type=Path);p.add_argument('--download',action='store_true');p.add_argument('--out',type=Path,default=Path('data/private_input/water_reference'));p.add_argument('--http-header-file',type=Path,help='optional actual curl receipt');a=p.parse_args()
    if bool(a.source)==a.download:raise SystemExit('choose exactly one --source pinned tile or --download')
    bbox=json.loads(Path('config/model.json').read_text(encoding='utf-8'))['buffer']
    if a.download:
        with tempfile.TemporaryDirectory(prefix='jrc-water-tile-') as d:
            f=Path(d)/URL.rsplit('/',1)[-1]
            with urllib.request.urlopen(URL,timeout=60) as src,f.open('wb') as dest:
                assert src.status==200
                headers={k:src.headers.get(k) for k in ('ETag','Last-Modified','Content-Length')};shutil.copyfileobj(src,dest)
            result=collect(f,a.out,bbox,headers)
    else:
        headers={}
        if a.http_header_file:
            for line in a.http_header_file.read_text(errors='ignore', encoding='utf-8').splitlines():
                k,sep,v=line.partition(':')
                if sep and k.lower() in ('etag','last-modified','content-length','accept-ranges'):headers[k.lower()]=v.strip()
        result=collect(a.source,a.out,bbox,headers)
    print(json.dumps(result,ensure_ascii=False,indent=2))
if __name__=='__main__':main()
