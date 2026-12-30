/** Private, local-only analysis exports. No network requests or fabricated data.
 * GeoJSON is RFC 7946-style lon,lat features; computational metric CRS is
 * recorded separately as metadata. Inputs come from actual API results.
 */
// Compare the submitted snapshot against every current request field. Sort
// object keys recursively (damage-factor maps have no order semantics) while
// retaining array order (e.g. coordinates) and rejecting missing snapshots.
function stableRequest(v) {
  if(Array.isArray(v))return v.map(stableRequest)
  if(v && typeof v==='object')return Object.fromEntries(Object.keys(v).sort().filter(k=>v[k]!==undefined).map(k=>[k,stableRequest(v[k])]))
  return v
}
export function requestMatches(submitted,current){
  return !!submitted&&!!current&&JSON.stringify(stableRequest(submitted))===JSON.stringify(stableRequest(current))
}

const KINDS = new Set(['route','service','siting','comparison'])
function sameIds(a,b){if(!Array.isArray(a)||!Array.isArray(b)||a.length!==b.length||new Set(a).size!==a.length||new Set(b).size!==b.length)return false;const x=[...a].sort((u,v)=>u-v),y=[...b].sort((u,v)=>u-v);return x.every((id,i)=>id===y[i])}
// Context is derived from the exported request, not current UI labels.
// A mixed or modified historical closure is not falsely named F1.
function verifiedContext(kind,meta,request,historicalDemo){
  const out={}
  const q=kind==='comparison'?request.siting_request:kind==='siting'?request:null
  if(q&&meta.candidate_review?.available){
    const p=(meta.candidate_review?.policies||[]).find(x=>x.id==='baseline_all'&&q.candidate_ids==null||sameIds(x.candidate_ids,q.candidate_ids))
    if(p)out.candidate_screen={id:p.id,label:p.label,candidate_count:p.count,source_pbf_sha256:meta.candidate_review.source_pbf_sha256,warning:meta.candidate_review.warning}
  }
  if(historicalDemo?.simulation_only&&meta.ground_failure_reference?.available&&sameIds(request.blocked_segment_ids,historicalDemo.blocked_segment_ids)&&!(request.blocked_edge_ids||[]).length&&!(request.avoid_polygons||[]).length&&!Object.keys(request.damage_factors||{}).length&&!Object.keys(request.damage_segment_factors||{}).length){
    out.historical_closure={scenario_id:historicalDemo.scenario_id,source_attribution:meta.ground_failure_reference.source_attribution,event_date:meta.ground_failure_reference.event_date,simulation_only:true,warning:meta.ground_failure_reference.warning}
  }
  return out
}
export function buildAnalysisExport({kind,meta,request,result,baseline=null,historicalDemo=null,exportedAt=new Date().toISOString()}){
  if(!KINDS.has(kind)||!meta?.dataset_version||!request||!result)throw new Error('请选择已完成的有效分析结果。')
  const analysisContext=verifiedContext(kind,meta,request,historicalDemo)
  return {
    format:'gis-emergency-routing-analysis/1',
    kind,
    exported_utc:exportedAt,
    dataset_version:meta.dataset_version,
    coordinate_reference:{geometry:'OGC:CRS84 (longitude, latitude)',analysis:meta.crs_proj||'EPSG:32648'},
    source_attribution:(meta.attribution||'© OpenStreetMap contributors, Copernicus DEM, WorldPop 2025')+(analysisContext.historical_closure?' · '+analysisContext.historical_closure.source_attribution:''),
    scope:'课程模拟结果；含真实地理位置与估计人口，须妥善私下保管，非官方灾害指挥数据，不得未经许可公开发布。',
    input:request,
    output:result,
    ...(Object.keys(analysisContext).length?{analysis_context:analysisContext}:{}),
    ...(baseline?{baseline}:{}),
  }
}
export function buildGeoJSONExport(bundle){
  if(bundle?.format!=='gis-emergency-routing-analysis/1')throw new Error('缺少有效分析结果。')
  const {kind,output:r,baseline:b}=bundle
  const features=[]
  const add=(src,layer,version)=>{
    const fs=src?.type==='FeatureCollection'?src.features:src?.type==='Feature'?[src]:[]
    for(const f of fs||[]){
      if(f?.type!=='Feature'||!f.geometry)continue
      features.push({type:'Feature',geometry:f.geometry,properties:{...(f.properties||{}),analysis_layer:layer,dataset_version:bundle.dataset_version,scenario_version:version??null}})
    }
  }
  const route=(data,layer)=>add(data?.route_geojson,layer,data?.scenario_version)
  const siting=(data,prefix,{withDemand=true,withAreas=true}={})=>{
    add(data?.selected_facilities_geojson,prefix+'_facilities',data?.scenario_version)
    if(withAreas)add(data?.service_areas_geojson,prefix+'_service_areas',data?.scenario_version)
    if(withDemand)add(data?.demands_geojson,prefix+'_demand_coverage',data?.scenario_version)
  }
  if(kind==='route'){
    if(b&&b.scenario_version!==r.scenario_version)route(b,'baseline_route')
    route(r,'planned_route')
  }else if(kind==='service'){
    add(r.isochrones_geojson,'isochrones',r.scenario_version)
    add(r.reachable_edges_geojson,'reachable_edges',r.scenario_version)
  }else if(kind==='siting'){
    siting(r,'selected')
  }else if(kind==='comparison'){
    if(r.route){route(r.route.baseline,'baseline_route');route(r.route.scenario,'scenario_route')}
    if(r.siting){
      siting(r.siting.baseline,'baseline',{withDemand:false,withAreas:false})
      siting(r.siting.fixed_after,'fixed_after',{withDemand:false,withAreas:false})
      siting(r.siting.reselected,'reselected')
    }
  }
  for(const g of bundle.input.avoid_polygons||[]){
    if(g?.type==='Polygon'||g?.type==='MultiPolygon'){
      add({type:'Feature',geometry:g,properties:{simulation_only:true}},'simulated_avoid_region',null)
    }
  }
  return {
    type:'FeatureCollection',
    features,
    metadata:{
      format:'gis-emergency-routing-geojson/1',
      kind,
      exported_utc:bundle.exported_utc,
      dataset_version:bundle.dataset_version,
      coordinate_reference:bundle.coordinate_reference,
      source_attribution:bundle.source_attribution,
      scope:bundle.scope,
      input:bundle.input,
      ...(bundle.analysis_context?{analysis_context:bundle.analysis_context}:{}),
      ...(kind==='siting'?{service_area_geometries_included:r.service_area_geometries_included}:{}),
      ...(kind==='comparison'&&r.siting?{service_area_geometries_included:r.siting.reselected.service_area_geometries_included}:{}),
    }
  }
}
