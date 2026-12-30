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


def test_invalid_scenarios_are_rejected_without_mutation(real):
    req=sample_route(real)
    with TestClient(create_app(dataset=real)) as c:
        baseline=c.post('/api/v1/route/plan',json=req).json()['data'];assert baseline['reachable']
        e=real.graphs['drive'].edges_by_id[baseline['summary']['edge_ids'][0]]
        l,b,r,t=real.cfg['buffer'];x,y=(l+r)/2,(b+t)/2;delta=.0001
        bow={'type':'Polygon','coordinates':[[[x-delta,y-delta],[x+delta,y+delta],[x-delta,y+delta],[x+delta,y-delta],[x-delta,y-delta]]]}
        outside={'type':'Polygon','coordinates':[[[0.,0.],[.1,0.],[.1,.1],[0.,0.]]]}
        for params in ({'blocked_segment_ids':[-99]}, {'blocked_edge_ids':[-99]}, {'damage_segment_factors':{'-99':.5}}, {'damage_factors':{str(e.edge_id):1.01}}, {'avoid_polygons':[bow]}, {'avoid_polygons':[outside]}, {'avoid_polygons':[{'type':'Point','coordinates':[x,y]}]}):
            response=c.post('/api/v1/route/plan',json={**req,**params});assert response.status_code==400,response.text;assert response.json()['code']==4003
        assert c.post('/api/v1/service-area/isochrone',json={'facility_id':999999,'thresholds_sec':[5]}).status_code==400
        assert c.post('/api/v1/service-area/isochrone',json={'center':req['origin'],'thresholds_sec':[]}).status_code==422
        assert c.post('/api/v1/siting/mclp',json={'k':2,'service_threshold_sec':300,'candidate_ids':[-99]}).status_code==400
        assert c.post('/api/v1/scenario/compare',json={'route_request':{**req,'blocked_segment_ids':[e.segment_id]}}).status_code==422
        assert c.post('/api/v1/route/plan',json=req).json()['data']['summary']['edge_ids']==baseline['summary']['edge_ids']


def test_parallel_real_request_isolation(real):
    from concurrent.futures import ThreadPoolExecutor
    import math
    req=sample_route(real)
    with TestClient(create_app(dataset=real)) as c:
        baseline=c.post('/api/v1/route/plan',json=req).json()['data'];assert baseline['reachable']
        graph=real.graphs['drive'];edge=graph.edges_by_id[baseline['summary']['edge_ids'][0]]
        cases=[{}, {'blocked_segment_ids':[edge.segment_id]}, {'damage_segment_factors':{str(edge.segment_id):.4}}]
        expected=[c.post('/api/v1/route/plan',json={**req,**z}).json()['data'] for z in cases]
        def call(i):
            response=c.post('/api/v1/route/plan',json={**req,**cases[i%3]});assert response.status_code==200;return response.json()['data']
        with ThreadPoolExecutor(max_workers=6) as pool:actual=list(pool.map(call,range(18)))
        for j,value in enumerate(actual):
            desired=expected[j%3];assert value['scenario_version']==desired['scenario_version'];assert value['reachable']==desired['reachable'];assert value['summary']['edge_ids']==desired['summary']['edge_ids']
            if value['reachable']:assert math.isclose(value['summary']['network_time_s'],desired['summary']['network_time_s'],abs_tol=1e-8)
        assert c.post('/api/v1/route/plan',json=req).json()['data']['scenario_version']==baseline['scenario_version']


def test_historical_report_reference_isolated(real):
    with TestClient(create_app(dataset=real)) as c:
        meta=c.get('/api/v1/network/meta').json()['data']['historical_reference']
        if not meta['available']:
            # Historical overlay is optional in the authorized baseline pack.
            assert meta['report_count']==0 and not meta['features']['features'];return
        assert meta['report_count']==3 and meta['displayable_count']==1 and meta['coarse_hidden_count']==2
        assert meta['accuracy_distribution']=={'50km':1,'25km':1,'1km':1}
        assert meta['features']['features'][0]['properties']['uncertainty_m']==1000
        assert all(f['properties']['status']=='historical_reference_only' for f in meta['features']['features'])
        assert 'source_link' not in meta['features']['features'][0]['properties']


