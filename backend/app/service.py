"""Application services; optimizers operate on request-local scenarios."""
from dataclasses import asdict
import hashlib,json,math
from shapely.geometry import shape,Point,LineString,box
from .dataset import Dataset,PROJECT,DISPLAY,project,feature,fc
from .core.graph import Scenario,EMPTY
from .core.dijkstra import dijkstra
from .core.astar import astar
from .core.isochrone import service_area
from .core.mclp import coverage_map,greedy,summarize

class UserError(Exception):
    def __init__(self,code,msg):super().__init__(msg);self.code=code

MAX_AVOID_GEOMETRY_POSITIONS=512
MAX_AVOID_SCENARIO_POSITIONS=4096

def polygon_positions(geojson):
    """Reject malformed/oversized coordinate arrays before constructing GEOS geometry.
    Count the repeated closing position as GeoJSON serialization does. This is a
    local user-operation budget, not a spatial approximation or route truncation.
    """
    if not isinstance(geojson,dict) or geojson.get('type') not in ('Polygon','MultiPolygon'):
        raise ValueError('避灾区必须为Polygon或MultiPolygon')
    coords=geojson.get('coordinates')
    if not isinstance(coords,(list,tuple)) or not coords:raise ValueError('避灾区缺少坐标')
    polygons=[coords] if geojson['type']=='Polygon' else coords
    total=0
    for rings in polygons:
        if not isinstance(rings,(list,tuple)) or not rings:raise ValueError('避灾区缺少多边形环')
        for ring in rings:
            if not isinstance(ring,(list,tuple)) or len(ring)<4:raise ValueError('每个环至少需要三个不同顶点和闭合点')
            total+=len(ring)
            if total>MAX_AVOID_GEOMETRY_POSITIONS:raise ValueError(f'单个避灾区最多 {MAX_AVOID_GEOMETRY_POSITIONS} 个坐标位置（含闭合点）')
            for pt in ring:
                if not isinstance(pt,(list,tuple)) or len(pt)!=2 or any(type(v) not in (float,int) or not math.isfinite(v) for v in pt):raise ValueError('多边形坐标须为有效二维经纬度')
                if not (-180<=pt[0]<=180 and -90<=pt[1]<=90):raise ValueError('多边形经纬度超出范围')
            if tuple(ring[0])!=tuple(ring[-1]) or len({tuple(x) for x in ring[:-1]})<3:raise ValueError('多边形环未闭合或顶点不足')
    return total

def scenario_for(ds,req,mode):
    graph=ds.graphs[mode];blk=set();not_applicable=set()
    if (set(req.blocked_segment_ids)|set(req.damage_segment_factors))-ds.all_segment_ids:raise UserError(4003,'道路物理段编号不存在，请重新点选。')
    if (set(req.blocked_edge_ids)|set(req.damage_factors))-ds.all_edge_ids:raise UserError(4003,'有向道路边编号不存在，请重新点选。')
    for sid in req.blocked_segment_ids:
        if sid in graph.segment_to_edges:blk.update(graph.segment_to_edges[sid])
        else:not_applicable.add(sid)
    blk.update(i for i in req.blocked_edge_ids if i in graph.edges_by_id)
    polygon_position_total=0
    for g in req.avoid_polygons:
        try:
            polygon_position_total+=polygon_positions(g)
            if polygon_position_total>MAX_AVOID_SCENARIO_POSITIONS:raise ValueError(f'全部避灾区最多 {MAX_AVOID_SCENARIO_POSITIONS} 个坐标位置')
            poly=shape(g)
            if poly.geom_type not in ('Polygon','MultiPolygon') or poly.is_empty or not poly.is_valid:raise ValueError('避灾区需要有效、无自交的多边形')
            if not box(*ds.cfg['buffer']).covers(poly):raise ValueError('避灾区超出路由缓冲范围')
            if len(poly.wkb)>500000:raise ValueError('绘制区域过于复杂')
            ids,tree=ds.segment_trees[mode]
            for index in tree.query(project(poly),predicate='intersects'):
                blk.update(graph.segment_to_edges[ids[int(index)]])
        except Exception as e:raise UserError(4003,f'避灾区域不能使用：{e}') from e
    if any(not 0<float(v)<=1 for v in (*req.damage_factors.values(),*req.damage_segment_factors.values())):raise UserError(4003,'模拟通行系数必须大于0且不超过1；封闭请选择道路阻断。')
    factors={i:v for i,v in req.damage_factors.items() if i in graph.edges_by_id}
    for sid,value in req.damage_segment_factors.items():
        if sid not in graph.segment_to_edges:not_applicable.add(sid)
        for eid in graph.segment_to_edges.get(sid,()):
            factors[eid]=min(factors.get(eid,1.),value)
    s=Scenario(frozenset(blk),factors)
    key=hashlib.sha256(json.dumps([mode,sorted(blk),sorted(factors.items())]).encode()).hexdigest()[:16]
    return s,sorted(not_applicable),key

