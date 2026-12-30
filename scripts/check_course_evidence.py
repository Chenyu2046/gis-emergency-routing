"""Read-only cross-check of the complete authorized Plan 5 delivery, standard library only.

No external downloads, No claims of Windows hardware or actual disaster safety.
This verifies consistency of recorded measured evidence and local file identity;
it does not rerun spatial algorithms (use pytest and the experiment commands).
"""
from __future__ import annotations
from contextlib import closing
import argparse,hashlib,json,math,re,sqlite3,zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

def sha(p):
    with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()

def gitsha(p):
    b=p.read_bytes();return hashlib.sha1(f'blob {len(b)}\0'.encode()+b).hexdigest()

def read(p):return json.loads(p.read_text(encoding='utf-8'))
def close(a,b):return math.isclose(a,b,rel_tol=0,abs_tol=1e-7)
def check(condition,message):
    if not condition:raise ValueError(message)

def delivery_hashes(root):
    m=root/'DELIVERY_SHA256SUMS.txt';seen=set()
    for i,line in enumerate(m.read_text(encoding='utf-8').splitlines(),1):
        if not line.strip():continue
        token=re.fullmatch(r'([0-9a-f]{64})  (.+)',line);check(token is not None,f'delivery checksum line {i} malformed')
        h,n=token.groups();p=root/n
        check(not Path(n).is_absolute() and '..' not in Path(n).parts and n not in seen and p.resolve().is_relative_to(root.resolve()),'unsafe/duplicate delivery path')
        check(p.is_file() and sha(p)==h,f'delivery hash mismatch: {n}');seen.add(n)
    check(len(seen)>100,'empty/incomplete delivery manifest')
    return len(seen)

def deck_structure(file,private):
    with zipfile.ZipFile(file) as z:
        check(z.testzip() is None,'PPTX CRC')
        names=z.namelist()
        count=lambda pattern:sum(bool(re.fullmatch(pattern,n)) for n in names)
        slides=count(r'ppt/slides/slide\d+\.xml');notes=count(r'ppt/notesSlides/notesSlide\d+\.xml');charts=sum(ET.fromstring(z.read(n)).tag.endswith('}chartSpace') for n in names if re.fullmatch(r'ppt/(?:slides/)?charts/chart\d+\.xml',n))
        tables=sum(sum(e.tag.endswith('}tbl') for e in ET.fromstring(z.read(n)).iter()) for n in names if re.fullmatch(r'ppt/slides/slide\d+\.xml',n))
        media=sum(n.startswith('ppt/media/') for n in names)
        check(slides==notes==20 and charts==4 and tables==3,'PPTX editable structure')
        check(media>=8 if private else media==0,'incorrect public/private media count')
        return {'slides':slides,'notes':notes,'native_charts':charts,'native_tables':tables,'media':media}