def test_georeferenced_terrain_display_isolated(real):
    from io import BytesIO
    from PIL import Image
    from backend.app.dataset import DISPLAY
    with TestClient(create_app(dataset=real)) as c:
        m=c.get('/api/v1/network/meta').json()['data'];t=m['terrain']
        if not t['available']:
            assert c.get('/api/v1/network/terrain/slope').status_code==404;return
        assert t['source_crs']=='EPSG:32648' and t['display_crs']=='EPSG:3857' and t['source_resolution_m']==30
        l,b,r,y=t['bounds_wgs84'];a,z,d,e=m['bbox_wgs84'];assert l<=a<d<=r and b<=z<e<=y
        for layer in ('hillshade','slope'):
            res=c.get('/api/v1/network/terrain/'+layer);assert res.status_code==200 and res.headers['content-type']=='image/png'
            with Image.open(BytesIO(res.content)) as im:assert im.size==tuple(t['display_grid_shape'][::-1]) and im.mode=='RGBA'
        assert c.get('/api/v1/network/terrain/imaginary').status_code==422


def test_response_pacing_without_changing_coverage(real):
    import math
    with TestClient(create_app(dataset=real)) as c:
        fac=real.candidates[0].id
        req={'facility_id':fac,'thresholds_sec':[120,240],'direction':'inbound'}
        a=c.post('/api/v1/service-area/isochrone',json=req).json()['data'];b=c.post('/api/v1/service-area/isochrone',json={**req,'include_reachable_edges':False}).json()['data']
        assert a['statistics']==b['statistics'] and a['isochrones_geojson']==b['isochrones_geojson']
        assert a['reachable_edges_geojson']['features'] and a['reachable_edges_included']
        assert not b['reachable_edges_geojson']['features'] and not b['reachable_edges_included']
        large={'k':37,'service_threshold_sec':1200,'include_demands':False}
        x=c.post('/api/v1/siting/mclp',json=large);assert x.status_code==400 and 'include_geometries=false' in x.json()['message']
        y=c.post('/api/v1/siting/mclp',json={**large,'include_geometries':False});assert y.status_code==200
        assert len(y.json()['data']['selected_facilities'])==37 and not y.json()['data']['service_area_geometries_included']
        # Static caching preserves API object, not just byte content size.
        assert not c.app.state.static_json
        a=c.get('/api/v1/network/roads?network_mode=drive');b=c.get('/api/v1/network/roads?network_mode=drive')
        assert set(c.app.state.static_json)=={'drive'}
        import json
        assert a.content==b.content and a.json()['data']==json.loads(json.dumps(real.road_features['drive']))


def test_missing_dataset_startup_is_read_only_and_explained(tmp_path):
    missing=tmp_path/'missing.gpkg'
    with TestClient(create_app(data_path=missing)) as c:
        h=c.get('/healthz');assert h.status_code==503 and h.json()['data']['reason']=='missing_authorized_dataset'
        m=c.get('/api/v1/network/meta');assert m.status_code==503 and '完整交付' in m.json()['message']
    assert not missing.exists()

def test_avoid_geojson_preflight_no_private_data():
    import pytest
    from backend.app.service import polygon_positions,MAX_AVOID_GEOMETRY_POSITIONS
    outer=[[0,0],[1,0],[1,1],[0,0]]
    hole=[[.1,.1],[.2,.1],[.2,.2],[.1,.1]]
    assert polygon_positions({'type':'Polygon','coordinates':[outer]})==4
    assert polygon_positions({'type':'MultiPolygon','coordinates':[[outer,hole],[outer]]})==12
    for geom in ({'type':'Point','coordinates':[0,0]},{'type':'Polygon','coordinates':[[[0,0],[1,0],[1,1],[2,2]]]},
                 {'type':'Polygon','coordinates':[[[0,0],[1,0],[True,1],[0,0]]]},{'type':'Polygon','coordinates':[[[0,0],[1,0],[1,1,0],[0,0]]]},
                 {'type':'Polygon','coordinates':[[[0,0],[1,0],[float('nan'),1],[0,0]]]},{'type':'Polygon','coordinates':[[[0,0]]*(MAX_AVOID_GEOMETRY_POSITIONS+1)]}):
        with pytest.raises(ValueError):polygon_positions(geom)


