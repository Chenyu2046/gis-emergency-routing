"""Fresh server with Python outbound sockets restricted to loopback.
Not an OS firewall or whole-machine offline test: native C libraries might bypass
Python wrappers. PROJ network is disabled; only authorized local files are opened.
"""
import argparse,hashlib,ipaddress,json,math,os,socket,subprocess,sys,time
from pathlib import Path


def guard():
    import errno
    blocked=[]
    def loop(host):
        if host in (None,'localhost','localhost.localdomain','127.0.0.1','::1'):return True
        try:return ipaddress.ip_address(host).is_loopback
        except (ValueError,TypeError):return False
    def deny(host):
        blocked.append(str(host));print('GUARD_DENIED_NONLOOP',host,flush=True);raise OSError(errno.ENETUNREACH,'non-loopback socket blocked in offline diagnostic')
    old_get=socket.getaddrinfo;old_conn=socket.socket.connect;old_ex=socket.socket.connect_ex;old_send=socket.socket.sendto
    def addr(host,*args,**kwargs):
        if not loop(host):deny(host)
        return old_get(host,*args,**kwargs)
    def checked(method):
        def wrapped(sock,address,*args,**kwargs):
            if sock.family in (socket.AF_INET,socket.AF_INET6) and not loop(address[0]):deny(address[0])
            return method(sock,address,*args,**kwargs)
        return wrapped
    def sendto(sock,data,*args):
        if sock.family in (socket.AF_INET,socket.AF_INET6) and args and isinstance(args[-1],tuple) and not loop(args[-1][0]):deny(args[-1][0])
        return old_send(sock,data,*args)
    socket.getaddrinfo=addr;socket.socket.connect=checked(old_conn);socket.socket.connect_ex=checked(old_ex);socket.socket.sendto=sendto
    # Negative control: documentation-address attempt caught by the guard before a syscall.
    try:
        with socket.socket() as s:s.connect(('192.0.2.1',9))
    except OSError as e:assert e.errno==errno.ENETUNREACH and blocked==['192.0.2.1'];print('GUARD_NEGATIVE_CONTROL_PASS',flush=True)
    else:raise RuntimeError('loopback guard failed negative control')
    blocked.clear()
    return blocked


def server(port):
    os.environ['PROJ_NETWORK']='OFF';os.environ['HTTP_PROXY']='http://127.0.0.1:9';os.environ['HTTPS_PROXY']='http://127.0.0.1:9';os.environ['ALL_PROXY']='http://127.0.0.1:9';os.environ['NO_PROXY']='localhost,127.0.0.1,::1'
    blocked=guard();import uvicorn
    uvicorn.run('backend.app.main:app',host='127.0.0.1',port=port)
    print('GUARD_APPLICATION_NONLOOP_ATTEMPTS',len(blocked),flush=True)
    if blocked:raise SystemExit(1)


