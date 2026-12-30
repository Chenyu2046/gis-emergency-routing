from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal
import os,json,threading
from fastapi import FastAPI,Query,Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse,FileResponse,Response
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.cors import CORSMiddleware
from .dataset import Dataset
from .models import RouteRequest,ServiceRequest,SitingRequest,CompareRequest
from . import service
from .http_json import byte_response,adaptive_json,accepts_gzip,compress_json_bytes,MIN_GZIP_BYTES
ROOT=Path(__file__).resolve().parents[2]

def ok(data,code=0,message='ok'):return {'code':code,'message':message,'data':data}
def create_app(data_path=None,dataset=None):
    @asynccontextmanager
    async def lifespan(app):
        app.state.dataset=None;app.state.error=None;app.state.reason=None;app.state.static_json={};app.state.static_lock=threading.Lock()
        try:
            app.state.dataset=dataset or Dataset(Path(data_path or os.getenv('GIS_DATA_PATH',ROOT/'data/processed/emergency_data.gpkg')))

        except Exception as e:
            app.state.error=repr(e);app.state.dataset=None;app.state.static_json={}
            app.state.reason='missing_authorized_dataset' if isinstance(e,FileNotFoundError) else 'data_integrity_or_environment_error'
            print('GIS data not ready:',repr(e))
        yield
        app.state.dataset=None;app.state.static_json={}
    app=FastAPI(title='GIS 教学模拟 · 都江堰',version='1.1.0',lifespan=lifespan)
    app.add_middleware(CORSMiddleware,allow_origins=['http://localhost:5173','http://127.0.0.1:5173'],allow_methods=['GET','POST'],allow_headers=['Content-Type'])
    def ds():
        if app.state.dataset is None:
            message='未找到授权真实 GeoPackage。请解压完整交付或先导入数据运行预处理。' if app.state.reason=='missing_authorized_dataset' else '真实数据未就绪。请运行 scripts/doctor.py，检查预处理及服务日志。'
            raise service.UserError(5030,message)
        return app.state.dataset
    def static_response(key,request):
        d=ds();entry=app.state.static_json.get(key)
        want_gzip=accepts_gzip(request.headers.get('accept-encoding'))
        if entry is None or (want_gzip and entry[1] is None and len(entry[0])>=MIN_GZIP_BYTES):
            # Immutable raw JSON and optional compressed representation generated
            # at most once per source layer under concurrent first requests.
            with app.state.static_lock:
                entry=app.state.static_json.get(key)
                if entry is None:
                    source=d.population_geojson if key=='population' else d.road_features[key]
                    serialized=json.dumps(ok(source),ensure_ascii=False,separators=(',',':'),allow_nan=False).encode('utf-8')
                    entry=(serialized,None);app.state.static_json[key]=entry
                if want_gzip and entry[1] is None and len(entry[0])>=MIN_GZIP_BYTES:
                    entry=(entry[0],compress_json_bytes(entry[0]));app.state.static_json[key]=entry
        return byte_response(entry[0],request,entry[1])
    @app.exception_handler(service.UserError)
    def usererror(request,exc):
        return JSONResponse(status_code=503 if exc.code==5030 else 400,content=ok(None,exc.code,str(exc)))
    @app.exception_handler(RequestValidationError)
    def valerror(request,exc):
        return JSONResponse(status_code=422,content=ok({'issues':[{'parameter':'.'.join(map(str,e.get('loc',[]))),'reason':e.get('msg','invalid')} for e in exc.errors()]},4220,'请求参数不合法，请检查坐标、时间阈值、模式或选址数量。'))
    @app.exception_handler(RuntimeError)
    def internalerror(request,exc):
        print('GIS calculation error',repr(exc))
        return JSONResponse(status_code=500,content=ok(None,5001,'算法或图校验失败，请查看服务日志。'))
    @app.get('/healthz')
    def health():
        if app.state.dataset is None:return JSONResponse(status_code=503,content=ok({'state':'not_ready','reason':app.state.reason},5030,'data not ready'))
        return ok({'state':'ready','dataset_version':ds().cfg['dataset_version']})
    @app.get('/api/v1/network/meta')
    def meta(request:Request):
        d=ds();q=d.qa
        return adaptive_json(ok({'dataset_version':d.cfg['dataset_version'],'study_area':d.cfg['study_area'],'bbox_wgs84':d.cfg['bbox'],'routing_buffer_wgs84':d.cfg['buffer'],'crs_proj':'EPSG:32648','graph_stats_by_mode':q['mode_stats'],'topology_stats_by_mode':d.topology_summary,'population':{k:v for k,v in q.items() if k.startswith('population_')},'available_candidate_count':q['actual_eligible_candidates'],'demo':d.demo,'facilities_geojson':d.facilities_geojson,'hazards_geojson':d.hazards_geojson,'historical_reference':d.historical_reference,'terrain':d.terrain,'water_reference':d.water_reference,'ground_failure_reference':d.ground_failure_reference,'candidate_review':d.candidate_review,'aoi_geojson':d.aoi_geojson,'snap_max_m':d.cfg['snap_max_m'],'data_limits':['OSM非官方路况，人口模型估计，候选场所非官方避难所。','风险和阻断为课堂模拟，未覆盖完整交通转向约束。'],'attribution':'© OpenStreetMap contributors, Copernicus DEM, WorldPop 2025'}),request)
    @app.get('/api/v1/network/terrain/{layer}')
    def terrain(layer:Literal['hillshade','slope']):
        file=ds().terrain_paths.get(layer)
        if file is None:return JSONResponse(status_code=404,content=ok(None,4040,'地形显示图层未生成；请使用已授权数据运行预处理。'))
        return FileResponse(file,media_type='image/png')
    @app.get('/api/v1/network/water-reference')
    def water_reference():
        path=ds().water_reference_path
        if path is None:return JSONResponse(status_code=404,content=ok(None,4040,'本地遥感历史水体参考尚未导入，可正常运行其它图层。'))
        return FileResponse(path,media_type='image/png')
    @app.get('/api/v1/network/ground-failure-reference')
    def ground_failure_reference(request:Request):
        payload=ds().ground_failure_payload
        if payload is None:return JSONResponse(status_code=404,content=ok(None,4040,'历史滑坡编目尚未导入；基础网络分析可独立运行。'))
        return adaptive_json(ok(payload),request)
    @app.get('/api/v1/network/candidate-review')
    def candidate_review(request:Request):
        payload=ds().candidate_review_payload
        if payload is None:return JSONResponse(status_code=404,content=ok(None,4040,'场所轮廓参考未导入；仍可对全部初筛候选执行选址。'))
        return adaptive_json(ok(payload),request)
    @app.get('/api/v1/network/topology')
    def topology():return ok(ds().topology_summary)
    @app.get('/api/v1/network/roads')
    def roads(request:Request,network_mode:str=Query(default='drive',pattern='^(drive|walk)$')):
        return static_response(network_mode,request)
    @app.get('/api/v1/network/pick')
    def pick(lon:float,lat:float,network_mode:str=Query(default='drive',pattern='^(drive|walk)$'),radius_m:float=Query(default=35,gt=0,le=100)):
        try:return ok(ds().pick_segment(lon,lat,network_mode,radius_m))
        except ValueError as e:raise service.UserError(4001,str(e)) from e
    @app.get('/api/v1/network/population')
    def population(request:Request):return static_response('population',request)
    @app.post('/api/v1/route/plan')
    def r(req:RouteRequest,request:Request):
        x=service.route(ds(),req);return adaptive_json(ok(x,0 if x['reachable'] else 2001,'ok' if x['reachable'] else '当前模式和情景不可达'),request)
    @app.post('/api/v1/service-area/isochrone')
    def i(req:ServiceRequest,request:Request):return adaptive_json(ok(service.iso(ds(),req)),request)
    @app.post('/api/v1/siting/mclp')
    def m(req:SitingRequest,request:Request):return adaptive_json(ok(service.siting(ds(),req)),request)
    @app.post('/api/v1/scenario/compare')
    def c(req:CompareRequest,request:Request):return adaptive_json(ok(service.compare(ds(),req)),request)
    dist=ROOT/'frontend/dist'
    if dist.exists():app.mount('/',StaticFiles(directory=dist,html=True),name='frontend')
    else:
        @app.get('/')
        def home():return ok({'message':'前端尚未构建：cd frontend && npm ci && npm run build'})
    return app
app=create_app()