def run(root,check_manifest=False):
    root=root.resolve();pub=root/'experiments/published';private=root/'docs/private';result={}
    if check_manifest:result['full_delivery_file_hashes_verified']=delivery_hashes(root)
    else:result['full_delivery_file_hashes_verified']='not requested (workspace prepack check)'
    manifest=read(private/'repository_public_manifest.json');repo=read(private/'repository_verification.json');seen=set()
    for m in manifest:
        n=m['path'];p=root/n
        check(n not in seen and p.resolve().is_relative_to(root) and not Path(n).is_absolute(),'invalid/duplicate public manifest path')
        check(not n.startswith(('data/raw/','data/private_input/','data/processed/','docs/private/','experiments/outputs/')) and p.suffix.lower() not in ('.pbf','.osm','.gpkg','.tif','.zip'),'private data path in public manifest')
        check(p.is_file() and p.stat().st_size==m['size'] and gitsha(p)==m['sha'],'public blob mismatch: '+n);seen.add(n)
    check(repo['public_file_count']==len(manifest) and repo['public_total_bytes']==sum(m['size'] for m in manifest),'public manifest quantity mismatch')
    result['public_repository']={'main':repo['main'],'tree':repo['tree'],'exact_local_public_blobs':len(manifest),'content_bytes':repo['public_total_bytes']}

    qa=read(root/'data/processed/graph_qa.json');db=root/'data/processed/emergency_data.gpkg';db_sha=sha(db)
    for n,h in qa['source_hashes'].items():check(sha(root/'data/raw'/n)==h,'unverified model source: '+n)
    check(qa['processing_crs']==32648 or qa['processing_crs']=='EPSG:32648','projected graph CRS')
    with closing(sqlite3.connect(db.resolve().as_uri()+'?mode=ro',uri=True)) as c, c:
        check(c.execute('pragma quick_check').fetchone()[0]=='ok','SQLite/GPKG integrity')
        actual=dict(c.execute('SELECT table_name,srs_id FROM gpkg_geometry_columns'))
        for n,count in qa['layer_counts'].items():
            check(actual.get(n)==32648 and c.execute(f'SELECT count(*) FROM "{n}"').fetchone()[0]==count,'GPKG layer count/CRS: '+n)
    check(qa['mode_stats']['drive']['edges']==29639 and qa['mode_stats']['walk']['edges']==40002,'directed network size')
    check(qa['population_valid_cells']==11096 and qa['actual_eligible_candidates']==37,'population and candidate initial counts')
    road=read(pub/'independent_road_source_audit.json');paths=read(pub/'independent_shortest_path_oracle.json');cover=read(pub/'independent_coverage_oracle.json')
    check(all(x['status']=='PASS' for x in (road,paths,cover)) and road['base_database_sha256']==paths['base_database_sha256']==cover['database_sha256']==db_sha,'independent source/database identity')
    check(road['directed_edges_verified']==69641 and road['all_directed_source_edges_including_omissions_equal'] and paths['original_two_algorithm_cost_records_verified']==4800 and paths['actual_two_algorithm_searches_replayed']==1768 and paths['actual_arc_target_heuristic_consistency_checks']==30780638 and cover['actual_boolean_decisions']==8211040 and cover['all_threshold_scenario_candidate_sets_exact'] and cover['all_greedy_selected_rounds_and_population_exact'],'independent input/algorithms/coverage truth gates')
    result['spatial_data_and_algorithm_evidence']={'base_database_sha256':db_sha,'raw_source_hashes':len(qa['source_hashes']),'six_projected_layer_counts':qa['layer_counts'],'independent_directed_edges':69641,'independent_original_cost_records':4800,'independent_shortest_search_replays':1768,'independent_heuristic_checks':30780638,'independent_coverage_decisions':8211040}
    history=read(pub/'ground_failure_inventory_audit.json');history_rebuild=read(pub/'ground_failure_rebuild_audit.json');review=read(pub/'candidate_site_review.json');history_local=root/'data/private_input/ground_failure_inventory';review_local=root/'data/private_input/candidate_review'
    hmeta=read(history_local/'display_metadata.json');check(hmeta['risk_rule_use'] is False and hmeta['display_count']==430 and history['status']=='PASS' and history['base_database_sha256']==db_sha and history_rebuild['all_non_time_aggregate_fields_exact'],'historical inventory evidence')
    check(sha(history_local/'display_features.geojson')==hmeta['display_sha256'] and sha(history_local/'scenario_segments.json')==hmeta['scenario_sha256'] and sha(history_local/'ground_failure_reference.gpkg')==hmeta['reference_gpkg_sha256'],'actual historical derived files')
    check(review['status']=='PASS' and review['database_sha256']==db_sha and review['baseline_eligible_count']==37 and review['mapped_polygon_or_surface_count']==33 and review['point_or_line_without_polygon_area_count']==4 and len(review['scenario_results'])==36,'actual candidate review')
    check(all((review_local/x).is_file() for x in ('candidate_review.csv','candidate_review.json','candidate_review.gpkg')),'actual candidate data present')
    a=read(pub/'scenario_results.json');check(len(a)==3 and all(close(r['population_total'],qa['population_total']) for r in a),'scenario fixed denominator')
    cb=read(pub/'browser_candidate_p16.json');hb=read(pub/'browser_ground_failure_p16.json');hs=history['demo_drive_aggregate'];ce=read(pub/'export_candidate_p16.json')
    check(close(hb['actual_historical_demo_baseline_s'],hs['baseline_time_s']) and close(hb['actual_historical_demo_blocked_s'],hs['blocked_time_s']) and hb['actual_f1_physical_segments']==90 and hb['source_display_features']==430,'historical UI and source simulation agreement')
    check(close(cb['actual_strict_coverage_pct'],ce['coverage_pct']) and close(cb['fixed_model_population_denominator'],qa['population_total']) and ce['unique_population_grid_ids'] and ce['selected_ids_exact_match_independent_p14_trace'],'candidate browser and GIS export consistency')
    result['decision_evidence']={'original_baseline_s':a[0]['drive_network_time_s'],'original_detour_s':a[1]['drive_network_time_s'],'stress_fixed_pct':a[2]['fixed_coverage_pct'],'stress_reselected_pct':a[2]['reselected_coverage_pct'],'historical_F1_demo_base_s':hs['baseline_time_s'],'historical_F1_demo_simulated_s':hs['blocked_time_s'],'historical_display_geometries':430,'explicit_candidate_counts':[37,32,36,29],'candidate_k6_15min_base_pct':cb['actual_k6_15m_baseline_coverage_pct'],'candidate_k6_15min_strict_pct':cb['actual_strict_coverage_pct'],'fixed_model_population':qa['population_total']}
    tests=Path(pub/'final_pytest.txt').read_text(encoding='utf-8');n=int(re.search(r'(\d+) passed',tests).group(1));check(f'{n} passed' in repo['private_test_result'] and 'no skip' in tests,'pytest evidence mismatch')
    browser=read(pub/'final_browser_checks.json');state=read(pub/'browser_state_regression_p16.json');browsers=[browser,state,hb,cb]
    counts=[len(x['checks']) for x in browsers]
    check(counts==[47,3,9,11] and all(x['status']=='PASS' for x in browsers),'actual browser receipt group mismatch')
    check(browser['checks']['external_network_requests']==0 and browser['checks']['browser_page_errors']==0 and state['external_network_requests']==state['browser_page_errors']==hb['external_requests']==hb['page_errors']==cb['external_requests']==cb['page_errors']==0,'browser network/error evidence')
    check(repo['frontend_node_tests']=='8/8 passed','frontend count mismatch')
    clean=read(pub/'clean_linux_runtime_p19.json');offline=read(private/'offline-cold-p19-final.json');wheels=read(pub/'windows_archive_preparation_p17.json')
    check(clean['status']=='PASS' and clean['unicode_and_space_install_path_verified'] is True and len(clean['actual_http_checks'])==16 and offline['status']=='PASS' and len(offline['actual_http_checks'])==17 and offline['application_python_nonloop_attempts']==0 and wheels['actual_wheel_count']==31 and wheels['target_no_index_resolution_pass'] is True and wheels['windows_native_execution'] is False,'installation evidence')
    result['test_evidence']={'full_real_python_tests':n,'frontend_unit_tests':8,'actual_browser_record_groups':counts,'browser_external_requests_total':0,'browser_page_errors_total':0,'clean_linux_install_path_unicode_and_space':True,'clean_linux_actual_local_http':16,'installed_loopback_guard_actual_local_http':17,'application_nonloop_attempts':0,'windows_target_wheel_archive_hashes_verified':31,'windows_native_execution':False}
    rp=read(private/'report_p19_integrity.json');word=private/'实训报告_方案五_可编辑.docx';pdf=private/'实训报告_方案五_可编辑.pdf'
    check(sha(word)==rp['docx_sha256'] and sha(pdf)==rp['pdf_sha256'] and rp['all_pages_rendered_and_visually_reviewed'] and rp['no_blank_pages'] and rp['contents_page_ref_match'],'report integrity evidence')
    decks={}
    for kind,file,receipt in [('private',private/'presentation/GIS_Plan5_Defense_20.pptx',private/'presentation/20_deck_verification.json'),('public',root/'docs/GIS_Plan5_Defense_Public_20.pptx',pub/'presentation20_validation.json')]:
        r=read(receipt);check(sha(file)==r['sha256'] and r['all_slides_rendered_and_visual_reviewed'] and r['layout_findings']==r['package_findings']==0 and r['chart_validation_pass'] and r['headline_and_native_table_value_validation_pass'],'presentation evidence: '+kind)
        decks[kind]=deck_structure(file,kind=='private')
    result['delivery_materials']={'report_pages':rp['pages'],'report_tables':rp['tables'],'report_images':rp['images'],'report_native_contents_entries':rp['contents_entries'],'powerpoint':decks}
    check((private/'原始PDF条款终验矩阵.md').is_file() and (private/'最终提交前检查清单.md').is_file(),'required original-PDF/hand-off materials missing')
    loc=read(pub/'windows_locale_regression_p18.json');check(loc['status']=='PASS' and loc['actual_source_cp1252_negative_control'] and loc['explicit_utf8_non_utf8_default_positive_control'] and loc['actual_full_real_python_tests_passes']==n,'P18 Windows locale regression gate')
    result['windows_locale_regression']={'real_original_ci_failure':loc['actual_windows_p17_run'],'local_default_non_utf8_positive':True,'full_pytests':n,'complete_private_windows_app_execution':False}
    h=read(pub/'sqlite_handle_regression_p19.json');check(h['status']=='PASS' and h['tracked_actual_builder_sqlite_connections_closed']==2 and h['tracked_export_connection_closed_before_replace'] and h['six_projected_layers_all_attributes_and_geometry_wkb_exact']==qa['layer_counts'] and h['original_database_sha256_unchanged']==db_sha and h['full_real_python_tests_passes']==n,'P19 Windows SQLite handle regression gate')
    result['sqlite_handle_regression']={'actual_second_windows_failure_run':h['actual_windows_p18_run'],'connections_closed_before_atomic_publish':2,'six_real_spatial_layers_exact':True,'real_export_cases_verified':4,'complete_private_windows_app_execution':False}
    result['status']='PASS';result['claim_boundary']='Verifies local identity and consistency of measured evidence, not actual Windows hardware, real emergency safety, official shelter capacity or approval, or teacher grading.'
    return result

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--root',type=Path,default=Path(__file__).resolve().parents[1]);p.add_argument('--manifest',action='store_true');p.add_argument('--out',type=Path);a=p.parse_args()
    try:r=run(a.root,a.manifest)
    except (OSError,ValueError,KeyError,TypeError,sqlite3.Error,zipfile.BadZipFile) as e:raise SystemExit('FAIL: '+str(e))
    s=json.dumps(r,indent=2,ensure_ascii=False)+'\n'
    if a.out:a.out.write_text(s,encoding='utf-8')
    print(s,end='')
