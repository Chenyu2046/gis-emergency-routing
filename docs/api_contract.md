# API 契约 v1.1

统一前缀 /api/v1；数据版本和模式图来自实际 GPKG。响应 {"code":0,"message":"ok","data":{...}}，不可达 code=2001（200，空路线，代价null）；非法参数400/422、缺失数据503。所有 GeoJSON lon,lat、EPSG:4326。

| 方法 | 路径 | 请求/响应主要字段 |
|---|---|---|
| GET | /network/meta | 真实双模式统计、研究区、设施/环境图层、候选数、人口分母、demo |
| GET | /network/roads?network_mode=drive | 物理 segment_id、对应 edge_ids、road_class、risk_proxy_level |
| GET | /network/pick?lon=...&lat=...&network_mode=drive&radius_m=... | 地图点选后端空间索引拾取合法物理段，规避 Canvas 遮挡；返回 segment_id、edge_ids、distance_m |
| GET | /network/population | demand_id、格人口、吸附状态 |
| POST | /route/plan | origin/destination、network_mode、algorithm、impedance；返回 snapped_origin/destination、route_geojson、summary、metrics |
| POST | /service-area/isochrone | center 或 facility_id、network_mode、direction、thresholds_sec；返回截断可达线、近似等时圈及网络覆盖统计 |
| POST | /siting/mclp | k、service_threshold_sec、walk、candidate_ids(可选)、include_geometries/include_demands；返回固定分母、覆盖、轮次、选址点与需求状态 |
| POST | /scenario/compare | route_request 和/或 siting_request（不含内嵌场景），外层共用场景；基线/受阻路线及沿用原址/重选址数据 |

所有 POST 分析场景字段：blocked_segment_ids（物理段双向关闭）、blocked_edge_ids（单向关闭）、damage_factors（edge_id→0<factor≤1）、avoid_polygons（GeoJSON 多边形）。已阻断优先于降速。无关模式物理段报告不适用；未知 ID 拒绝。点吸附最大距离300m，可从 meta 查配置。walk 的估计总时长含接驳，drive 报告网络时长。

Siting 固定总人口为有效原始格网权重总和，未吸附仍计入分母；候选37个初筛实际构图后37个可吸附，仍非官方认定设施。isochrone 几何为近似展示面，不按包含点面积统计网络覆盖。

所有实现使用请求级不可变图，不自动修改全局基础权重。详情由 FastAPI 自动生成 /docs，示例“加载示例路线”来自私有真实实验 demo.json（可用命令重新生成）。

## 课程验收补充接口（兼容既有接口）
- GET /api/v1/network/topology：每模式返回 NetworkX 有向和无向物理路段数、弱/强连通组件、边界和非边界一度节点、悬挂段及孤立单段计数。无向图仅用于拓扑连通诊断，不放宽实际有向通行。
- 路径、服务区、选址及情景对比均接受 `damage_segment_factors: {segment_id: coefficient}`（0<coefficient<=1），将同一物理段当前模式内所有有效边的速度乘该系数；与旧 `damage_factors` 的重叠取较小系数，封闭优先。1 为恢复正常，0 用显式封闭字段，不可输入大于1的损伤系数。路径返回 affected_damage_edges。
- 距离阻抗不受非零速度折减影响；时间阻抗增大且不会损坏 A* 下界；场景与图不可变隔离。

`GET /api/v1/network/meta` 增加 `historical_reference` 可选辅助对象（availability, report_count, displayable_count, coarse_hidden_count, accuracy_distribution, features / EPSG:4326）。默认无数据时为空；已授权历史报告数据只暴露定位精度≤1km的名义点、日期、误差范围和类别，不暴露原始链接/个人字段。粗定位仅计数；任何历史报告均不参与权重和阻断。

