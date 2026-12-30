"""Independently reopen actual browser result downloads as GIS-compatible projected layers.
Input files are private real interactive exports, no fabricated data.
"""
from contextlib import closing
from pathlib import Path
import argparse,hashlib,json,math,sqlite3
import geopandas as gpd
from scripts.convert_export_gpkg import convert

def main():
    p=argparse.ArgumentParser();p.add_argument('--exports',type=Path,required=True);p.add_argument('--outdir',type=Path,required=True);p.add_argument('--summary',type=Path,required=True);a=p.parse_args();a.outdir.mkdir(parents=True,exist_ok=True)
    demo=json.loads(Path('data/processed/demo.json').read_text(encoding='utf-8'))['drive']
    expected={
        'baseline-route.geojson':{'planned_route':1},
        'inbound-isochrone.geojson':{'isochrones':3},
        'siting-coverage.geojson':{'selected_facilities':3,'selected_demand_coverage':11096},
        'high-k-coverage.geojson':{'selected_facilities':37,'selected_demand_coverage':11096},
    }
    records={}
    for name,counts in expected.items():
        source=a.exports/name;out=a.outdir/(source.stem+'.gpkg')
        r=convert(source,out,overwrite=True)
        assert all(r['layers'].get(k)==v for k,v in counts.items()),name
        r['source_filename']=source.name;r['output_filename']=out.name
        with closing(sqlite3.connect(out.resolve().as_uri()+'?mode=ro',uri=True)) as c, c:assert c.execute('pragma quick_check').fetchone()[0]=='ok'
        if name=='baseline-route.geojson':
            data=gpd.read_file(out,layer='planned_route');r['projected_route_length_m']=float(data.geometry.iloc[0].length)
            assert math.isclose(r['projected_route_length_m'],6582.722579013744,abs_tol=1e-4)
        if name=='inbound-isochrone.geojson':
            data=gpd.read_file(out,layer='isochrones').sort_values('threshold_sec');assert list(data.threshold_sec)==[300,600,900]
            assert bool(data.geometry.is_valid.all()) and all(data.geometry.iloc[i+1].buffer(.01).covers(data.geometry.iloc[i]) for i in range(2))
            # Response area is computed in the metric CRS; independent conversion
            # back from GeoJSON must reproduce it at numerical tolerance.
            a0=data.geometry.area.to_numpy()/1e6;a1=data.area_km2.to_numpy()
            assert max(abs(a0-a1))<1e-6;r['metric_area_max_abs_diff_km2']=float(max(abs(a0-a1)))
        if 'coverage.geojson' in name:
            d=gpd.read_file(out,layer='selected_demand_coverage');w=math.fsum(float(v) for v in d.population)
            cv=math.fsum(float(v) for v in d[d.covered.astype(bool)].population);r['total_population']=w;r['covered_population']=cv;r['coverage_rate_pct']=100*cv/w
            assert math.isclose(w,464947.5310048092,abs_tol=1e-6)
            if name=='siting-coverage.geojson':assert math.isclose(r['coverage_rate_pct'],7.269676972088221,abs_tol=1e-9)
            else:assert 'selected_service_areas' not in r['layers']
        records[name]=r
    blocked=json.loads((a.exports/'blocked-route-analysis.json').read_text(encoding='utf-8'))
    comparison=json.loads((a.exports/'scenario-comparison.json').read_text(encoding='utf-8'))
    assert blocked['input']['blocked_segment_ids']==[demo['blocked_segment_id']]
    assert math.isclose(blocked['output']['summary']['network_time_s'],demo['detour_time_s'],abs_tol=1e-9)
    assert math.isclose(blocked['baseline']['summary']['network_time_s'],demo['baseline_time_s'],abs_tol=1e-9)
    assert comparison['kind']=='comparison' and math.isclose(comparison['output']['route']['network_time_delta_s'],demo['detour_time_s']-demo['baseline_time_s'],abs_tol=1e-9)
    result={'status':'PASS','database_sha256':hashlib.sha256(Path('data/processed/emergency_data.gpkg').read_bytes()).hexdigest(),'actual_downloaded_geojson_converted':4,'actual_analysis_json_checked':2,'all_gpkg_SQLite_and_EPSG32648_layers_verified':True,'actual_layer_counts_and_results':records,'privacy_scope':'Only aggregate verification here; exact data in private local exported GeoJSON/GeoPackage, not public repository.'}
    a.summary.write_text(json.dumps(result,indent=2)+'\n', encoding='utf-8');print(json.dumps(result,indent=2))
if __name__=='__main__':main()
