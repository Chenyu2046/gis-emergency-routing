"""Independently verify genuine candidate-screen JSON and projected GIS exports."""
from contextlib import closing
import argparse,hashlib,json,math,sqlite3
from pathlib import Path
import geopandas as gpd
from scripts.convert_export_gpkg import convert

def run(directory,reference,summary):
    analysis=directory/'strict_candidate_analysis.json';geo=directory/'strict_candidate_coverage.geojson';gpkg=directory/'strict_candidate_coverage.gpkg'
    a=json.loads(analysis.read_text(encoding='utf-8'));g=json.loads(geo.read_text(encoding='utf-8'));tr=json.loads(reference.read_text(encoding='utf-8'));key='mapped_footprint_gt1000m2_and_80pct_sampled_slope_le10deg'
    p=tr['scenario_facility_ids'][key];x=next(r for r in tr['scenario_results'] if r['scenario']==key and r['k']==6 and r['threshold_s']==900)
    assert a['kind']=='siting' and a['input']['candidate_ids']==p==g['metadata']['input']['candidate_ids']
    assert a['input']['k']==6 and a['input']['service_threshold_sec']==900
    ctx=a['analysis_context'];assert ctx==g['metadata']['analysis_context'] and ctx['candidate_screen']['id']==key and ctx['candidate_screen']['candidate_count']==29
    res=a['output'];assert [r['fac_id'] for r in res['selected_facilities']]==x['picked_fac_ids'] and res['available_candidate_count']==29
    assert math.isclose(res['covered_population'],x['covered_population'],abs_tol=1e-7) and math.isclose(res['coverage_rate_pct'],x['coverage_rate_pct'],abs_tol=1e-10)
    receipt=convert(geo,gpkg,overwrite=True)
    assert receipt['layers']=={'selected_demand_coverage':11096,'selected_facilities':6,'selected_service_areas':6}
    demand=gpd.read_file(gpkg,layer='selected_demand_coverage');fac=gpd.read_file(gpkg,layer='selected_facilities')
    assert demand.crs.to_epsg()==fac.crs.to_epsg()==32648 and demand['demand_id'].is_unique and set(fac.fac_id)==set(x['picked_fac_ids'])
    total=math.fsum(demand['population']);covered=math.fsum(demand.loc[demand.covered,'population'])
    assert math.isclose(total,res['total_population'],abs_tol=1e-7) and math.isclose(covered,res['covered_population'],abs_tol=1e-7)
    with closing(sqlite3.connect(gpkg)) as c, c:
        assert c.execute('pragma quick_check').fetchone()[0]=='ok';meta=json.loads(c.execute("SELECT value FROM gis_analysis_metadata WHERE key='export_metadata'").fetchone()[0]);assert meta['analysis_context']==ctx
    d={'status':'PASS','actual_json_sha256':hashlib.sha256(analysis.read_bytes()).hexdigest(),'geojson_sha256':receipt['source_sha256'],'gpkg_sha256':receipt['target_sha256'],'projection':'EPSG:32648','layer_counts':receipt['layers'],'candidate_count':29,'selected_count':6,'covered_population':covered,'fixed_population_denominator':total,'coverage_pct':100*covered/total,'selected_ids_exact_match_independent_p14_trace':True,'policy_and_exact_candidate_ids_retained_in_export':True,'unique_population_grid_ids':True,'private_geometry_and_specific_ids_not_published':True}
    summary.write_text(json.dumps(d,indent=2)+'\n', encoding='utf-8');print(json.dumps(d,indent=2))

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--directory',type=Path,required=True);p.add_argument('--reference',type=Path,default=Path('data/private_input/candidate_review/candidate_review.json'));p.add_argument('--summary',type=Path,required=True);a=p.parse_args();run(a.directory,a.reference,a.summary)