def test_large_avoid_geometry_rejected_before_route_state_change(real):
    from math import cos,sin,pi
    req=sample_route(real);lon=req['origin']['lon'];lat=req['origin']['lat']
    ring=[[lon+.00001*cos(i*2*pi/520),lat+.00001*sin(i*2*pi/520)] for i in range(520)];ring.append(ring[0])
    with TestClient(create_app(dataset=real)) as c:
        base=c.post('/api/v1/route/plan',json=req).json()['data']
        bad=c.post('/api/v1/route/plan',json={**req,'avoid_polygons':[{'type':'Polygon','coordinates':[ring]}]})
        assert bad.status_code==400 and '512' in bad.json()['message']
        after=c.post('/api/v1/route/plan',json=req).json()['data']
        assert after['scenario_version']==base['scenario_version'] and after['summary']['edge_ids']==base['summary']['edge_ids']


def test_gzip_content_negotiation_public_unit():
    from backend.app.http_json import accepts_gzip,byte_response
    from types import SimpleNamespace
    import gzip
    assert accepts_gzip('gzip, deflate, br')
    assert accepts_gzip('GZIP;q=0.5')
    assert accepts_gzip('*;q=0.8')
    assert not accepts_gzip('gzip;q=0,*;q=1')
    assert not accepts_gzip('gzip;q=bad')
    assert not accepts_gzip('identity')
    raw=b'{"data":"'+b'a'*100000+b'"}'
    r=byte_response(raw,SimpleNamespace(headers={'accept-encoding':'gzip'}))
    assert r.headers['content-encoding']=='gzip' and r.headers['vary']=='Accept-Encoding'
    assert gzip.decompress(r.body)==raw and len(r.body)<len(raw)
    a=byte_response(raw,SimpleNamespace(headers={'accept-encoding':'gzip;q=0'}))
    assert 'content-encoding' not in a.headers and a.body==raw
    assert 'content-encoding' not in byte_response(b'{}',SimpleNamespace(headers={'accept-encoding':'gzip'})).headers


def test_real_gzip_preserves_actual_map_and_service_data(real):
    with TestClient(create_app(dataset=real)) as c:
        url='/api/v1/network/roads?network_mode=drive'
        a=c.get(url,headers={'Accept-Encoding':'identity'});g=c.get(url,headers={'Accept-Encoding':'gzip'});g2=c.get(url,headers={'Accept-Encoding':'gzip'})
        assert a.content==g.content==g2.content and 'content-encoding' not in a.headers and g.headers['content-encoding']=='gzip'
        assert int(g.headers['content-length'])<int(a.headers['content-length']) and int(g.headers['content-length'])==int(g2.headers['content-length'])
        assert c.app.state.static_json['drive'][1] is not None
        fac=real.candidates[0].id;req={'facility_id':fac,'thresholds_sec':[300,600,900],'include_reachable_edges':False}
        a=c.post('/api/v1/service-area/isochrone',json=req,headers={'Accept-Encoding':'identity'})
        b=c.post('/api/v1/service-area/isochrone',json=req,headers={'Accept-Encoding':'gzip'})
        assert a.json()==b.json()
        # If this actual output is above the budget, the negotiated body is compressed.
        if len(a.content)>=32768:assert b.headers['content-encoding']=='gzip' and int(b.headers['content-length'])<int(a.headers['content-length'])