def smoke(output):
    import httpx
    with socket.socket() as s:s.bind(('127.0.0.1',0));port=s.getsockname()[1]
    output.parent.mkdir(parents=True,exist_ok=True);log=output.with_suffix('.server.log');start=time.perf_counter()
    with log.open('w',encoding='utf8') as f:
        proc=subprocess.Popen([sys.executable,'-m','experiments.offline_cold_smoke','--serve-guarded','--port',str(port)],stdout=f,stderr=subprocess.STDOUT,cwd=Path.cwd())
        c=httpx.Client(base_url=f'http://127.0.0.1:{port}',timeout=90,trust_env=False)
        try:
            for _ in range(240):
                if proc.poll() is not None:raise RuntimeError('guarded server exited before readiness')
                try:
                    if c.get('/healthz',timeout=1).status_code==200:break
                except httpx.HTTPError:pass
                time.sleep(.125)
            else:raise RuntimeError('cold start not ready')
            elapsed=(time.perf_counter()-start)*1000;assert c.get('/').status_code==200
            m=c.get('/api/v1/network/meta').json()['data'];assert m['available_candidate_count']==37
            # Actual geojson and PNG loads, not mocked, all served from the local project.
            assert len(c.get('/api/v1/network/roads?network_mode=drive').json()['data']['features'])==16947
            assert len(c.get('/api/v1/network/population').json()['data']['features'])==11096
            assert c.get('/api/v1/network/terrain/hillshade').headers['content-type']=='image/png'
            assert c.get('/api/v1/network/terrain/slope').headers['content-type']=='image/png'
            assert m['historical_reference']['displayable_count']==1
            water_check=[]
            if m.get('water_reference',{}).get('available'):
                w=c.get('/api/v1/network/water-reference');assert w.status_code==200 and w.headers['content-type']=='image/png'
                assert hashlib.sha256(w.content).hexdigest()==m['water_reference']['png_sha256'] and m['water_reference']['risk_rule_use'] is False
                water_check=['jrc_water_occurrence']

            ground_checks=[]
            if m.get('ground_failure_reference',{}).get('available'):
                g=c.get('/api/v1/network/ground-failure-reference');assert g.status_code==200
                gp=g.json()['data'];gd=gp['demo'];assert len(gp['feature_collection']['features'])==430 and len(gd['blocked_segment_ids'])==90 and m['ground_failure_reference']['risk_rule_use'] is False
                gr={'origin':gd['origin'],'destination':gd['destination'],'algorithm':'both'}
                g0=c.post('/api/v1/route/plan',json=gr).json()['data']
                g1=c.post('/api/v1/route/plan',json={**gr,'blocked_segment_ids':gd['blocked_segment_ids']}).json()['data']
                assert g0['metrics']['cost_consistent'] and g1['metrics']['cost_consistent'] and math.isclose(g0['summary']['network_time_s'],1367.6685752495937,abs_tol=1e-7) and math.isclose(g1['summary']['network_time_s'],3738.181753592891,abs_tol=1e-7)
                ground_checks=['usgs_historical_inventory','usgs_history_demo_baseline','usgs_history_explicit_simulation']
            candidate_checks=[]
            if m.get('candidate_review',{}).get('available'):
                cr=c.get('/api/v1/network/candidate-review');assert cr.status_code==200 and len(cr.json()['data']['feature_collection']['features'])==44
                pp=m['candidate_review']['policies'];assert [p['count'] for p in pp]==[37,32,36,29]
                cs=c.post('/api/v1/siting/mclp',json={'candidate_ids':pp[-1]['candidate_ids'],'k':6,'service_threshold_sec':900,'include_geometries':False,'include_demands':False}).json()['data']
                assert cs['available_candidate_count']==29 and math.isclose(cs['coverage_rate_pct'],23.207379700905243,abs_tol=1e-8) and math.isclose(cs['total_population'],m['population']['population_total'],abs_tol=1e-7)
                candidate_checks=['candidate_review_actual_44','explicit_strict_candidate_siting']
            d=m['demo']['drive'];req={'origin':d['origin'],'destination':d['destination'],'algorithm':'both'}
            baseline=c.post('/api/v1/route/plan',json=req).json()['data'];detour=c.post('/api/v1/route/plan',json={**req,'blocked_segment_ids':[d['blocked_segment_id']]}).json()['data']
            assert baseline['metrics']['cost_consistent'] and detour['summary']['network_time_s']>baseline['summary']['network_time_s']
            f=next(x['properties']['fac_id'] for x in m['facilities_geojson']['features'] if x['properties']['selection_eligible'])
            iso=c.post('/api/v1/service-area/isochrone',json={'facility_id':f,'thresholds_sec':[300,600,900],'include_reachable_edges':False}).json()['data'];assert len(iso['statistics'])==3
            siting=c.post('/api/v1/siting/mclp',json={'k':3,'service_threshold_sec':600,'include_geometries':False,'include_demands':False}).json()['data'];assert math.isclose(siting['coverage_rate_pct'],7.269676972088221,abs_tol=1e-9)
        finally:
            c.close();proc.terminate()
            try:proc.wait(15)
            except subprocess.TimeoutExpired:proc.kill();proc.wait()
    s=log.read_text(encoding='utf-8');assert 'GUARD_NEGATIVE_CONTROL_PASS' in s and 'GUARD_DENIED_NONLOOP 192.0.2.1' in s and s.count('GUARD_DENIED_NONLOOP')==1 and 'Application shutdown complete' in s and proc.returncode in (0,-15),(proc.returncode,s[-1500:])
    result={'status':'PASS','scope':'Fresh app process with Python socket loopback guard, PROJ network OFF. Actual local HTTP paths and terrain assets, negative guard control; not OS-level network isolation. strace/unshare were unavailable (host operation not permitted).','cold_ready_ms':elapsed,'guard_control_blocked':1,'application_python_nonloop_attempts':0,'route_baseline_time_s':baseline['summary']['network_time_s'],'route_detour_time_s':detour['summary']['network_time_s'],'siting_coverage_pct':siting['coverage_rate_pct'],'database_sha256':hashlib.sha256(Path('data/processed/emergency_data.gpkg').read_bytes()).hexdigest(),'actual_http_checks':['health','index','roads','population','hillshade','slope','historical','baseline','detour','isochrone','siting']+water_check+ground_checks+candidate_checks}
    output.write_text(json.dumps(result,indent=2)+'\n', encoding='utf-8');print(json.dumps(result,indent=2))

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--serve-guarded',action='store_true');p.add_argument('--port',type=int,default=8769);p.add_argument('--out',type=Path,default=Path('docs/private/offline-cold-smoke.json'));a=p.parse_args();server(a.port) if a.serve_guarded else smoke(a.out)