def _snaps(ds,req):
    try:return ds.snap(req.origin.lon,req.origin.lat,req.network_mode),ds.snap(req.destination.lon,req.destination.lat,req.network_mode)
    except ValueError as e:raise UserError(4001,str(e)) from e

def route(ds,req,scenario_req=None):
    origin,dest=_snaps(ds,req)
    s,na,version=scenario_for(ds,scenario_req or req,req.network_mode);g=ds.graphs[req.network_mode]
    algo={}
    for label,fn in [('dijkstra',dijkstra),('astar',astar)]:
        if req.algorithm in ('both',label):algo[label]=fn(g,origin['node_id'],dest['node_id'],req.impedance,s)
    if len(algo)==2:
        d,a=algo['dijkstra'],algo['astar']
        consistent=d.reachable==a.reachable and (not d.reachable or math.isclose(d.cost,a.cost,rel_tol=1e-9,abs_tol=1e-6))
        if not consistent:raise RuntimeError('Dijkstra/A* consistency failure')
    else:consistent=None
    chosen=algo.get('astar') or algo['dijkstra'];access=origin['access_time_s']+dest['access_time_s'] if req.network_mode=='walk' else 0.
    geometry=feature(LineString(chosen.coords) if len(chosen.coords)>1 else Point(chosen.coords[0]),{'algorithm':'astar' if 'astar' in algo else 'dijkstra'}) if chosen.reachable else None
    summary={'optimization_cost':chosen.cost,'network_distance_m':chosen.network_distance_m,'network_time_s':chosen.network_time_s,'access_time_s':access if chosen.reachable and req.network_mode=='walk' else None,'estimated_total_time_s':chosen.network_time_s+access if chosen.reachable else None,'edge_ids':list(chosen.edge_ids),'edge_count':len(chosen.edge_ids)}
    metrics={name:{'reachable':r.reachable,'cost':r.cost,'expanded_nodes':r.expanded_nodes,'elapsed_ms':r.elapsed_ms,'edge_ids':list(r.edge_ids)} for name,r in algo.items()}
    reduction=100*(algo['dijkstra'].expanded_nodes-algo['astar'].expanded_nodes)/algo['dijkstra'].expanded_nodes if len(algo)==2 and algo['dijkstra'].expanded_nodes else None
    metrics.update(cost_consistent=consistent,node_reduction_pct=reduction)
    return {'reachable':chosen.reachable,'network_mode':req.network_mode,'impedance':req.impedance,'scenario_version':version,'snapped_origin':origin,'snapped_destination':dest,'route_geojson':geometry,
            'summary':summary,'metrics':metrics,'affected_blocked_edges':sorted(s.blocked),'affected_damage_edges':sorted(i for i,v in s.factors.items() if v<1),'not_applicable_segments':na,'warnings':['估计通行时间，课堂模拟；不包含完整转向法规约束。']}

