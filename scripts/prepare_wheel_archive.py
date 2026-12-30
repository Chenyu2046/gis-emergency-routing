"""Safely install the optional pinned Win64 CPython 3.12 wheel *archive* into wheels/.

Uses only the Python standard library. It does not install or execute packages,
does not access the network, and never overwrites an incompatible nonempty
destination. The project launcher may subsequently invoke pip --no-index.
"""
from __future__ import annotations
import argparse,hashlib,json,os,re,stat,sys,tempfile,zipfile
from pathlib import Path

NAME='GIS_Windows_x64_Python312_Offline_Runtime.zip'
EXPECTED_SHA256='7fb6468d6e09d25e9a433c3d4bd961e751e1bac784bde3fe66db2884ca027791'
EXPECTED_COUNT=31
MANIFEST='WHEEL_SHA256SUMS.txt'
ALLOWED_EXTRA={'requirements-runtime-lock.txt','WHEEL_VERIFICATION.json','README_离线安装.md'}
CHUNK=1024*1024

def file_sha(path:Path):
    with path.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()

def parse_manifest(raw:bytes,count:int):
    expected={}
    for i,line in enumerate(raw.decode('utf-8').splitlines(),1):
        if not line.strip():continue
        match=re.fullmatch(r'([0-9a-f]{64})  ([A-Za-z0-9_.+-]+\.whl)',line)
        if not match:raise ValueError(f'unsafe manifest line {i}')
        h,n=match.groups()
        if n.lower() in {s.lower() for s in expected}:raise ValueError('duplicate or case-colliding wheel')
        expected[n]=h
    if len(expected)!=count:raise ValueError(f'expected {count} wheel entries, found {len(expected)}')
    return expected

def verify_existing(directory:Path,raw:bytes,expected):
    if directory.is_symlink() or not directory.is_dir():raise ValueError('destination is not a regular wheel directory')
    files={p.name for p in directory.iterdir()}
    if files!=set(expected)|{MANIFEST}:raise ValueError('destination contains unexpected or missing files; rename it before retrying')
    if (directory/MANIFEST).is_symlink() or (directory/MANIFEST).read_bytes()!=raw:raise ValueError('existing wheel manifest does not match pinned archive')
    for name,h in expected.items():
        p=directory/name
        if p.is_symlink() or not p.is_file() or file_sha(p)!=h:raise ValueError(f'existing wheel mismatch: {name}')
    return {'wheel_count':len(expected),'all_wheels_sha256_verified':True,'reused_existing':True}

def prepare(archive:Path,dest:Path,lock:Path,*,expected_sha=EXPECTED_SHA256,expected_count=EXPECTED_COUNT):
    archive=Path(archive);dest=Path(dest);lock=Path(lock)
    if not archive.is_file() or file_sha(archive)!=expected_sha:raise ValueError('offline archive SHA256 mismatch; use the verified delivery file, not a modified ZIP')
    if not lock.is_file():raise ValueError('project runtime lock missing')
    with zipfile.ZipFile(archive) as z:
        members=z.infolist();names=[p.filename for p in members]
        if len(names)!=len(set(n.lower() for n in names)):raise ValueError('duplicate or case-colliding ZIP members')
        if any(p.is_dir() or stat.S_ISLNK(p.external_attr>>16) or p.flag_bits&1 for p in members):raise ValueError('unexpected directory, symlink or encrypted member')
        raw=z.read('wheels/'+MANIFEST);expected=parse_manifest(raw,expected_count)
        allowed={'wheels/'+MANIFEST}|{'wheels/'+n for n in expected}|ALLOWED_EXTRA
        if set(names)!=allowed:raise ValueError('archive contains unlisted or missing members')
        if z.read('requirements-runtime-lock.txt')!=lock.read_bytes():raise ValueError('archive runtime lock mismatch; wrong delivery version')
        if any(p.file_size<=0 or p.file_size>80*1024*1024 for p in members) or sum(p.file_size for p in members)>220*1024*1024:raise ValueError('unexpected archive size')
        if dest.is_symlink():raise ValueError('refusing to write through a symlink destination')
        if dest.exists() and (not dest.is_dir() or any(dest.iterdir())):
            out=verify_existing(dest,raw,expected)
        else:
            dest.parent.mkdir(parents=True,exist_ok=True)
            with tempfile.TemporaryDirectory(prefix='.gis-wheels-',dir=dest.parent) as name:
                stage=Path(name)/'verified';stage.mkdir()
                (stage/MANIFEST).write_bytes(raw)
                for n,h in expected.items():
                    observed=hashlib.sha256()
                    with z.open('wheels/'+n) as src,(stage/n).open('xb') as dst:
                        while block:=src.read(CHUNK):
                            observed.update(block);dst.write(block)
                    if observed.hexdigest()!=h:raise ValueError(f'wheel hash mismatch: {n}')
                # Only an empty, non-symlink destination may be replaced.
                if dest.exists():
                    if dest.is_symlink() or not dest.is_dir() or any(dest.iterdir()):raise ValueError('destination changed; refusing replacement')
                    dest.rmdir()
                stage.rename(dest)
            out=verify_existing(dest,raw,expected);out['reused_existing']=False
        return {**out,'status':'PASS','archive_sha256':expected_sha,'runtime_lock_exact_match':True,'no_network_or_package_execution':True}

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--archive',required=True,type=Path);p.add_argument('--destination',type=Path,default=Path('wheels'));p.add_argument('--lock',type=Path,default=Path('requirements-runtime-lock.txt'));a=p.parse_args()
    try:print(json.dumps(prepare(a.archive,a.destination,a.lock),indent=2));return 0
    except (ValueError,OSError,KeyError,zipfile.BadZipFile,UnicodeError) as e:print('FAIL:',e,file=sys.stderr);return 1
if __name__=='__main__':raise SystemExit(main())
