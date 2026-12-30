"""Three order-alternated fresh-process pairs for public-layer and route performance.
Baseline directory must be the earlier exact authorized ZIP/public-source checkout
with private data; compare identical database SHA and semantic response hashes.
"""
from pathlib import Path
import argparse,hashlib,json,math,socket,statistics,subprocess,sys,threading,time
import httpx
from experiments.runtime_profile import rss,pct


def digest(value):return hashlib.sha256(json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(',',':'),allow_nan=False).encode()).hexdigest()


def arm(root,label,out):
    db_sha=hashlib.sha256((root/'data/processed/emergency_data.gpkg').read_bytes()).hexdigest()
    with socket.socket() as s:s.bind(('127.0.0.1',0));port=s.getsockname()[1]
    start=time.perf_counter();log=(out/(label+'.log')).open('w',encoding='utf8')
    proc=subprocess.Popen([sys.executable,'-m','uvicorn','backend.app.main:app','--host','127.0.0.1','--port',str(port)],cwd=root,stdout=log,stderr=subprocess.STDOUT)
    done=threading.Event();samples=[]
    def sample():
        while not done.is_set():
            v=rss(proc.pid)
            if v is not None:samples.append(v)
            done.wait(.075)
    mon=threading.Thread(target=sample,daemon=True);mon.start();c=httpx.Client(base_url=f'http://127.0.0.1:{port}',trust_env=False,timeout=90)
    def timed(fn,n):
        latency=[];response=None
        for _ in range(n):
            t=time.perf_counter();response=fn();latency.append((time.perf_counter()-t)*1000);response.raise_for_status()
        return {'n':n,'first_ms':latency[0],'warm_median_ms':statistics.median(latency[1:]) if n>1 else None,'median_ms':statistics.median(latency),'p95_ms':pct(latency,.95) if n>=10 else None,'bytes':len(response.content)},response.json()['data']
    try:
        for _ in range(240):
            try:
                if c.get('/healthz',timeout=1).status_code==200:break
            except httpx.HTTPError:pass
            if proc.poll() is not None:raise RuntimeError('server process exited during cold init')
            time.sleep(.125)
        else:raise RuntimeError('no health ready')
        ready=(time.perf_counter()-start)*1000;load=rss(proc.pid);m=c.get('/api/v1/network/meta').json()['data'];d=m['demo']['drive'];req={'origin':d['origin'],'destination':d['destination'],'algorithm':'both'}
        cases={};cases['roads'],x=timed(lambda:c.get('/api/v1/network/roads?network_mode=drive'),5);road_dig=digest(x)
        cases['population'],x=timed(lambda:c.get('/api/v1/network/population'),5);pop_dig=digest(x)
        cases['route'],x=timed(lambda:c.post('/api/v1/route/plan',json=req),12);time_s=x['summary']['network_time_s'];assert x['metrics']['cost_consistent']
        cases['closure'],x=timed(lambda:c.post('/api/v1/route/plan',json={**req,'blocked_segment_ids':[d['blocked_segment_id']]}),12);detour=x['summary']['network_time_s'];assert x['metrics']['cost_consistent'] and detour>time_s
        hosp=next(f['properties']['fac_id'] for f in m['facilities_geojson']['features'] if f['properties']['fac_type']=='hospital' and f['properties']['drive_node_id'] is not None)
        iq={'facility_id':hosp,'network_mode':'drive','direction':'outbound','thresholds_sec':[300,600,900]}
        cases['iso_full'],x=timed(lambda:c.post('/api/v1/service-area/isochrone',json=iq),1);iso_dig=digest([x['statistics'],x['isochrones_geojson'],x['reachable_edges_geojson']]);base_iso_stats=digest([x['statistics'],x['isochrones_geojson']])
        if label.endswith('-B'):
            cases['iso_light'],x=timed(lambda:c.post('/api/v1/service-area/isochrone',json={**iq,'include_reachable_edges':False}),1);assert not x['reachable_edges_included'] and digest([x['statistics'],x['isochrones_geojson']])==base_iso_stats
        return {'arm':label,'database_sha256':db_sha,'ready_ms':ready,'rss_ready_mib':load,'rss_peak_mib':max(samples) if samples else None,'rss_end_mib':rss(proc.pid),'roads_semantic_sha256':road_dig,'population_semantic_sha256':pop_dig,'iso_semantic_sha256':iso_dig,'route_time_s':time_s,'detour_time_s':detour,'cases':cases}
    finally:
        c.close();done.set();mon.join(1);proc.terminate()
        try:proc.wait(8)
        except subprocess.TimeoutExpired:proc.kill();proc.wait()
        log.close()


def main(a,b,out,pairs):
    out.mkdir(parents=True,exist_ok=True);allpairs=[];ratio={}
    for i in range(1,pairs+1):
        res={}
        # Alternate process order; no overlapping server runs; fixed graph and route.
        for flavor,root in ([('A',a),('B',b)] if i%2 else [('B',b),('A',a)]):
            tag=f'pair{i}-{flavor}';res[flavor]=arm(root,tag,out);print(tag,'complete',flush=True)
        x,y=res['A'],res['B']
        for k in ('database_sha256','roads_semantic_sha256','population_semantic_sha256','iso_semantic_sha256','route_time_s','detour_time_s'):assert x[k]==y[k],f'{k} changed'
        allpairs.append({'pair':i,'order':'AB' if i%2 else 'BA','baseline':x,'optimized':y})
        for k in ('roads','population','route','closure','iso_full'):
            key='warm_median_ms' if k in ('roads','population') else 'median_ms';ratio.setdefault(k,[]).append(y['cases'][k][key]/x['cases'][k][key])
        (out/'paired_summary.json').write_text(json.dumps({'pairs':allpairs,'paired_median_ratio_B_over_A':{k:statistics.median(v) for k,v in ratio.items()},'all_semantic_outputs_match':True,'method':'Alternate A/B process order; warm static-layer medians exclude first request; server startup and peak RSS reported, not a production SLA.'},indent=2)+'\n',encoding='utf8')
    print('ratios B/A', {k:statistics.median(v) for k,v in ratio.items()})

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--baseline',type=Path,required=True);p.add_argument('--optimized',type=Path,default=Path('.'));p.add_argument('--out',type=Path,required=True);p.add_argument('--pairs',type=int,default=3,choices=(1,2,3));a=p.parse_args();main(a.baseline.resolve(),a.optimized.resolve(),a.out.resolve(),a.pairs)
