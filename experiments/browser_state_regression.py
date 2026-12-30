"""Actual browser negative-control/positive regression for cross-tab scenario staleness.

No API mock: the delayed request below is fetched from the genuine local
service and its untouched response is released after changing a map control.
All coordinates and IDs are public only as aggregate boolean checks; detailed
actual downloaded JSON stays in the private output directory.
"""
import argparse,asyncio,json,math,os
from pathlib import Path
import httpx
from playwright.async_api import async_playwright,expect

async def main():
    p=argparse.ArgumentParser();p.add_argument('--url',default='http://127.0.0.1:8765');p.add_argument('--out',type=Path,required=True);p.add_argument('--expect-before-fix',action='store_true');a=p.parse_args();a.out.mkdir(parents=True,exist_ok=True)
    before=a.expect_before_fix;external=[];errors=[];checks={}
    async with httpx.AsyncClient(base_url=a.url,trust_env=False,timeout=60) as c:
        for _ in range(90):
            try:
                if (await c.get('/healthz',timeout=1)).status_code==200:break
            except httpx.HTTPError:pass
            await asyncio.sleep(1)
        else:raise RuntimeError('service not ready')
        meta=(await c.get('/api/v1/network/meta')).json()['data'];roads=(await c.get('/api/v1/network/roads?network_mode=drive')).json()['data']['features']
    demo=meta['demo']['drive'];sid=demo['blocked_segment_id'];road=next(f for f in roads if f['properties']['segment_id']==sid);coords=road['geometry']['coordinates'];x=(coords[0][0]+coords[-1][0])/2;y=(coords[0][1]+coords[-1][1])/2
    origin=demo['origin'];destination=demo['destination']
    hospital=next(f['properties']['fac_id'] for f in meta['facilities_geojson']['features'] if f['properties']['fac_type']=='hospital' and f['properties']['drive_node_id'] is not None)
    async with async_playwright() as pw:
        browser=await pw.chromium.launch(executable_path=os.getenv('CHROMIUM_BINARY') or None,headless=True,args=['--no-sandbox','--disable-dev-shm-usage'])
        ctx=await browser.new_context(viewport={'width':1440,'height':900},accept_downloads=True,locale='zh-CN');page=await ctx.new_page();page.set_default_timeout(90000)
        async def offline(route):
            if not route.request.url.startswith(a.url+'/') and not route.request.url.startswith(('data:','blob:'+a.url+'/')):
                external.append(route.request.url);await route.abort()
            else:await route.continue_()
        await page.route('**/*',offline);page.on('pageerror',lambda exc:errors.append(str(exc)))
        async def click_geo(lon,lat):
            await page.evaluate('([lat,lon])=>window.__GIS_MAP_TEST__.setView([lat,lon],18,{animate:false})',[lat,lon]);await page.wait_for_timeout(250)
            pos=await page.evaluate("([lat,lon])=>{const q=window.__GIS_MAP_TEST__.latLngToContainerPoint([lat,lon]);const r=document.querySelector('[data-testid=map]').getBoundingClientRect();return [q.x+r.left,q.y+r.top]}",[lat,lon])
            await page.mouse.click(*pos)
        async def route_response(button):
            async with page.expect_response(lambda r:r.url.endswith('/route/plan') and r.request.method=='POST') as future:await button.click()
            return (await future.value)
        async def download(name):
            async with page.expect_download() as future:await page.get_by_test_id('export-analysis').click()
            d=await future.value;target=a.out/name;await d.save_as(target);return json.loads(target.read_text(encoding='utf-8'))
        await page.goto(a.url+'/?e2e=1',wait_until='domcontentloaded');await expect(page.get_by_test_id('notice')).to_contain_text('真实来源图层加载完成')
        await route_response(page.get_by_test_id('demo'));await expect(page.get_by_test_id('route-result')).to_be_visible()
        await page.get_by_role('button',name='02 服务区分析').click()
        # Change the real physical road scenario while the route result is not visible.
        await page.get_by_test_id('block').click()
        async with page.expect_response(lambda r:'/network/pick?' in r.url) as picked:await click_geo(x,y)
        assert (await (await picked.value).json())['data']['segment_id']==sid
        await expect(page.locator('.tiny-badge')).to_have_text('1')
        if before:
            await page.get_by_role('button',name='01 路径规划').click();await expect(page.get_by_test_id('route-result')).to_be_visible()
            old=await download('negative-cross-tab-route.json')
            assert old['input']['blocked_segment_ids']==[] and math.isclose(old['output']['summary']['network_time_s'],demo['baseline_time_s'],abs_tol=1e-7)
            checks['stale_route_export_after_service_tab_scenario_change_reproduced']=True
            await route_response(page.get_by_test_id('plan'))
        else:
            # Real same-OD route auto-recomputes on returning to the route tab.
            resp=await route_response(page.get_by_role('button',name='01 路径规划'))
            data=(await resp.json())['data'];assert resp.request.post_data_json['blocked_segment_ids']==[sid] and math.isclose(data['summary']['network_time_s'],demo['detour_time_s'],abs_tol=1e-7)
            await expect(page.get_by_test_id('route-result')).to_be_visible();new=await download('positive-cross-tab-route.json')
            assert new['input']['blocked_segment_ids']==[sid] and math.isclose(new['output']['summary']['network_time_s'],demo['detour_time_s'],abs_tol=1e-7)
            checks['cross_tab_route_autorecompute_and_current_export']=True
        # Actual service result while the road is closed.
        await page.get_by_role('button',name='02 服务区分析').click();await page.get_by_role('button',name='救援出站').click()
        await page.locator('.left-panel select').select_option(str(hospital))
        async with page.expect_response(lambda r:r.url.endswith('/service-area/isochrone')) as f:await page.get_by_test_id('iso').click()
        assert (await f.value).request.post_data_json['blocked_segment_ids']==[sid]
        await expect(page.get_by_test_id('iso-result')).to_be_visible()
        await page.get_by_role('button',name='01 路径规划').click()
        resp=await route_response(page.get_by_test_id('demo-block'));assert resp.request.post_data_json['blocked_segment_ids']==[]
        await expect(page.get_by_test_id('route-result')).to_be_visible()
        await page.get_by_role('button',name='02 服务区分析').click()
        if before:
            await expect(page.get_by_test_id('iso-result')).to_be_visible();old=await download('negative-cross-tab-iso.json')
            assert old['input']['blocked_segment_ids']==[sid]
            checks['stale_service_export_after_route_tab_scenario_change_reproduced']=True
        else:
            await expect(page.get_by_test_id('iso-result')).to_have_count(0);await expect(page.get_by_test_id('analysis-export')).to_have_count(0)
            checks['cross_tab_service_result_and_export_invalidated']=True
        # Center A -> actual server response held -> center B. A real backend
        # response is not allowed to resurrect an older center after user changed it.
        await page.get_by_test_id('pick-center').click();await click_geo(origin['lon'],origin['lat'])
        await expect(page.get_by_test_id('iso-result')).to_have_count(0)
        ready=asyncio.Event();release=asyncio.Event();captured={}
        async def hold(route):
            resp=await route.fetch();captured['input']=route.request.post_data_json;captured['status']=resp.status
            captured['body']=(await resp.json())['data'];ready.set()
            await release.wait();await route.fulfill(response=resp)
        await page.route('**/api/v1/service-area/isochrone',hold)
        await page.get_by_test_id('iso').click();await asyncio.wait_for(ready.wait(),90)
        assert captured['status']==200 and 'center' in captured['input'] and captured['body']['statistics']
        await page.get_by_test_id('pick-center').click();await click_geo(destination['lon'],destination['lat'])
        await expect(page.get_by_test_id('iso-result')).to_have_count(0)
        release.set();await page.wait_for_timeout(800)
        await page.unroute('**/api/v1/service-area/isochrone',hold)
        if before:
            await expect(page.get_by_test_id('iso-result')).to_be_visible();old=await download('negative-late-center-iso.json')
            assert old['input']['center']==captured['input']['center'] and old['input']['center']!=destination
            checks['late_real_response_restored_stale_center_reproduced']=True
        else:
            await expect(page.get_by_test_id('iso-result')).to_have_count(0);await expect(page.get_by_test_id('analysis-export')).to_have_count(0)
            async with page.expect_response(lambda r:r.url.endswith('/service-area/isochrone')) as f:await page.get_by_test_id('iso').click()
            newresp=await f.value;newinput=newresp.request.post_data_json
            assert newinput['center']!=captured['input']['center'] and math.isclose(newinput['center']['lon'],destination['lon'],abs_tol=1e-5)
            await expect(page.get_by_test_id('iso-result')).to_be_visible();new=await download('positive-new-center-iso.json')
            assert new['input']==newinput
            checks['late_real_response_ignored_and_new_center_export_current']=True
        await browser.close()
    assert not external and not errors,(external,errors)
    result={'status':'REPRODUCED' if before else 'PASS','actual_live_server':True,'negative_control':before,'checks':checks,'external_network_requests':len(external),'browser_page_errors':len(errors),'claim_boundary':'Real local Chromium, genuine backend responses. Only latency was controlled for one response; no fabricated data. Exact geographic results remain private.'}
    (a.out/'state_regression_summary.json').write_text(json.dumps(result,indent=2)+'\n', encoding='utf-8');print(result,flush=True)

if __name__=='__main__':asyncio.run(main())
