"""Verify exact Windows x64 CPython 3.12 wheel corpus, target dependency closure and optional PyPI SHA.
This is not a physical Windows execution test. Network optional for published digest verification.
"""
from __future__ import annotations
import argparse,base64,csv,hashlib,io,json,zipfile,urllib.request,concurrent.futures
from email.parser import BytesParser
from pathlib import Path
from packaging.requirements import Requirement
from packaging.utils import canonicalize_name,parse_wheel_filename
from packaging.markers import default_environment
from packaging.tags import cpython_tags,compatible_tags
from scripts.check_runtime_dependencies import parse_lock

ENV=default_environment()
ENV.update(os_name='nt',sys_platform='win32',platform_system='Windows',platform_machine='AMD64',platform_release='10',platform_version='10.0.19045',implementation_name='cpython',python_version='3.12',python_full_version='3.12.16',implementation_version='3.12.16',platform_python_implementation='CPython',extra='')
TAGS=set(cpython_tags((3,12),platforms=['win_amd64']))|set(compatible_tags((3,12),interpreter='cp312',platforms=['win_amd64']))

def check_wheel(p):
    name,version,build,tags=parse_wheel_filename(p.name)
    assert tags&TAGS,f'wheel not compatible with target: {p.name}'
    with p.open('rb') as f:sha=hashlib.file_digest(f,'sha256').hexdigest()
    with zipfile.ZipFile(p) as z:
        assert z.testzip() is None,p.name
        files=z.namelist()
        assert all(not Path(n).is_absolute() and '..' not in Path(n).parts for n in files)
        metadata=[n for n in files if n.endswith('.dist-info/METADATA')];records=[n for n in files if n.endswith('.dist-info/RECORD')]
        assert len(metadata)==len(records)==1,p.name
        m=BytesParser().parsebytes(z.read(metadata[0]));assert canonicalize_name(m['Name'])==canonicalize_name(name) and m['Version']==str(version)
        count=0
        for f,digest,size in csv.reader(io.StringIO(z.read(records[0]).decode('utf-8'))):
            if not digest:continue
            alg,d=digest.split('=',1);data=z.read(f)
            assert base64.urlsafe_b64encode(hashlib.new(alg,data).digest()).decode().rstrip('=')==d,f'{p.name}: bad RECORD {f}'
            assert not size or int(size)==len(data);count+=1
    return {'name':canonicalize_name(name),'version':str(version),'wheel':p.name,'size_bytes':p.stat().st_size,'sha256':sha,'record_hashed_entries_verified':count,'requires_dist':m.get_all('Requires-Dist',[])}

def verify_pypi(row):
    url=f"https://pypi.org/pypi/{row['name']}/{row['version']}/json"
    with urllib.request.urlopen(urllib.request.Request(url,headers={'User-Agent':'GIS-course-wheel-integrity-check/1.0'}),timeout=20) as f:resp=json.load(f)
    matches=[x for x in resp['urls'] if x['filename']==row['wheel']]
    assert len(matches)==1 and matches[0]['digests']['sha256']==row['sha256'] and matches[0]['size']==row['size_bytes'],row['wheel']
    return {'official_source':matches[0]['url'],'pypi_metadata':url,'pypi_digest_match':True}

def main():
    p=argparse.ArgumentParser();p.add_argument('--directory',type=Path,required=True);p.add_argument('--lock',type=Path,default=Path('requirements-runtime-lock.txt'));p.add_argument('--out',type=Path,required=True);p.add_argument('--verify-pypi',action='store_true');a=p.parse_args()
    rows=[check_wheel(x) for x in sorted(a.directory.glob('*.whl'))];assert rows
    by={x['name']:x for x in rows};assert len(by)==len(rows),'multiple wheels of same project'
    lock=parse_lock(a.lock)
    for name,v in lock.items():assert name in by and by[name]['version']==v,f'locked dependency missing or mismatched: {name}'
    closure=[]
    for item in rows:
        for expr in item['requires_dist']:
            req=Requirement(expr)
            if req.marker is not None and not req.marker.evaluate(environment=ENV):continue
            name=canonicalize_name(req.name)
            assert name in by and by[name]['version'] in req.specifier,f'Missing/incompatible Win64 dependency {item["name"]}: {expr}'
            # No direct lock requests extras: assert any activated required extras
            # are represented by this corpus; no inactive optional extras pulled.
            if req.extras:raise RuntimeError(f'Unexpected dependency extra requires expanded marker evaluation: {expr}')
            closure.append({'owner':item['name'],'requirement':str(req),'resolved':by[name]['version']})
    if a.verify_pypi:
        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
            for row,result in zip(rows,pool.map(verify_pypi,rows)):row.update(result)
    result={'status':'PASS','target':'Windows x64 / CPython 3.12','wheel_count':len(rows),'direct_locked_count':len(lock),'active_target_dependency_edges':len(closure),'target_environment_marker_evaluation':True,'wheel_tag_and_record_checks':True,'official_pypi_digests_verified':a.verify_pypi,'bytes':sum(row['size_bytes'] for row in rows),'wheels':rows,'target_dependency_closure':closure,'claim_boundary':'Wheel integrity/platform/dependency closure verified, not installed/executed on a Windows host.'}
    (a.directory/'WHEEL_SHA256SUMS.txt').write_text(''.join(f"{r['sha256']}  {r['wheel']}\n" for r in rows), encoding='utf-8')
    a.out.write_text(json.dumps(result,indent=2)+'\n', encoding='utf-8');print('PASS',len(rows),'wheels, target closure',len(closure),'active requirements, bytes',result['bytes'])
if __name__=='__main__':main()
