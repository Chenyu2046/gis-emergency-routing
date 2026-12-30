"""Aggregate topology audit of the actual, pinned offline GeoPackage (no location IDs exported)."""
import argparse,json
from pathlib import Path
from backend.app.dataset import Dataset,frame
from backend.app.core.topology import audit_intersections
def main():
 p=argparse.ArgumentParser();p.add_argument('--database',type=Path,default=Path('data/processed/emergency_data.gpkg'));p.add_argument('--out',type=Path,default=Path('experiments/outputs/topology_audit.json'));a=p.parse_args()
 ds=Dataset(a.database)
 rows=frame(a.database,'edges')[['segment_id','u','v','geometry','tags_json']].to_dict('records')
 result={'dataset_version':ds.cfg['dataset_version'],'mode_topology':ds.topology_summary,
         'intersection_audit':audit_intersections(rows),
         'interpretation':'Common OSM node IDs determine intersections. Unconnected geometric intersections are flagged; do not fabricate road joins. Degree-one valid segments are retained.'}
 a.out.parent.mkdir(parents=True,exist_ok=True);a.out.write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n', encoding='utf-8');print(json.dumps(result,ensure_ascii=False,indent=2))
if __name__=='__main__':main()
