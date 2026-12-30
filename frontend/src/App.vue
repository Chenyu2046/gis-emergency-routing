<script setup>
import {ref,computed,onMounted,onUnmounted,watch,nextTick} from 'vue'
import L from 'leaflet'
import * as echarts from 'echarts/core'
import {BarChart,LineChart} from 'echarts/charts'
import {GridComponent,TooltipComponent,LegendComponent} from 'echarts/components'
import {CanvasRenderer} from 'echarts/renderers'
import {buildAnalysisExport,buildGeoJSONExport,requestMatches} from './export_analysis.js'
echarts.use([BarChart,LineChart,GridComponent,TooltipComponent,LegendComponent,CanvasRenderer])

const meta=ref(null),tab=ref('route'),mode=ref('drive'),algorithm=ref('both'),impedance=ref('time')
const origin=ref(null),destination=ref(null),center=ref(null),facility=ref(null),direction=ref('inbound')
const thresholdOptions=[5,10,15],thresholds=ref([5,10,15]),k=ref(3),maxMinutes=ref(10),candidatePolicy=ref('baseline_all')
const intent=ref(''),blocked=ref([]),polygons=ref([]),drawPoints=ref([]),damaged=ref({}),damageFactor=ref(.5)
const result=ref(null),baseline=ref(null),isoResult=ref(null),sitingResult=ref(null),comparison=ref(null),exportScope=ref('current')
const busy=ref(false),notice=ref('正在加载真实数据…'),problem=ref(''),riskVisible=ref(false),popVisible=ref(false),waterVisible=ref(true),modeLoading=ref(false)
const mapEl=ref(),chartEl=ref(),showChart=ref(true),historicalVisible=ref(false),terrainMode=ref('none'),waterOccurrenceVisible=ref(false),groundFailureVisible=ref(false),groundScenarioLoading=ref(false),candidateReviewVisible=ref(false)
let map,roadLayer,roadsById=new Map(),hazardLayer,historicalLayer,terrainLayer,waterOccurrenceLayer,groundFailureLayer,candidateReviewLayer,facilityLayer,areaLayer,popLayer,originLayer,resultLayer,isoLayer,coverageLayer,drawLayer,chart=null
let routeVersion=0,workVersion=0,roadVersion=0,pickVersion=0,dead=false,lastRouteRequest=null,lastRouteFullRequest=null,lastIsoRequest=null,lastSitingRequest=null,lastCompareRequest=null
let populationPromise=null,groundFailurePromise=null,groundFailurePayload=null,candidateReviewPayload=null,candidateReviewPromise=null,resizeObserver=null
const roadCache=new Map()
const fmt=(n,d=0)=>n==null?'—':Number(n).toLocaleString('zh-CN',{maximumFractionDigits:d,minimumFractionDigits:d})
const dur=s=>s==null?'—':s<60?fmt(s,1)+' 秒':fmt(s/60,1)+' 分钟'
const distance=m=>m==null?'—':m<1000?fmt(m)+' 米':fmt(m/1000,2)+' km'
const pointText=p=>p?fmt(p.lon,5)+', '+fmt(p.lat,5):'未选择'
const baselineCandidates=computed(()=>meta.value?.available_candidate_count||0)
const candidatePolicies=computed(()=>meta.value?.candidate_review?.policies||[])
const selectedPolicy=computed(()=>candidatePolicies.value.find(p=>p.id===candidatePolicy.value)||null)
const candidates=computed(()=>selectedPolicy.value?.count??baselineCandidates.value)
const modeInfo=computed(()=>meta.value?.graph_stats_by_mode?.[mode.value]||{})
const facList=computed(()=>meta.value?.facilities_geojson?.features||[])
const statusText=computed(()=>busy.value||modeLoading.value?'计算 / 加载中':meta.value?'数据已就绪':'等待数据')
const activeRoute=computed(()=>result.value?.reachable===true)

const demoMatches=computed(()=>{
  const d=meta.value?.demo?.[mode.value]
  if(!d||!origin.value||!destination.value)return false
  const same=(p,q)=>Math.abs(p.lon-q.lon)<1e-8&&Math.abs(p.lat-q.lat)<1e-8
  return impedance.value==='time'&&same(origin.value,d.origin)&&same(destination.value,d.destination)
})
const demoSegmentBlocked=computed(()=>blocked.value.includes(meta.value?.demo?.[mode.value]?.blocked_segment_id))
function toggleDemoBlock(){
  const d=meta.value?.demo?.[mode.value]
  if(!d||!demoMatches.value){problem.value='请先选择最快时间并加载示例路线，再复现固定实验阻断。';return}
  if(polygons.value.length||Object.keys(damaged.value).length||blocked.value.some(x=>x!==d.blocked_segment_id)){
    problem.value='请先清空其他模拟情景，确保固定实验可复现。';return
  }
  problem.value='';toggleBlock(d.blocked_segment_id)
}

const currentExport=computed(()=>{
  if(busy.value||!meta.value)return null
  if(tab.value==='route'&&result.value&&requestMatches(lastRouteFullRequest,{...routeBody(),...scenario()})){
    const b=baseline.value?.scenario_version!==result.value.scenario_version?baseline.value:null
    return {kind:'route',meta:meta.value,request:lastRouteFullRequest,result:result.value,baseline:b}
  }
  if(tab.value==='service'&&isoResult.value&&requestMatches(lastIsoRequest,serviceBody()))return {kind:'service',meta:meta.value,request:lastIsoRequest,result:isoResult.value}
  if(tab.value==='siting'){
    if(exportScope.value==='comparison'&&comparison.value&&requestMatches(lastCompareRequest,compareBody()))return {kind:'comparison',meta:meta.value,request:lastCompareRequest,result:comparison.value}
    if(sitingResult.value&&requestMatches(lastSitingRequest,{...sitingBody(),...scenario()}))return {kind:'siting',meta:meta.value,request:lastSitingRequest,result:sitingResult.value}
  }
  return null
})
function downloadResult(format){
  if(!currentExport.value)return
  try{
    const analysis=buildAnalysisExport({...currentExport.value,historicalDemo:groundFailurePayload?.demo})
    const data=format==='geojson'?buildGeoJSONExport(analysis):analysis
    const mime=format==='geojson'?'application/geo+json':'application/json'
    const blob=new Blob([JSON.stringify(data,null,2)],{type:mime})
    const url=URL.createObjectURL(blob)
    const a=document.createElement('a');a.href=url;a.download='GIS_'+analysis.kind+'_'+analysis.exported_utc.replace(/[:.]/g,'-')+'.'+format
    document.body.appendChild(a);a.click();a.remove();window.setTimeout(()=>URL.revokeObjectURL(url),1000)
    notice.value='分析结果已在本机导出（含真实地理信息，妥善私下保存）。'
  }catch(e){problem.value=e.message}
}

