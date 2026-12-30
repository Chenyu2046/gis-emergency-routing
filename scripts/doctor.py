"""Delivery integrity and startup preflight; no third-party imports for hash checks."""
from __future__ import annotations
from contextlib import closing
import argparse,hashlib,importlib,importlib.metadata,platform,re,sqlite3,struct,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]


def check_hash_manifest(root):
    m=root/'DELIVERY_SHA256SUMS.txt';seen=set();errors=[]
    if not m.is_file():return ['delivery checksum manifest is absent (public source checkouts do not include private bundle manifest)']
    for no,line in enumerate(m.read_text(encoding='utf-8').splitlines(),1):
        if not line.strip():continue
        hit=re.fullmatch(r'([0-9a-f]{64})  (.+)',line)
        if not hit:errors.append(f'manifest line {no} malformed');continue
        expected,relative=hit.groups();p=root/relative
        if Path(relative).is_absolute() or '..' in Path(relative).parts or relative in seen or not p.resolve().is_relative_to(root.resolve()):
            errors.append(f'manifest line {no} unsafe or duplicate path');continue
        seen.add(relative)
        if not p.is_file():errors.append(f'missing: {relative}');continue
        with p.open('rb') as f:
            observed=hashlib.file_digest(f,'sha256').hexdigest()
        if observed!=expected:errors.append(f'hash mismatch: {relative}')
    if not seen:errors.append('manifest lists no files')
    if not errors:print(f'PASS manifest: {len(seen)} listed files verified')
    return errors


def check_runtime(root):
    problems=[]
    print('Python:',sys.version.split()[0],platform.system(),platform.machine())
    if sys.version_info[:2]!=(3,12) or struct.calcsize('P')!=8:problems.append('This delivery was tested on Python 3.12. Use a 64-bit CPython 3.12 environment before installing pinned dependencies.')
    for mod in ('fastapi','uvicorn','pydantic','geopandas','rasterio','scipy','pyproj','shapely','networkx','numpy','pyogrio','PIL'):
        try:importlib.import_module(mod)
        except Exception as e:problems.append(f'import {mod}: {e}')
    gpkg=root/'data/processed/emergency_data.gpkg';raw=root/'data/raw/metadata.md'
    if not gpkg.is_file():
        problems.append('Processed database missing: import the authorized source data, or restore the full private package. See README.')
        if not raw.is_file():problems.append('Raw dataset manifest absent; public code checkout is not the private demo package.')
    else:
        try:
            with closing(sqlite3.connect(gpkg.resolve().as_uri()+'?mode=ro',uri=True)) as c, c:
                assert c.execute('pragma quick_check').fetchone()[0]=='ok','GeoPackage integrity check failed'
                found={r[0]:r[1] for r in c.execute('SELECT table_name,srs_id FROM gpkg_geometry_columns')}
                required={'nodes','edges','demand_points','facilities','hazard_environment','aoi'}
                assert required<=found.keys() and all(found[k]==32648 for k in required),'missing or wrong projected layers'
                print('PASS database SQLite quick_check +',len(required),'projected spatial layers (EPSG:32648)')
        except Exception as e:problems.append(f'database check: {e}')
    if not (root/'frontend/dist/index.html').is_file():problems.append('Frontend assets missing: npm ci and npm run build inside frontend.')
    else:print('PASS frontend production entry')
    return problems


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--manifest',action='store_true',help='verify every file in the complete private delivery');p.add_argument('--root',type=Path,default=ROOT);p.add_argument('--no-runtime',action='store_true',help='only check manifest, no third-party dependencies needed');a=p.parse_args()
    problems=(check_hash_manifest(a.root) if a.manifest else [])+([] if a.no_runtime else check_runtime(a.root))
    for problem in problems:print('FAIL:',problem,file=sys.stderr)
    if problems:return 1
    print('PASS preflight');return 0
if __name__=='__main__':raise SystemExit(main())
