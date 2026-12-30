"""Mixed real HTTP workload and resource observation for the local teaching server.
This is not a production throughput or emergency-response SLA.
"""
from __future__ import annotations
import argparse,concurrent.futures,hashlib,json,math,os,socket,statistics,subprocess,sys,threading,time
from pathlib import Path
import httpx
from experiments.runtime_profile import rss,pct


def stable(v):
    if isinstance(v,dict):return {k:stable(x) for k,x in v.items() if k not in ('elapsed_ms',)}
    if isinstance(v,list):return [stable(x) for x in v]
    return v


def fingerprint(obj):
    return hashlib.sha256(json.dumps(stable(obj),sort_keys=True,separators=(',',':'),allow_nan=False).encode()).hexdigest()


def resources(pid):
    f=Path('/proc')/str(pid)
    try:
        status={x.split(':',1)[0]:x.split(':',1)[1].strip() for x in (f/'status').read_text(encoding='utf-8').splitlines() if ':' in x}
        return {'rss_mib':rss(pid),'fds':len(list((f/'fd').iterdir())),'threads':int(status['Threads'])}
    except (OSError,KeyError,ValueError):
        return {'rss_mib':rss(pid),'fds':None,'threads':None}


def run(cycles,workers,output,raw):
    output.parent.mkdir(parents=True,exist_ok=True);raw.parent.mkdir(parents=True,exist_ok=True)
    with socket.socket() as s:s.bind(('127.0.0.1',0));port=s.getsockname()[1]
    uri=f'http://127.0.0.1:{port}';log=raw.with_suffix('.server.log')
    done=threading.Event();samples=[];records=[];root=Path.cwd()
    with log.open('w') as f:
        began=time.perf_counter();proc=subprocess.Popen([sys.executable,'-m','uvicorn','backend.app.main:app','--host','127.0.0.1','--port',str(port)],cwd=root,stdout=f,stderr=subprocess.STDOUT)
        def monitor():
            while not done.is_set():
                value=resources(proc.pid)
                if value['rss_mib'] is not None:samples.append({'t_s':time.perf_counter()-began,**value})
                done.wait(.2)
        mon=threading.Thread(target=monitor,daemon=True);mon.start()
        c=httpx.Client(base_url=uri,trust_env=False,timeout=120)
        phases={}
        try:
            for _ in range(240):
                try:
                    if c.get('/healthz',timeout=1).status_code==200:break
                except httpx.HTTPError:pass
                if proc.poll() is not None:raise RuntimeError('server exited')
                time.sleep(.125)
            else:raise RuntimeError('server not ready')
            phases['ready']={'ms':(time.perf_counter()-began)*1000,**resources(proc.pid)}
            m=c.get('/api/v1/network/meta').json()['data']
            d=m['demo']['drive'];w=m['demo']['walk'];req={'origin':d['origin'],'destination':d['destination'],'algorithm':'both'}
            q={'k':3,'service_threshold_sec':600,'include_geometries':False,'include_demands':False}
            cand=next(f['properties']['fac_id'] for f in m['facilities_geojson']['features'] if f['properties']['selection_eligible'])
            hospital=next(f['properties']['fac_id'] for f in m['facilities_geojson']['features'] if f['properties']['fac_type']=='hospital' and f['properties']['drive_node_id'] is not None)
            cases={
                'roads_drive':('GET','/api/v1/network/roads?network_mode=drive',None,200),
                'roads_walk':('GET','/api/v1/network/roads?network_mode=walk',None,200),
                'population':('GET','/api/v1/network/population',None,200),
                'route_base':('POST','/api/v1/route/plan',req,200),
                'route_closure':('POST','/api/v1/route/plan',{**req,'blocked_segment_ids':[d['blocked_segment_id']]},200),
                'route_damage':('POST','/api/v1/route/plan',{**req,'damage_segment_factors':{str(d['blocked_segment_id']):.5}},200),
                'route_walk':('POST','/api/v1/route/plan',{'origin':w['origin'],'destination':w['destination'],'algorithm':'both','network_mode':'walk'},200),
                'iso_inbound_light':('POST','/api/v1/service-area/isochrone',{'facility_id':cand,'thresholds_sec':[180,300,600],'include_reachable_edges':False},200),
                'iso_outbound_light':('POST','/api/v1/service-area/isochrone',{'facility_id':hospital,'network_mode':'drive','direction':'outbound','thresholds_sec':[180,300],'include_reachable_edges':False},200),
                'siting':('POST','/api/v1/siting/mclp',q,200),
                'compare':('POST','/api/v1/scenario/compare',{'route_request':req,'siting_request':q,'blocked_segment_ids':[d['blocked_segment_id']]},200),
                'invalid':('POST','/api/v1/route/plan',{**req,'origin':{'lon':0,'lat':0}},400)}
            def call(client,name):
                method,path,body,http=cases[name];t=time.perf_counter()
                r=client.get(path) if method=='GET' else client.post(path,json=body)
                elapsed=(time.perf_counter()-t)*1000
                assert r.status_code==http,(name,r.status_code,r.text[:180])
                ans=r.json()
                if name.startswith('route_'):
                    assert ans['data']['reachable'] and ans['data']['metrics']['cost_consistent']
                if name.startswith('iso_'):
                    assert not ans['data']['reachable_edges_included']
                if name in ('siting','compare'):
                    v=ans['data'] if name=='siting' else ans['data']['siting']['reselected']
                    assert math.isclose(v['coverage_rate_pct'],7.269676972088221,abs_tol=1e-9)
                if name=='invalid':assert ans['code']==4001
                return {'case':name,'elapsed_ms':elapsed,'bytes':len(r.content),'wire_bytes':int(r.headers.get('content-length',len(r.content))),'content_encoding':r.headers.get('content-encoding','identity'),'fingerprint':fingerprint(ans),'http_status':r.status_code},ans
            expected={}
            idle={}
            for name in cases:
                r,ans=call(c,name);expected[name]=r['fingerprint'];idle[name]=r['elapsed_ms']
            phases['warmed']={'elapsed_s':time.perf_counter()-began,**resources(proc.pid)}
            # Every cycle includes all request types, with a bounded number of clients.
            tasks=list(cases)*cycles;start=time.perf_counter();mixed_start_s=start-began
            tls=threading.local();clients=[];clients_lock=threading.Lock()
            def worker(name):
                if not hasattr(tls,'client'):
                    tls.client=httpx.Client(base_url=uri,trust_env=False,timeout=120)
                    with clients_lock:clients.append(tls.client)
                rec,ans=call(tls.client,name);rec['semantic_equal']=rec['fingerprint']==expected[name]
                if not rec['semantic_equal']:raise RuntimeError(f'wrong result or cross-request scenario contamination: {name}')
                return rec
            try:
                with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as pool:
                    for j,rec in enumerate(pool.map(worker,tasks),1):
                        records.append(rec)
                        if j%len(cases)==0:print('complete cycle',j//len(cases),'/',cycles,flush=True)
            finally:
                for client in clients:client.close()
            mixed_sec=time.perf_counter()-start;mixed_end_s=time.perf_counter()-began
            phases['after_mixed']={'elapsed_s':mixed_end_s,**resources(proc.pid)}
            mixed_samples=[x for x in samples if mixed_start_s<=x['t_s']<=mixed_end_s]
            quarter=max(1,len(mixed_samples)//4)
            def window(ys):
                return {k:{'median':statistics.median([x[k] for x in ys if x[k] is not None]),'max':max(x[k] for x in ys if x[k] is not None)} for k in ('rss_mib','fds','threads') if any(x[k] is not None for x in ys)}
            plateau={'first_quarter':window(mixed_samples[:quarter]),'last_quarter':window(mixed_samples[-quarter:]),'samples_n':len(mixed_samples)}
            # Explicit largest supported selection count / time threshold.
            t=time.perf_counter();high=c.post('/api/v1/siting/mclp',json={'k':37,'service_threshold_sec':3600,'include_geometries':False,'include_demands':False});high_ms=(time.perf_counter()-t)*1000
            assert high.status_code==200;h=high.json()['data'];assert len(h['selected_facilities'])==37 and not h['service_area_geometries_included'] and h['coverage_rate_pct']>=7.269676972088221
            # All six supported thresholds through the maximum, optional raw edge-line output omitted;
            # result still has actual network statistics and a filled isochrone.
            t=time.perf_counter();large=c.post('/api/v1/service-area/isochrone',json={'facility_id':hospital,'direction':'outbound','network_mode':'drive','thresholds_sec':[300,600,900,1800,2700,3600],'include_reachable_edges':False});large_ms=(time.perf_counter()-t)*1000
            assert large.status_code==200;l=large.json()['data'];stats=l['statistics'];assert [z['threshold_sec'] for z in stats]==[300,600,900,1800,2700,3600] and len(l['isochrones_geojson']['features'])==6 and not l['reachable_edges_included']
            assert all(stats[i]['reachable_nodes']<=stats[i+1]['reachable_nodes'] and stats[i]['area_km2']<=stats[i+1]['area_km2']+1e-8 for i in range(5))
            # Re-check baseline after all mixed and high workloads. Wait for a bounded
            # idle interval to distinguish retained allocator pages from in-flight work.
            r,_=call(c,'route_base');assert r['fingerprint']==expected['route_base'];time.sleep(8)
            phases['quiescent']={'elapsed_s':time.perf_counter()-began,**resources(proc.pid)}
            summary={}
            for name in cases:
                arr=[z['elapsed_ms'] for z in records if z['case']==name]
                summary[name]={'n':len(arr),'idle_ms_single':idle[name],'mixed_latency_ms_p50':statistics.median(arr),'mixed_latency_ms_p95':pct(arr,.95),'max_ms':max(arr),'median_decoded_response_bytes':statistics.median([z['bytes'] for z in records if z['case']==name]),'median_wire_response_bytes':statistics.median([z['wire_bytes'] for z in records if z['case']==name])}
            peaks={k:max((x[k] for x in samples if x[k] is not None),default=None) for k in ('rss_mib','fds','threads')}
            result={'status':'PASS','database_sha256':hashlib.sha256(Path('data/processed/emergency_data.gpkg').read_bytes()).hexdigest(),'cycles':cycles,'workers':workers,'mixed_actual_requests':len(records),'mixed_duration_s':mixed_sec,'mixed_throughput_req_s':len(records)/mixed_sec,'all_semantic_results_equal_to_idle_reference':True,'logic_invariant_baseline_restored_after_stress':True,'process_resources':phases,'mixed_phase_resource_windows':plateau,'peak':peaks,'latency_by_case':summary,'largest_supported_siting_stats':{'k':37,'threshold_sec':3600,'coverage_rate_pct':h['coverage_rate_pct'],'elapsed_ms':high_ms,'response_bytes':len(high.content),'wire_response_bytes':int(high.headers.get('content-length',len(high.content))),'content_encoding':high.headers.get('content-encoding','identity')},'six_level_max_isochrone_threshold':{'threshold_sec':3600,'levels':6,'statistics':l['statistics'],'elapsed_ms':large_ms,'response_bytes':len(large.content),'wire_response_bytes':int(large.headers.get('content-length',len(large.content))),'content_encoding':large.headers.get('content-encoding','identity')},'claim_boundary':'Real local single-process course workload. No production, physical Windows or indefinite leak-free guarantee. Peak includes a max-threshold service area; post-warm RSS may retain allocator pages.'}
            # Never include actual geo identifiers or coordinates in public result.
            output.write_text(json.dumps(result,indent=2)+'\n', encoding='utf-8');print(json.dumps(result,indent=2),flush=True)
        finally:
            done.set();mon.join(2);c.close();proc.terminate()
            try:proc.wait(15)
            except subprocess.TimeoutExpired:proc.kill();proc.wait()
            raw.write_text(json.dumps({'measurements':records,'resource_samples':samples},indent=2)+'\n', encoding='utf-8')

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--cycles',type=int,default=10);p.add_argument('--workers',type=int,default=4);p.add_argument('--out',type=Path,default=Path('experiments/published/endurance_p8.json'));p.add_argument('--raw',type=Path,default=Path('docs/private/endurance_p8_raw.json'));a=p.parse_args();run(a.cycles,a.workers,a.out,a.raw)