const mapsHint=computed(()=>({origin:'在地图上点击起点',destination:'在地图上点击终点',center:'在地图上点击服务区中心',block:'点击真实路段以封闭或取消',damage:'点击真实路段设置/解除模拟通行折减',polygon:'连续点击设置避灾区域顶点，完成后确认'})[intent.value]||'拖动地图 · 滚轮缩放')
async function api(path,body){
  const response=await fetch('/api/v1'+path,body===undefined?{}:{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)})
  const data=await response.json()
  if(!response.ok)throw Error(data.message||'接口返回错误')
  return data.data
}
function addPoint(layer,p,color,label){
  if(!p)return
  L.circleMarker([p.lat,p.lon],{radius:8,color:'#fff',weight:3,fillColor:color,fillOpacity:1,pane:'markerPane'}).bindTooltip(label,{permanent:true,direction:'top',className:'pin-tooltip'}).addTo(layer)
}
function refreshPoints(){
  if(!originLayer)return
  originLayer.clearLayers();addPoint(originLayer,origin.value,'#237e68','起点');addPoint(originLayer,destination.value,'#c04f3d','终点');addPoint(originLayer,center.value,'#355c8d','服务中心')
}
function styleRoad(f){
  const p=f.properties,major=['primary','trunk','motorway','secondary','primary_link','trunk_link'].includes(p.road_class)
  if(blocked.value.includes(p.segment_id))return {color:'#d1443f',weight:6,opacity:1,dashArray:'7 5'}
  if(damaged.value[p.segment_id]!=null)return {color:'#8556a7',weight:5,opacity:1,dashArray:'4 4'}
  if(riskVisible.value&&p.risk_proxy_level===2)return {color:'#c77c35',weight:major?3:2,opacity:.9}
  if(riskVisible.value&&p.risk_proxy_level===1)return {color:'#d1b36d',weight:2,opacity:.8}
  return {color:major?'#8b9eaa':'#c0cbd0',weight:major?2.0:1.15,opacity:major?.88:.75}
}
function paintRoads(){if(roadLayer)roadLayer.setStyle(styleRoad)}
async function loadRoads(){
  const v=++roadVersion;modeLoading.value=true
  try{
    const requestedMode=mode.value
    let roads=roadCache.get(requestedMode)
    if(!roads){roads=await api('/network/roads?network_mode='+requestedMode);roadCache.set(requestedMode,roads)}
    if(v!==roadVersion||dead)return
    if(roadLayer)map.removeLayer(roadLayer);roadsById.clear()
    roadLayer=L.geoJSON(roads,{pane:'roadPane',renderer:L.canvas({padding:.35,pane:'roadPane'}),interactive:false,style:styleRoad,onEachFeature(f,l){
      roadsById.set(f.properties.segment_id,l)

    }}).addTo(map)
  }catch(e){if(v===roadVersion&&!dead)problem.value=e.message}finally{if(v===roadVersion)modeLoading.value=false}
}
function drawPolygons(){
  if(!drawLayer)return
  drawLayer.clearLayers()
  for(const p of polygons.value)L.geoJSON(p,{style:{color:'#b43c39',weight:2,fillColor:'#e26860',fillOpacity:.16,dashArray:'5 5'},interactive:false}).addTo(drawLayer)
  if(drawPoints.value.length){
    const pts=drawPoints.value.map(p=>[p.lat,p.lon]);L.polyline(pts,{color:'#b43c39',weight:3,dashArray:'2 5'}).addTo(drawLayer)
    for(const ll of pts)L.circleMarker(ll,{radius:4,color:'#b43c39',fillOpacity:1}).addTo(drawLayer)
  }
}
const scenarioCount=computed(()=>blocked.value.length+polygons.value.length+Object.keys(damaged.value).length)
const scenario=()=>({blocked_segment_ids:[...blocked.value],avoid_polygons:[...polygons.value],damage_segment_factors:{...damaged.value}})
function routeBody(){return {origin:origin.value,destination:destination.value,network_mode:mode.value,algorithm:algorithm.value,impedance:impedance.value}}
function sitingBody(){const b={k:k.value,service_threshold_sec:maxMinutes.value*60,include_geometries:k.value*maxMinutes.value<=12*20,include_demands:true};if(selectedPolicy.value&&candidatePolicy.value!=='baseline_all')b.candidate_ids=[...selectedPolicy.value.candidate_ids];return b}
function serviceBody(){
  const req={network_mode:mode.value,thresholds_sec:thresholds.value.map(t=>t*60),direction:direction.value,include_reachable_edges:false,...scenario()}
  if(facility.value!==null)req.facility_id=+facility.value;else req.center=center.value
  return req
}
function compareBody(){
  const b={siting_request:sitingBody(),...scenario()}
  if(lastRouteRequest)b.route_request=lastRouteRequest
  return b
}
function invalidateWork(){
  workVersion++;busy.value=false;isoResult.value=null;sitingResult.value=null;comparison.value=null
  lastIsoRequest=null;lastSitingRequest=null;lastCompareRequest=null;exportScope.value='current'
  isoLayer?.clearLayers();coverageLayer?.clearLayers()
}
function invalidateRouteOutput(){
  routeVersion++;result.value=null;lastRouteFullRequest=null;resultLayer?.clearLayers()
}
function invalidateScenarioAnalysis(){
  // The scenario is shared across all three tabs. Invalidate their results
  // together, and cancel stale response versions even while a tab is hidden.
  invalidateRouteOutput();invalidateWork()
}
function scenarioChanged(){
  invalidateScenarioAnalysis()
  // A scenario never changes the most recent route's origin/destination:
  // preserve lastRouteRequest for comparison, but not its stale output.
  if(origin.value&&destination.value&&tab.value==='route')plan(true)
}
function toggleBlock(id){
  const i=blocked.value.indexOf(id)
  blocked.value=i>=0?blocked.value.filter(x=>x!==id):[...blocked.value,id]
  paintRoads();notice.value=(i>=0?'已解除':'已模拟封闭')+'路段 '+id
  scenarioChanged()
}
function toggleDamage(id){
  const factor=Number(damageFactor.value)
  if(!Number.isFinite(factor)||factor<=0||factor>1){problem.value='通行系数必须大于0且不超过1，封闭请使用道路阻断。';return}
  const next={...damaged.value}
  if(factor===1||next[id]===factor){delete next[id];notice.value='已恢复路段通行系数'}
  else{next[id]=factor;notice.value='已设置模拟通行系数 '+factor}
  damaged.value=next;paintRoads()
  scenarioChanged()
}
function setIntent(x){if(!map)return;pickVersion++;problem.value='';intent.value=intent.value===x?'':x;map.getContainer().style.cursor=intent.value?'crosshair':'';if(intent.value!=='polygon'){drawPoints.value=[];drawPolygons()}if(intent.value&&window.matchMedia('(max-width:840px)').matches)mapEl.value?.scrollIntoView({block:'center',behavior:'smooth'})}
function inside(p,bbox){return !!bbox&&bbox[0]<=p.lon&&p.lon<=bbox[2]&&bbox[1]<=p.lat&&p.lat<=bbox[3]}
function polygonIssue(points){
  if(points.length<3)return '至少绘制三个不同顶点。'
  if(points.some(p=>!inside(p,meta.value?.routing_buffer_wgs84)))return '避灾区域必须在路由缓冲区内。'
  if(new Set(points.map(p=>p.lon+','+p.lat)).size!==points.length)return '存在重复顶点，请撤销或重新绘制。'
  const cross=(a,b,c)=>(b.lon-a.lon)*(c.lat-a.lat)-(b.lat-a.lat)*(c.lon-a.lon),eps=1e-13
  const sign=x=>x>eps?1:x< -eps?-1:0
  const on=(a,b,c)=>Math.min(a.lon,b.lon)-1e-10<=c.lon&&c.lon<=Math.max(a.lon,b.lon)+1e-10&&Math.min(a.lat,b.lat)-1e-10<=c.lat&&c.lat<=Math.max(a.lat,b.lat)+1e-10
  const intersects=(a,b,c,d)=>{const x=sign(cross(a,b,c)),y=sign(cross(a,b,d)),u=sign(cross(c,d,a)),v=sign(cross(c,d,b));return (x*y<0&&u*v<0)||(!x&&on(a,b,c))||(!y&&on(a,b,d))||(!u&&on(c,d,a))||(!v&&on(c,d,b))}
  const n=points.length
  for(let i=0;i<n;i++)for(let j=i+1;j<n;j++){if((i+1)%n===j||(j+1)%n===i)continue;if(intersects(points[i],points[(i+1)%n],points[j],points[(j+1)%n]))return '避灾区域边界自交，请撤销顶点或按顺序重新绘制。'}
  let area=0;for(let i=1;i<n-1;i++)area+=cross(points[0],points[i],points[i+1]);if(Math.abs(area)<=eps)return '避灾区域面积过小或顶点共线。'
  return ''
}
function undoPolygonPoint(){drawPoints.value=drawPoints.value.slice(0,-1);problem.value='';drawPolygons()}
function finishPolygon(){
  if(polygons.value.length>=20){problem.value='最多保存20个避灾区域，请清空现有情景后重绘。';return}
  const total=polygons.value.reduce((a,p)=>a+p.coordinates[0].length,0)+drawPoints.value.length+1;if(total>4096){problem.value='全部避灾区域顶点超出4096个坐标位置，请简化或清空。';return}
  const issue=polygonIssue(drawPoints.value);if(issue){problem.value=issue;return}
  const pts=drawPoints.value.map(p=>[p.lon,p.lat]);pts.push(pts[0])
  polygons.value=[...polygons.value,{type:'Polygon',coordinates:[pts]}];drawPoints.value=[];intent.value='';map.getContainer().style.cursor='';drawPolygons()
  scenarioChanged()
}
function resetScenario(){
  pickVersion++;blocked.value=[];polygons.value=[];damaged.value={};drawPoints.value=[];intent.value='';map?.getContainer().style.removeProperty('cursor');paintRoads();drawPolygons()
  invalidateScenarioAnalysis()
  if(origin.value&&destination.value&&tab.value==='route')plan(false)
}
function changedOD(){
  invalidateRouteOutput();busy.value=false;baseline.value=null;lastRouteRequest=null;comparison.value=null;lastCompareRequest=null
}
async function onMapClick(e){
  const p={lon:+e.latlng.lng.toFixed(7),lat:+e.latlng.lat.toFixed(7)}
  if(intent.value==='block'||intent.value==='damage'){
    const v=++pickVersion,requestedMode=mode.value,requestedIntent=intent.value
    try{const point=map.latLngToContainerPoint(e.latlng);const near=map.containerPointToLatLng([point.x+7,point.y]);const radius=Math.max(5,Math.min(100,map.distance(e.latlng,near)));const selected=await api('/network/pick?network_mode='+requestedMode+'&lon='+p.lon+'&lat='+p.lat+'&radius_m='+radius);if(v!==pickVersion||dead||mode.value!==requestedMode||intent.value!==requestedIntent)return;problem.value='';if(requestedIntent==='damage')toggleDamage(selected.segment_id);else toggleBlock(selected.segment_id)}catch(err){if(v===pickVersion&&!dead)problem.value=err.message}
    return
  }
  if(intent.value==='polygon'){if(drawPoints.value.length>=511){problem.value='最多添加511个不同顶点（另1个闭合点），请撤销或确认。';return}if(!inside(p,meta.value?.routing_buffer_wgs84)){problem.value='请在路由缓冲边界内绘制避灾区域。';return}problem.value='';drawPoints.value=[...drawPoints.value,p];drawPolygons();return}
  if(['origin','destination','center'].includes(intent.value)&&!inside(p,meta.value?.bbox_wgs84)){problem.value='请在深色虚线研究区范围内点选位置。';return}
  problem.value=''
  if(intent.value==='origin'){origin.value=p;changedOD()}
  else if(intent.value==='destination'){destination.value=p;changedOD()}
  else if(intent.value==='center'){center.value=p;facility.value=null;invalidateWork()}
  else return
  intent.value='';map.getContainer().style.cursor='';refreshPoints()
}
function paintResult(r){
  resultLayer.clearLayers()
  if((scenarioCount.value>0)&&baseline.value?.route_geojson)
    L.geoJSON(baseline.value.route_geojson,{style:{color:'#7f8790',weight:5,opacity:.7,dashArray:'7 6'},interactive:false}).addTo(resultLayer)
  if(r?.route_geojson){
    L.geoJSON(r.route_geojson,{pointToLayer:(f,ll)=>L.circleMarker(ll,{radius:5}),style:{color:'#116e9d',weight:6,opacity:.97},interactive:false}).addTo(resultLayer)
  }
  for(const key of ['snapped_origin','snapped_destination']){
    const sn=r?.[key]
    if(sn)L.polyline([[sn.origin_lat,sn.origin_lon],[sn.lat,sn.lon]],{color:'#376176',weight:2,dashArray:'2 5',interactive:false}).addTo(resultLayer)
  }
}
async function plan(keepBaseline=false){
  if(!origin.value||!destination.value){problem.value='请先点选起点和终点。';return}
  const v=++routeVersion;busy.value=true;problem.value='';comparison.value=null
  try{
    if(!keepBaseline)baseline.value=null
    if((scenarioCount.value>0)&&!baseline.value){
      const b=await api('/route/plan',routeBody());if(v!==routeVersion)return;baseline.value=b
    }
    const requestedRoute=routeBody(),submittedRoute={...requestedRoute,...scenario()};const r=await api('/route/plan',submittedRoute)
    if(v!==routeVersion||dead)return
    lastRouteRequest=requestedRoute;lastRouteFullRequest=submittedRoute;result.value=r;if(!scenarioCount.value)baseline.value=r
    paintResult(r);notice.value=r.reachable?'路线计算完成':'当前模式与情景下不可达'
  }catch(e){if(v===routeVersion){problem.value=e.message;result.value=null;resultLayer.clearLayers()}}finally{if(v===routeVersion)busy.value=false}
}
const isoColors=['#347ba0','#dfbd59','#da864e']
function paintIso(geo){
  isoLayer.clearLayers();const fs=[...(geo?.features||[])].sort((a,b)=>b.properties.threshold_sec-a.properties.threshold_sec)
  fs.forEach((f,i)=>L.geoJSON(f,{style:{color:isoColors[Math.max(0,fs.length-1-i)%3],weight:1.5,fillOpacity:.22},interactive:false}).addTo(isoLayer))
}
async function iso(){
  if(!center.value&&facility.value===null){problem.value='请点选服务中心或选择设施。';return}
  if(!thresholds.value.length){problem.value='请选择时间阈值。';return}
  const v=++workVersion;busy.value=true;problem.value=''
  try{
    const req=serviceBody()
    const d=await api('/service-area/isochrone',req);if(v!==workVersion||dead)return
    lastIsoRequest=req;isoResult.value=d;paintIso(d.isochrones_geojson);notice.value='服务区计算完成'
  }catch(e){if(v===workVersion){problem.value=e.message;isoResult.value=null;isoLayer.clearLayers()}}finally{if(v===workVersion)busy.value=false}
}
function paintSiting(r){
  coverageLayer.clearLayers();isoLayer.clearLayers()
  if(r.demands_geojson)L.geoJSON(r.demands_geojson,{pane:'populationPane',renderer:L.canvas({pane:'populationPane'}),interactive:false,pointToLayer:(f,ll)=>L.circleMarker(ll,{radius:f.properties.covered?2.8:1.8,weight:0,fillOpacity:f.properties.covered?.7:.30,fillColor:f.properties.covered?'#167fa2':'#b2bac2'})}).addTo(coverageLayer)
  if(r.service_areas_geojson)L.geoJSON(r.service_areas_geojson,{style:{color:'#11829c',weight:1.2,fillOpacity:.12},interactive:false}).addTo(isoLayer)
  if(r.selected_facilities_geojson)L.geoJSON(r.selected_facilities_geojson,{pointToLayer:(f,ll)=>L.circleMarker(ll,{radius:10,color:'#fff',weight:3,fillColor:'#157f69',fillOpacity:1})}).bindTooltip(l=>l.feature.properties.name||'候选设施').addTo(coverageLayer)
}
async function siting(){
  const v=++workVersion;busy.value=true;problem.value='';comparison.value=null
  try{
    const req={...sitingBody(),...scenario()};const r=await api('/siting/mclp',req);if(v!==workVersion||dead)return;lastSitingRequest=req;exportScope.value='current';sitingResult.value=r;paintSiting(r);notice.value='入站最大覆盖选址计算完成'
  }catch(e){if(v===workVersion){problem.value=e.message;sitingResult.value=null;coverageLayer.clearLayers()}}finally{if(v===workVersion)busy.value=false}
}
async function compare(){
  const v=++workVersion;busy.value=true;problem.value=''
  try{
    const b=compareBody()
    const r=await api('/scenario/compare',b);if(v!==workVersion||dead)return
    lastCompareRequest=b;const {siting_request,route_request,...capturedScenario}=b;lastSitingRequest={...siting_request,...capturedScenario};comparison.value=r;exportScope.value='comparison';sitingResult.value=r.siting.reselected;paintSiting(sitingResult.value);notice.value='基线 / 沿用原址 / 重选址已完成对比'
  }catch(e){if(v===workVersion)problem.value=e.message}finally{if(v===workVersion)busy.value=false}
}
async function switchTab(t){
  tab.value=t;exportScope.value='current';intent.value='';map?.getContainer().style.removeProperty('cursor');pickVersion++;workVersion++;routeVersion++;busy.value=false
  resultLayer?.clearLayers();isoLayer?.clearLayers();coverageLayer?.clearLayers()
  if(t==='siting')mode.value='walk'
  if(t==='route'){
    if(result.value&&requestMatches(lastRouteFullRequest,{...routeBody(),...scenario()}))paintResult(result.value)
    else {
      invalidateRouteOutput()
      // Automatically re-evaluate the previously submitted same OD when a
      // scenario changed elsewhere; do not reinterpret an unrelated mode/OD.
      if(origin.value&&destination.value&&requestMatches(lastRouteRequest,routeBody()))await plan(true)
    }
  }
  if(t==='service'&&isoResult.value&&requestMatches(lastIsoRequest,serviceBody()))paintIso(isoResult.value.isochrones_geojson)
  if(t==='siting'&&sitingResult.value&&requestMatches(lastSitingRequest,{...sitingBody(),...scenario()}))paintSiting(sitingResult.value)
  await nextTick();map?.invalidateSize()
}
async function demo(){
  const d=meta.value?.demo?.[mode.value]
  if(d){origin.value=d.origin;destination.value=d.destination}
  else {
    const r=roadCache.get(mode.value)?.features||[]
    const bb=meta.value?.bbox_wgs84
    if(!bb||r.length<2){problem.value='示例路网尚未加载。';return}
    const ps=r.flatMap(f=>f.geometry.coordinates).filter(p=>p[0]>bb[0]+.003&&p[0]<bb[2]-.003&&p[1]>bb[1]+.003&&p[1]<bb[3]-.003)
    if(ps.length<2)return
    origin.value={lon:ps[Math.floor(ps.length*.25)][0],lat:ps[Math.floor(ps.length*.25)][1]}
    destination.value={lon:ps[Math.floor(ps.length*.75)][0],lat:ps[Math.floor(ps.length*.75)][1]}
  }
  baseline.value=null;refreshPoints();await plan()
}
// The historical inventory is display-only until someone explicitly loads the
// separate teaching closure. Turning the display off never clears an active scenario.
async function getGroundFailure(){
  if(groundFailurePayload)return groundFailurePayload
  groundFailurePromise??=api('/network/ground-failure-reference').then(data=>{groundFailurePayload=data;return data}).finally(()=>{groundFailurePromise=null})
  return await groundFailurePromise
}
async function showGroundFailure(v){
  const info=meta.value?.ground_failure_reference
  if(!info?.available||dead)return
  if(!v){
    if(groundFailureLayer)map?.removeLayer(groundFailureLayer)
    map?.attributionControl.removeAttribution(info.source_attribution)
    return
  }
  try{
    const data=await getGroundFailure()
    if(dead||!groundFailureVisible.value)return
    if(!groundFailureLayer){
      const renderer=L.canvas({pane:'groundFailurePane'})
      groundFailureLayer=L.geoJSON(data.feature_collection,{
      pane:'groundFailurePane',interactive:false,renderer,
      style:f=>f.properties.role==='primary_xu'?{color:'#a5502c',weight:1.1,fillColor:'#c17739',fillOpacity:.45}:{color:'#445da3',weight:1.4,fillColor:'#7088cb',fillOpacity:.13,dashArray:'4 3'},
      pointToLayer:(f,ll)=>L.circleMarker(ll,{pane:'groundFailurePane',renderer,radius:3.2,color:'#6a387f',weight:1.3,fillColor:'#b485c1',fillOpacity:.75,interactive:false})
      })
    }
    groundFailureLayer.addTo(map);map.attributionControl.addAttribution(info.source_attribution)
  }catch(e){
    if(!dead&&groundFailureVisible.value){groundFailureVisible.value=false;problem.value='历史滑坡图层加载失败：'+e.message}
  }
}
async function loadGroundScenario(){
  const info=meta.value?.ground_failure_reference
  if(!info?.demo_available||tab.value!=='route'||mode.value!=='drive'||impedance.value!=='time'||busy.value||modeLoading.value)return
  const guard={routeVersion,workVersion,pickVersion}
  groundScenarioLoading.value=true
  try{
    const {demo:d}=await getGroundFailure()
    // Do not overwrite a newer map action or navigation while the local file loads.
    if(dead||tab.value!=='route'||mode.value!=='drive'||impedance.value!=='time'||guard.routeVersion!==routeVersion||guard.workVersion!==workVersion||guard.pickVersion!==pickVersion)return
    if(!d.simulation_only||d.scenario_id!=='F1_xu_polygon_intersection'||d.blocked_segment_ids.length!==info.primary_intersection_segment_count)throw Error('历史相交示例未通过数据完整性检查。')
    origin.value=d.origin;destination.value=d.destination;center.value=null;facility.value=null
    pickVersion++;blocked.value=[...d.blocked_segment_ids];polygons.value=[];damaged.value={};drawPoints.value=[];intent.value=''
    map?.getContainer().style.removeProperty('cursor');changedOD();invalidateScenarioAnalysis();refreshPoints();paintRoads();drawPolygons()
    groundFailureVisible.value=true
    await plan(false)
    if(!dead&&result.value?.reachable)notice.value='历史滑坡面相交教学封路已模拟；非2008实际封路，非当前灾情。'
  }catch(e){if(!dead)problem.value=e.message}finally{groundScenarioLoading.value=false}
}
function reviewStyle(f){
  const p=f.properties,eligible=!!selectedPolicy.value?.candidate_ids.includes(p.fac_id)
  if(p.geometry_kind==='point_only')return {color:!p.baseline_eligible?'#8c9a9d':eligible?'#217f6e':'#be8b45',weight:2,fillOpacity:0,dashArray:'3 3'}
  if(!p.baseline_eligible)return {color:'#8c9a9d',weight:1,fillColor:'#a9b4b3',fillOpacity:.10,dashArray:'3 4'}
  return eligible?{color:'#217f6e',weight:1.7,fillColor:'#50a389',fillOpacity:.24}:{color:'#be8b45',weight:1.5,fillColor:'#d9b071',fillOpacity:.12,dashArray:'5 4'}
}
async function showCandidateReview(v){
  if(dead||!meta.value?.candidate_review?.available)return
  if(!v){if(candidateReviewLayer)map?.removeLayer(candidateReviewLayer);return}
  try{
    if(!candidateReviewLayer){
      if(!candidateReviewPayload)candidateReviewPromise??=api('/network/candidate-review').then(data=>{candidateReviewPayload=data;return data}).finally(()=>{candidateReviewPromise=null})
      const data=candidateReviewPayload||await candidateReviewPromise
      if(dead||!candidateReviewVisible.value)return
      const renderer=L.canvas({pane:'candidateReviewPane'})
      candidateReviewLayer=L.geoJSON(data.feature_collection,{pane:'candidateReviewPane',renderer,interactive:false,style:reviewStyle,
        pointToLayer:(f,ll)=>L.circleMarker(ll,{pane:'candidateReviewPane',renderer,radius:6.8,fillOpacity:0,weight:2,dashArray:'3 3',color:'#be8b45',interactive:false})})
    }
    if(!dead&&candidateReviewVisible.value){candidateReviewLayer.setStyle(reviewStyle);candidateReviewLayer.addTo(map)}
  }catch(e){if(!dead&&candidateReviewVisible.value){candidateReviewVisible.value=false;problem.value='场所轮廓加载失败：'+e.message}}
}
async function togglePopulation(){
  popVisible.value=!popVisible.value
  if(!popVisible.value){if(popLayer)map.removeLayer(popLayer);return}
  try{
    if(!popLayer){
      populationPromise??=api('/network/population').finally(()=>{populationPromise=null})
      const g=await populationPromise;if(dead)return
      popLayer??=L.geoJSON(g,{pane:'populationPane',renderer:L.canvas({pane:'populationPane'}),interactive:false,pointToLayer:(f,ll)=>L.circleMarker(ll,{radius:1.5+Math.min(4,Math.sqrt(f.properties.population)/5),stroke:false,fillColor:'#417a98',fillOpacity:.35})})
    }
    if(popVisible.value&&!dead)popLayer.addTo(map)
  }catch(e){if(!dead){popVisible.value=false;problem.value=e.message}}
}
function updateChart(){
  if(!chartEl.value||!showChart.value)return
  if(chart)chart.dispose();chart=echarts.init(chartEl.value)
  const common={animation:false,grid:{top:20,left:42,right:12,bottom:28},textStyle:{fontFamily:'system-ui'},tooltip:{trigger:'axis'}}
  if(tab.value==='route'&&result.value?.metrics?.dijkstra&&result.value.metrics.astar){
    const a=result.value.metrics;chart.setOption({...common,xAxis:{type:'category',data:['Dijkstra','A*']},yAxis:{type:'value'},series:[{type:'bar',data:[a.dijkstra.expanded_nodes,a.astar.expanded_nodes],itemStyle:{color:'#267c9d'},barWidth:24}]})
  }else if(tab.value==='siting'&&sitingResult.value){
    const rows=sitingResult.value.rounds,values=rows.map(r=>r.coverage_rate_pct),peak=Math.max(0,...values.filter(v=>v!=null)),ceiling=Math.min(100,Math.max(5,Math.ceil(peak*1.15/5)*5));chart.setOption({...common,xAxis:{type:'category',data:rows.map(r=>'第'+r.round+'轮')},yAxis:{type:'value',min:0,max:ceiling,axisLabel:{formatter:'{value}%'}},series:[{type:'line',data:values,smooth:false,symbolSize:7,lineStyle:{color:'#177f7a'},itemStyle:{color:'#177f7a'},label:{show:values.length<=6,formatter:p=>fmt(p.value,2)+'%',fontSize:10}}]})
  }else chart.setOption({...common,xAxis:{type:'category',data:[]},yAxis:{type:'value'},series:[]})
}
watch([result,sitingResult,tab,showChart],()=>nextTick(updateChart))
watch(riskVisible,paintRoads)
watch([algorithm,impedance],()=>{baseline.value=null;invalidateRouteOutput();comparison.value=null;lastCompareRequest=null;if(tab.value==='route'&&origin.value&&destination.value)plan(false)})
watch(waterVisible,v=>{if(hazardLayer){if(v)hazardLayer.addTo(map);else map.removeLayer(hazardLayer)}})
watch(terrainMode,layer=>{
  if(terrainLayer){map.removeLayer(terrainLayer);terrainLayer=null}
  const info=meta.value?.terrain
  if(layer==='none'||!info?.available)return
  const [l,b,r,t]=info.bounds_wgs84
  const image=L.imageOverlay('/api/v1/network/terrain/'+layer+'?v='+info.png_sha256[layer],[[b,l],[t,r]],{pane:'terrainPane',opacity:layer==='slope'?.70:.84,interactive:false,className:'terrain-image'})
  image.on('error',()=>{if(terrainLayer===image)problem.value='地形显示图层加载失败，请检查本地数据完整性。'})
  terrainLayer=image.addTo(map)
})
watch(waterOccurrenceVisible,v=>{
  const info=meta.value?.water_reference
  if(waterOccurrenceLayer){map.removeLayer(waterOccurrenceLayer);waterOccurrenceLayer=null}
  if(!info?.available)return
  if(!v){map.attributionControl.removeAttribution(info.source_attribution);return}
  const [l,b,r,t]=info.display_bounds_wgs84
  const image=L.imageOverlay('/api/v1/network/water-reference?v='+info.png_sha256,[[b,l],[t,r]],{pane:'waterOccurrencePane',opacity:.92,interactive:false,className:'terrain-image'})
  image.on('error',()=>{if(waterOccurrenceLayer===image)problem.value='历史水体参考加载失败，请检查本地数据完整性。'})
  waterOccurrenceLayer=image.addTo(map);map.attributionControl.addAttribution(info.source_attribution)
})
watch(groundFailureVisible,showGroundFailure)
watch(candidateReviewVisible,showCandidateReview)
watch(candidatePolicy,()=>{if(k.value>Math.max(1,candidates.value))k.value=Math.max(1,candidates.value);candidateReviewLayer?.setStyle(reviewStyle);if(tab.value==='siting')invalidateWork()},{flush:'sync'})
watch(historicalVisible,v=>{if(historicalLayer){if(v){historicalLayer.addTo(map);map.attributionControl.addAttribution("NASA GSFC / COOLR")}else{map.removeLayer(historicalLayer);map.attributionControl.removeAttribution("NASA GSFC / COOLR")}}})
watch(mode,async()=>{pickVersion++;invalidateRouteOutput();invalidateWork();baseline.value=null;await loadRoads()})
watch([direction,facility,thresholds],()=>{if(tab.value==='service')invalidateWork()},{deep:true})
watch([k,maxMinutes],()=>{if(tab.value==='siting')invalidateWork()})
function fit(){if(meta.value){const [l,b,r,t]=meta.value.bbox_wgs84;map.fitBounds([[b,l],[t,r]],{padding:[20,20]})}}
onMounted(async()=>{
  map=L.map(mapEl.value,{zoomControl:true,preferCanvas:true,attributionControl:true,minZoom:9,maxZoom:19}).setView([31.005,103.64],13)
  L.control.scale({metric:true,imperial:false,position:'bottomleft',maxWidth:100}).addTo(map)
  for(const [p,z] of [['terrainPane',210],['waterOccurrencePane',245],['waterPane',250],['populationPane',310],['candidateReviewPane',330],['groundFailurePane',340],['roadPane',350]]){map.createPane(p).style.zIndex=z}
  if(new URLSearchParams(location.search).has('e2e'))window.__GIS_MAP_TEST__=map;map.attributionControl.setPrefix(false);map.attributionControl.addAttribution('© OpenStreetMap contributors · Copernicus DEM · WorldPop 2025')
  originLayer=L.layerGroup().addTo(map);resultLayer=L.layerGroup().addTo(map);isoLayer=L.layerGroup().addTo(map);coverageLayer=L.layerGroup().addTo(map);drawLayer=L.layerGroup().addTo(map)
  map.on('click',onMapClick)
  resizeObserver=new ResizeObserver(()=>{map?.invalidateSize({pan:false});chart?.resize()});resizeObserver.observe(mapEl.value)
  try{
    meta.value=await api('/network/meta')
    areaLayer=L.geoJSON(meta.value.aoi_geojson,{style:f=>({color:f.properties.name==='analysis_bbox'?'#718899':'#b6c5cc',fill:false,weight:f.properties.name==='analysis_bbox'?1.8:1,dashArray:'8 6'}),interactive:false}).addTo(map)
    hazardLayer=L.geoJSON(meta.value.hazards_geojson,{pane:'waterPane',interactive:false,style:f=>({color:f.properties.category.startsWith('water')?'#65a9bf':'#c7b5a2',weight:2.2,fillOpacity:.48}),pointToLayer:(f,ll)=>L.circleMarker(ll,{radius:3,fillColor:'#b78c5c',stroke:false,fillOpacity:.8})}).addTo(map)
    historicalLayer=L.layerGroup();for(const f of meta.value.historical_reference?.features?.features||[]){const [lon,lat]=f.geometry.coordinates,p=f.properties;if(p.uncertainty_m>0)L.circle([lat,lon],{radius:p.uncertainty_m,color:'#966136',dashArray:'5 4',fillOpacity:.10,weight:2,interactive:false}).addTo(historicalLayer);L.circleMarker([lat,lon],{radius:7,color:'#966136',fillColor:'#d99c48',fillOpacity:.9,weight:2}).bindTooltip('历史报告 '+(p.date||'日期未知')+' · 定位 '+p.accuracy+' · 非当前灾情').addTo(historicalLayer)}
    facilityLayer=L.geoJSON(meta.value.facilities_geojson,{pointToLayer(f,ll){const p=f.properties;return L.circleMarker(ll,{radius:p.fac_type==='hospital'?6:4.7,color:'#fff',weight:1.5,fillColor:p.fac_type==='hospital'?'#ad4b4b':p.selection_eligible?'#378e7e':'#a4aab1',fillOpacity:1,pane:'markerPane'})},onEachFeature(f,l){const p=f.properties;l.bindTooltip(p.name||('未命名 '+p.category));l.on('click',e=>{if(tab.value==='service'&&!intent.value){facility.value=p.fac_id;center.value=null;refreshPoints()}})}}).addTo(map)
    fit();await loadRoads();notice.value='真实来源图层加载完成'
  }catch(e){problem.value=e.message;notice.value='请检查数据构建与服务启动'}
})
onUnmounted(()=>{dead=true;resizeObserver?.disconnect();chart?.dispose();map?.remove()})
</script>

