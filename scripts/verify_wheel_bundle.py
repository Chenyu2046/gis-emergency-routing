"""Standard-library verification of an optional downloaded offline wheel bundle."""
from pathlib import Path
import argparse,hashlib,re,sys


def verify(directory):
    p=Path(directory);m=p/'WHEEL_SHA256SUMS.txt'
    if not m.is_file():return ['WHEEL_SHA256SUMS.txt missing from wheel bundle']
    expected={};errors=[]
    for i,line in enumerate(m.read_text(encoding='utf-8').splitlines(),1):
        if not line.strip():continue
        hit=re.fullmatch(r'([0-9a-f]{64})  ([A-Za-z0-9_.+-]+\.whl)',line)
        if not hit:errors.append(f'unsafe wheel manifest line {i}');continue
        sha,name=hit.groups()
        if name in expected:errors.append(f'duplicate wheel {name}');continue
        expected[name]=sha
        f=p/name
        if not f.is_file():errors.append(f'missing wheel {name}');continue
        with f.open('rb') as r:actual=hashlib.file_digest(r,'sha256').hexdigest()
        if actual!=sha:errors.append(f'hash mismatch: {name}')
    extra={f.name for f in p.glob('*.whl')}-expected.keys()
    if extra:errors.append(f'{len(extra)} unlisted wheels')
    if not expected:errors.append('empty wheel list')
    if not errors:print(f'PASS {len(expected)} offline wheel hashes verified')
    return errors


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('directory',type=Path,default=Path('wheels'),nargs='?');a=p.parse_args()
    errors=verify(a.directory)
    for e in errors:print('FAIL:',e,file=sys.stderr)
    return int(bool(errors))
if __name__=='__main__':raise SystemExit(main())
