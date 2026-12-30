"""Compare actual service HTTP transfer of original P8 and optimized P9.
Uses exact authorized P8 private bundle, same graph database, local services only.
"""
from __future__ import annotations
import argparse,hashlib,json,math,socket,subprocess,sys,tempfile,threading,time,zipfile
from pathlib import Path
import httpx
from experiments.runtime_profile import rss


def arm(root,label,logs,compress):
    with socket.socket() as s:s.bind(('127.0.0.1',0));port=s.getsockname()[1]
    uri=f'http://127.0.0.1:{port}';start=time.perf_counter();done=threading.Event();samples=[]
    with (logs/(label+'.server.log')).open('w') as f:
        proc=subprocess.Popen([sys.executable,'-m','uvicorn','backend.app.main:app','--host','127.0.0.1','--port',str(port)],cwd=root,stdout=f,stderr=subprocess.STDOUT)
        def monitor():
            while not done.is_set():
                v=rss(proc.pid)
                if v is not None:samples.append(v)
                done.wait(.075)
        t=threading.Thread(target=monitor,daemon=True);t.start();c=httpx.Client(base_url=uri,trust_env=False,timeout=180)
        def get(name,path,method='GET',body=None,encoding='identity'):
            began=time.perf_counter();headers={'Accept-Encoding':encoding}
            resp=c.get(path,headers=headers) if method=='GET' else c.post(path,json=body,headers=headers)
            elapsed=(time.perf_counter()-began)*1000;resp.raise_for_status()
            return {'case':name,'elapsed_ms':elapsed,'decoded_json_bytes':len(resp.content),'wire_body_bytes':int(resp.headers['content-length']),'content_encoding':resp.headers.get('content-encoding','identity'),'decoded_sha256':hashlib.sha256(resp.content).hexdigest()},resp.json()['data']
        try:
            for _ in range(240):
                try:
                    if c.get('/healthz',timeout=1).status_code==200:break
                except httpx.HTTPError:pass
                if proc.poll() is not None:raise RuntimeError('local test service exited')
                time.sleep(.125)
            else:raise RuntimeError('local test service not ready')
            ready=(time.perf_counter()-start)*1000
            results={};data={}
            for name,path in [('meta','/api/v1/network/meta'),('roads','/api/v1/network/roads?network_mode=drive'),('population','/api/v1/network/population')]:
                r,a=get(name+'_identity',path);g,b=get(name+'_gzip',path,encoding='gzip');assert a==b
                results[name]={'identity':r,'gzip':g}
                if compress:assert g['content_encoding']=='gzip' and g['wire_body_bytes']<r['wire_body_bytes']
                data[name+'_identity_sha256']=r['decoded_sha256']
                if name=='meta':m=a
                # Repeat warm gzip; compressed static byte cache should preserve body.
                if name in ('roads','population'):
                    w,z=get(name+'_gzip_warm',path,encoding='gzip');assert z==a;results[name]['warm_gzip']=w
            h=next(f['properties']['fac_id'] for f in m['facilities_geojson']['features'] if f['properties']['fac_type']=='hospital' and f['properties']['drive_node_id'] is not None)
            req={'facility_id':h,'network_mode':'drive','direction':'outbound','thresholds_sec':[300,600,900,1800,2700,3600],'include_reachable_edges':False}
            encoding='gzip' if compress else 'identity'
            g,v=get('six_level', '/api/v1/service-area/isochrone','POST',req,encoding)
            assert len(v['statistics'])==6 and len(v['isochrones_geojson']['features'])==6 and not v['reachable_edges_geojson']['features']
            results['six_level']={encoding:g}
            data['six_statistics']=[{k:x for k,x in row.items() if k!='area_km2'} for row in v['statistics']]
            data['six_visual_area_km2']=[row['area_km2'] for row in v['statistics']]
            if compress:
                assert g['content_encoding']=='gzip'
                identity,w=get('six_level_identity','/api/v1/service-area/isochrone','POST',req,'identity')
                assert v==w and g['decoded_sha256']==identity['decoded_sha256']
                results['six_level']['identity']=identity
            d=m['demo']['drive'];r={'origin':d['origin'],'destination':d['destination'],'algorithm':'both'}
            y,base=get('route','/api/v1/route/plan','POST',r,'gzip')
            _,after=get('closure','/api/v1/route/plan','POST',{**r,'blocked_segment_ids':[d['blocked_segment_id']]},'gzip')
            assert base['metrics']['cost_consistent'] and after['metrics']['cost_consistent'] and after['summary']['network_time_s']>base['summary']['network_time_s']
            data.update(baseline_route_time_s=base['summary']['network_time_s'],detour_route_time_s=after['summary']['network_time_s'])
            results['route']=y
            return {'label':label,'database_sha256':hashlib.sha256((root/'data/processed/emergency_data.gpkg').read_bytes()).hexdigest(),'static_and_route_verification':data,'cases':results,'peak_rss_mib':max(samples),'ready_ms':ready}
        finally:
            done.set();t.join(2);c.close();proc.terminate()
            try:proc.wait(15)
            except subprocess.TimeoutExpired:proc.kill();proc.wait()

def main():
    p=argparse.ArgumentParser();p.add_argument('--baseline-zip',type=Path,required=True);p.add_argument('--out',type=Path,default=Path('experiments/published/http_geometry_p9.json'));p.add_argument('--logs',type=Path,default=Path('docs/private/http-geometry-p9'));a=p.parse_args();a.logs.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='gis-p8-http-ab-') as d:
        with zipfile.ZipFile(a.baseline_zip) as z:
            assert all(not Path(f.filename).is_absolute() and '..' not in Path(f.filename).parts for f in z.infolist())
            z.extractall(d)
        baseline=Path(d)/'GIS_Plan5_Dujiangyan'
        # Fresh services, same actual database; one full HTTP observation each.
        x=arm(baseline,'P8_original',a.logs,False);print('A done',x['cases']['six_level'],flush=True)
        y=arm(Path.cwd(),'P9_optimized',a.logs,True);print('B done',y['cases']['six_level'],flush=True)
    assert x['database_sha256']==y['database_sha256']
    da=x['static_and_route_verification'];db=y['static_and_route_verification']
    for k in ('roads_identity_sha256','population_identity_sha256','six_statistics','baseline_route_time_s','detour_route_time_s'):assert da[k]==db[k],k
    # Visual geometry only is a bounded approximation; exact cost/line results
    # and geometric proximity independently checked by isochrone_visual_ab.
    max_area_rel=max(abs(u-v)/max(u,v,1e-9) for u,v in zip(da['six_visual_area_km2'],db['six_visual_area_km2']))
    assert max_area_rel<=5e-6
    a0=x['cases']['six_level']['identity'];b0=y['cases']['six_level']['identity'];b1=y['cases']['six_level']['gzip']
    result={'status':'PASS','same_database_and_exact_network_stats':True,'gzip_identity_decoded_equivalence':True,'max_visual_area_relative_difference':max_area_rel,'baseline':x,'optimized':y,'six_level_wire_reduction_percent':100*(1-b1['wire_body_bytes']/a0['wire_body_bytes']),'six_level_decoded_change_percent':100*(b0['decoded_json_bytes']/a0['decoded_json_bytes']-1),'claim_boundary':'Single fresh process observation per HTTP arm, gzip wire body length from Content-Length. Decoded geometry may be larger; does not assert a production SLA. Independent geometry A/B tests bound display differences.'}
    a.out.write_text(json.dumps(result,indent=2)+'\n', encoding='utf-8');print(json.dumps(result,indent=2))
if __name__=='__main__':main()