<template>
  <div class="app-shell">
    <header class="topbar">
      <div class="brand-mark">✚</div><div class="brand"><div class="brand-title">GIS 应急路径分析</div><div class="brand-sub">都江堰 · 空间信息感知综合实训 / 方案五</div></div>
      <div class="top-spacer"></div><span class="tag dark">教学模拟</span><span class="tag snapshot">OSM 2026.12.01</span><span class="status"><i></i>{{statusText}}</span>
    </header>
    <main class="workspace">
      <aside class="left-panel">
        <div class="panel-heading"><div class="section-caption">应急调度</div>
        <nav class="tabs"><button :class="{active:tab==='route'}" @click="switchTab('route')"><span>01</span>路径规划</button><button :class="{active:tab==='service'}" @click="switchTab('service')"><span>02</span>服务区分析</button><button :class="{active:tab==='siting'}" @click="switchTab('siting')"><span>03</span>避难所选址</button></nav></div>
        <div class="control-body">
          <div class="label">出行模式</div><div class="segmented"><button data-testid="mode-drive" :disabled="tab==='siting'" :class="{selected:mode==='drive'}" @click="mode='drive'">车辆救援</button><button data-testid="mode-walk" :class="{selected:mode==='walk'}" @click="mode='walk'">步行疏散</button></div>
          <template v-if="tab==='route'">
            <div class="field"><label>起点</label><button data-testid="pick-origin" aria-label="在地图点选起点" class="pick" :class="{picking:intent==='origin'}" @click="setIntent('origin')"><i class="dot green"></i><span>{{pointText(origin)}}</span><b>⌖</b></button></div>
            <div class="field"><label>终点</label><button data-testid="pick-destination" aria-label="在地图点选终点" class="pick" :class="{picking:intent==='destination'}" @click="setIntent('destination')"><i class="dot red"></i><span>{{pointText(destination)}}</span><b>⌖</b></button></div>
            <div class="label">优化目标</div><div class="segmented"><button :class="{selected:impedance==='time'}" @click="impedance='time'">最快时间</button><button :class="{selected:impedance==='distance'}" @click="impedance='distance'">最短距离</button></div>
            <div class="field"><label>算法</label><select v-model="algorithm"><option value="both">Dijkstra + A* 对比</option><option value="dijkstra">Dijkstra</option><option value="astar">A*</option></select></div>
            <button class="primary" data-testid="plan" :disabled="busy||modeLoading" @click="plan(false)">计算路线 <span>→</span></button>
            <button class="ghost full" data-testid="demo" :disabled="busy||modeLoading||!meta" @click="demo">加载示例路线</button>
            <button v-if="meta?.ground_failure_reference?.demo_available" class="ghost full historical-demo" data-testid="ground-failure-demo" :disabled="busy||modeLoading||groundScenarioLoading||mode!=='drive'||impedance!=='time'" title="替换当前起终点与模拟情景；使用车辆最快时间，历史滑坡面相交仅作教学封路" @click="loadGroundScenario">{{groundScenarioLoading?'加载历史图层…':'复现历史相交封路（模拟）'}}</button>
            <p v-if="meta?.ground_failure_reference?.demo_available && (mode!=='drive'||impedance!=='time')" class="hint">历史相交示例使用车辆最快时间。</p>
          </template>
          <template v-if="tab==='service'">
            <div class="label">网络方向</div><div class="segmented"><button :class="{selected:direction==='outbound'}" @click="direction='outbound';mode='drive'">救援出站</button><button :class="{selected:direction==='inbound'}" @click="direction='inbound';mode='walk'">疏散入站</button></div>
            <div class="field"><label>设施出发 / 目标点</label><select v-model="facility"><option :value="null">地图上自定义</option><option v-for="f in facList" :key="f.properties.fac_id" :value="f.properties.fac_id">{{f.properties.name||'未命名设施 '+f.properties.fac_id}}</option></select></div>
            <button class="pick" aria-label="在地图点选服务中心" data-testid="pick-center" :class="{picking:intent==='center'}" @click="setIntent('center')"><i class="dot blue"></i><span>{{pointText(center)}}</span><b>⌖</b></button>
            <div class="label">服务时间（分钟）</div><div class="check-row"><label v-for="t in thresholdOptions" :key="t"><input type="checkbox" :value="t" v-model="thresholds"/>{{t}} 分钟</label></div>
            <button data-testid="iso" class="primary" :disabled="busy||modeLoading" @click="iso">生成等时圈 <span>→</span></button>
            <p class="hint">入站计算居民到设施，出站计算设施到现场。彩色面为网络可达线的缓冲近似。</p>
          </template>
          <template v-if="tab==='siting'">
            <div class="field"><label>当前教学候选（初筛 {{baselineCandidates}}）</label><strong class="big" data-testid="candidate-count">{{candidates}} <small>处</small></strong></div>
            <div v-if="meta?.candidate_review?.available" class="field"><label>教学筛选（非官方安全认定）</label><select v-model="candidatePolicy" data-testid="candidate-policy" aria-label="教学候选筛选"><option v-for="p in candidatePolicies" :key="p.id" :value="p.id">{{p.label}}（{{p.count}}）</option></select><p class="hint">面积为地图映射范围，地表坡度为DSM代理；缺面面积未知，被更严格条件排除。人口分母不变。</p></div>
            <div class="field"><label>选址数量 k</label><div class="range"><input type="range" aria-label="选址数量" min="1" :max="Math.max(1,candidates)" v-model.number="k"/><b>{{k}}</b></div></div>
            <div class="field"><label>步行到达时间</label><select v-model.number="maxMinutes" data-testid="siting-threshold"><option :value="5">5 分钟</option><option :value="10">10 分钟</option><option :value="15">15 分钟</option><option :value="20">20 分钟</option></select></div>
            <button data-testid="siting" class="primary" :disabled="busy||modeLoading" @click="siting">运行最大覆盖选址 <span>→</span></button><button data-testid="compare" class="ghost full" :disabled="busy" @click="compare">对比基线 / 受阻场景</button>
            <p class="hint">按步行入站可达时长去重计算人口覆盖，未吸附人口仍计入总分母；候选地点未经官方认定。</p>
          </template>
          <div class="divider"></div><div class="section-caption row"><span>灾损与阻断模拟</span><span class="tiny-badge">{{scenarioCount}}</span></div>
          <div class="split-buttons"><button data-testid="block" :class="{picking:intent==='block'}" @click="setIntent('block')">⚑ 点选道路</button><button data-testid="polygon" :class="{picking:intent==='polygon'}" @click="setIntent('polygon')">▱ 圈选区域</button></div>
          <button v-if="tab==='route'&&meta?.demo?.[mode]?.blocked_segment_id!=null" class="ghost full" data-testid="demo-block" title="最快时间的固定真实路段实验，便于课堂复现" :disabled="!demoMatches||busy" @click="toggleDemoBlock">{{demoSegmentBlocked?'解除固定示例阻断':'复现固定示例阻断'}}</button>

          <div class="field"><label>模拟通行系数（速度折减）</label><input data-testid="damage-factor" aria-label="模拟通行系数" type="number" min="0.1" max="1" step="0.1" v-model.number="damageFactor" style="width:100%;box-sizing:border-box;padding:8px;border:1px solid #cbd6da;border-radius:6px;background:#fff;font:inherit"/></div>
          <button data-testid="damage" class="ghost full" :class="{picking:intent==='damage'}" @click="setIntent('damage')">⚡ 点选路段设置灾损</button>
          <div v-if="intent==='polygon'" class="split-buttons"><button data-testid="undo-polygon" :disabled="!drawPoints.length" @click="undoPolygonPoint">撤销顶点</button><button class="ghost full" @click="finishPolygon">确认区域 ({{drawPoints.length}} 点)</button></div>
          <button data-testid="reset" class="ghost full" @click="resetScenario">清空阻断 / 恢复基线</button>
          <div class="disclaimer">仅用于课程研究。风险和阻断为模拟；道路、设施准入及实际灾情须另行核实。</div>
        </div>
      </aside>
      <section class="map-wrap">
        <div class="map-toolbar"><div><strong>{{meta?.study_area||'四川省都江堰市'}}</strong><span> EPSG:4326 显示 · UTM 48N 计算</span></div><button @click="fit">◎ 全域</button></div>
        <div ref="mapEl" class="map-view" data-testid="map"></div>
        <div class="floating-tools"><button :class="{selected:riskVisible}" @click="riskVisible=!riskVisible">易灾参考</button><button :class="{selected:popVisible}" @click="togglePopulation">人口分布</button><button :class="{selected:waterVisible}" @click="waterVisible=!waterVisible">水系 / 环境</button><button v-if="meta?.water_reference?.available" data-testid="water-occurrence-toggle" :aria-pressed="waterOccurrenceVisible" :class="{selected:waterOccurrenceVisible}" @click="waterOccurrenceVisible=!waterOccurrenceVisible">遥感水体</button><button v-if="meta?.historical_reference?.available" data-testid="historical-toggle" :class="{selected:historicalVisible}" @click="historicalVisible=!historicalVisible">历史报告</button><button v-if="meta?.ground_failure_reference?.available" data-testid="ground-failure-toggle" :aria-pressed="groundFailureVisible" :class="{selected:groundFailureVisible}" @click="groundFailureVisible=!groundFailureVisible">历史滑坡</button><button v-if="meta?.candidate_review?.available" data-testid="candidate-review-toggle" :aria-pressed="candidateReviewVisible" :class="{selected:candidateReviewVisible}" @click="candidateReviewVisible=!candidateReviewVisible">场所轮廓</button><select v-if="meta?.terrain?.available" data-testid="terrain-select" aria-label="地形图层" v-model="terrainMode"><option value="none">地形关闭</option><option value="hillshade">地形阴影</option><option value="slope">坡度参考</option></select></div>
        <div class="map-guide">{{mapsHint}}</div><div class="map-legend"><template v-if="terrainMode==='slope'"><b>地表坡度（非灾害概率）</b><span v-for="row in meta?.terrain?.slope_legend" :key="row.label"><i class="slope-swatch" :style="{background:row.color}"></i>{{row.label}}</span></template><template v-if="waterOccurrenceVisible&&meta?.water_reference?.available"><b data-testid="water-occurrence-legend">历史水体出现频率</b><span v-for="row in meta.water_reference.legend" :key="row.label"><i class="slope-swatch" :style="{background:row.color}"></i>{{row.label}}</span></template><template v-if="candidateReviewVisible"><b data-testid="candidate-review-legend">教学候选轮廓</b><span><i class="slope-swatch" style="background:#50a389"></i>当前候选面/点</span><span><i class="slope-swatch" style="background:#d9b071"></i>筛选排除</span><span><i class="dot" style="background:#a9b4b3"></i>初筛外参考</span></template><template v-if="groundFailureVisible"><b data-testid="ground-failure-legend">2008 历史滑坡编目</b><span><i class="slope-swatch" style="background:#c17739"></i>Xu 滑坡面</span><span><i class="slope-swatch" style="background:#7088cb"></i>Li 滑坡面</span><span><i class="dot" style="background:#b485c1"></i>Gorum 滑坡点</span></template><template v-if="riskVisible"><b data-testid="risk-proxy-legend">易灾环境参考（非灾害概率）</b><span><i class="l-line risk-mid"></i>中参考</span><span><i class="l-line risk-high"></i>高参考</span></template><span><i class="l-line"></i>道路</span><span><i class="l-line route"></i>规划路线</span><span><i class="l-line closure"></i>模拟封闭</span><span><i class="l-line damage"></i>灾损折减</span><span><i class="dot red"></i>医院</span><span><i class="dot green"></i>候选设施</span></div>
        <div v-if="busy" class="busy-overlay"><span class="spinner"></span> 执行网络分析…</div>
      </section>
      <aside class="right-panel">
        <div class="section-caption">分析结果 <span class="live-pill">本地计算</span></div>
        <div class="summary-grid"><div><small>节点数</small><strong>{{fmt(modeInfo.nodes)}}</strong></div><div><small>有向路段</small><strong>{{fmt(modeInfo.edges)}}</strong></div><div><small>人口估计</small><strong>{{fmt(meta?.population?.population_total)}}</strong></div><div><small>{{tab==='siting'?'当前候选':'初筛候选'}}</small><strong>{{fmt(tab==='siting'?candidates:baselineCandidates)}}</strong></div></div>
        <div v-if="meta?.topology_stats_by_mode?.[mode]" class="status-note" data-testid="topology-summary">无向物理路段 {{fmt(meta.topology_stats_by_mode[mode].undirected_physical_segments)}} · 端点 {{fmt(meta.topology_stats_by_mode[mode].degree_one_nodes)}}（保留合法尽端）</div>
        <div v-if="terrainMode!=='none'" class="status-note" data-testid="terrain-summary">真实 DSM 30m {{terrainMode==='slope'?'坡度':'地形阴影'}}显示；EPSG:3857 仅用于显示，原始分析仍为 UTM 48N。非实测道路坡度。</div>
        <div v-if="riskVisible" class="status-note" data-testid="risk-proxy-summary">原易灾参考按地表坡度、OSM 水体/燃油/工业邻近分级；颜色并非真实灾害危险度，须现场核查。不自动封闭道路。</div><div v-if="waterOccurrenceVisible && meta?.water_reference?.available" class="status-note" data-testid="water-occurrence-summary">JRC 1984–2024 历史水体出现频率；30m UTM 分析参考，EPSG:3857 仅显示。非洪水概率、实时险情或积水深度，不参与路权与阻断。Source: EC JRC/Google</div><div v-if="historicalVisible && meta?.historical_reference?.available" class="status-note" data-testid="historical-summary">NASA 历史报告 {{meta.historical_reference.report_count}} 条；显示 {{meta.historical_reference.displayable_count}} 个定位≤1km参考及误差圈；较粗 {{meta.historical_reference.coarse_hidden_count}} 条不定位。不参与风险权重。</div>
        <div v-if="groundFailureVisible&&meta?.ground_failure_reference?.available" class="status-note" data-testid="ground-failure-summary">USGS 汇编 2008-05-12 地震历史滑坡：Xu 198 面、Li 156 面、Gorum 76 点（编目可能重复）。非当前灾情，不自动影响路权；仅显式历史相交模拟才封闭道路。</div>
        <div v-if="candidateReviewVisible&&meta?.candidate_review?.available" class="status-note" data-testid="candidate-review-summary">真实OSM：44个场所参考、37初筛，其中33映射面/4仅点（面积未知）。当前条件 {{candidates}} 处；不是官方避难所或可用面积/容量，地表坡度非实际地面安全评估。</div>
        <div v-if="problem" role="alert" class="alert" data-testid="error">{{problem}}</div>
        <div v-else class="status-note" role="status" data-testid="notice">{{notice}}</div>
        <template v-if="tab==='route'">
          <div class="result-card" v-if="result" data-testid="route-result">
            <div class="card-top"><b>{{activeRoute?'规划路线':'不可达'}}</b><span :class="activeRoute?'ok-label':'bad-label'">{{activeRoute?'已求解':'无合法路径'}}</span></div>
            <div class="big-metrics"><div><span>网络估计时间</span><strong>{{dur(result.summary.network_time_s)}}</strong></div><div><span>网络长度</span><strong>{{distance(result.summary.network_distance_m)}}</strong></div></div>
            <div v-if="baseline&&scenarioCount>0&&activeRoute&&baseline.reachable" class="delta">相较基线 {{result.summary.network_time_s-baseline.summary.network_time_s>=0?'+':''}}{{fmt(result.summary.network_time_s-baseline.summary.network_time_s,1)}} 秒</div>
            <div class="small-row">起点吸附 <b>{{distance(result.snapped_origin.snap_dist_m)}}</b></div><div class="small-row">终点吸附 <b>{{distance(result.snapped_destination.snap_dist_m)}}</b></div>
            <div v-if="mode==='walk'" class="small-row">含接驳估计 <b>{{dur(result.summary.estimated_total_time_s)}}</b></div>
          </div><div v-else class="empty">点选起终点或加载示例路线，查看实际可达路径和算法指标。</div>
          <div v-if="result?.metrics?.dijkstra||result?.metrics?.astar" class="result-card"><div class="card-top"><b>算法比较</b><span v-if="result.metrics.cost_consistent" class="ok-label">代价一致</span></div><table><thead><tr><th>算法</th><th>扩展节点</th><th>用时</th></tr></thead><tbody><tr v-if="result.metrics.dijkstra"><td>Dijkstra</td><td>{{fmt(result.metrics.dijkstra.expanded_nodes)}}</td><td>{{fmt(result.metrics.dijkstra.elapsed_ms,2)}}ms</td></tr><tr v-if="result.metrics.astar"><td>A*</td><td>{{fmt(result.metrics.astar.expanded_nodes)}}</td><td>{{fmt(result.metrics.astar.elapsed_ms,2)}}ms</td></tr></tbody></table></div>
        </template>
        <template v-if="tab==='service'">
          <div v-if="isoResult" class="result-card" data-testid="iso-result"><div class="card-top"><b>{{direction==='inbound'?'疏散入站':'救援出站'}}可达域</b><span class="ok-label">已计算</span></div><div class="iso-row" v-for="(s,i) in isoResult.statistics" :key="s.threshold_sec"><i :style="{background:isoColors[i%3]}"></i><div><b>{{s.threshold_sec/60}} 分钟</b><small>{{fmt(s.reachable_nodes)}} 节点 · {{fmt(s.area_km2,2)}} km²</small></div><strong>{{s.covered_population==null?'—':fmt(s.covered_population)}}</strong></div></div>
          <div v-else class="empty">选择医院或避难所等中心位置，生成网络服务范围。</div>
        </template>
        <template v-if="tab==='siting'">
          <div v-if="sitingResult" class="result-card" data-testid="siting-result"><div class="card-top"><b>入站最大人口覆盖</b><span class="ok-label">贪婪求解</span></div><div class="big-metrics"><div><span>估计覆盖率</span><strong>{{fmt(sitingResult.coverage_rate_pct,2)}}%</strong></div><div><span>估计覆盖人口</span><strong>{{fmt(sitingResult.covered_population)}}</strong></div></div><div class="small-row">固定人口分母<b>{{fmt(sitingResult.total_population)}}</b></div><div class="small-row">无法吸附人口<b>{{fmt(sitingResult.unsnappable_population)}}</b></div><p v-if="sitingResult.service_area_geometries_included===false" class="hint">高数量/长阈值时隐藏逐设施服务面以降低渲染开销；全部选址与人口覆盖统计仍有效。</p></div>
          <div v-if="sitingResult" class="result-card"><b>各轮选址 · {{sitingResult.selected_facilities.length}}处</b><div class="rank" v-for="(f,i) in sitingResult.selected_facilities" :key="f.fac_id"><span>{{String(i+1).padStart(2,'0')}}</span><div><b>{{f.name||'未命名候选点'}}</b><small>{{f.category}}</small></div><strong>+{{fmt(f.marginal_population)}}</strong></div></div>
          <div v-else class="empty">设定候选点数量和时间阈值，服务区按网络入站时间计算。</div>
          <div v-if="comparison" class="result-card" data-testid="comparison"><b>场景覆盖率比较</b><div class="small-row">正常基线<b>{{fmt(comparison.siting.baseline.coverage_rate_pct,2)}}%</b></div><div class="small-row">受阻 · 原址<b>{{fmt(comparison.siting.fixed_after.coverage_rate_pct,2)}}%</b></div><div class="small-row">受阻 · 重选<b>{{fmt(comparison.siting.reselected.coverage_rate_pct,2)}}%</b></div><div class="small-row">原址下降<b>{{fmt(comparison.siting.coverage_drop_pp,2)}}pp</b></div><div class="small-row">重选变化<b>{{fmt(comparison.siting.reselection_gain_pp,2)}}pp</b></div><p v-if="comparison.siting.reselection_gain_pp<0" class="hint">贪婪重选不优于原址，建议保留原址。该解不保证全局最优。</p></div>
          <div v-if="comparison?.route" class="result-card" data-testid="dispatch-route-comparison"><div class="card-top"><b>最近规划路线 · 调度比较</b><span class="ok-label">{{comparison.route.baseline.network_mode==='drive'?'车辆':'步行'}}</span></div><div class="small-row">原路径<b>{{dur(comparison.route.baseline.summary.network_time_s)}}</b></div><div class="small-row">受阻重规划<b>{{comparison.route.scenario.reachable?dur(comparison.route.scenario.summary.network_time_s):'不可达'}}</b></div><div class="small-row">网络时间差<b>{{fmt(comparison.route.network_time_delta_s,1)}}秒</b></div><div class="small-row">网络距离差<b>{{fmt(comparison.route.distance_delta_m,1)}}米</b></div><p class="hint">使用最近一次成功提交的路线参数与当前模拟阻断；路线在路径规划页查看。</p></div>
        </template>
        <div v-show="showChart&&((tab==='route'&&result?.metrics?.dijkstra&&result?.metrics?.astar)||(tab==='siting'&&sitingResult))" class="chart-card"><div class="label">{{tab==='route'?'扩展节点数量':'累计覆盖率（%）'}}</div><div ref="chartEl" class="chart"></div></div>
        <div v-if="currentExport" class="result-card export-card" data-testid="analysis-export">
          <div class="card-top"><b>结果导出</b><span class="ok-label">本机 · WGS84</span></div>
          <label v-if="tab==='siting'&&comparison" class="export-scope">导出内容<select data-testid="export-scope" v-model="exportScope"><option value="current">当前选址结果</option><option value="comparison">调度方案对比</option></select></label>
          <div class="split-buttons"><button class="ghost" data-testid="export-geojson" @click="downloadResult('geojson')">GeoJSON</button><button class="ghost" data-testid="export-analysis" @click="downloadResult('json')">分析 JSON</button></div>
          <p class="hint">GIS 图层与完整请求、统计分开保存。含真实空间信息，仅供授权课程使用。</p>
        </div>
        <div class="footer-note">地表坡度代理 / WorldPop 人口模型 / OSM 公开数据<br/>未覆盖完整交通转向法规，不用于真实救援指挥。</div>
      </aside>
    </main>
  </div>
</template>
