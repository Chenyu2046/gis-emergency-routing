"""Actual local Chromium exercise of review geometry and explicit teaching cohort selection."""
import argparse,asyncio,json,math,os,time
from pathlib import Path
import httpx
from playwright.async_api import async_playwright,expect

async def run(url,out):
    out.mkdir(parents=True,exist_ok=True)
    async with httpx.AsyncClient(timeout=3,trust_env=False) as c:
        for _ in range(120):
            try:
                if (await c.get(url+'/healthz')).status_code==200:break
            except httpx.HTTPError:pass
            await asyncio.sleep(.5)
        else:raise RuntimeError('server not ready')
        m=(await c.get(url+'/api/v1/network/meta')).json()['data']
    policies={x['id']:x for x in m['candidate_review']['policies']}
    assert [x['count'] for x in policies.values()]==[37,32,36,29]
    strict='mapped_footprint_gt1000m2_and_80pct_sampled_slope_le10deg';area='mapped_footprint_gt1000m2';point='point_slope_le10deg'
    trace=json.loads(Path('data/private_input/candidate_review/candidate_review.json').read_text(encoding='utf-8'))['scenario_results']
    target={(x['scenario'],x['threshold_s'],x['k']):x for x in trace}
    den=m['population']['population_total'];checks={};external=[];errors=[];siting_requests=[]
    async with async_playwright() as p:
        browser=await p.chromium.launch(executable_path=os.getenv('CHROMIUM_BINARY') or None,headless=True,args=['--no-sandbox','--disable-dev-shm-usage'])
        page=await browser.new_page(viewport={'width':1440,'height':900},locale='zh-CN',accept_downloads=True)
        page.set_default_timeout(90000)
        async def offline(route):
            if route.request.url.startswith((url+'/','data:','blob:'+url+'/')):await route.continue_()
            else:external.append(route.request.url);await route.abort()
        await page.route('**/*',offline)
        page.on('pageerror',lambda e:errors.append(str(e)))
        page.on('request',lambda r:siting_requests.append(r.post_data_json) if r.url.endswith('/siting/mclp') and r.method=='POST' else None)
        await page.goto(url+'/?e2e=1',wait_until='domcontentloaded');await expect(page.get_by_test_id('notice')).to_contain_text('真实来源图层加载完成')
        await page.get_by_role('button',name='03 避难所选址').click()
        policy=page.get_by_test_id('candidate-policy');slider=page.get_by_role('slider',name='选址数量');threshold=page.get_by_test_id('siting-threshold')
        await expect(policy).to_have_value('baseline_all');await expect(page.get_by_test_id('candidate-count')).to_contain_text('37')
        await expect(page.get_by_test_id('siting')).to_be_enabled()
        toggle=page.get_by_test_id('candidate-review-toggle');await expect(toggle).to_have_attribute('aria-pressed','false')
        checks['baseline_policy_and_overlay_default_off']=True
        before=len(siting_requests)
        async with page.expect_response(lambda r:r.url.endswith('/network/candidate-review')) as rr:await toggle.click()
        r=await rr.value;assert r.status==200;g=(await r.json())['data']['feature_collection']
        assert len(g['features'])==44 and sum(f['properties']['geometry_kind']=='mapped_footprint' for f in g['features'])==33
        assert all(f['properties']['official_status_verified'] is False and f['properties']['capacity_people'] is None for f in g['features'])
        await expect(page.get_by_test_id('candidate-review-legend')).to_be_visible();await expect(page.get_by_test_id('candidate-review-summary')).to_contain_text('面积未知')
        assert len(siting_requests)==before;checks['actual_44_geometry_overlay_no_automatic_siting']=True
        await slider.fill('6');await threshold.select_option('15')
        async def sit():
            async with page.expect_response(lambda r:r.url.endswith('/siting/mclp') and r.request.method=='POST') as q:await page.get_by_test_id('siting').click()
            resp=await q.value;assert resp.status==200;return resp.request.post_data_json,(await resp.json())['data']
        req,baseline=await sit();await expect(page.get_by_test_id('siting-result')).to_be_visible()
        x=target[('baseline_all',900,6)];assert 'candidate_ids' not in req and math.isclose(baseline['coverage_rate_pct'],x['coverage_rate_pct'],abs_tol=1e-10)
        assert math.isclose(baseline['total_population'],den,abs_tol=1e-7);await page.screenshot(path=str(out/'19_candidate_baseline.png'))
        checks['actual_baseline_k6_15m_independent_match']=True
        await policy.select_option(area);await expect(page.get_by_test_id('candidate-count')).to_contain_text('32');await expect(page.get_by_test_id('siting-result')).to_have_count(0);await expect(page.get_by_test_id('analysis-export')).to_have_count(0)
        await policy.select_option(point);await expect(page.get_by_test_id('candidate-count')).to_contain_text('36')
        checks['policy_counts_area_slope_and_old_export_invalidated']=True
        # Hold a real backend response; changing the cohort must discard it, not resurrect old exported results.
        ready=asyncio.Event();release=asyncio.Event();captured={}
        async def hold(route):
            response=await route.fetch();captured['status']=response.status;captured['request']=route.request.post_data_json;captured['body']=(await response.json())['data'];ready.set()
            await release.wait();await route.fulfill(response=response)
        await page.route('**/api/v1/siting/mclp',hold)
        await page.get_by_test_id('siting').click();await asyncio.wait_for(ready.wait(),timeout=90)
        assert captured['status']==200 and captured['request']['candidate_ids']==policies[point]['candidate_ids']
        assert math.isclose(captured['body']['coverage_rate_pct'],target[(point,900,6)]['coverage_rate_pct'],abs_tol=1e-10)
        await policy.select_option(strict);await expect(page.get_by_test_id('candidate-count')).to_contain_text('29')
        release.set();await page.wait_for_timeout(600);await page.unroute('**/api/v1/siting/mclp',hold)
        await expect(page.get_by_test_id('siting-result')).to_have_count(0);await expect(page.get_by_test_id('analysis-export')).to_have_count(0)
        checks['late_actual_prior_policy_response_rejected']=True
        # Confirm reducing feasible cohort safely limits k, not server error or silently keeping invalid values.
        await policy.select_option('baseline_all');await slider.fill('37');await policy.select_option(strict)
        await expect(slider).to_have_value('29');await expect(slider).to_have_attribute('max','29')
        await slider.fill('6');checks['k_automatically_clamped_to_valid_cohort']=True
        req,filtered=await sit();await expect(page.get_by_test_id('siting-result')).to_be_visible()
        expected=target[(strict,900,6)];assert req['candidate_ids']==policies[strict]['candidate_ids']
        assert filtered['available_candidate_count']==29 and [x['fac_id'] for x in filtered['selected_facilities']]==expected['picked_fac_ids']
        assert math.isclose(filtered['coverage_rate_pct'],expected['coverage_rate_pct'],abs_tol=1e-10) and math.isclose(filtered['total_population'],baseline['total_population'],abs_tol=1e-7)
        assert filtered['coverage_rate_pct']<baseline['coverage_rate_pct'];checks['actual_strict_cohort_k6_15m_changes_coverage_fixed_denominator']=True
        await page.screenshot(path=str(out/'20_candidate_strict.png'))
        async with page.expect_download() as dd:await page.get_by_test_id('export-analysis').click()
        dest=out/'strict_candidate_analysis.json';await (await dd.value).save_as(dest)
        x=json.loads(dest.read_text(encoding='utf-8'));assert x['input']['candidate_ids']==policies[strict]['candidate_ids'] and x['analysis_context']['candidate_screen']['id']==strict
        async with page.expect_download() as dd:await page.get_by_test_id('export-geojson').click()
        gpath=out/'strict_candidate_coverage.geojson';await (await dd.value).save_as(gpath)
        gd=json.loads(gpath.read_text(encoding='utf-8'));assert gd['metadata']['analysis_context']['candidate_screen']['id']==strict
        checks['actual_json_geojson_exports_preserve_policy_and_candidate_ids']=True
        async with page.expect_response(lambda r:r.url.endswith('/scenario/compare')) as rr:await page.get_by_test_id('compare').click()
        response=await rr.value;assert response.status==200
        assert response.request.post_data_json['siting_request']['candidate_ids']==policies[strict]['candidate_ids']
        cmp=(await response.json())['data']['siting']
        for stage in ('baseline','fixed_after','reselected'):
            assert cmp[stage]['available_candidate_count']==29 and math.isclose(cmp[stage]['coverage_rate_pct'],filtered['coverage_rate_pct'],abs_tol=1e-10) and math.isclose(cmp[stage]['total_population'],den,abs_tol=1e-7)
        await expect(page.get_by_test_id('comparison')).to_be_visible();checks['scenario_compare_preserves_current_candidate_cohort']=True
        # Layer visibility is independent from chosen cohort and actual current result.
        await toggle.click();await expect(page.get_by_test_id('candidate-review-summary')).to_have_count(0)
        await expect(policy).to_have_value(strict);await expect(page.get_by_test_id('siting-result')).to_be_visible()
        checks['hide_overlay_preserves_selected_cohort_and_result']=True
        await page.set_viewport_size({'width':412,'height':915});await toggle.click()
        await expect(page.get_by_test_id('candidate-review-summary')).to_be_visible()
        assert await page.evaluate('document.documentElement.scrollWidth <= window.innerWidth + 1')
        assert await page.locator('.floating-tools').evaluate('(e)=>e.getBoundingClientRect().left>=0&&e.getBoundingClientRect().right<=window.innerWidth+1')
        checks['narrow_layout_review_controls_within_viewport']=True
        await browser.close()
    assert not external and not errors,(external,errors)
    out_data={'status':'PASS','checks':checks,'check_count':len(checks),'source_reference_group':44,'candidate_counts':[37,32,36,29],'actual_k6_15m_baseline_coverage_pct':baseline['coverage_rate_pct'],'actual_strict_coverage_pct':filtered['coverage_rate_pct'],'fixed_model_population_denominator':den,'external_requests':0,'page_errors':0,'claim_boundary':'Real local Chromium, real backend responses and actual private data; one response latency controlled, not fabricated. Teaching filter not official safety qualification or capacity.'}
    (out/'candidate_browser_checks.json').write_text(json.dumps(out_data,indent=2)+'\n', encoding='utf-8');print(json.dumps(out_data,indent=2))

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--url',default='http://127.0.0.1:8765');p.add_argument('--out',type=Path,required=True);a=p.parse_args();asyncio.run(run(a.url,a.out))