def iso(ds,req,scenario_req=None):
    if any(not 0<t<=3600 for t in req.thresholds_sec):raise UserError(4002,'服务时间应大于0且不超过60分钟。')
    try:
        center=ds.facility_center(req.facility_id,req.network_mode) if req.facility_id is not None else ds.snap(req.center.lon,req.center.lat,req.network_mode)
    except ValueError as e:raise UserError(4001,str(e)) from e
    s,na,key=scenario_for(ds,scenario_req or req,req.network_mode)
    g=ds.graphs[req.network_mode];levels=service_area(g,center['node_id'],req.thresholds_sec,s,inbound=req.direction=='inbound',center_access_s=center['access_time_s'],buffer_m=ds.cfg['isochrone_buffer_m'])
    polygons=[];statistics=[]
    for L in levels:
        cover=math.fsum(d.population for d in ds.demands if d.node is not None and d.node in L.distances and d.access_s is not None and L.distances[d.node]+center['access_time_s']+d.access_s<=L.threshold_s+1e-9) if req.network_mode=='walk' else None
        props={'threshold_sec':L.threshold_s,'area_km2':L.polygon.area/1e6,'reachable_nodes':len(L.reached_nodes),'reachable_edge_count':len(L.reached_lines),'complete_edge_count':sum(frac==1 for _,_,frac,_ in L.reached_lines),'covered_population':cover,'direction':req.direction}
        statistics.append(props)
        if not L.polygon.is_empty:polygons.append(feature(L.polygon,props))
    # For map bandwidth, return network portions at largest threshold plus all cumulative polygons.
    last=levels[-1];lines=fc(feature(line,{'edge_id':i,'segment_id':sid,'fraction':f,'threshold_sec':last.threshold_s}) for i,sid,f,line in last.reached_lines) if req.include_reachable_edges else fc([])
    return {'network_mode':req.network_mode,'direction':req.direction,'scenario_version':key,'snapped_center':center,'isochrones_geojson':fc(polygons),'reachable_edges_geojson':lines,'reachable_edges_included':req.include_reachable_edges,'statistics':statistics,'affected_blocked_edges':sorted(s.blocked),'warnings':['等时圈为路网缓冲近似；覆盖人口另按网络可达与接驳估计，驾车模式不计算步行人口覆盖。']}

def select_candidates(ds,req):
    c=ds.candidates
    if req.candidate_ids is not None:
        ids=set(req.candidate_ids)
        if len(ids)!=len(req.candidate_ids):raise UserError(4002,'候选设施 ID 不得重复。')
        if ids-set(x.id for x in c):raise UserError(4002,'选择了未通过初筛的候选设施。')
        c=tuple(x for x in c if x.id in ids)
    if req.k>len(c):raise UserError(4002,f'选址数量超过当前可用候选点数 {len(c)}。')
    # Exact coverage always remains available; large batches of buffered visual
    # polygons are expensive and not needed for the optimization itself.
    if req.include_geometries and req.k*req.service_threshold_sec>12*1200:
        raise UserError(4002,'选址范围过大，完整覆盖结果可计算；请关闭逐设施服务面绘制 (include_geometries=false) 后重试。')
    return c
def siting_details(ds,req,s,*,selected=None):
    candidates=select_candidates(ds,req);cov,times=coverage_map(ds.graphs['walk'],ds.demands,candidates,req.service_threshold_sec,s)
    result=greedy(ds.demands,cov,times,req.k) if selected is None else summarize(ds.demands,cov,times,selected)
    return result,candidates
