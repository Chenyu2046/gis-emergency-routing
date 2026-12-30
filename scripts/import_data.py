"""Safely import only the prepared/ contents of the authorized course dataset ZIP."""
from pathlib import Path,PurePosixPath
import argparse, zipfile, hashlib, shutil, tempfile
ROOT=Path(__file__).resolve().parents[1]
def main():
    parser=argparse.ArgumentParser();parser.add_argument('archive',type=Path);parser.add_argument('--raw',type=Path,default=ROOT/'data/raw');a=parser.parse_args()
    with zipfile.ZipFile(a.archive) as z:
        if z.testzip() is not None:raise ValueError('ZIP corrupt')
        names=set(z.namelist())
        if 'SHA256SUMS.txt' not in names:raise ValueError('package checksum manifest missing')
        checks=z.read('SHA256SUMS.txt').decode().splitlines()
        prepared={}
        for line in checks:
            h,name=line.split('  ',1)
            if not name.startswith('prepared/'):continue
            path=PurePosixPath(name)
            if len(path.parts)!=2 or '..' in path.parts or name not in names:raise ValueError('invalid prepared file name')
            data=z.read(name)
            if hashlib.sha256(data).hexdigest()!=h:raise ValueError(f'checksum mismatch: {name}')
            prepared[path.name]=data
        required={'roads_complete.osm','roads.geojson','dem_30m_utm48n.tif','slope_deg_utm48n.tif','population_cells.csv','hospitals.geojson','shelter_candidates.geojson','hazard_environment.geojson','validation.json'}
        if not required<=set(prepared):raise ValueError('required real data missing')
        a.raw.mkdir(parents=True,exist_ok=True)
        for name,data in prepared.items():
            path=a.raw/name
            if path.exists() and path.read_bytes()!=data:raise ValueError(f'conflicting existing file: {name}; choose new raw folder to preserve it')
        for name,data in prepared.items():
            path=a.raw/name
            if not path.exists():path.write_bytes(data)
        (a.raw/'PACKAGE_SHA256SUMS.txt').write_bytes(z.read('SHA256SUMS.txt'))
    print(f'Imported {len(prepared)} verified course data files to {a.raw}')
if __name__=='__main__':main()
