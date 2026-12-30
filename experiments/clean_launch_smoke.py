"""Actually install the minimal runtime in a new Linux environment and run the packaged launcher.
Downloads public Python wheels only. Copies authorized local processed data into a temporary
private directory, never uploads data. No development dependencies or inherited site-packages.
"""
from __future__ import annotations
import argparse,hashlib,json,math,os,shutil,signal,subprocess,tempfile,time,urllib.request,socket
from pathlib import Path

def run(out,log):
    src=Path.cwd();out.parent.mkdir(parents=True,exist_ok=True);log.parent.mkdir(parents=True,exist_ok=True)
    if not (src/'data/processed/emergency_data.gpkg').is_file():raise FileNotFoundError('authorized real database is required')
    with tempfile.TemporaryDirectory(prefix='gis-clean-runtime 中文 空格-') as tmp:
        root=Path(tmp)
        for d in ('backend/app','data/processed','data/private_input','frontend/dist','scripts','config'):
            if not (src/d).is_dir():continue
            shutil.copytree(src/d,root/d,ignore=shutil.ignore_patterns('__pycache__','*.pyc'))
        for f in ('backend/__init__.py','requirements-runtime-lock.txt','requirements-lock.txt','start_demo.sh'):
            p=root/f;p.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(src/f,p)
        # No source raw dataset needs to be rebuilt for the preprocessed demo.
        assert not (root/'data/raw').exists() and not (root/'.venv').exists()
        with socket.socket() as s:
            try:s.bind(('127.0.0.1',8000))
            except OSError as e:raise RuntimeError('required local demo port is already in use') from e
        env=os.environ.copy()
        for k in ('PYTHONPATH','PYTHONHOME','VIRTUAL_ENV','PIP_EXTRA_INDEX_URL','PIP_FIND_LINKS','PIP_NO_INDEX'):env.pop(k,None)
        env.update(PYTHONNOUSERSITE='1',PIP_INDEX_URL='https://pypi.org/simple',PIP_CONFIG_FILE=os.devnull,PIP_NO_CACHE_DIR='1',PIP_DISABLE_PIP_VERSION_CHECK='1',PROJ_NETWORK='OFF')
        opener=urllib.request.build_opener(urllib.request.ProxyHandler({}))
        def read(path,body=None):
            req=urllib.request.Request('http://127.0.0.1:8000'+path,data=None if body is None else json.dumps(body).encode(),headers={} if body is None else {'Content-Type':'application/json'})
            with opener.open(req,timeout=90) as f:return f.read(),dict(f.headers)
        def get(path,body=None):return json.loads(read(path,body)[0])['data']
        began=time.perf_counter()
        with log.open('w',encoding='utf-8') as f:
            process=subprocess.Popen(['bash','start_demo.sh'],cwd=root,env=env,stdout=f,stderr=subprocess.STDOUT,start_new_session=True)
            try:
                for _ in range(300):
                    try:
                        if get('/healthz')['state']=='ready':break
                    except (OSError,ValueError,KeyError):pass
                    if process.poll() is not None:raise RuntimeError(f'clean launcher exited {process.returncode}')
                    time.sleep(1)
                else:raise RuntimeError('clean runtime launcher readiness timed out')
                ready_ms=(time.perf_counter()-began)*1000
                python=root/'.venv/bin/python';assert python.is_file()
                check=subprocess.run([str(python),'-m','pip','check'],capture_output=True,text=True,env=env,cwd=root)
                assert check.returncode==0,check.stdout+check.stderr
                versions=json.loads(subprocess.check_output([str(python),'-c',"import importlib.metadata as m,sys,json;print(json.dumps({'isolated':sys.prefix != sys.base_prefix,'packages':{d.metadata['Name'].lower():d.version for d in m.distributions()}}))"],env=env,cwd=root))
                assert versions['isolated'] and not set(versions['packages'])&{'pytest','httpx','matplotlib','osmium','playwright','python-pptx','python-docx'}
                m=get('/api/v1/network/meta');assert m['available_candidate_count']==37
                index,_=read('/');assert b'index-' in index
                assert len(get('/api/v1/network/roads?network_mode=drive')['features'])==16947
                assert len(get('/api/v1/network/population')['features'])==11096
                assert read('/api/v1/network/terrain/slope')[1]['content-type']=='image/png'
                water_check=[]
                if m.get('water_reference',{}).get('available'):
                    im,headers=read('/api/v1/network/water-reference')
                    assert headers['content-type']=='image/png' and hashlib.sha256(im).hexdigest()==m['water_reference']['png_sha256'] and m['water_reference']['risk_rule_use'] is False
                    water_check=['jrc_water_occurrence']

                history_checks=[]
                if m.get('ground_failure_reference',{}).get('available'):
                    hf=get('/api/v1/network/ground-failure-reference');hd=hf['demo']
                    assert len(hf['feature_collection']['features'])==430 and len(hd['blocked_segment_ids'])==90
                    hr={'origin':hd['origin'],'destination':hd['destination'],'algorithm':'both'}
                    h0=get('/api/v1/route/plan',hr);h1=get('/api/v1/route/plan',{**hr,'blocked_segment_ids':hd['blocked_segment_ids']})
                    assert h0['metrics']['cost_consistent'] and h1['metrics']['cost_consistent'] and math.isclose(h0['summary']['network_time_s'],1367.6685752495937,abs_tol=1e-7) and math.isclose(h1['summary']['network_time_s'],3738.181753592891,abs_tol=1e-7)
                    history_checks=['usgs_historical_inventory','usgs_history_demo_baseline','usgs_history_explicit_simulation']
                candidate_checks=[]
                if m.get('candidate_review',{}).get('available'):
                    cr=get('/api/v1/network/candidate-review');assert len(cr['feature_collection']['features'])==44
                    pp=m['candidate_review']['policies'];assert [p['count'] for p in pp]==[37,32,36,29]
                    cs=get('/api/v1/siting/mclp',{'candidate_ids':pp[-1]['candidate_ids'],'k':6,'service_threshold_sec':900,'include_geometries':False,'include_demands':False})
                    assert cs['available_candidate_count']==29 and math.isclose(cs['coverage_rate_pct'],23.207379700905243,abs_tol=1e-8) and math.isclose(cs['total_population'],m['population']['population_total'],abs_tol=1e-7)
                    candidate_checks=['candidate_review_actual_44','explicit_strict_candidate_siting']
                d=m['demo']['drive'];req={'origin':d['origin'],'destination':d['destination'],'algorithm':'both'}
                a=get('/api/v1/route/plan',req);b=get('/api/v1/route/plan',{**req,'blocked_segment_ids':[d['blocked_segment_id']]})
                assert a['reachable'] and a['metrics']['cost_consistent'] and b['summary']['network_time_s']>a['summary']['network_time_s']
                cand=next(f['properties']['fac_id'] for f in m['facilities_geojson']['features'] if f['properties']['selection_eligible'])
                iso=get('/api/v1/service-area/isochrone',{'facility_id':cand,'thresholds_sec':[300,600,900],'include_reachable_edges':False});assert len(iso['statistics'])==3
                opt=get('/api/v1/siting/mclp',{'k':3,'service_threshold_sec':600,'include_geometries':False,'include_demands':False});assert math.isclose(opt['coverage_rate_pct'],7.269676972088221,abs_tol=1e-9)
                result={'status':'PASS','host':'Linux CPU x86_64 CPython 3.12','fresh_environment_no_inherited_site_packages':True,'unicode_and_space_install_path_verified':True,'source_raw_not_present':True,'dev_dependencies_absent':True,'install_and_start_ready_ms':ready_ms,'pip_check':check.stdout.strip(),'installed_distributions':versions['packages'],'database_sha256':hashlib.sha256((root/'data/processed/emergency_data.gpkg').read_bytes()).hexdigest(),'route_time_s':a['summary']['network_time_s'],'detour_time_s':b['summary']['network_time_s'],'coverage_pct':opt['coverage_rate_pct'],'actual_http_checks':['health','index','meta','roads','population','terrain_slope','route','detour','isochrone','siting']+water_check+history_checks+candidate_checks,'claim_boundary':'Actual clean Linux first-install and launcher, no Windows hardware execution; public PyPI was used for dependency installation.'}
                out.write_text(json.dumps(result,indent=2)+'\n', encoding='utf-8');print(json.dumps(result,indent=2))
            finally:
                try:os.killpg(process.pid,signal.SIGTERM)
                except ProcessLookupError:pass
                try:process.wait(15)
                except subprocess.TimeoutExpired:os.killpg(process.pid,signal.SIGKILL);process.wait()

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--out',type=Path,default=Path('experiments/published/clean_linux_runtime.json'));p.add_argument('--log',type=Path,default=Path('docs/private/clean-linux-runtime-p8.log'));a=p.parse_args();run(a.out,a.log)
