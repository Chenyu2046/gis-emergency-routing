"""Private-data end-to-end browser test. Uses real app and real dataset, not mocks."""
import argparse,json,time,math,os,hashlib
from pathlib import Path
import httpx
from playwright.sync_api import sync_playwright,expect

def main():
    p=argparse.ArgumentParser();p.add_argument('--url',default='http://127.0.0.1:8765');p.add_argument('--out',type=Path,default=Path('experiments/outputs/e2e'));a=p.parse_args()
    a.out.mkdir(parents=True,exist_ok=True)
    for _ in range(90):
        try:
            if httpx.get(a.url+'/healthz',timeout=2,trust_env=False).status_code==200:break
        except httpx.HTTPError:pass
        time.sleep(1)
    else:raise RuntimeError('server not ready')
    errors=[];external=[];checks={}
    with sync_playwright() as p:
        browser=p.chromium.launch(executable_path=os.getenv("CHROMIUM_BINARY") or None,headless=True,args=['--no-sandbox','--disable-dev-shm-usage'])
        context=browser.new_context(viewport={'width':1440,'height':900},locale='zh-CN',accept_downloads=True)
        page=context.new_page();page.set_default_timeout(90000)
        def offline(r):
            if not r.request.url.startswith(a.url+'/') and not r.request.url.startswith('data:') and not r.request.url.startswith('blob:'+a.url+'/'):
                external.append(r.request.url);r.abort()
            else:r.continue_()
        page.route('**/*',offline)
        page.on('pageerror',lambda exc:errors.append(str(exc)))
        meta=httpx.get(a.url+'/api/v1/network/meta',trust_env=False).json()['data'];demo=meta['demo']['drive']
        roads=httpx.get(a.url+'/api/v1/network/roads?network_mode=drive',timeout=40,trust_env=False).json()['data']['features']
        sid=demo['blocked_segment_id'];road=next(f for f in roads if f['properties']['segment_id']==sid)
        page.goto(a.url+'/?e2e=1',wait_until='domcontentloaded')
        expect(page.get_by_test_id('notice')).to_contain_text('真实来源图层加载完成',timeout=90000)
        expect(page.get_by_test_id('topology-summary')).to_contain_text('无向物理路段')
        checks['topology_summary_visible']=True
        expect(page.locator('.leaflet-control-scale-line')).to_be_visible();assert page.locator('.leaflet-control-scale-line').inner_text().strip().endswith(('m','km'));checks['metric_map_scale_visible']=True
        (a.out/'exports').mkdir(exist_ok=True)
        def export_result(button,name):
            with page.expect_download(timeout=90000) as d:page.get_by_test_id(button).click()
            download=d.value;assert download.suggested_filename.endswith('.'+name.rsplit('.',1)[-1]);dest=a.out/'exports'/name;download.save_as(dest)
            return json.loads(dest.read_text(encoding='utf8'))
        if meta.get('terrain',{}).get('available'):
            with page.expect_response(lambda r:'/network/terrain/hillshade?' in r.url) as r:page.get_by_test_id('terrain-select').select_option('hillshade')
            assert r.value.status==200;expect(page.get_by_test_id('terrain-summary')).to_contain_text('30m');page.screenshot(path=str(a.out/'12_hillshade.png'));checks['terrain_hillshade_real_png']=True
            with page.expect_response(lambda r:'/network/terrain/slope?' in r.url) as r:page.get_by_test_id('terrain-select').select_option('slope')
            assert r.value.status==200;expect(page.get_by_test_id('terrain-summary')).to_contain_text('EPSG:3857');expect(page.locator('.map-legend')).to_contain_text('≥30°');page.screenshot(path=str(a.out/'13_slope.png'));checks['terrain_slope_real_png_legend']=True
            # Combine actual slope raster and the independently derived road risk-proxy style.
            risk=page.get_by_role('button',name='易灾参考');risk.click();expect(risk).to_have_class('selected');expect(page.get_by_test_id('risk-proxy-legend')).to_be_visible();expect(page.get_by_test_id('risk-proxy-summary')).to_contain_text('不自动封闭道路');page.screenshot(path=str(a.out/'14_slope_risk_overlay.png'));checks['terrain_risk_overlay_visible']=True;risk.click()
            page.get_by_test_id('terrain-select').select_option('none');expect(page.get_by_test_id('terrain-summary')).to_have_count(0);checks['terrain_toggle_restored']=True
        if meta.get('water_reference',{}).get('available'):
            toggle=page.get_by_test_id('water-occurrence-toggle');expect(toggle).to_be_visible()
            with page.expect_response(lambda r:'/network/water-reference?' in r.url) as rr:toggle.click()
            resp=rr.value;assert resp.status==200 and hashlib.sha256(resp.body()).hexdigest()==meta['water_reference']['png_sha256']
            expect(page.get_by_test_id('water-occurrence-summary')).to_contain_text('非洪水概率');expect(page.get_by_test_id('water-occurrence-summary')).to_contain_text('不参与路权与阻断')
            expect(page.get_by_test_id('water-occurrence-legend')).to_be_visible();expect(page.locator('.map-legend')).to_contain_text('≥50%')
            expect(page.locator('.leaflet-control-attribution')).to_contain_text('Source: EC JRC/Google')
            assert meta['water_reference']['risk_rule_use'] is False;checks['water_occurrence_actual_png_legend_attribution']=True
            risk=page.get_by_role('button',name='易灾参考');risk.click();expect(risk).to_have_class('selected');expect(page.get_by_test_id('risk-proxy-legend')).to_be_visible()
            page.screenshot(path=str(a.out/'16_water_occurrence.png'));checks['water_occurrence_and_risk_reference_combined']=True
            risk.click();toggle.click();expect(page.get_by_test_id('water-occurrence-summary')).to_have_count(0)
            expect(page.locator('.leaflet-control-attribution')).not_to_contain_text('Source: EC JRC/Google');checks['water_occurrence_toggle_restored']=True
        if meta.get('historical_reference',{}).get('available'):
            page.get_by_test_id('historical-toggle').click();expect(page.get_by_test_id('historical-summary')).to_contain_text('显示 1 个');expect(page.get_by_test_id('historical-summary')).to_contain_text('较粗 2 条');checks['historical_reference_accuracy_visible']=True
            page.screenshot(path=str(a.out/'11_historical_reference.png'));page.get_by_test_id('historical-toggle').click();expect(page.get_by_test_id('historical-summary')).to_have_count(0)
            checks['historical_reference_toggle_restored']=True
        # Actual map picks use pixels, not injection of application state.
        def click_geo(lon,lat):
            page.evaluate("([lat,lon])=>window.__GIS_MAP_TEST__.setView([lat,lon],18,{animate:false})",[lat,lon])
            page.wait_for_timeout(250)
            pt=page.evaluate("([lat,lon])=>{const q=window.__GIS_MAP_TEST__.latLngToContainerPoint([lat,lon]);const r=document.querySelector('[data-testid=map]').getBoundingClientRect();return [q.x+r.left,q.y+r.top]}",[lat,lon])
            page.mouse.click(*pt)
        page.get_by_test_id('pick-origin').click();l,b,_,_=meta['routing_buffer_wgs84'];click_geo(l+.001,b+.001);expect(page.get_by_test_id('error')).to_contain_text('研究区范围内');checks['outside_aoi_pick_rejected']=True;click_geo(demo['origin']['lon'],demo['origin']['lat'])
        page.get_by_test_id('pick-destination').click();click_geo(demo['destination']['lon'],demo['destination']['lat'])
        with page.expect_response(lambda r:r.url.endswith('/route/plan') and r.request.method=='POST') as rr:page.get_by_test_id('plan').click()
        manual=rr.value.json()['data'];assert manual['reachable'] and manual['metrics']['cost_consistent']
        assert math.isclose(manual['summary']['network_time_s'],demo['baseline_time_s'],abs_tol=1e-4)
        checks['manual_origin_destination']=True
        page.get_by_role('button',name='◎ 全域').click()
        with page.expect_response(lambda r:r.url.endswith('/route/plan') and r.request.method=='POST') as r:
            page.get_by_test_id('demo').click()
        base=r.value.json()['data'];expect(page.get_by_test_id('route-result')).to_be_visible()
        assert base['reachable'] and base['metrics']['cost_consistent']
        checks['baseline_time_s']=base['summary']['network_time_s'];checks['baseline_route_edges']=len(base['summary']['edge_ids'])
        assert abs(base['summary']['network_time_s']-demo['baseline_time_s'])<1e-4
        # Actual local browser download from the computed route, not an injected object.
        gx=export_result('export-geojson','baseline-route.geojson');assert gx['type']=='FeatureCollection' and gx['metadata']['kind']=='route';assert gx['features'][0]['geometry']==base['route_geojson']['geometry'];assert gx['features'][0]['properties']['analysis_layer']=='planned_route';checks['local_route_geojson_export']=True
        page.screenshot(path=str(a.out/'15_local_export.png'));page.locator('.right-panel').evaluate('(e)=>e.scrollTop=0')
        page.screenshot(path=str(a.out/'01_route.png'))
        # Reproducible classroom shortcut applies the *same real road ID*;
        # independent manual pixel-click verification remains below.
        with page.expect_response(lambda r:r.url.endswith('/route/plan') and r.request.method=='POST') as r:page.get_by_test_id('demo-block').click()
        fixed=r.value.json()['data'];assert sid in r.value.request.post_data_json['blocked_segment_ids'] and math.isclose(fixed['summary']['network_time_s'],demo['detour_time_s'],abs_tol=1e-6)
        with page.expect_response(lambda r:r.url.endswith('/route/plan') and r.request.method=='POST') as r:page.get_by_test_id('demo-block').click()
        assert math.isclose(r.value.json()['data']['summary']['network_time_s'],base['summary']['network_time_s'],abs_tol=1e-6);checks['classroom_fixed_real_block_shortcut']=True
        # Map is actually operated through a pixel click. The test-only hook is
        # used to position the viewport and compute midpoint screen coordinates.
        page.get_by_test_id('block').click()
        coords=road['geometry']['coordinates'];x=(coords[0][0]+coords[-1][0])/2;y=(coords[0][1]+coords[-1][1])/2
        page.evaluate("([lat,lon])=>window.__GIS_MAP_TEST__.setView([lat,lon],18,{animate:false})",[y,x])
        page.wait_for_timeout(250)
        xy=page.evaluate("([lat,lon])=>{const q=window.__GIS_MAP_TEST__.latLngToContainerPoint([lat,lon]);const r=document.querySelector('[data-testid=map]').getBoundingClientRect();return [q.x+r.left,q.y+r.top]}",[y,x])
        with page.expect_response(lambda r:r.url.endswith('/route/plan') and r.request.method=='POST') as r:
            page.mouse.click(*xy)
        assert sid in r.value.request.post_data_json['blocked_segment_ids'],r.value.request.post_data_json
        detour=r.value.json()['data'];assert detour['reachable'] and detour['summary']['network_time_s']>base['summary']['network_time_s']
        assert not set(detour['summary']['edge_ids'])&set(detour['affected_blocked_edges'])
        checks['detour_time_s']=detour['summary']['network_time_s'];checks['blocked_segment_clicked']=True
        exported=export_result('export-analysis','blocked-route-analysis.json');assert exported['kind']=='route' and sid in exported['input']['blocked_segment_ids'];assert math.isclose(exported['output']['summary']['network_time_s'],detour['summary']['network_time_s'],abs_tol=1e-7);assert math.isclose(exported['baseline']['summary']['network_time_s'],base['summary']['network_time_s'],abs_tol=1e-7);checks['local_blocked_route_analysis_export']=True
        page.get_by_role('button',name='◎ 全域').click();page.wait_for_timeout(400);expect(page.get_by_test_id('route-result')).to_be_visible()
        page.locator('.right-panel').evaluate('(e)=>e.scrollTop=0');page.screenshot(path=str(a.out/'02_detour.png'))
        with page.expect_response(lambda r:r.url.endswith('/route/plan') and r.request.method=='POST') as r:page.get_by_test_id('reset').click()
        assert math.isclose(r.value.json()['data']['summary']['network_time_s'],base['summary']['network_time_s'])
        checks['reset_restores']=True
        page.get_by_test_id('damage-factor').fill('0.5')
        page.get_by_test_id('damage').click()
        with page.expect_response(lambda r:r.url.endswith('/route/plan') and r.request.method=='POST') as r:
            click_geo(x,y)
        dg=r.value.json()['data']
        assert r.value.request.post_data_json['damage_segment_factors'][str(sid)]==.5
        assert dg['affected_damage_edges'] and dg['metrics']['cost_consistent']
        assert dg['summary']['network_time_s']>base['summary']['network_time_s']
        checks['damage_factor_half']=True
        checks['damage_route_time_s']=dg['summary']['network_time_s']
        page.screenshot(path=str(a.out/'06_damage.png'))
        with page.expect_response(lambda r:r.url.endswith('/route/plan') and r.request.method=='POST') as r:page.get_by_test_id('reset').click()
        assert math.isclose(r.value.json()['data']['summary']['network_time_s'],base['summary']['network_time_s'])
        # Invalid self-crossing polygon stays a draft, user can undo; no false closure.
        page.get_by_test_id('polygon').click()
        page.evaluate("([lat,lon])=>window.__GIS_MAP_TEST__.setView([lat,lon],18,{animate:false})",[y,x]);page.wait_for_timeout(250)
        for dx,dy in ((-.00005,-.00005),(.00005,.00005),(-.00005,.00005),(.00005,-.00005)):
            pix=page.evaluate("([lat,lon])=>{const q=window.__GIS_MAP_TEST__.latLngToContainerPoint([lat,lon]);const r=document.querySelector('[data-testid=map]').getBoundingClientRect();return [q.x+r.left,q.y+r.top]}",[y+dy,x+dx]);page.mouse.click(*pix)
        page.get_by_role('button',name='确认区域 (4 点)').click();expect(page.get_by_test_id('error')).to_contain_text('自交');expect(page.locator('.tiny-badge')).to_have_text('0');page.get_by_test_id('undo-polygon').click();expect(page.get_by_role('button',name='确认区域 (3 点)')).to_be_visible();checks['invalid_polygon_draft_undo']=True;page.get_by_test_id('polygon').click()
        # Draw a small valid polygon around the same road via actual map clicks.
        page.get_by_test_id('polygon').click()
        page.evaluate("([lat,lon])=>window.__GIS_MAP_TEST__.setView([lat,lon],18,{animate:false})",[y,x])
        page.wait_for_timeout(250)
        for dx,dy in ((-0.00005,-0.00005),(0.00005,-0.00005),(0.00005,0.00005),(-0.00005,0.00005)):
            pix=page.evaluate("([lat,lon])=>{const q=window.__GIS_MAP_TEST__.latLngToContainerPoint([lat,lon]);const r=document.querySelector('[data-testid=map]').getBoundingClientRect();return [q.x+r.left,q.y+r.top]}",[y+dy,x+dx])
            page.mouse.click(*pix)
        with page.expect_response(lambda r:r.url.endswith('/route/plan') and r.request.method=='POST') as r:
            page.get_by_role('button',name='确认区域 (4 点)').click()
        pg=r.value.json()['data']
        assert r.value.request.post_data_json['avoid_polygons'] and pg['affected_blocked_edges']
        assert not set(pg['summary']['edge_ids'])&set(pg['affected_blocked_edges'])
        checks['polygon_closure']=True
        with page.expect_response(lambda r:r.url.endswith('/route/plan') and r.request.method=='POST') as r:page.get_by_test_id('reset').click()
        assert math.isclose(r.value.json()['data']['summary']['network_time_s'],base['summary']['network_time_s'])
        with page.expect_response(lambda r:r.url.endswith('/route/plan') and r.request.method=='POST') as r:page.get_by_role('button',name='最短距离').click()
        assert r.value.json()['data']['impedance']=='distance'
        expect(page.get_by_test_id('route-result')).to_be_visible()
        with page.expect_response(lambda r:r.url.endswith('/route/plan') and r.request.method=='POST') as r:
            page.locator('.left-panel select').select_option('dijkstra')
        assert r.value.json()['data']['impedance']=='distance' and 'dijkstra' in r.value.json()['data']['metrics']
        checks['distance_dijkstra_switch']=True
        with page.expect_response(lambda r:r.url.endswith('/route/plan') and r.request.method=='POST') as r:page.get_by_role('button',name='最快时间').click()
        with page.expect_response(lambda r:r.url.endswith('/route/plan') and r.request.method=='POST') as r:page.locator('.left-panel select').select_option('both')
        # Keep the actual blocked road through service-area and siting tabs, proving
        # comparison uses the scenario that was created through the map.
        page.get_by_test_id('block').click()
        with page.expect_response(lambda r:r.url.endswith('/route/plan') and r.request.method=='POST') as r:click_geo(x,y)
        assert sid in r.value.request.post_data_json['blocked_segment_ids']
        page.get_by_role('button',name='02 服务区分析').click()
        page.get_by_role('button',name='救援出站').click()
        hosp=next(f['properties']['fac_id'] for f in meta['facilities_geojson']['features'] if f['properties']['fac_type']=='hospital' and f['properties']['drive_node_id'] is not None)
        page.locator('.left-panel select').select_option(str(hosp))
        with page.expect_response(lambda r:r.url.endswith('/service-area/isochrone') and r.request.method=='POST') as r:page.get_by_test_id('iso').click()
        outbound=r.value.json()['data'];assert outbound['direction']=='outbound' and outbound['network_mode']=='drive'
        checks['outbound_thresholds']=len(outbound['statistics'])
        page.get_by_role('button',name='疏散入站').click()
        facility=next(f['properties']['fac_id'] for f in meta['facilities_geojson']['features'] if f['properties']['selection_eligible'])
        page.locator('.left-panel select').select_option(str(facility))
        with page.expect_response(lambda r:r.url.endswith('/service-area/isochrone') and r.request.method=='POST') as r:page.get_by_test_id('iso').click()
        iso=r.value.json()['data'];assert iso['direction']=='inbound' and len(iso['statistics'])==3
        assert all(x['covered_population'] is not None for x in iso['statistics'])
        checks['inbound_thresholds']=len(iso['statistics']);expect(page.get_by_test_id('iso-result')).to_be_visible()
        geo=export_result('export-geojson','inbound-isochrone.geojson');actual=[f for f in geo['features'] if f['properties']['analysis_layer']=='isochrones'];assert [f['geometry'] for f in actual]==[f['geometry'] for f in iso['isochrones_geojson']['features']];checks['local_service_area_geojson_export']=True
        page.locator('.right-panel').evaluate('(e)=>e.scrollTop=0');page.screenshot(path=str(a.out/'03_isochrone.png'));page.get_by_role('button',name='◎ 全域').click();page.wait_for_timeout(350);page.screenshot(path=str(a.out/'07_isochrone_overview.png'))
        # Changing one threshold must clear stale result before any explicit recomputation.
        page.get_by_role('checkbox',name='15 分钟').uncheck();expect(page.get_by_test_id('iso-result')).to_have_count(0);checks['threshold_change_invalidates_previous_result']=True;expect(page.get_by_test_id('analysis-export')).to_have_count(0);checks['stale_analysis_export_removed']=True;page.get_by_role('checkbox',name='15 分钟').check()
        page.get_by_role('button',name='03 避难所选址').click()
        with page.expect_response(lambda r:r.url.endswith('/siting/mclp') and r.request.method=='POST',timeout=120000) as r:page.get_by_test_id('siting').click()
        sol=r.value.json()['data'];assert len(sol['selected_facilities'])==3 and math.isclose(sol['total_population'],meta['population']['population_total'])
        checks['selected_facilities']=len(sol['selected_facilities']);checks['coverage_rate_pct']=sol['coverage_rate_pct'];expect(page.get_by_test_id('siting-result')).to_be_visible()
        gx=export_result('export-geojson','siting-coverage.geojson');assert gx['metadata']['service_area_geometries_included'];assert sum(f['properties']['analysis_layer']=='selected_facilities' for f in gx['features'])==3;assert sum(f['properties']['analysis_layer']=='selected_demand_coverage' for f in gx['features'])==len(sol['demands_geojson']['features']);checks['local_siting_geojson_export']=True
        page.locator('.right-panel').evaluate('(e)=>e.scrollTop=0');page.screenshot(path=str(a.out/'04_siting.png'));page.get_by_role('button',name='◎ 全域').click();page.wait_for_timeout(350);page.screenshot(path=str(a.out/'08_siting_overview.png'))
        with page.expect_response(lambda r:r.url.endswith('/scenario/compare') and r.request.method=='POST',timeout=120000) as r:page.get_by_test_id('compare').click()
        comp=r.value.json()['data']
        assert sid in r.value.request.post_data_json['blocked_segment_ids']
        assert comp['route']['network_time_delta_s']>0
        assert comp['siting']['fixed_after']['coverage_rate_pct']<=comp['siting']['baseline']['coverage_rate_pct']+1e-9
        checks['compare_with_actual_blocked_route']=True
        checks['compare_blocked_time_delta_s']=comp['route']['network_time_delta_s']
        expect(page.get_by_test_id('export-scope')).to_have_value('comparison');e=export_result('export-analysis','scenario-comparison.json');assert e['kind']=='comparison' and sid in e['input']['blocked_segment_ids'] and math.isclose(e['output']['route']['network_time_delta_s'],comp['route']['network_time_delta_s'],abs_tol=1e-7);checks['local_comparison_analysis_export']=True
        expect(page.get_by_test_id('comparison')).to_be_visible();page.get_by_test_id('dispatch-route-comparison').scroll_into_view_if_needed();expect(page.get_by_test_id('dispatch-route-comparison')).to_contain_text('网络时间差');checks['route_dispatch_comparison_visible']=True;page.screenshot(path=str(a.out/'05_comparison.png'))
        page.get_by_test_id('reset').click()
        with page.expect_response(lambda r:r.url.endswith('/scenario/compare') and r.request.method=='POST',timeout=120000) as r:page.get_by_test_id('compare').click()
        comp=r.value.json()['data'];assert comp['siting']['coverage_drop_pp']==0 and comp['route']['network_time_delta_s']==0
        checks['compare_baseline_no_closure']=True
        # Large candidate selection remains available with all population stats,
        # expensive individual service-area polygons are explicitly omitted.
        page.get_by_role('slider',name='选址数量').fill('37');page.get_by_test_id('siting-threshold').select_option('20')
        with page.expect_response(lambda r:r.url.endswith('/siting/mclp') and r.request.method=='POST') as r:page.get_by_test_id('siting').click()
        high=r.value.json()['data'];assert len(high['selected_facilities'])==37 and not high['service_area_geometries_included'];expect(page.get_by_test_id('siting-result')).to_contain_text('隐藏逐设施服务面');checks['high_k_stats_preserved_geometry_budget']=True
        gx=export_result('export-geojson','high-k-coverage.geojson');assert not gx['metadata']['service_area_geometries_included'] and sum(f['properties']['analysis_layer']=='selected_facilities' for f in gx['features'])==37 and not any(f['properties']['analysis_layer']=='selected_service_areas' for f in gx['features']);checks['high_k_export_no_invented_service_geometry']=True
        page.get_by_role('button',name='01 路径规划').click()
        with page.expect_response(lambda r:r.url.endswith('/route/plan') and r.request.method=='POST') as r:page.get_by_test_id('demo').click()
        wr=r.value.json()['data'];assert wr['network_mode']=='walk' and wr['reachable']
        checks['walk_route']=True
        # Actual desktop 1366 × 768 and narrow Android-class viewport checks.
        page.set_viewport_size({'width':1366,'height':768});page.wait_for_timeout(250)
        assert page.evaluate('document.documentElement.scrollWidth <= window.innerWidth+1')
        expect(page.get_by_test_id('route-result')).to_be_visible();page.get_by_role('button',name='◎ 全域').click();page.screenshot(path=str(a.out/'09_desktop_1366.png'));checks['desktop_1366_no_horizontal_scroll']=True
        page.set_viewport_size({'width':412,'height':915});page.wait_for_timeout(300)
        assert page.evaluate('document.documentElement.scrollWidth <= window.innerWidth+1')
        expect(page.get_by_test_id('demo')).to_be_visible();page.get_by_test_id('map').scroll_into_view_if_needed();page.get_by_role('button',name='◎ 全域').click();page.screenshot(path=str(a.out/'10_narrow_412.png'));checks['narrow_412_no_horizontal_scroll']=True
        if meta.get('water_reference',{}).get('available'):
            page.get_by_test_id('water-occurrence-toggle').click();expect(page.get_by_test_id('water-occurrence-legend')).to_be_visible()
            assert page.evaluate('document.documentElement.scrollWidth<=window.innerWidth+1')
            assert page.evaluate("()=>{const a=document.querySelector('.floating-tools').getBoundingClientRect(),b=document.querySelector('[data-testid=map]').getBoundingClientRect();return a.left>=b.left-1&&a.right<=b.right+1}")
            page.get_by_test_id('water-occurrence-toggle').click();checks['water_occurrence_narrow_no_horizontal_overflow']=True
        assert not external,external
        assert not errors,errors
        checks['external_network_requests']=0;checks['browser_page_errors']=0
        (a.out/'browser_checks.json').write_text(json.dumps({'status':'PASS','checks':checks},ensure_ascii=False,indent=2), encoding='utf-8')
        print('PASS',checks)
        browser.close()
if __name__=='__main__':main()
