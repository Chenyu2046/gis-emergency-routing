"""Bounded real-data local HTTP performance diagnostic, not a production SLA.
Starts a fresh loopback-only Uvicorn; reports actual CPU platform, response sizes,
latency and Linux server RSS. Public JSON omits all private geographic IDs.
"""
from __future__ import annotations
import argparse,concurrent.futures,hashlib,json,math,os,platform,socket,statistics,subprocess,sys,threading,time
from pathlib import Path
import httpx


def rss(pid):
    try:
        with open(f'/proc/{pid}/status') as f:
            for row in f:
                if row.startswith('VmRSS:'):return int(row.split()[1])/1024
    except (FileNotFoundError,PermissionError):pass
    return None


def pct(a,q):
    z=sorted(a);i=(len(z)-1)*q;k=int(i);return z[k]+(z[min(k+1,len(z)-1)]-z[k])*(i-k)


def measure(function,n):
    rows=[]
    for _ in range(n):
        t=time.perf_counter();response=function();dt=(time.perf_counter()-t)*1000
        response.raise_for_status();rows.append({'elapsed_ms':dt,'bytes':len(response.content)})
    a=[r['elapsed_ms'] for r in rows]
    return {'n':n,'min_ms':min(a),'median_ms':statistics.median(a),'p95_ms':pct(a,.95) if n>=10 else None,'max_ms':max(a),'response_bytes_min':min(r['bytes'] for r in rows),'response_bytes_max':max(r['bytes'] for r in rows)}


def main(out,heavy):
    with socket.socket() as s:s.bind(('127.0.0.1',0));port=s.getsockname()[1]
    root=Path.cwd();out.parent.mkdir(parents=True,exist_ok=True)
    log=out.with_suffix('.server.log').open('w',encoding='utf8')
    t=time.perf_counter();proc=subprocess.Popen([sys.executable,'-m','uvicorn','backend.app.main:app','--host','127.0.0.1','--port',str(port)],cwd=root,stdout=log,stderr=subprocess.STDOUT)
    stop=threading.Event();samples=[]
    def monitor():
        while not stop.is_set():
            v=rss(proc.pid)
            if v is not None:samples.append(v)
            stop.wait(.075)
    thread=threading.Thread(target=monitor,daemon=True);thread.start();base=f'http://127.0.0.1:{port}';c=httpx.Client(base_url=base,timeout=180,trust_env=False)
    try:
        for _ in range(240):
            try:
                z=c.get('/healthz',timeout=1)
                if z.status_code==200:break
            except httpx.HTTPError:pass
            if proc.poll() is not None:raise RuntimeError('server exited before readiness')
            time.sleep(.125)
        else:raise RuntimeError('server not ready')
        ready=(time.perf_counter()-t)*1000;loaded=rss(proc.pid);m=c.get('/api/v1/network/meta').json()['data'];demo=m['demo']['drive'];req={'origin':demo['origin'],'destination':demo['destination'],'algorithm':'both'}
        variants=[req,{**req,'blocked_segment_ids':[demo['blocked_segment_id']]},{**req,'damage_segment_factors':{str(demo['blocked_segment_id']):.5}}]
        expect=[c.post('/api/v1/route/plan',json=q).json()['data'] for q in variants]
        cases={}
        cases['route_both_steady']=measure(lambda:c.post('/api/v1/route/plan',json=req),24)
        cases['route_blockage']=measure(lambda:c.post('/api/v1/route/plan',json=variants[1]),12)
        cases['roads_drive_full']=measure(lambda:c.get('/api/v1/network/roads?network_mode=drive'),3)
        cases['population_full']=measure(lambda:c.get('/api/v1/network/population'),3)
        hospital=next(f['properties']['fac_id'] for f in m['facilities_geojson']['features'] if f['properties']['fac_type']=='hospital' and f['properties']['drive_node_id'] is not None)
        candidate=next(f['properties']['fac_id'] for f in m['facilities_geojson']['features'] if f['properties']['selection_eligible'])
        cases['iso_outbound_5_10_15']=measure(lambda:c.post('/api/v1/service-area/isochrone',json={'facility_id':hospital,'network_mode':'drive','direction':'outbound','thresholds_sec':[300,600,900]}),3)
        cases['iso_outbound_ui_light']=measure(lambda:c.post('/api/v1/service-area/isochrone',json={'facility_id':hospital,'network_mode':'drive','direction':'outbound','thresholds_sec':[300,600,900],'include_reachable_edges':False}),3)
        cases['iso_inbound_5_10_15']=measure(lambda:c.post('/api/v1/service-area/isochrone',json={'facility_id':candidate,'network_mode':'walk','direction':'inbound','thresholds_sec':[300,600,900]}),3)
        cases['mclp_k3_10min_full']=measure(lambda:c.post('/api/v1/siting/mclp',json={'k':3,'service_threshold_sec':600}),5)
        if heavy:
            cases['mclp_k37_20min_stats']=measure(lambda:c.post('/api/v1/siting/mclp',json={'k':37,'service_threshold_sec':1200,'include_geometries':False,'include_demands':False}),3)
            cases['mclp_k10_20min_full']=measure(lambda:c.post('/api/v1/siting/mclp',json={'k':10,'service_threshold_sec':1200}),1)
        def parallel(i):
            t=time.perf_counter();x=c.post('/api/v1/route/plan',json=variants[i%3]);dt=(time.perf_counter()-t)*1000;x.raise_for_status();a=x.json()['data'];b=expect[i%3]
            assert a['scenario_version']==b['scenario_version'] and a['reachable']==b['reachable'] and a['summary']['edge_ids']==b['summary']['edge_ids']
            assert math.isclose(a['summary']['network_time_s'],b['summary']['network_time_s'],abs_tol=1e-8)
            return dt
        q=time.perf_counter();n=36
        with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:d=list(pool.map(parallel,range(n)))
        elapsed=time.perf_counter()-q;cases['route_concurrent_mixed']={'n':n,'clients':6,'median_ms':statistics.median(d),'p95_ms':pct(d,.95),'max_ms':max(d),'requests_per_second':n/elapsed,'scenario_isolation_all_pass':True}
        result={'platform':platform.platform(),'python':sys.version.split()[0],'cpu_count':os.cpu_count(),'dataset_version':m['dataset_version'],'database_sha256':hashlib.sha256((root/'data/processed/emergency_data.gpkg').read_bytes()).hexdigest(),'method':'Fresh locally bound Uvicorn process; actual local HTTP JSON/GeoJSON responses; sequential except mixed route concurrency; P95 only >=10 samples, Linux process RSS sampled at 75ms. No geographic identifiers; no production SLA.', 'server_ready_ms':ready,'rss_loaded_mib':loaded,'rss_peak_sampled_mib':max(samples) if samples else None,'rss_end_mib':rss(proc.pid),'cases':cases}
        out.write_text(json.dumps(result,indent=2,ensure_ascii=False)+'\n',encoding='utf8');print(json.dumps(result,indent=2,ensure_ascii=False),flush=True)
    finally:
        c.close();stop.set();thread.join(2);proc.terminate()
        try:proc.wait(5)
        except subprocess.TimeoutExpired:proc.kill();proc.wait()
        log.close()

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--out',type=Path,required=True);p.add_argument('--heavy',action='store_true');a=p.parse_args();main(a.out,a.heavy)
