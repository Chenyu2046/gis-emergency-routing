"""Check exact direct package versions before the launch script starts a demo."""
from __future__ import annotations
import argparse,importlib.metadata,re,struct,sys
from pathlib import Path


def parse_lock(lock:Path):
    packages={}
    for i,line in enumerate(lock.read_text(encoding='utf-8-sig').splitlines(),1):
        line=line.split('#',1)[0].strip()
        if not line:continue
        m=re.fullmatch(r'([A-Za-z0-9_.-]+)==([^\s=]+)',line)
        if not m:raise ValueError(f'{lock.name} line {i}: requires an exact pin')
        n,v=m.groups();n=re.sub(r'[-_.]+','-',n.lower())
        if n in packages:raise ValueError(f'{lock.name} contains duplicate normalized package: {n}')
        packages[n]=v
    if not packages:raise ValueError('expected at least one dependency pin')
    return packages


def check_lock(lock,version=importlib.metadata.version):
    errors=[]
    for name,expected in parse_lock(Path(lock)).items():
        try:actual=version(name)
        except importlib.metadata.PackageNotFoundError:errors.append(f'{name} missing (requires {expected})');continue
        if actual!=expected:errors.append(f'{name} version {actual}, requires {expected}')
    return errors


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--lock',type=Path,default=Path('requirements-runtime-lock.txt'));a=p.parse_args()
    if sys.version_info[:2]!=(3,12) or struct.calcsize('P')!=8:
        print('Use 64-bit CPython 3.12.',file=sys.stderr);return 1
    try:errors=check_lock(a.lock)
    except (ValueError,OSError) as e:errors=[str(e)]
    for e in errors:print('FAIL:',e,file=sys.stderr)
    if errors:return 1
    print('PASS direct dependency versions:',a.lock.name);return 0
if __name__=='__main__':raise SystemExit(main())
