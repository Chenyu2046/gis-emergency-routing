/** Reproducible PowerPoint source, using the installed official presentation runtime.
 *  Run in project root with @oai/artifact-tool and the presentation helpers available.
 *  --private requires authorized data images. --public includes no geographic imagery.
 */
import fs from 'node:fs/promises';
import path from 'node:path';
import {Presentation,PresentationFile} from '@oai/artifact-tool';
import {pathToFileURL} from 'node:url';
const helperPath=process.env.PRESENTATION_HELPERS;
if(!helperPath)throw Error('Set PRESENTATION_HELPERS to the installed artifact_tool_utils.mjs file');
const {applyPresentationChartFont,makeSpeakerNotesParagraphs}=await import(pathToFileURL(path.resolve(helperPath)).href);
const root=process.cwd(),mode=process.argv.includes('--public')?'public':'private',priv=mode==='private';
const out=process.env.PPT_OUTPUT_DIR||path.join(root,'.ppt-course-work','deck20-'+mode);
const deck=Presentation.create({slideSize:{width:1280,height:720}});
const C={paper:'#F5F6F0',white:'#FFFFFF',ink:'#142D35',muted:'#496064',faint:'#C9D5D0',teal:'#168477',deep:'#0F625E',mint:'#D6E8E0',navy:'#132C37',blue:'#267B9E',orange:'#DE8A54',red:'#A93F3D',gold:'#EAC16C',gray:'#899F9D',dark:'#15313A'};
const font='Noto Sans CJK SC',none={style:'solid',fill:'none',width:0};
const fmt=(v,n=0)=>Number(v).toLocaleString('en-US',{minimumFractionDigits:n,maximumFractionDigits:n});
const percent=(v,n=2)=>fmt(v,n)+'%';
const read=async(base)=>JSON.parse(await fs.readFile(path.join(root,base),'utf8'));
async function fallback(...files){for(const f of files)try{return await read(f)}catch(e){if(e.code!=='ENOENT')throw e}throw Error('missing data '+files.join(','))}
const topology=await read('experiments/published/course_topology_audit.json');
const benchmarks=await fallback('experiments/outputs/benchmark_summary.json','experiments/published/benchmark_summary.json');
const sens=await read('experiments/published/sensitivity.json');
const scenarios=await read('experiments/published/scenario_results.json');
const browser=await fallback('experiments/outputs/e2e-p16-final/browser_checks.json','experiments/published/final_browser_checks.json');
const tests=Number(process.env.PPT_TEST_COUNT||61),source='来源：项目真实实验与源数据清单（课堂模拟）';
const mapdir='docs/private/presentation/maps',e2e='experiments/outputs/e2e-p16-final';
const m=(f)=>mapdir+'/'+f;const shot=(f)=>e2e+'/'+f;
const isoAB=await read('experiments/published/isochrone_geometry_ab.json');
const httpAB=await read('experiments/published/http_geometry_p9.json');
const stateProof=await read('experiments/published/browser_state_regression_p16.json');
const oracle=await read('experiments/published/independent_coverage_oracle.json');
const waterEvidence=await read('experiments/published/water_reference_audit.json');
const roadOracle=await read('experiments/published/independent_road_source_audit.json');
const pathOracle=await read('experiments/published/independent_shortest_path_oracle.json');
const gfdb=await read('experiments/published/ground_failure_inventory_audit.json');
const historyBrowser=await read('experiments/published/browser_ground_failure_p16.json');
const candidateBrowser=await read('experiments/published/browser_candidate_p16.json');
const candidateAudit=await read('experiments/published/candidate_site_review.json');
const confidence='真实数据驱动的教学模拟；不用于现场救援指挥';
function addText(sl,x,y,w,h,t,o={}){const a=sl.shapes.add({name:o.name||'text',geometry:'textbox',position:{left:x,top:y,width:w,height:h},fill:'none',line:none});a.text=t;a.text.style={typeface:font,fontSize:`${o.size||18}pt`,color:o.color||C.ink,bold:o.bold||false,italic:o.italic||false,alignment:o.align||'left',verticalAlignment:o.valign||'top',insets:0,wrap:o.wrap||'square',autoFit:'none'};return a}
function rect(sl,x,y,w,h,fill=C.white,stroke='none',sw=0,name='panel'){return sl.shapes.add({name,geometry:'rect',position:{left:x,top:y,width:w,height:h},fill,line:{style:'solid',fill:stroke,width:sw}})}
function line(sl,x1,y1,x2,y2,color=C.faint,width=1,dashed=false){return sl.shapes.add({geometry:'line',name:'diagram line',position:{left:Math.min(x1,x2),top:Math.min(y1,y2),width:Math.max(.01,Math.abs(x2-x1)),height:Math.max(.01,Math.abs(y2-y1)),horizontalFlip:x2<x1,verticalFlip:y2<y1},fill:'none',line:{style:dashed?'dashed':'solid',fill:color,width}})}
function circle(sl,x,y,r,color,stroke='none',sw=0){return sl.shapes.add({geometry:'ellipse',name:'diagram node',position:{left:x-r,top:y-r,width:2*r,height:2*r},fill:color,line:{style:'solid',fill:stroke,width:sw}})}
function heading(sl,title,sub,section){addText(sl,62,37,1110,24,section,{size:12,color:C.teal,bold:true,name:'Section label'});addText(sl,62,67,1160,54,title,{size:29,bold:true,name:'Title'});if(sub)addText(sl,63,125,1140,42,sub,{size:14,color:C.muted,name:'Subtitle'})}
function footer(sl,i,src=source,light=false){let color=light?'#B2CDC8':C.muted;line(sl,62,662,1218,662,light?'#40646B':C.faint,.8);addText(sl,63,674,1048,22,src,{size:9,color,name:'Source'});addText(sl,1140,673,78,25,String(i).padStart(2,'0')+' / 20',{size:10,color,align:'right'})}
function notes(sl,cues,sources=[]){sl.speakerNotes.text=makeSpeakerNotesParagraphs({cues,sources})}
function page(title,sub,section,src=source){let s=deck.slides.add();s.background.fill=C.paper;heading(s,title,sub,section);footer(s,deck.slides.items.length,src);return s}
function small(sl,x,y,w,h,label,detail,color=C.ink){addText(sl,x,y,w,30,label,{size:17,bold:true,color,name:'Panel heading'});addText(sl,x,y+40,w,h-40,detail,{size:14,color:C.muted})}
function number(sl,x,y,w,val,label,sub='',color=C.deep){addText(sl,x,y,w,80,val,{size:45,bold:true,color});addText(sl,x,y+81,w,33,label,{size:17,bold:true});if(sub)addText(sl,x,y+126,w,62,sub,{size:13,color:C.muted})}
function arrow(sl,x,y,color=C.teal){addText(sl,x,y,45,40,'→',{size:25,color,bold:true,align:'center'})}
async function image(sl,f,x,y,w,h,alt){const b=await fs.readFile(path.join(root,f));return sl.images.add({name:alt,blob:b.buffer.slice(b.byteOffset,b.byteOffset+b.byteLength),contentType:'image/png',alt,fit:'contain',position:{left:x,top:y,width:w,height:h}})}
function noteBar(sl,x,y,w,text){rect(sl,x,y,w,57,C.mint);addText(sl,x+14,y+12,w-28,39,text,{size:13,color:C.deep,bold:true})}
function table(sl,x,y,w,h,rows,widths=null){let t=sl.tables.add({rows:rows.length,columns:rows[0].length,left:x,top:y,width:w,height:h,values:rows,...(widths?{columnWidths:widths}:{})});t.styleOptions={headerRow:false,bandedRows:false};for(let i=0;i<rows.length;i++){for(let j=0;j<rows[0].length;j++){let cell=t.getCell(i,j);cell.fill=i===0?C.navy:i%2?C.white:'#E8F0EB';cell.text.style={typeface:font,fontSize:'14pt',color:i===0?C.white:C.ink,bold:i===0||j===0,verticalAlignment:'middle',insets:{left:10,right:7,top:4,bottom:4},alignment:j===0?'left':'center'};}}t.borders.assign({style:'solid',fill:'#CCD8D3',width:.6});return t}
function chart(sl,type,x,y,w,h,cats,series,opts={}){const a=sl.charts.add(type,{position:{left:x,top:y,width:w,height:h},categories:cats,series,chartFill:C.white,chartLine:none,plotAreaFill:C.white,plotAreaLine:none,hasLegend:series.length>1,legend:{position:'bottom',textStyle:{fontSize:'11pt',typeface:font,fill:C.muted}},xAxis:{textStyle:{fontSize:'11pt',typeface:font,fill:C.muted}},yAxis:{textStyle:{fontSize:'11pt',typeface:font,fill:C.muted},min:0,majorGridlines:{style:'solid',fill:'#D8E2DC',width:1},...(opts.max?{max:opts.max}:{}),...(opts.format?{numberFormatCode:opts.format}:{})},...(type==='bar'?{barOptions:{direction:'column',grouping:'clustered',gapWidth:90}}:{}),...opts});applyPresentationChartFont(a,{fontFamily:font});return a}
function schema(sl,x,y,w,h,title='原理示意（不是研究区地图）'){
 rect(sl,x,y,w,h,C.mint);let pts=[[.12,.28],[.28,.15],[.38,.50],[.57,.24],[.77,.38],[.87,.17],[.68,.70],[.31,.82],[.10,.70]];let pairs=[[0,1],[0,2],[0,8],[1,2],[1,3],[2,3],[2,7],[3,4],[3,6],[4,5],[4,6],[6,7],[7,8]];let P=pts.map(p=>[x+p[0]*w,y+p[1]*h]);for(let [a,b] of pairs)line(sl,...P[a],...P[b],C.gray,2.5);for(let [i,p] of P.entries())circle(sl,...p,6.5,i===0?C.orange:i===5?C.teal:C.white,C.deep,1.5);for(let [a,b] of [[0,2],[2,3],[3,4],[4,5]])line(sl,...P[a],...P[b],C.teal,4);addText(sl,x+14,y+h-34,w-28,27,title,{size:11,color:C.muted});}