## P7 本地展示与响应预算（兼容既有接口）
- metadata `terrain` 可选（available、display_crs、source_crs、source_resolution_m、bounds_wgs84、坡度legend与PNG哈希）；GET /api/v1/network/terrain/{hillshade|slope} 本地 PNG，缺失图层返回404、数据未就绪503。源分析 EPSG:32648 30m，PNG为EPSG:3857展示。
- `ServiceRequest.include_reachable_edges` 默认true，false仅不返回原始逐边可达线，等时圈多边形及统计不变；响应 `reachable_edges_included` 标识。
- `SitingRequest.include_geometries` 默认true；绘制预算 k×阈值秒 > 14400 时返回明确400，需传 false 关闭逐设施面。全部选址/覆盖计算及点位仍可获得，`service_area_geometries_included` 标识。自动前端规则一致。
- 静态道路和人口响应按图层、首次请求并发加锁序列化后复用不可变JSON字节；动态情景则保持请求隔离，不缓存整套状态。
- 参数422统一 JSON `code=4220`、中文消息、issues 含 parameter 和 reason。数据无法加载5030与健康接口 state/reason，禁止凭空生成数据库。

## P8 绘制预算防护
- `avoid_polygons` 总数仍≤20。每Polygon/MultiPolygon最多512个二维有限有效经纬度坐标位置（包括闭合），所有避灾区域总计≤4096。每环必须闭合，≥3不同点；拒绝非二维/布尔/非数值/无效坐标、自交、超路由缓冲范围。先检查数组再构建GEOS，确保错误4003且原图/场景不被污染。前端最多511个草稿顶点（另1个闭合点）以及20区域/4096总预算。原合理交互及算法不改变。

## P9 本地结果复核与大响应传输（兼容既有接口）
- 响应 JSON 按请求的 Accept-Encoding 协商；大小不少于32KiB且客户端明确接收gzip时采用gzip level 3，带 Content-Encoding: gzip 和 Vary: Accept-Encoding。明确gzip;q=0或未声明可接收gzip时返回原始JSON。HTTP客户端自动解压后的结构及字段保持可读。静态道路、人口层分别懒加载并缓存原始与压缩表示；动态分析仅压缩本次响应，不缓存跨情景结果。
- 等时圈仍逐向计算真实可达节点、距离和截断可达路段，展示面复用相同已完整缓冲的物理几何并增量扩展；与原版独立对照的几何精度和体积差异另见公开实测。视觉面不用于人口覆盖计算，不代表真实行政范围。
- WebGIS 中当前分析结果可在右侧导出原始分析JSON、WGS84 GeoJSON（手动选择，本地浏览器Blob，无上传）。导出包含当前请求、实际服务结果、图层标识、主要数据归属、模型范围；不为大k统计模式虚构服务面。情景或参数变更造成旧结果失效后，导出按钮同步不可用。离线转换脚本 scripts/convert_export_gpkg.py 将GeoJSON按层投影至 EPSG:32648，并保存原导出SHA256和说明，拒绝默认覆盖。
- 示例按钮只针对原始真实演示OD、车辆最快时间与固定存储的示例闭锁物理段；是模拟而非实际灾损。非匹配的当前场景禁用快捷操作，任意点选/画区/系数场景仍从正常交互进入。

## P10 跨页状态一致性
路线/服务/选址共享场景。任一模拟封路、折减或区域变更均立即作废全部受影响结果，即使当前标签页隐藏；返回同一已提交OD自动重算。变更服务中心时旧请求版本取消，迟到真实响应忽略。导出下载额外校验已提交请求快照与当前完整字段，拒绝不一致；JSON内容契约、算法和真实数据库不变。

## P11 可选真实历史水体参考
network/meta 的 water_reference 表明本地可用性、1984–2024历史时段、原生EPSG4326/分析EPSG32648/显示EPSG3857、图例、来源、PNG SHA与risk_rule_use=false；GET /api/v1/network/water-reference 返回本地PNG，缺失404，不影响其它网络功能。可选原生/UTM/显示文件哈希和空间CRS独立验证，默认关闭；不修改图权、路段状态或现有路线/选址模型。
