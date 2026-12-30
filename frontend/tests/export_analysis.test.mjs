import {test} from 'node:test'
import assert from 'node:assert/strict'
import {buildAnalysisExport,buildGeoJSONExport,requestMatches} from '../src/export_analysis.js'

// Explicitly synthetic unit fixtures; these are not the actual study area.
const meta={dataset_version:'fixture-only',crs_proj:'EPSG:32648',attribution:'test fixture'}
const feat=(type,coordinates,properties={})=>({type:'Feature',geometry:{type,coordinates},properties})
const point=feat('Point',[0,0],{id:1})
const line=feat('LineString',[[0,0],[1,1]])
const poly=feat('Polygon',[[[0,0],[1,0],[1,1],[0,0]]])
const fc=(...features)=>({type:'FeatureCollection',features})
const make=(kind,result,request={},baseline=null)=>buildAnalysisExport({kind,meta,request,result,baseline,exportedAt:'2026-01-01T00:00:00Z'})
test('current route export retains private input and original geometry without duplication',()=>{
  const output={scenario_version:'base',route_geojson:line,summary:{network_time_s:10}}
  const x=make('route',output,{algorithm:'both'},output);const g=buildGeoJSONExport(x)
  assert.equal(g.features.length,1);assert.deepEqual(g.features[0].geometry,line.geometry)
  assert.equal(g.features[0].properties.analysis_layer,'planned_route')
  assert.equal(x.output.summary.network_time_s,10)
  assert.equal(g.metadata.coordinate_reference.analysis,'EPSG:32648')
})
test('blocked route export distinguishes baseline and scenario and optional avoid geometry',()=>{
  const base={scenario_version:'base',route_geojson:line}
  const after={scenario_version:'closed',route_geojson:null,reachable:false}
  const x=make('route',after,{avoid_polygons:[poly.geometry]},base)
  assert.deepEqual(buildGeoJSONExport(x).features.map(f=>f.properties.analysis_layer),['baseline_route','simulated_avoid_region'])
  assert.equal(x.output.reachable,false)
})
test('service export preserves actual isochrone and optional raw reachable edges',()=>{
  const g=buildGeoJSONExport(make('service',{scenario_version:'s',isochrones_geojson:fc(poly),reachable_edges_geojson:fc(line)}))
  assert.deepEqual(g.features.map(f=>f.properties.analysis_layer),['isochrones','reachable_edges'])
  assert.deepEqual(g.features[0].geometry,poly.geometry)
})
test('high-k stats-only siting does not invent a service area',()=>{
  const g=buildGeoJSONExport(make('siting',{scenario_version:'s',service_area_geometries_included:false,selected_facilities_geojson:fc(point),demands_geojson:fc(point)}))
  assert.equal(g.metadata.service_area_geometries_included,false)
  assert.deepEqual(g.features.map(f=>f.properties.analysis_layer),['selected_facilities','selected_demand_coverage'])
})
test('comparison exports both routes and fixed/reselected distinct layers',()=>{
  const p={scenario_version:'b',selected_facilities_geojson:fc(point)}
  const x=make('comparison',{route:{baseline:{scenario_version:'b',route_geojson:line},scenario:{scenario_version:'d',route_geojson:line}},siting:{baseline:p,fixed_after:p,reselected:{...p,service_area_geometries_included:true,service_areas_geojson:fc(poly)}}})
  const g=buildGeoJSONExport(x)
  assert.deepEqual(g.features.map(f=>f.properties.analysis_layer),['baseline_route','scenario_route','baseline_facilities','fixed_after_facilities','reselected_facilities','reselected_service_areas'])
  assert.equal(g.metadata.service_area_geometries_included,true)
})
test('no valid result means rejection rather than invented feature',()=>{
  assert.throws(()=>buildAnalysisExport({kind:'route',meta:null,request:{},result:null}))
  assert.throws(()=>buildGeoJSONExport({}))
  assert.deepEqual(buildGeoJSONExport(make('route',{scenario_version:'x',reachable:false,route_geojson:null})).features,[])
})

test('submitted request snapshots reject stale mode, scenario, center and thresholds',()=>{
  const current={network_mode:'drive',center:{lon:103.6,lat:31},thresholds_sec:[300,600],blocked_segment_ids:[1],damage_segment_factors:{2:.5,3:.75},avoid_polygons:[]}
  const reordered={damage_segment_factors:{3:.75,2:.5},blocked_segment_ids:[1],thresholds_sec:[300,600],center:{lat:31,lon:103.6},network_mode:'drive',avoid_polygons:[]}
  assert.equal(requestMatches(current,reordered),true)
  for(const change of [{network_mode:'walk'},{center:{lon:103.61,lat:31}},{blocked_segment_ids:[]},{thresholds_sec:[300,900]},{damage_segment_factors:{2:.25,3:.75}}]){
    assert.equal(requestMatches(current,{...current,...change}),false)
  }
  assert.equal(requestMatches(null,current),false)
})

test('candidate and historical provenance is actual request-derived, not a stale UI label',()=>{
  const extended={...meta,candidate_review:{available:true,source_pbf_sha256:'fixture',warning:'teaching only',policies:[{id:'baseline_all',label:'all',count:3,candidate_ids:[1,2,3]},{id:'strict',label:'screened',count:2,candidate_ids:[1,3]}]},ground_failure_reference:{available:true,source_attribution:'historic fixture',event_date:'2008-05-12',warning:'not current'}}
  const historic={scenario_id:'F1_fixture',simulation_only:true,blocked_segment_ids:[10,20,30]}
  const result={scenario_version:'x'}
  const exportOf=(kind,request)=>buildAnalysisExport({kind,meta:extended,request,result,historicalDemo:historic})
  const x=exportOf('siting',{candidate_ids:[3,1],blocked_segment_ids:[30,10,20]})
  assert.equal(x.analysis_context.candidate_screen.id,'strict')
  assert.equal(x.analysis_context.historical_closure.scenario_id,'F1_fixture')
  assert.match(x.source_attribution,/historic fixture/)
  assert.deepEqual(buildGeoJSONExport(x).metadata.analysis_context,x.analysis_context)
  assert.equal(exportOf('siting',{}).analysis_context.candidate_screen.id,'baseline_all')
  assert.equal(exportOf('comparison',{siting_request:{candidate_ids:[1,3]}}).analysis_context.candidate_screen.id,'strict')
  for(const patch of [{blocked_segment_ids:[10,20]},{damage_segment_factors:{3:.5}},{avoid_polygons:[poly.geometry]},{blocked_edge_ids:[4]}]){
    assert.equal(exportOf('route',{blocked_segment_ids:[10,20,30],...patch}).analysis_context,undefined)
  }
  assert.equal(exportOf('siting',{candidate_ids:[2]}).analysis_context,undefined)
  assert.equal(requestMatches({candidate_ids:[1,3]},{candidate_ids:[1,2,3]}),false)
})
