from contextlib import asynccontextmanager
from pathlib import Path
import os
from fastapi import FastAPI,Query,Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.cors import CORSMiddleware
from .dataset import Dataset
from .models import RouteRequest,ServiceRequest,SitingRequest,CompareRequest
from . import service
ROOT=Path(__file__).resolve().parents[2]

def ok(data,code=0,message='ok'):return {'code':code,'message':message,'data':data}
def create_app(data_path=None,dataset=None):
    @asynccontextmanager
    async def lifespan(app):
        app.state.dataset=None;app.state.error=None
        try:app.state.dataset=dataset or Dataset(Path(data_path or os.getenv('GIS_DATA_PATH',ROOT/'data/processed/emergency_data.gpkg')))
        except Exception as e:app.state.error=repr(e);print('GIS data not ready:',repr(e))
        yield
        app.state.dataset=None
    app=FastAPI(title='GIS 教学模拟 · 都江堰',version='1.1.0',lifespan=lifespan)
    app.add_middleware(CORSMiddleware,allow_origins=['http://localhost:5173','http://127.0.0.1:5173'],allow_methods=['GET','POST'],allow_headers=['Content-Type'])
    def ds():
        if app.state.dataset is None:raise service.UserError(5030,'真实数据未就绪。请先运行预处理。')
        return app.state.dataset
    @app.exception_handler(service.UserError)
    def usererror(request,exc):
        return JSONResponse(status_code=503 if exc.code==5030 else 400,content=ok(None,exc.code,str(exc)))
    @app.exception_handler(RequestValidationError)
    def valerror(request,exc):
        return JSONResponse(status_code=422,content=ok(None,4220,'请求参数不合法: '+str(exc)))
    @app.exception_handler(RuntimeError)
    def internalerror(request,exc):
        print('GIS calculation error',repr(exc))
        return JSONResponse(status_code=500,content=ok(None,5001,'算法或图校验失败，请查看服务日志。'))
    @app.get('/healthz')
    def health():
        if app.state.dataset is None:return JSONResponse(status_code=503,content=ok({'state':'not_ready'},5030,'data not ready'))
        return ok({'state':'ready','dataset_version':ds().cfg['dataset_version']})
    @app.get('/api/v1/network/meta')
    def meta():
        d=ds();q=d.qa
        return ok({'dataset_version':d.cfg['dataset_version'],'study_area':d.cfg['study_area'],'bbox_wgs84':d.cfg['bbox'],'routing_buffer_wgs84':d.cfg['buffer'],'crs_proj':'EPSG:32648','graph_stats_by_mode':q['mode_stats'],'topology_stats_by_mode':d.topology_summary,'population':{k:v for k,v in q.items() if k.startswith('population_')},'available_candidate_count':q['actual_eligible_candidates'],'demo':d.demo,'facilities_geojson':d.facilities_geojson,'hazards_geojson':d.hazards_geojson,'historical_reference':d.historical_reference,'aoi_geojson':d.aoi_geojson,'snap_max_m':d.cfg['snap_max_m'],'data_limits':['OSM非官方路况，人口模型估计，候选场所非官方避难所。','风险和阻断为课堂模拟，未覆盖完整交通转向约束。'],'attribution':'© OpenStreetMap contributors, Copernicus DEM, WorldPop 2025'})
    @app.get('/api/v1/network/topology')
    def topology():return ok(ds().topology_summary)
    @app.get('/api/v1/network/roads')
    def roads(network_mode:str=Query(default='drive',pattern='^(drive|walk)$')):
        return ok(ds().road_features[network_mode])
    @app.get('/api/v1/network/pick')
    def pick(lon:float,lat:float,network_mode:str=Query(default='drive',pattern='^(drive|walk)$'),radius_m:float=Query(default=35,gt=0,le=100)):
        try:return ok(ds().pick_segment(lon,lat,network_mode,radius_m))
        except ValueError as e:raise service.UserError(4001,str(e)) from e
    @app.get('/api/v1/network/population')
    def population():return ok(ds().population_geojson)
    @app.post('/api/v1/route/plan')
    def r(req:RouteRequest):
        x=service.route(ds(),req);return ok(x,0 if x['reachable'] else 2001,'ok' if x['reachable'] else '当前模式和情景不可达')
    @app.post('/api/v1/service-area/isochrone')
    def i(req:ServiceRequest):return ok(service.iso(ds(),req))
    @app.post('/api/v1/siting/mclp')
    def m(req:SitingRequest):return ok(service.siting(ds(),req))
    @app.post('/api/v1/scenario/compare')
    def c(req:CompareRequest):return ok(service.compare(ds(),req))
    dist=ROOT/'frontend/dist'
    if dist.exists():app.mount('/',StaticFiles(directory=dist,html=True),name='frontend')
    else:
        @app.get('/')
        def home():return ok({'message':'前端尚未构建：cd frontend && npm ci && npm run build'})
    return app
app=create_app()
