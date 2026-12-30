from fastapi.testclient import TestClient
from backend.app.main import create_app
from backend.app.dataset import DISPLAY
from backend.app.core.astar import astar
import random

def sample_route(d):
    rng=random.Random(20261230);g=d.graphs['drive'];l,b,r,t=d.cfg['bbox']
    pool=[]
    for n,p in g.nodes.items():
        x,y=DISPLAY.transform(*p)
        if l< x <r and b<y<t:pool.append((n,x,y))
    for _ in range(100):
        a,b=rng.sample(pool,2)
        rr=astar(g,a[0],b[0])
        if rr.reachable and rr.network_distance_m>150 and len(rr.edge_ids)>2:
            return {'origin':{'lon':a[1],'lat':a[2]},'destination':{'lon':b[1],'lat':b[2]},'algorithm':'both'}
    raise AssertionError('no test OD')

def test_health_meta_roads_and_validation(real):
    with TestClient(create_app(dataset=real)) as c:
        assert c.get('/healthz').status_code==200
        m=c.get('/api/v1/network/meta').json()['data'];assert m['available_candidate_count']==37
        r=c.get('/api/v1/network/roads?network_mode=drive').json()['data'];assert len(r['features'])==real.qa['mode_stats']['drive']['segments']
        l,b,rr,t=real.cfg['buffer']; fs=next(f for f in r['features'] if all(l<p[0]<rr and b<p[1]<t for p in f['geometry']['coordinates'])); a,b=fs['geometry']['coordinates']; x,y=(a[0]+b[0])/2,(a[1]+b[1])/2
        pick=c.get('/api/v1/network/pick',params={'network_mode':'drive','lon':x,'lat':y,'radius_m':25});assert pick.status_code==200 and pick.json()['data']['distance_m']<.1
        bad=c.post('/api/v1/route/plan',json={'origin':{'lon':0,'lat':0},'destination':{'lon':103.63,'lat':31.}});assert bad.status_code==400 and bad.json()['code']==4001
        bad=c.post('/api/v1/siting/mclp',json={'k':0,'service_threshold_sec':600});assert bad.status_code==422

def test_route_block_iso_and_siting(real):
    req=sample_route(real)
    with TestClient(create_app(dataset=real)) as c:
        r=c.post('/api/v1/route/plan',json=req);assert r.status_code==200 and r.json()['data']['reachable']
        base=r.json()['data'];assert base['metrics']['cost_consistent'];e=base['summary']['edge_ids'][0]
        b=c.post('/api/v1/route/plan',json={**req,'blocked_edge_ids':[e]}).json()['data']
        assert not b['reachable'] or e not in b['summary']['edge_ids']
        assert c.post('/api/v1/route/plan',json=req).json()['data']['summary']['network_time_s']==base['summary']['network_time_s']
        fac=real.candidates[0].id
        iso=c.post('/api/v1/service-area/isochrone',json={'facility_id':fac,'thresholds_sec':[120,240],'direction':'inbound'})
        assert iso.status_code==200 and len(iso.json()['data']['statistics'])==2
        m=c.post('/api/v1/siting/mclp',json={'k':2,'service_threshold_sec':300,'include_geometries':False,'include_demands':False})
        assert m.status_code==200 and len(m.json()['data']['selected_facilities'])==2
        s=c.post('/api/v1/scenario/compare',json={'route_request':req,'siting_request':{'k':2,'service_threshold_sec':300,'include_geometries':False,'include_demands':False},'blocked_edge_ids':[e]})
        assert s.status_code==200 and 'fixed_after' in s.json()['data']['siting']

def test_actual_damage_and_topology_api(real):
    import math
    req=sample_route(real)
    with TestClient(create_app(dataset=real)) as c:
        t=c.get('/api/v1/network/topology').json()['data']
        assert t['drive']['undirected_physical_segments']==real.qa['mode_stats']['drive']['segments']
        base=c.post('/api/v1/route/plan',json=req).json()['data']
        assert base['reachable']
        graph=real.graphs['drive'];sid=graph.edges_by_id[base['summary']['edge_ids'][0]].segment_id
        inp={**req,'damage_segment_factors':{str(sid):.5}}
        r=c.post('/api/v1/route/plan',json=inp);assert r.status_code==200
        a=r.json()['data']
        assert a['reachable'] and a['metrics']['cost_consistent']
        assert set(a['affected_damage_edges'])==set(graph.segment_to_edges[sid])
        assert a['summary']['network_time_s']>=base['summary']['network_time_s']-1e-8
        assert a['scenario_version']!=base['scenario_version']
        b=c.post('/api/v1/route/plan',json=req).json()['data']
        assert math.isclose(b['summary']['network_time_s'],base['summary']['network_time_s'])
        d0=c.post('/api/v1/route/plan',json={**req,'impedance':'distance'}).json()['data']
        d1=c.post('/api/v1/route/plan',json={**inp,'impedance':'distance'}).json()['data']
        assert math.isclose(d0['summary']['optimization_cost'],d1['summary']['optimization_cost'])
        assert c.post('/api/v1/route/plan',json={**req,'damage_segment_factors':{str(sid):0}}).status_code==400
        assert c.post('/api/v1/route/plan',json={**req,'damage_segment_factors':{str(sid):1.1}}).status_code==400
