"""Real Chromium P15 inventory and explicit teaching-scenario integration."""
import argparse,json,math,os,time
from pathlib import Path
import httpx
from playwright.sync_api import sync_playwright,expect

def run(url,out):
    out.mkdir(parents=True,exist_ok=True)
    for _ in range(120):
        try:
            if httpx.get(url+'/healthz',timeout=1,trust_env=False).status_code==200:break
        except httpx.HTTPError:pass
        time.sleep(.5)
    else:raise RuntimeError('server not ready')
    checks={};external=[];errors=[];route_requests=[]
    def route_url(r):return r.url.endswith('/route/plan') and r.request.method=='POST'
    with sync_playwright() as p:
        browser=p.chromium.launch(executable_path=os.getenv('CHROMIUM_BINARY') or None,headless=True,args=['--no-sandbox','--disable-dev-shm-usage'])
        page=browser.new_page(viewport={'width':1440,'height':900},locale='zh-CN',accept_downloads=True)
        page.set_default_timeout(90000)
        def offline(r):
            if r.request.url.startswith((url+'/','data:','blob:'+url+'/')):r.continue_()
            else:external.append(r.request.url);r.abort()
        page.route('**/*',offline)
        page.on('pageerror',lambda e:errors.append(str(e)))
        page.on('request',lambda r:route_requests.append(r.post_data_json) if r.url.endswith('/route/plan') and r.method=='POST' else None)
        page.goto(url+'/?e2e=1',wait_until='domcontentloaded')
        expect(page.get_by_test_id('notice')).to_contain_text('真实来源图层加载完成')
        toggle=page.get_by_test_id('ground-failure-toggle');expect(toggle).to_have_attribute('aria-pressed','false')
        expect(page.get_by_test_id('ground-failure-summary')).to_have_count(0)
        expect(page.locator('.tiny-badge')).to_have_text('0');checks['optional_layer_default_off_no_closure']=True
        # Ordinary route remains identical when an actual historical data layer is loaded.
        with page.expect_response(route_url) as base_response:page.get_by_test_id('demo').click()
        ordinary=base_response.value.json()['data'];expect(page.get_by_test_id('route-result')).to_be_visible()
        before=len(route_requests)
        with page.expect_response(lambda r:r.url.endswith('/network/ground-failure-reference')) as inventory_response:toggle.click()
        resp=inventory_response.value;assert resp.status==200;payload=resp.json()['data']
        from collections import Counter
        assert Counter(f['properties']['role'] for f in payload['feature_collection']['features'])=={'primary_xu':198,'secondary_li':156,'gorum_point':76}
        expect(page.get_by_test_id('ground-failure-summary')).to_contain_text('非当前灾情')
        expect(page.get_by_test_id('ground-failure-legend')).to_be_visible()
        expect(page.locator('.leaflet-control-attribution')).to_contain_text('USGS GFDB')
        expect(page.locator('.tiny-badge')).to_have_text('0')
        assert len(route_requests)==before
        checks['actual_430_features_legend_attribution_no_auto_route']=True
        # Real display map and report screenshot; do not use the image as authoritative positioning.
        page.screenshot(path=str(out/'17_historical_inventory.png'))
        toggle.click();expect(page.get_by_test_id('ground-failure-summary')).to_have_count(0)
        expect(page.locator('.leaflet-control-attribution')).not_to_contain_text('USGS GFDB')
        assert len(route_requests)==before
        with page.expect_response(route_url) as again:page.get_by_test_id('plan').click()
        assert again.value.json()['data']['summary']['edge_ids']==ordinary['summary']['edge_ids']
        checks['hide_overlay_and_replan_same_baseline']=True
        d=payload['demo'];assert d['simulation_only'] and len(d['blocked_segment_ids'])==90
        with page.expect_response(lambda r:route_url(r) and len(r.request.post_data_json.get('blocked_segment_ids',[]))==90) as blocked_resp:
            page.get_by_test_id('ground-failure-demo').click()
        q=blocked_resp.value;scenario=q.json()['data'];req=q.request.post_data_json
        assert req['origin']==d['origin'] and req['destination']==d['destination'] and req['blocked_segment_ids']==d['blocked_segment_ids']
        assert math.isclose(scenario['summary']['network_time_s'],3738.181753592891,abs_tol=1e-7)
        assert len(scenario['affected_blocked_edges'])==130 and scenario['metrics']['cost_consistent']
        assert not set(scenario['summary']['edge_ids'])&set(scenario['affected_blocked_edges'])
        expect(page.get_by_test_id('notice')).to_contain_text('非2008实际封路')
        expect(page.locator('.tiny-badge')).to_have_text('90')
        expect(page.get_by_test_id('route-result')).to_contain_text('相较基线')
        expect(toggle).to_have_attribute('aria-pressed','true')
        expect(page.get_by_test_id('analysis-export')).to_be_visible()
        checks['explicit_f1_90_physical_130_directed_edges_actual_route']=True
        page.screenshot(path=str(out/'18_historical_scenario.png'))
        # Export is actual file download and retains scenario input.
        with page.expect_download() as dd:page.get_by_test_id('export-analysis').click()
        dst=out/'historical_scenario_export.json';dd.value.save_as(dst)
        ex=json.loads(dst.read_text(encoding='utf-8'));assert ex['input']['blocked_segment_ids']==d['blocked_segment_ids'];assert ex['kind']=='route'
        assert ex['analysis_context']['historical_closure']['scenario_id']=='F1_xu_polygon_intersection' and ex['analysis_context']['historical_closure']['simulation_only'] is True and 'USGS GFDB' in ex['source_attribution']
        checks['actual_download_preserves_explicit_f1_ids']=True
        before=len(route_requests);toggle.click();expect(page.locator('.tiny-badge')).to_have_text('90')
        expect(page.get_by_test_id('ground-failure-summary')).to_have_count(0);assert len(route_requests)==before
        checks['hiding_reference_does_not_clear_explicit_closure']=True
        with page.expect_response(lambda r:route_url(r) and not r.request.post_data_json.get('blocked_segment_ids')) as cleared:
            page.get_by_test_id('reset').click()
        reset=cleared.value.json()['data'];assert math.isclose(reset['summary']['network_time_s'],1367.6685752495937,abs_tol=1e-8)
        expect(page.locator('.tiny-badge')).to_have_text('0');checks['reset_restores_same_historical_demo_baseline']=True
        page.get_by_role('button',name='最短距离').click();expect(page.get_by_test_id('ground-failure-demo')).to_be_disabled()
        page.get_by_role('button',name='最快时间').click();expect(page.get_by_test_id('ground-failure-demo')).to_be_enabled()
        checks['historical_demo_requires_drive_time']=True
        page.set_viewport_size({'width':412,'height':915});toggle.click();expect(page.get_by_test_id('ground-failure-summary')).to_be_visible()
        assert page.evaluate('document.documentElement.scrollWidth <= window.innerWidth + 1')
        assert page.locator('.floating-tools').evaluate('(e)=>e.getBoundingClientRect().left >= 0 && e.getBoundingClientRect().right <= window.innerWidth + 1')
        checks['narrow_layout_history_controls_within_viewport']=True
        browser.close()
    assert not external and not errors,(external,errors)
    result={'status':'PASS','checks':checks,'check_count':len(checks),'external_requests':len(external),'page_errors':len(errors),'actual_historical_demo_baseline_s':reset['summary']['network_time_s'],'actual_historical_demo_blocked_s':scenario['summary']['network_time_s'],'actual_f1_physical_segments':90,'actual_f1_drive_edges':130,'source_display_features':430,'claim_boundary':'real local Chromium; historical source and simulated closure, not real disaster navigation; no Windows native test'}
    (out/'history_browser_checks.json').write_text(json.dumps(result,indent=2)+'\n', encoding='utf-8');print(json.dumps(result,indent=2))

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--url',default='http://127.0.0.1:8765');p.add_argument('--out',type=Path,required=True);a=p.parse_args();run(a.url,a.out)