// 01 dedicated editorial cover.
{
let s=deck.slides.add();s.background.fill=C.navy;
addText(s,62,41,530,32,'空间信息感知综合实训  /  方案五',{size:13,bold:true,color:'#7BC5B0'});
addText(s,62,139,600,140,'基于 GIS 网络分析的\n灾害应急疏散与救援',{size:35,bold:true,color:C.white,name:'Title'});
addText(s,62,300,630,80,'路径优化系统开发',{size:32,bold:true,color:'#95D1C0',name:'Subtitle'});
addText(s,65,425,570,75,'研究区：四川都江堰城区\n路网建模、路径搜索、服务分析、最大覆盖选址',{size:15,color:'#BED4D0'});
addText(s,65,560,550,35,'2026 年 12 月',{size:14,italic:true,color:'#BED4D0'});
if(priv)await image(s,m('terrain.png'),682,82,552,535,'真实地形阴影与骨干道路');else schema(s,690,110,528,445,'示意网络（非真实地理图）');
footer(s,1,'项目答辩材料 | '+confidence,true);
notes(s,['以都江堰真实多源地理数据为输入，通过自主算法和本地交互演示完成课程方案五；真实灾情、官方避难所、实际容量未确认。'],['docs/course_acceptance.md','data/raw/metadata.md']);}
// 02 results first.
{
let s=page('真实路网、两个决策场景、四类算法','软件核心与课程功能已复验；实际应急行动仍需专业核验','01  项目概览');
number(s,65,202,365,fmt(2400),'真实 OD 成对搜索','另有 800 对在独立重建图上复验');number(s,455,202,360,'90.03 s','一次模拟封路时间增量','基线 561.63 s，封路 651.66 s',C.red);number(s,847,202,355,'+2.56 pp','接入受阻后重选址恢复','同一人口分母，k=3、10 分钟');
line(s,67,419,1213,419,C.faint,1);small(s,65,452,530,125,'救援：最快到达','车行有向路网；模拟道路关闭、速度折减与路线重规划');small(s,655,452,540,125,'疏散：尽量覆盖人口','步行入站可达；按候选设施边际人口增益选择 k 个');
notes(s,['这三项数字来自实际执行的模型实验；参数不是实际灾损或实测速度。先介绍两个决策任务，再解释算法为何不同。'],['experiments/published/benchmark_summary.json','experiments/published/scenario_results.csv','experiments/published/course_regression_summary.json','experiments/published/runtime_p7.json','experiments/published/http_geometry_p9.json','experiments/published/search_kernel_ab.json']);}
// 03 agenda/scope.
{
let s=page('课程任务的四个可交付模块','不是单纯用地图画线路：所有核心决策均来自网络分析','01  项目概览');
const rows=[['01','路网处理','真实道路、坡度、环境和人口 → 投影统一、双图与拓扑审计'],['02','路径与可达','自主 Dijkstra / A*、正反向阈值搜索、部分边与等时圈'],['03','设施优化','覆盖矩阵 → 贪婪最大覆盖 → 去重人口统计'],['04','系统及实验','本地 WebGIS、点选与绘制、阻断对比、可复现实验及报告']];rows.forEach(([a,b,c],i)=>{let y=204+100*i;addText(s,70,y,90,64,a,{size:33,bold:true,color:C.teal});addText(s,170,y+1,255,40,b,{size:22,bold:true});addText(s,440,y+5,730,57,c,{size:15,color:C.muted});line(s,70,y+74,1204,y+74,C.faint,.8)});
notes(s,['对应原始课程方案五四阶段和共性数据规范：空间数据、拓扑、算法、前后端一体化、结果图和报告。'],['docs/course_acceptance.md','docs/PSTACK.md']);}
// 04 study area.
{
let s=page('山地与城区交界的多源空间分析','研究区采用自定义教学范围，核心区约 10 km × 10 km','02  数据与拓扑');
if(priv)await image(s,m('terrain.png'),67,171,753,474,'真实地形与道路图');else schema(s,63,185,760,440,'非真实地图，仅表示山区与城区路网的分析流程');
number(s,855,190,340,'30 m','DEM 地表分辨率','Copernicus GLO-30，非实测路面坡度');number(s,855,395,340,'100 m','人口格网分辨率','WorldPop 2025 模型估计');
notes(s,['都江堰地形坡度和水系同时存在，适合课程中坡度及危险环境叠加。使用约10 km教学范围，不宣称已获老师批准。原始 WGS84，计算 UTM48N。'],['data/raw/metadata.md','experiments/presentation_maps.py']);}
// 05 native dataset table.
{
let s=page('五类数据均有真实来源和使用边界','源文件校验、年月、坐标和分辨率记录到元数据','02  数据与拓扑');
table(s,63,178,1154,375,[['类型','实际来源','格式 / 时点','边界'],['道路网','OSM / Geofabrik','OSM / 2026-12-01','开放数据；非交通实时状态'],['高程与坡度','Copernicus GLO-30','GeoTIFF / 30 m','数字表面模型；坡度代理'],['人口格网','WorldPop 2025','GeoTIFF / 100 m','模型估计；非实时在场人数'],['医院 / 避难候选','真实 OSM 图层','3 医院POI / 44场所参考','37 初筛；未认证容量'],['易灾环境参考','OSM / JRC / USGS GFDB','164 环境实体 + 354 历史滑坡面','另76滑坡点；非当前险情'] ],[190,245,314,405]);
noteBar(s,64,573,1152,'NASA 历史报告 3 条；USGS 2008 同一地震三套库存可能重叠；JRC 历史水体并非洪水概率');
notes(s,['数据不是随机生成。核对成都公开数据目录中的都江堰地质灾害点30条，2021-02-26更新，字段仅含名称、行政区镇、灾害类型和威胁统计，缺空间坐标。另从 NASA COOLR 实际取回历史报告3条，定位精度分别1km、25km、50km；仅1km者误差圈参考显示。实际下载JRC 2024 occurrence官方瓦片，裁剪600×440、UTM30m；21423段120m邻近比较共同1705、仅OSM2710、仅JRC803，未加入权重，非洪水概率。USGS官方公开GFDB点层82、面层354，逐源ID及SHA验证；Xu198、Li156面、Gorum76滑坡点，Cao6液化点不混用。同一2008地震不同库存；源3857，查询4326，分析32648。历史图层默认关闭且不改权重。官方避难所容量未获取，不能把候选当认证场所。'],['data/raw/metadata.md','https://www.chengdu.gov.cn/data/oportal/catalog/414dff9c6089407c8851068e58aaa80d','docs/official_data_review.md','experiments/published/water_reference_audit.json','experiments/published/ground_failure_inventory_audit.json']);}
// 06 pipeline.
{
let s=page('相同坐标体系保证长度、坡度与接驳可比较','显示使用 WGS84，经纬度不直接参与距离计算','02  数据与拓扑');
const stages=[['01','读入与验真','源版本 / SHA256 / 坐标'],['02','研究区裁剪','分析区 + 外扩路由缓冲'],['03','统一投影','EPSG:32648，单位 m'],['04','建库与索引','GeoPackage + KDTree / STRtree']];
stages.forEach(([n,t,b],i)=>{let x=64+291*i;rect(s,x,226,262,168,i===2?C.mint:C.white,C.faint,1);addText(s,x+18,246,90,45,n,{size:23,color:C.teal,bold:true});addText(s,x+18,294,229,38,t,{size:18,bold:true,name:'Panel heading'});addText(s,x+18,342,229,43,b,{size:12,color:C.muted});if(i<3)arrow(s,x+267,284)});
small(s,65,454,555,120,'网络拓扑处理','按原始共享 OSM 节点打断。保留合法桥隧层级与尽端，拒绝非法零长边。');small(s,662,454,540,120,'人口和设施吸附','合法网络节点最近距离；步行接驳 4.5 km/h；超 300 m 标记无法吸附，人口仍计入分母。');
notes(s,['不对经纬度直接计算欧氏距离。UTM48N 覆盖研究区东经范围，单位为米，便于坡度采样、距离、面积与接驳。超距人口留在分母，避免虚增覆盖率。'],['pipeline/build_data.py','data/raw/metadata.md','docs/TDD_v1.1.md']);}
// 07 dual graph schematic.
{
let s=page('同一物理道路生成有向与无向图','合法方向参与路径搜索，无向物理拓扑用于连通性和悬挂边审计','02  数据与拓扑');
for(let j=0;j<2;j++){let x=63+588*j;rect(s,x,182,560,354,C.white,C.faint,1);addText(s,x+25,202,507,38,j?'无向视图  MultiGraph':'有向视图  MultiDiGraph',{size:19,bold:true,name:'Panel heading'});let p=[[x+100,306],[x+290,306],[x+464,306],[x+290,430]];for(let [a,b] of [[0,1],[1,2],[1,3]])line(s,...p[a],...p[b],j?C.gray:C.teal,4);for(let [i,xy] of p.entries()){circle(s,...xy,15,i===3?C.gold:C.deep);addText(s,xy[0]-15,xy[1]-12,30,28,'ABCD'[i],{size:13,color:C.white,bold:true,align:'center'})}if(!j){addText(s,x+180,276,40,35,'→',{size:24,color:C.deep});addText(s,x+385,276,40,35,'→',{size:24,color:C.deep});addText(s,x+307,360,35,45,'↓',{size:24,color:C.deep})}addText(s,x+25,484,505,34,j?'判断物理连通分量与合法尽端 D':'允许 A→B→C，不自动允许反方向',{size:13,color:C.muted});}
noteBar(s,63,563,1154,'桥隧或无共享节点的几何相交不自动连通；不能为凑连通率虚构道路');
notes(s,['小图仅手算示意，不是研究区地图。真实图由 NetworkX 双视图辅助审计，自主算法仍基于 immutable 邻接表。原始道路方向、通行过滤和边ID不丢失；实际唯一no_u_turn是同物理路段互逆正权环，正权最优路无需该环，另480次搜索440条可达路径无禁转；一般转向尚未实现。'],['backend/app/core/graph.py','backend/app/core/topology.py','pipeline/build_data.py','experiments/published/turn_restriction_audit.json']);}
// 08 QA native table.
{
let s=page('拓扑质量问题显式记录而不是强行修补','车行最大弱连通分量占 96.91%，步行占 92.76%','02  数据与拓扑');
const d=topology.mode_topology.drive,w=topology.mode_topology.walk;table(s,63,180,725,365,[['指标','车行','步行'],['有向节点',fmt(d.directed_nodes),fmt(w.directed_nodes)],['有向边',fmt(d.directed_edges),fmt(w.directed_edges)],['无向物理段',fmt(d.undirected_physical_segments),fmt(w.undirected_physical_segments)],['弱连通分量',fmt(d.weak_components),fmt(w.weak_components)],['度为 1 的节点',fmt(d.degree_one_nodes),fmt(w.degree_one_nodes)],['悬挂段',fmt(d.dangling_physical_segments),fmt(w.dangling_physical_segments)]],[321,202,202]);
number(s,833,196,360,'216','未连接的几何相交对','210 有层级标签，6 对待核实',C.orange);small(s,837,411,364,134,'近邻端点额外诊断','5 m 内 16 车 / 26 步；15 / 24 缺证据，不自动连线。');
noteBar(s,63,573,1154,'独立源 XML / GEOS 裁剪：69,641 有向边及方向、端点与预期排除完全一致');
notes(s,['NetworkX MultiGraph 与 MultiDiGraph 的节点、物理段、弱/强连通分量统计独立复算，和生成前QA比较。道路源几何无共同OSM节点的216对中，210有高程/桥隧等标签，另6对保留待核验；另5m非边界悬挂端点近邻诊断车16步26，15车24步未明确，不自动连线。真实全21,423段的投影/测地相对差最大0.02146%，30m坡度独立采样无差异。P12从2717原XML way独立GEOS裁剪，复核69641合法边及遗漏；车一度节点141边界、382原尽端、72筛选/裁剪，步131/528/158。独立SciPy强分量车755、步44。'],['experiments/published/course_topology_audit.json','experiments/published/course_rebuild_summary.json','experiments/published/independent_road_source_audit.json']);}
// 09 edge weight.
{
let s=page('四因子共同决定最快时间权重','坡度与环境仅作风险参考；JRC 遥感水体及 NASA 历史报告不加入权重','03  核心算法');
rect(s,63,185,626,186,C.navy);addText(s,89,205,572,37,'时间阻抗',{size:19,bold:true,color:'#91D0C1',name:'Panel heading'});addText(s,89,263,570,68,'t = L / (v × f坡 × f灾)',{size:29,bold:true,color:C.white});addText(s,75,396,600,43,'路类速度 v  /  路段长度 L  /  地表坡度折减  /  灾损系数',{size:13,color:C.muted});
small(s,75,460,590,135,'速度下降 ≠ 路径长度变长','0 < f灾 ≤ 1；0表示阻断。坡度影响33.04%车行边、37.59%步行边。距离仅L。');if(priv)await image(s,m('risk.png'),700,176,516,449,'真实坡度与易灾参考叠加');else{rect(s,705,184,510,383,C.mint);['地表坡度','燃油 / 工业邻近','水系邻近'].forEach((a,i)=>{addText(s,730,223+i*93,450,38,String(i+1).padStart(2,'0')+'   '+a,{size:17,bold:true,color:C.deep});});addText(s,730,506,445,42,'参考风险等级 ≠ 官方灾害概率',{size:13,color:C.red,bold:true})}
notes(s,['坡度参考来自 DEM 采样，越陡模型速度越低；道路等级与限速决定基础速度；灾损系数只减慢或封路。易灾参考通过坡度和水系/工业/燃油邻近规则计算，不等同于实际灾害记录。44个可通行物理段缺坡度（清理前46）；69,641有向边独立权重复算误差0，缓冲与精确距离1段差异在120m阈值0.068m附近。240真实OD有坡度/无坡度双算法一致，部分路线改变，非实测速率。'],['pipeline/build_data.py','config/model.json','backend/app/core/graph.py','experiments/presentation_maps.py','experiments/published/model_uncertainty.json']);}
// 10 Dijkstra A* proof and small hand case.
{
let s=page('Dijkstra 与 A* 自主实现并共享同一成本定义','A* 的直线距离启发式是可采纳下界，结果要与 Dijkstra 一致','03  核心算法');
if(priv){
rect(s,63,178,550,79,C.white,C.faint,1);addText(s,83,195,510,47,'Dijkstra：按累计最小代价 g(n) 扩展',{size:17,bold:true,color:C.deep});
rect(s,647,178,569,79,C.mint);addText(s,667,194,532,47,'A*：f(n)=g(n)+h(n)，h=直线距离/最大速度',{size:15,bold:true,color:C.deep});
await image(s,m('hand_calculation.png'),68,269,1140,319,'独立合成7节点有向手算图，不是实际研究区');
noteBar(s,63,587,1154,'最快 62 s / 580 m；最短 570 m / 89 s；封闭边3后 69 s / 640 m。小图 A* 也扩展7节点。');
}else{
rect(s,63,185,550,325,C.white,C.faint,1);addText(s,83,206,500,38,'Dijkstra',{size:22,bold:true,name:'Panel heading'});addText(s,83,262,495,63,'g(n)\n按当前累计最小代价扩展',{size:19,color:C.deep,bold:true});small(s,83,361,495,115,'优先队列 + 前驱边','手算最快 62 秒 / 580 米；最短 570 米 / 89 秒。');
rect(s,647,185,569,325,C.mint);addText(s,670,206,510,38,'A*',{size:22,bold:true,name:'Panel heading'});addText(s,670,262,510,63,'f(n) = g(n) + h(n)\nh ≤ 从 n 到终点的真实最小代价',{size:18,color:C.deep,bold:true});small(s,670,361,510,115,'距离 / 时间的下界','手算小图仍扩展7节点；封闭边3后找到69秒 / 640米。');
noteBar(s,63,550,1154,'独立 SciPy 全核验原4,800成本；另1,768次复跑、174,934路径边完全一致');
}
notes(s,['算法不调用 NetworkX shortest_path；NetworkX 作为测试预言机。边长不小于欧氏距离、灾损速度不会上升，时间启发是下界。独立合成手算图有7节点10有向边，Dijkstra取出顺序0/1/2/3/4/5/6，A*为0/1/3/5/2/4/6，均扩展7节点；另外固定40秒可达线比例和25秒入站390/670。边3闭路/0.45折减后69秒，独立差分支持平行边、同点不可达。P12独立SQLite/SciPy前向CSR逐条验证原2400输入4800成本和884组1768次搜索，174934实际路径边/几何及30780638弧—终点启发一致性均通过，最短成本零差。E为实际边模拟新阻断和折减。'],['backend/app/core/search.py','docs/hand_calculation.md','backend/tests/test_toy_graph.py','backend/tests/test_differential.py','experiments/published/independent_shortest_path_oracle.json']);}
// 11 service area.
{
let s=page('正反向阈值搜索回答两种可达性','救援出站：从设施到现场。疏散入站：居民到设施','03  核心算法');
if(priv)await image(s,shot('07_isochrone_overview.png'),62,180,755,444,'真实 5/10/15 分钟等时圈 WebGIS');else schema(s,63,185,750,420,'示意：网络阈值向外扩展，几何面仅为可视化');
number(s,843,200,355,'5 / 10 / 15','可达时间（分钟）','阈值内节点，以及未完全到达的路段部分');small(s,843,385,352,132,'覆盖和面要分开计算','面为可达线缓冲近似；覆盖按网络时间及接驳成本。');rect(s,843,531,355,93,C.mint);addText(s,855,544,332,32,fmt(isoAB.by_case.six_out.median_baseline_ms/1000,1)+' → '+fmt(isoAB.by_case.six_out.median_candidate_ms/1000,1)+' s',{size:23,bold:true,color:C.deep});addText(s,855,580,332,34,'六级几何计算中位数（3对）',{size:13,color:C.muted});
notes(s,['从中心一次运行最大阈值 Dijkstra，再筛出每级已达节点；按剩余时间/整条边代价截取部分几何。入站反向遍历合法有向边，不当作无向图。缓冲近似面不是人口统计。P9实际独立7对A/B：六级计算三个配对中位41.47→10.58秒，峰值823.3→479.3MiB；网络距离、节点、原始可达线和人口精确一致，各场景首对每级1cm互相包含，最大展示面对称差比例1.06×10^-6。未压缩WKB增约22%，如实保留。'],['backend/app/core/isochrone.py','experiments/published/final_browser_checks.json','experiments/published/isochrone_geometry_ab.json']);}
// 12 MCLP with native chart.
{
let s=page('贪婪最大覆盖：每轮选取最大新增人口','在固定入站时间阈值下，每个格网人口只计一次','03  核心算法');
rect(s,63,180,440,400,C.white,C.faint,1);addText(s,85,207,396,38,'增益函数',{size:19,bold:true,name:'Panel heading'});addText(s,85,266,399,49,'Δ(j) = Σ Pᵢ，i ∈ Cⱼ \\ U',{size:20,bold:true,color:C.deep});small(s,85,336,389,105,'01  计算覆盖集合','反向阈值 Dijkstra + 两端接驳');small(s,85,449,389,115,'02  选择最大新增并更新','重复 k 轮，人口格网 ID 去重');
const v=sens.coverage_grid.filter(r=>r.threshold_min===10);chart(s,'line',527,180,688,400,v.map(r=>'k='+r.k),[{name:'覆盖率（%）',values:v.map(r=>+r.coverage_rate_pct.toFixed(2)),fill:C.teal,line:{style:'solid',fill:C.teal,width:3},marker:{symbol:'circle',size:7}}],{hasLegend:false,yAxis:{min:0,textStyle:{fontSize:'12pt',typeface:font},majorGridlines:{style:'solid',fill:C.faint,width:.7},numberFormatCode:'0.0"%"'},dataLabels:{showValue:true,position:'top',numberFormatCode:'0.00"%"',textStyle:{fontSize:'12pt',typeface:font}}});
noteBar(s,63,594,1154,'k=3 / 10 分钟：33,800 估计人口，覆盖率 7.27%；总分母 464,947.53 保持不变');
notes(s,['候选37处，仅适合课程初筛。贪婪每轮选新增人口最大者，属于近似方法。零重复覆盖、未吸附人口保留分母。后续精确枚举仅作实验对照，另独立SQLite/SciPy反向CSR在四模拟场景五阈值、37×11,096需求共8,211,040判定全部与生产一致，504,154可覆盖对时长最大差0秒；k1/3/6/37逐轮独立贪婪一致。'],['backend/app/core/mclp.py','experiments/published/sensitivity.json']);}
// 13 architecture.
{
let s=page('四层架构让核心算法不依赖前端和地图服务','真实源数据可重建，本地服务与前端资源离线加载','04  系统实现');
const blocks=[['展现层','Vue 3 / Leaflet / ECharts','交互点选、地图图层、阻断、多目标与统计'],['服务层','FastAPI REST / Pydantic','输入验证、场景隔离、路线 / 服务区 / 选址 / 比较'],['算法层','自研搜索与覆盖 / NetworkX 审计','Dijkstra、A*、反向阈值、贪婪 MCLP'],['数据层','OSM / GeoTIFF / GeoPackage','EPSG:32648、双图、空间索引、人口与设施']];
blocks.forEach(([a,b,d],i)=>{let y=181+103*i;rect(s,62,y,1160,83,i%2?C.white:C.mint,C.faint,.5);addText(s,86,y+20,185,39,a,{size:19,bold:true});addText(s,285,y+14,430,45,b,{size:17,bold:true,color:C.deep});addText(s,725,y+18,465,52,d,{size:13,color:C.muted});if(i<3)addText(s,620,y+79,45,30,'↓',{size:16,bold:true,color:C.teal,align:'center'})});
notes(s,['四层之间通过数据文件、不可变图与API边界连接。动态场景采用请求级阻断集合及速度系数，不改全局图；源程序和重建数据完整。'],['docs/TDD_v1.1.md','backend/app/main.py','frontend/src/App.vue']);}
// 14 actual desktop UI shots.
{
let s=page('三栏 WebGIS 将地图操作和结果验证放在一起',priv?'真实浏览器上的本地生产构建，不是界面效果 mockup':'真实生产构建已通过浏览器实测；本页为去地理信息结构示意','04  系统实现');
if(priv)await image(s,shot('01_route.png'),62,179,895,458,'实际本地 WebGIS 生产界面');else{rect(s,63,180,895,450,C.white,C.faint,1);rect(s,63,180,895,44,C.navy);addText(s,85,190,850,26,'GIS 应急路径分析  |  功能结构示意（非界面截图）',{size:14,bold:true,color:C.white});rect(s,75,237,184,376,C.mint);addText(s,91,258,150,260,'路径规划\n\n服务区\n\n选址\n\n灾损设置',{size:16,bold:true,color:C.deep});schema(s,269,237,479,376,'示意网络');rect(s,759,237,187,376,C.mint);addText(s,772,257,156,290,'分析结果\n\n最佳路线\n\n算法对比\n\n覆盖统计',{size:15,bold:true,color:C.deep})}
small(s,982,193,228,127,'操作面板','三模式；点选、区域绘制/撤销');if(priv){await image(s,'experiments/outputs/history-p16-final/18_historical_scenario.png',978,319,237,148,'真实浏览器历史滑坡与模拟绕行');addText(s,983,469,226,46,'历史滑坡相交模拟（实景）',{size:11,color:C.muted})}else small(s,982,338,228,117,'地图画布','真实底图、坡度、历史滑坡、水体、人口与风险');small(s,982,523,228,106,'分析及本地导出','成本与覆盖；\nGeoJSON / JSON');
notes(s,['私有版为实际浏览器生产构建截图；公网版为架构示意并移除真实地图。当前本地交互已验证桌面1366×768和窄屏412px无横向溢出；超范围点选阻止，自交多边形可撤销，高k只限制显示几何并保留统计；地形为本地源栅格，EPSG:3857仅显示。47项实际检查包含本地4份GeoJSON、2份JSON下载；转换脚本独立投影至32648并复核路线长度/等时圈面积/人口去重，大k不虚构服务面。新增米制比例尺与固定闭锁按钮。P9真实负控复现跨页旧路径/服务导出及中心迟到响应3类错误，P10修复后真实3项正控通过，当前导出与请求快照一致。JRC历史水体图层实际本地PNG/归属/图例/风险独立叠加及窄屏通过，非洪水概率。USGS历史滑坡430真实图形本地加载，开关独立于模拟封路，真实F1浏览器导出逐边核验。P16新增真实场所轮廓显示和明确政策筛选，11项新增真实浏览器记录；实际 Android 和 Windows 硬件未实跑。'],['experiments/published/final_browser_checks.json','frontend/src/App.vue','docs/presentation_design.md','experiments/published/export_gpkg_verification_p16.json','experiments/published/browser_ground_failure_p16.json']);}
// 15 historical-source explicit teaching route: independently measured F1.
{
let s=page('历史滑坡相交：一次模拟绕行的通行成本','2008 历史编目与 2026 静态路网叠加；不等于当年或当前实际封路','05  结果与实验');
if(priv)await image(s,m('historical_route_scenario.png'),63,176,720,468,'实际路网历史面相交的F1基线与模拟绕行');else schema(s,63,183,715,442,'历史面相交模拟流程（非真实地图）');
const d=gfdb.demo_drive_aggregate;
number(s,815,188,395,fmt(d.baseline_time_s/60,1)+' min','正常基线','163 条有向路径边');
number(s,815,388,395,fmt(d.blocked_time_s/60,1)+' min','历史相交模拟','521 条有向路径边',C.red);
addText(s,815,575,390,58,'模拟封闭 90 物理段（130 车行边）\n清空恢复，不是实际封路。',{size:12,color:C.muted});
notes(s,['取同一固定100车行OD序列首个核心区内且F1有正有限增加示例。实际时间1367.67→3738.18秒、共增加2370.51秒，真实路径边163→521。历史真实源是Xu2008面；只在主动选择情景时关闭与其相交的90条当前OSM物理路段，车行对应130条有效有向边。不把2008编目当当前危险或实际路损。F1/F2/F3由200固定OD比较共600组，各项SciPy/Dijkstra/A*一致，无成本下降；三套k3/10分钟覆盖均7.2697%，保留F3车行无效应。原基本90.03s小路段B情景仍保留在第2、16页。'],['experiments/published/ground_failure_inventory_audit.json','experiments/published/ground_failure_rebuild_audit.json','experiments/published/browser_ground_failure_p16.json','experiments/published/export_ground_failure_p16.json']);}
// 16 native damage sensitivity.
{
let s=page('灾损速度系数从 1 降到 0，最优时间单调增加','6 个模拟状态均经过 Dijkstra/A* 一致性检查','05  结果与实验');
const a=sens.damage_sweep;chart(s,'bar',63,181,780,413,a.map(r=>r.closed?'封闭 (0)':String(r.factor)),[{name:'估计通行时间（秒）',values:a.map(r=>+r.time_s.toFixed(2)),fill:C.teal}],{hasLegend:false,dataLabels:{showValue:true,position:'outEnd',numberFormatCode:'0.00',textStyle:{fontSize:'10pt',typeface:font}},yAxis:{min:0,textStyle:{fontSize:'11pt',typeface:font},majorGridlines:{style:'solid',fill:C.faint,width:.7},numberFormatCode:'0'}});
small(s,875,209,326,133,'0.5 速度折减','562.09 秒。路线未换，微小代价增加。');small(s,875,376,326,139,'0 代表阻断','651.66 秒。必须重新规划，代价显著变化。',C.red);
noteBar(s,63,602,1154,'全部状态保持非改善约束；距离阻抗与灾损时间阻抗区分，0 必须显式关闭道路');
notes(s,['变量是所选物理段及其合法有向边的速度折减，取 1、.75、.5、.25、.1、0。零用封闭；半速只加0.45秒是因为这条道路本身很短。不是灾害造成的实测通行时间。'],['experiments/sensitivity.py','experiments/published/sensitivity.json']);}
// 17 real candidate footprint screening / explicit cohorts.
{
let s=page('真实场所轮廓筛选会改变最大覆盖结果','相同路网与固定人口分母：k=6 / 15 分钟，比较两种教学候选范围','05  结果与实验');
if(priv)await image(s,'experiments/outputs/candidate-p16-final/20_candidate_strict.png',63,175,745,466,'真实本机联合筛选29候选及最大覆盖结果');else schema(s,63,181,730,445,'场所轮廓与覆盖集合原理示意（非真实地图）');
const cs=candidateAudit.scenario_results.filter(r=>r.k===6&&r.threshold_s===900);
const base=cs.find(x=>x.scenario==='baseline_all'),strict=cs.find(x=>x.scenario.endsWith('80pct_sampled_slope_le10deg'));
number(s,826,187,385,percent(base.coverage_rate_pct),'全部 37 候选',fmt(base.covered_population)+' 人模型估计');
number(s,826,380,385,percent(strict.coverage_rate_pct),'联合 29 候选',fmt(strict.covered_population)+' 人模型估计',C.orange);
addText(s,827,566,375,64,'k=3 / 10 分钟仍 7.27%；\n分母不变，映射面积不等于安全容量。',{size:12,color:C.muted});
notes(s,['37源初筛33实际映射面、4仅点；另7普通shelter参考排除。面积>1000m²、代表点DSM≤10°、联合面积且至少4有效像元/无NoData/80%≤10°形成37/32/36/29四种透明教学政策。k6/15分钟真实覆盖率24.49688567%→23.20737970%，减少1.2895个百分点；k3/10分钟四种7.2697%不变，4,031.37无法吸附人口保留分母464,947.53。实际11条新增浏览器交互含候选范围、旧政策真实延迟响应、自动限k、比较和导出；实际严格候选JSON/GeoJSON转三层UTM GPKG、11096唯一需求格/6选址/6服务面与独立结果一致。不是官方安全标准、可用面积或容量。'],['experiments/published/candidate_site_review.json','experiments/published/browser_candidate_p16.json','experiments/published/export_candidate_p16.json']);}
// 18 A* performance chart and table.
{
let s=page('A* 平均扩展节点减少 32% 至 72%，成本一致','原始实验 2,400 对，另 800 对独立重建回归；保留不利 P95','05  结果与实验');
let r=benchmarks.filter(q=>q.scenario==='A_baseline');let labels=['车行 / 时间','车行 / 距离','步行 / 时间','步行 / 距离'];chart(s,'bar',63,182,695,376,labels,[{name:'Dijkstra',values:r.map(z=>Math.round(z.dijkstra_mean_expanded)),fill:C.gray},{name:'A*',values:r.map(z=>Math.round(z.astar_mean_expanded)),fill:C.teal}],{dataLabels:{showValue:false},yAxis:{min:0,textStyle:{fontSize:'11pt',typeface:font},majorGridlines:{style:'solid',fill:C.faint,width:.7}}});
let vals=[['基线组','D P95','A* P95'],...r.map((e,i)=>[labels[i],fmt(e.dijkstra_ms_p95,1),fmt(e.astar_ms_p95,1)])];table(s,783,181,433,300,vals,[186,123,124]);addText(s,788,495,415,60,'车行时间 P95：70.3 → 81.9 ms，A* 尾延迟反而更高。',{size:14,bold:true,color:C.red});
noteBar(s,63,588,1154,'P13 五对独立内核 A/B：路线 P95 配对中位 -5.93%，阈值总时长 -24.12%；7 / 24 分组 P95 反向');
notes(s,['随机种子固定，按距离分层，四组A基线500对各、B封路100对各；运行次序交替，每组暖机。所有2,400对、4,800次搜索一致。另在独立重建图执行800对、一致。车行时间P95恶化必须解释；P50变化见完整实验。独立3对AB/BA/AB同库测试静态层暖缓存大幅改善，完整等时圈语义哈希一致，而路径中位略慢。P8极限几何41.88s/21.15MB已暴露瓶颈；P9对六级HTTP每臂实测P8 34.21s/21.15MB，P9 gzip11.51s/7.89MB（-62.70%），但解码25.78MB（+21.89%）。两算法基线结果不受展示优化影响。720次4客户端同业务混合P8 167.11→P9 176.99秒，围堵P95回退；极限六级41.88→13.29s、峰值930.53→675.59MiB。P13五对独立AB/BA实际17680路径/960阈值语义SHA逐对精确一致，路线P95配对中位-5.93%，阈值总时长-24.12%，24组中7组P95反向，原P10/P12独立结果复算不变。不是生产性能保证。'],['experiments/published/benchmark_summary.json','experiments/published/course_regression_summary.json','experiments/published/runtime_p7.json','experiments/published/http_geometry_p9.json','experiments/published/search_kernel_ab.json']);}
// 19 scenario recovery and exact validation, native chart.
{
let s=page('受阻后重选址恢复 2.56 个百分点的覆盖','场景 C 是针对设施接入的教学压力测试，不是真实灾情','05  结果与实验');
chart(s,'bar',63,185,655,366,['A 正常','B 普通封路','C 接入受阻'],[{name:'固定设施',values:scenarios.map(r=>+r.fixed_coverage_pct.toFixed(4)),fill:C.gray},{name:'重选址',values:scenarios.map(r=>+r.reselected_coverage_pct.toFixed(4)),fill:C.teal}],{dataLabels:{showValue:true,position:'outEnd',textStyle:{fontSize:'11pt',typeface:font},numberFormatCode:'0.00"%"'},yAxis:{min:0,textStyle:{fontSize:'11pt',typeface:font},majorGridlines:{style:'solid',fill:C.faint,width:.7},numberFormatCode:'0"%"'}});
number(s,753,200,455,fmt(sens.exhaustive_checks.reduce((a,b)=>a+b.combinations,0)),'独立穷举组合','37候选，k=1–3，5/10/15分钟');small(s,755,390,440,116,'九组：贪婪与精确最优相同','样本验证，不证明一般全局最优。');addText(s,755,523,444,45,fmt(oracle.actual_boolean_decisions)+' 次独立覆盖判定全部一致',{size:14,bold:true,color:C.deep});
noteBar(s,63,590,1154,'普通 B 与历史 F1/F2/F3 覆盖均不变；定向接入压力 C：7.27% → 4.46% → 7.01%');
notes(s,['C在B基础上关闭一个已选候选的相邻接入段。固定站址覆盖20717人，重选后32600人，比固定受阻提升2.5558pp。另做5/10/15/20分钟×k1–6共24格敏感性；穷举25,419组合仅含5/10/15分钟k1–3，9组贪婪值等于精确最优。合成反例单测证明贪婪一般非全局最优。独立SQLite/SciPy反图Oracle共8,211,040次候选需求覆盖判定，全同；504,154覆盖时长误差0。阶数k1/3/6/37独立逐轮一致。USGS历史F1/F2/F3的k3/10min固定与重选全部7.2697%，不得把历史滑坡结果换写成定向C的改善。'],['experiments/published/scenario_results.csv','experiments/published/sensitivity.json','backend/tests/test_differential.py','experiments/published/independent_coverage_oracle.json','experiments/published/candidate_site_review.json']);}
// 20 conclusion and demo.
{
let s=deck.slides.add();s.background.fill=C.navy;
addText(s,62,38,1100,28,'06  验收与答辩',{size:13,bold:true,color:'#84C4B5'});addText(s,62,79,1150,58,'核心功能、实测证据与真实数据边界',{size:30,bold:true,color:C.white,name:'Title'});
for(let [i,[a,b]] of [[String(tests)+' / '+String(tests),'最终 Python 单测'],[String(Object.keys(browser.checks).length+Object.keys(stateProof.checks || stateProof.after.checks).length+historyBrowser.check_count+candidateBrowser.check_count),'真实浏览器（47+3+9+11）'],['0','浏览器站外网络请求']].entries()){let x=63+i*388;addText(s,x,165,370,76,a,{size:43,bold:true,color:'#8DCDBB'});addText(s,x,244,370,36,b,{size:17,color:C.white,bold:true});}
line(s,63,311,1216,311,'#3D6266',1);addText(s,63,335,550,40,'现场展示顺序',{size:20,bold:true,color:C.white,name:'Panel heading'});addText(s,63,392,535,156,'01  加载真实图层、规划路径\n02  点选或历史模拟封路、恢复\n03  生成 5/10/15 分钟等时圈\n04  候选筛选、选址比较、本地导出',{size:16,color:'#BCD6D1'});
addText(s,671,335,522,40,'仍需确认的现实条件',{size:20,bold:true,color:C.white,name:'Panel heading'});addText(s,671,392,526,156,'官方避难所名录、容量、实时灾损\n六对几何相交、完整交通法规约束\n教师审批、真实组员分工、Windows 实机',{size:15,color:'#BCD6D1'});
footer(s,20,'感谢聆听  |  课堂演示与实验数据均可复现',true);
notes(s,['演示时优先跑示例路径→固定或手工封路→清空→等时圈→选址→对比→本地下载。另前端8项单测全部通过；实际新增9条历史与11条候选浏览器交互检查，整体47+3+9+11真实记录无站外/JS异常。最新干净Linux在中文和空格路径首次安装到ready60.17秒、16项实际HTTP，包含JRC本地PNG、USGS历史/F1及场所轮廓/筛选；4个实际GeoJSON独立转换为EPSG:32648 GPKG，2份JSON真实场景复核。课程核心软件已提供证据，但不代表实际救援系统得到官方认可。准备在Windows现场复验，另有Python应用进程loopback守卫17项实际本机HTTP检查，应用非回环尝试0；实际Win64离线wheel包31文件已核官方SHA、目标依赖闭包及dry-run；相邻ZIP自动SHA和锁校验/安全解包31个并复用实际验证。Windows hosted P17实际发现CP1252中文配置失败，P18全部显式UTF-8修复，强制ASCII文件文本默认的拓扑子集4/4通过；P18 hosted Windows第二次发现GeoPackage WinError32句柄锁；P19显式关闭SQLite连接，严格关闭时点正控和真实六层全库重建、实际输出复检通过。CI结果见最终实际回执。未实体Windows执行。将老师批准和小组真实分工补入学校交付材料。'],['docs/course_acceptance.md','docs/DELIVERY.md','experiments/published/final_browser_checks.json']);}
if(deck.slides.items.length!==20)throw Error('Expected 20 slides');
await fs.mkdir(out,{recursive:true});const f=path.join(out,'draft.pptx');await(await PresentationFile.exportPptx(deck)).save(f);
for(const [i,s] of deck.slides.items.entries()){const png=await deck.export({slide:s,format:'png',scale:1});await fs.writeFile(path.join(out,'slide-'+String(i+1).padStart(2,'0')+'.png'),new Uint8Array(await png.arrayBuffer()))}
console.log(mode,'20 slides exported',f);