def siting_response(ds,req,result,candidates,s,key):
    rounds={x['fac_id']:x for x in result['rounds']}
    selected=[{**ds.facilities[i],**rounds.get(i,{})} for i in result['selected']]
    public={k:result[k] for k in ('total_population','covered_population','uncovered_population','coverage_rate_pct','unsnappable_population')}
    public.update(available_candidate_count=len(candidates),selected_facilities=selected,rounds=result['rounds'],scenario_version=key,service_area_geometries_included=req.include_geometries)
    selected_ids=set(result['selected'])
    public['selected_facilities_geojson']=fc(f for f in ds.facilities_geojson['features'] if f['properties']['fac_id'] in selected_ids)
    assigned=result['assigned']
    if req.include_demands:
        public['demands_geojson']=fc({'type':'Feature','geometry':ds.demand_geometry[d.id],'properties':{'demand_id':d.id,'population':d.population,'covered':d.id in assigned,'assigned_fac_id':assigned[d.id][1] if d.id in assigned else None,'estimated_arrival_time_s':assigned[d.id][0] if d.id in assigned else None,'uncovered_reason':None if d.id in assigned else ('unsnappable' if d.node is None else 'outside_network_threshold')}} for d in ds.demands)
    if req.include_geometries:
        fs=[]
        for c in candidates:
            if c.id not in selected_ids:continue
            lev=service_area(ds.graphs['walk'],c.node,[req.service_threshold_sec],s,inbound=True,center_access_s=c.access_s or 0.,buffer_m=ds.cfg['isochrone_buffer_m'])[0]
            if not lev.polygon.is_empty:fs.append(feature(lev.polygon,{'fac_id':c.id,'threshold_sec':lev.threshold_s,'direction':'inbound'}))
        public['service_areas_geojson']=fc(fs)
    public['warnings']=['候选设施未获官方避难所或容量确认；人口为 WorldPop 模型估计；入站覆盖含直线接驳估计。']
    return public
def siting(ds,req,scenario_req=None):
    s,_,key=scenario_for(ds,scenario_req or req,'walk');result,candidates=siting_details(ds,req,s)
    return siting_response(ds,req,result,candidates,s,key)

def compare(ds,req):
    output={}
    if req.route_request:
        r=req.route_request;base=route(ds,r);after=route(ds,r,req);ok=base['reachable'] and after['reachable']
        output['route']={'baseline':base,'scenario':after,'baseline_route_geojson':base['route_geojson'],'detour_route_geojson':after['route_geojson'],
                         'network_time_delta_s':after['summary']['network_time_s']-base['summary']['network_time_s'] if ok else None,'distance_delta_m':after['summary']['network_distance_m']-base['summary']['network_distance_m'] if ok else None}
    if req.siting_request:
        q=req.siting_request;c=select_candidates(ds,q);s,_,key=scenario_for(ds,req,'walk')
        cov0,t0=coverage_map(ds.graphs['walk'],ds.demands,c,q.service_threshold_sec,EMPTY)
        b=greedy(ds.demands,cov0,t0,q.k)
        cov1,t1=coverage_map(ds.graphs['walk'],ds.demands,c,q.service_threshold_sec,s)
        fixed=summarize(ds.demands,cov1,t1,b['selected']);res=greedy(ds.demands,cov1,t1,q.k)
        if fixed['covered_population']>b['covered_population']+1e-6:raise RuntimeError('fixed coverage increased with non-improving scenario')
        v0,v1,v2=(z['coverage_rate_pct'] for z in (b,fixed,res))
        # Return concise baseline/fixed results and map-ready reselection, avoiding 3x population features.
        lite=q.model_copy(update={'include_geometries':False,'include_demands':False})
        output['siting']={'baseline':siting_response(ds,lite,b,c,EMPTY,'baseline'),'fixed_after':siting_response(ds,lite,fixed,c,s,key),'reselected':siting_response(ds,q,res,c,s,key),
                          'coverage_drop_pp':v0-v1 if v0 is not None else None,'coverage_drop_relative_pct':100*(v0-v1)/v0 if v0 else None,'reselection_gain_pp':v2-v1 if v0 is not None else None}
    return output
