# 《基于 GIS 网络分析的灾害应急疏散与救援路径优化系统》详细技术设计文档（TDD）

**版本**：v1.1（实施规范）  
**修订日期**：2026-12-30  
**适用选题**：空间信息感知综合实训 · 方案五（GIS / 灾害应急方向）  
**仓库**：[Chenyu2046/gis-emergency-routing](https://github.com/Chenyu2046/gis-emergency-routing)  
**研究区**：四川省都江堰市城区及龙门山前缘，自定义教学研究范围  
**真实数据基线**：`Dujiangyan_GIS_Datasets_20261230.zip`（已采集、裁剪并通过独立结构验证，包内含原始节点引用、栅格、点位、来源元数据、校验记录和重现脚本）  
**状态说明**：此文件保留 2026-12-30 开发前设计快照，待实施/待测描述是当时计划而非当前状态。当前实现、实测及边界参见 [PStack 验收](PSTACK.md)、[技术报告](report.md) 和 [验证口径](verification.md)。  

> 本文为原 TDD v1.0 的独立修订版，不改变实训选题。保留原有四层架构、核心算法、前端交互、测试及实施排期；纠正实际研究区、路网拓扑、分模式通行、风险解释、覆盖方向与实验口径。本设计以既定课程目标为参考；课程原始材料不在公共仓库发布。

---

## 一、项目定位、工程红线与总体架构

### 1.1 系统目标与业务闭环

系统面向灾后人员疏散和救援力量调度两种**教学模拟**场景，将真实地理路网抽象为带权有向拓扑图，完成：

**真实多源空间数据 → 拓扑清洗与坐标统一 → 分模式四因子赋权 → 自主 Dijkstra/A*、服务区与最大覆盖选址 → WebGIS 交互、模拟阻断及情景对比 → 可复现实验与报告。**

- 车辆救援：从医院/救援起点出发，经可行驶路网到目标地点，计算最短距离或最快时间。
- 人员疏散：从人口需求点出发，经可步行路网到候选避难所；优化可覆盖人口并展示覆盖率。
- 动态重算：可按物理路段封闭双向边，或按指定有向边、选定多边形构建模拟阻断情景。
- 定位：本科实训辅助决策原型，不是实测灾情系统、法定避难场所清单或可用于实际救援指挥的导航产品。

### 1.2 课程与工程硬性红线

1. **四层架构**：数据层、算法层、服务层、表现层职责明确。
2. **核心算法自主实现**：`backend/app/core/` 内不得调用 `networkx.dijkstra_path`、`networkx.astar_path`、`nx.shortest_path`、`pgr_dijkstra` 等现成路径/服务区/选址函数。第三方库只用于数据读写、几何处理、数值运算及独立结果核验。
3. **统一投影**：距离、面积、坡度、缓冲、吸附、A* 启发函数使用 EPSG:32648（米）；所有 API GeoJSON 输入输出为 WGS84 经度、纬度顺序。
4. **真实数据**：缺少真实基础文件必须明确报错；不得生成随机路网、设施、人口或伪造观测值替代研究区数据。仅单元测试允许清晰标记的手算虚拟图。
5. **事实边界**：人口为统计建模估计；地形为 DSM；设施来自 OSM，未获官方安全容量确认；道路阻断及灾损系数为模拟情景，不冒充真实灾害记录、实测车速或官方风险判定。
6. **只读图与可复现**：真实基础数据、图模型加载后不可变；每次请求独立阻断掩膜和模拟权重。记录数据哈希、模型参数、模式、情景 ID、软件版本及实验随机种子。
7. **离线演示与数据合规**：默认本机可运行；使用本地矢量数据及随程序打包的前端资源，不依赖现场地图服务或公网 API。保留数据署名、许可和出处；公开发布真实地图或数据前，按学校要求与适用地图规范核查，不默认提交原始/衍生真实数据到公开仓库。

### 1.3 四层系统架构图

```mermaid
flowchart TB
    subgraph L4["表现层 · Vue 3 + Leaflet + ECharts"]
        UI1["本地地图图层 / 研究区 / 设施 / 风险参考"]
        UI2["模式切换 / 起终点 / 阻断点选 / 避灾区域"]
        UI3["规划路径 / 多级等时圈 / MCLP / 情景对比"]
    end
    subgraph L3["服务层 · FastAPI REST"]
        API1["/route/plan"]
        API2["/service-area/isochrone"]
        API3["/siting/mclp"]
        API4["/scenario/compare"]
        CACHE["只读分模式内存图 / 空间索引 / 请求级情景"]
    end
    subgraph L2["算法层 · Python 自主实现"]
        ALG1["拓扑图 / 车行与步行 / 四因子边权"]
        ALG2["Dijkstra / A*"]
        ALG3["正向/反向阈值搜索 / 截断与等时圈"]
        ALG4["入站覆盖 / 贪婪 MCLP"]
    end
    subgraph L1["数据层 · GeoPackage"]
        RAW["已验收本地数据包 / 数据来源与校验"]
        PIPE["离线预处理 / OSM ID 拓扑 / 投影 / 赋权 / 吸附"]
        DB["emergency_data.gpkg / QA与版本元数据"]
    end
    RAW --> PIPE --> DB --> CACHE --> ALG1
    ALG1 --> ALG2 & ALG3 & ALG4
    ALG2 --> API1 & API4
    ALG3 --> API2 & API4
    ALG4 --> API3 & API4
    API1 & API2 & API3 & API4 <-->|"JSON / GeoJSON EPSG:4326"| UI1 & UI2 & UI3
```

### 1.4 技术栈选型规范

| 架构层级 | 默认技术方案 | 边界与职责 |
|---|---|---|
| 数据预处理 | Python 3.10+、pyosmium/原始 OSM XML、GeoPandas、GDAL/Rasterio、Shapely、pyproj、SciPy | 使用已下载数据包；自动化、可复现；可用 QGIS 辅助质检 |
| 数据存储 | GeoPackage (.gpkg) | 单文件多图层；不要求额外数据库服务 |
| 算法层 | Python 标准库 heapq、math、collections；NumPy、SciPy KDTree、Shapely | 图算法自研；几何、空间索引可用库 |
| 服务层 | FastAPI + Uvicorn + Pydantic | REST、Swagger；启动时一次加载只读数据 |
| 表现层 | Vue 3 + Vite + Leaflet + ECharts | 本地地图、交互、统计图；生产构建后由后端静态托管 |
| 测试与部署 | pytest、可选 NetworkX 结果交叉核验、前端端到端浏览器测试 | 一键导入、构建、运行和实验；固定依赖版本 |

PostGIS、pgRouting、多进程分布式图服务及在线地图提供方均不属于必做范围。先保证功能闭环、数据真实与答辩稳定。

### 1.5 交付状态与术语

| 状态 | 内容 |
|---|---|
| 已验证 | 数据包来源、下载与哈希、原始 OSM 节点引用、弱连通性、图层范围、栅格 CRS/抽检、人口原生格网统计 |
| 待完成 | GPKG、分模式路网、路径/服务区/选址算法、接口、前端、实验和报告 |
| 模拟假设 | 速度表、坡度折减、地形/水系邻近阈值、模拟封路和通行能力、步行接驳 |
| 非范围 | 实时交通、真实灾损预测、精确避难所容量、全功能机动车交通法规导航 |

---

## 二、数据工程、坐标系规范与存储 Schema

### 2.1 研究区、五类数据和元数据基线

**分析范围（WGS84 BBox，顺序 min_lon,min_lat,max_lon,max_lat）：**

```text
103.580, 30.960, 103.700, 31.050
```

约 11.46 × 9.98 km，测地面积约 114.35 km²。研究区不是都江堰行政界线。外部路网及高程缓冲区：

```text
103.565, 30.950, 103.715, 31.060
```

数据采集校验日期为 2026-12-30；真实数据取自如下固定版本。完整地址、SHA256、原始 PBF 的官方 MD5 和下载记录以数据包内 `prepared/source_manifest.json`、`metadata.md`、`stats.json`、`validation.json` 为准。

| 数据类别 | 真实来源 / 固定版本（免登录） | 数据包文件与原始坐标系 | 已验证事实 |
|---|---|---|---|
| 道路网 | [Geofabrik 四川 PBF](https://download.geofabrik.de/asia/china/sichuan/sichuan-261201.osm.pbf)、[官方 MD5](https://download.geofabrik.de/asia/china/sichuan/sichuan-261201.osm.pbf.md5)；PBF header 2026-12-01T20:58:13Z | `roads_complete.osm`、`roads.geojson`，WGS84/EPSG:4326；GeoJSON 保留原始 way 与 node_ids | 2,717 条原始道路 way、23,442 个道路节点、25,209 对相邻节点；全部节点引用完整；16 个弱连通分量，其中最大 23,239 节点（99.13%）。明确 oneway=yes 688、-1 为1、no 为10、缺省2,018 条；另保留1个转向限制关系。 |
| DEM、坡度 | Copernicus GLO-30 Public 2021 release，2026-12-30 实际下载 [N30/E103](https://copernicus-dem-30m.s3.amazonaws.com/Copernicus_DSM_COG_10_N30_00_E103_00_DEM/Copernicus_DSM_COG_10_N30_00_E103_00_DEM.tif)、[N31/E103](https://copernicus-dem-30m.s3.amazonaws.com/Copernicus_DSM_COG_10_N31_00_E103_00_DEM/Copernicus_DSM_COG_10_N31_00_E103_00_DEM.tif) | `dem_30m_wgs84.tif`（EPSG:4326，原生1弧秒）、`dem_30m_utm48n.tif`、`slope_deg_utm48n.tif`（EPSG:32648，30m） | 原生裁剪 540×396，213,840 像元全部有效；约659.75–1621.94m；UTM 格网483×413，高程/坡度有效像元194,052；坡度0–66.17°；AOI九点抽检均有效。 |
| 人口聚居点 | [WorldPop China 2025 constrained R2025A v1](https://worldpop-public-data.soton.ac.uk/GIS/Population/Global_2015_2030/R2025A/2025/CHN/v1/100m/constrained/chn_pop_2025_CN_100m_R2025A_v1.tif)，TIFF 元数据 2025-07-18，CC-BY-4.0 | `population_2025_100m.tif`、`population_cells.csv`，EPSG:4326，3弧秒（约100m） | 144×108=15,552 格；11,096 个有效格（10,991 正值），4,456 个 NoData；有效格心在 AOI 内的估计人口和464,947.5310048092。 |
| 医院与候选避难点 | 与道路同一个 2026-12-01 OSM 快照 | `hospitals.geojson/.csv`、`shelter_candidates.geojson/.csv`，EPSG:4326 | 3 个医院实体（中医院、首嘉医院及1个无名称实体）；44 个候选/参考实体，`selection_eligible_default=true` 的37个仅为初筛候选，7个普通 `amenity=shelter` 默认排除。不是官方核准的避难所。 |
| 风险环境参考 | 同一 OSM 快照 | `hazard_environment.geojson`（点/线/面混合），EPSG:4326 | 共164个实体：9个加油站、111个水系参考实体、35个水体参考实体、8个工业区及1个工业相关实体。非已核验隐患点或实际淹没范围。 |

`aoi.geojson` 提供分析范围和缓冲范围。所有原始矢量及人口、高程原生数据均为 WGS84；不含 GCJ-02/BD-09。

**数据口径限制**：上述道路数量和连通性来自原始提取 way 拓扑，并非分车行/步行后的 GPKG 节点/有向边数；分模式路网经过边界裁剪、禁行过滤后必须重新实测。人口估计总量不是都江堰官方常住人口或实际疏散人数。点位的面代表点不是已核实的合法入口。

### 2.2 坐标系规范

- 统一分析投影：**EPSG:32648（WGS84 / UTM 48N）**，单位米，适用 102°E–108°E、北半球，中央经线 105°E。研究区位于该分带内且范围小，适合统一计算道路折线长度、距离阈值、面积及 A* 欧氏下界。
- 不写未经验证的固定投影误差上限。报告可实际抽样对比 EPSG:32648 路段长度与 WGS84 测地线长度，记录相对误差。
- 原生高程水平为 EPSG:4326、垂向参考 EGM2008（米）。Copernicus DEM 为 DSM，可能包含树冠和建筑。
- 读取 GeoJSON 时保持坐标顺序 `[lon,lat]`，转换使用 `Transformer(..., always_xy=True)`；GeoPackage 几何统一 EPSG:32648；API 与 Leaflet 边界转换回 EPSG:4326。
- 如后续另行使用带偏移地图服务，不可直接叠加至本数据；本期不引入高德/百度 POI 或底图。

### 2.3 地学预处理管线设计

```text
pipeline/
  01_fetch_data.py
  02_reproject_and_slope.py
  03_build_topology.py
  04_export_db.py
  config.yaml
data/
  raw/                  # 解压授权数据包的 prepared/ 或按配置指定实际路径
  processed/
    emergency_data.gpkg
    graph_qa.json
    build_manifest.json
  metadata.md
  fixtures/
    toy_graph.json       # 明确标记“虚拟手算测试”，不进入真实数据层
```

#### Step 1：01_fetch_data.py（本地数据验收优先）

默认从已交付数据包导入，不再在线下载大文件。读取并核验包内文件及 SHA256SUMS，检查五类数据非空、来源版本、坐标系、区域覆盖、规范字段、人口估计总量和 `node_ids`/坐标一一对应。缺失、校验错误、CRS 错误应阻断构建并说明具体文件。

仅在显式 `--refetch` 或人工请求下，按数据包内 `collect.py` 固定链接重新获取源数据。不得将实时在线下载放进后端启动或答辩必经步骤。数据目录是否可提交须由组员确认许可和地图合规，不将大比例尺真实派生地图或全省/全国源文件直接推送公开仓库。

#### Step 2：02_reproject_and_slope.py（投影、坡度与情景参考）

1. 矢量通过 pyproj/GeoPandas 转换至 EPSG:32648；人口保持原生人口计数、先生成格心再重投影，避免普通双线性重采样改变人口总量。
2. 已交付 DEM 和坡度可直接使用。坡度栅格为实际 GDAL 处理结果，可用 `gdaldem slope` 自主复现；在投影后的 DEM 中按 Horn 3×3 高程梯度求得地表坡度角：

$$
\theta=\arctan\left(\sqrt{(\partial z/\partial x)^2+(\partial z/\partial y)^2}\right)\cdot180/\pi .
$$

3. 道路折线每30m插值采样，含两端；记录 `terrain_slope_mean_deg`、`terrain_slope_max_deg`、有效采样数/总数、缺失标记。DSM 周边地表坡度仅为通行难度参考，不声称是车辆实际纵坡；坡度缺失不得伪造，默认保留缺失标识并在配置中明确“中性坡度折减=1”作为教学回退，报告缺失数量及替代策略。严格敏感性实验可配置排除缺失边。
4. 风险候选图层只定义**模拟筛选等级**：高等级（2）若地表平均坡度≥15°、距选定危险因素参考150m以内、距主水系50m以内任一满足；中等级（1）若坡度8–15°、参考150–300m或主水系50–120m任一满足；其他为0。高优先于中。全部距离为 EPSG:32648 距离。对于无有效风险依据或坡度缺失的边，用单独缺失标志，不暗示现实安全。
5. 默认危险因素参考可选工业区/加油站，明确分类；河道缓冲不等于实际洪水淹没，陡坡不等于实测滑坡。阈值是可解释的课堂参数，不是法定或工程安全阈值。风险层仅提供模拟选边依据，**不自动代表损毁**。
6. 基线 `damage_factor=1`；灾损情景才由用户选定边给出0.75/0.45等折减或完全阻断，避免把同一风险代理在坡度与灾损中无意重复惩罚。参数写入配置及实验记录。

#### Step 3：03_build_topology.py（保真 OSM 拓扑与分模式有向图）

1. **路网交叉口与节点**：用 `roads_complete.osm` 或 GeoJSON 的 `node_ids`，按原始相邻节点编号切分 way，共同 OSM node ID 才连通；几何坐标交叉而无共享 ID 不连通。保留 `bridge`、`tunnel`、`layer` 等标签，禁止对全部 OSM 道路直接做全局 unary_union 平面化或简单坐标容差合并，否则会把立交、地下通道误接。
2. **边界与长度**：道路原始完整 way 可能伸出缓冲边界，按来源节点对切成物理段，然后对跨界几何确定性截断，仅在真实截断位置创建可追溯的边界节点（不能与不同 OSM 道路自动合并）。原始节点主键保留；内部 `node_id`、`segment_id` 和有向 `edge_id` 按稳定排序生成，其中 segment_id 跨模式共享，edge_id 在完整数据库内全局唯一（排序键包括模式、物理段及方向）；记录 `osm_way_id`、原始节点对、分段序号。移除无几何/非正长度边时记录原因。多条平行边必须保留，避免字典按 (u,v) 将其覆盖。
3. **车行（drive）**：采用机动车可行驶 highway 类别；排除施工、拟建、人行台阶、步道、不可通行、私有禁行或未获准通行的路段；解析 `access`、`motor_vehicle`、`motorcar`、明确 `oneway=yes/1/true`、`-1`、`no` 及 `junction=roundabout`、motorway 等默认规则，以显式标签优先。不能将缺失的 oneway 一律认定双向；不假设救援车辆可无条件闯禁行。需要目的地限定或条件限制的复杂标签无法可靠解析时，保守排除并列入 QA。
4. **步行（walk）**：包含准许步行的住宅道路、步行道、footway、pedestrian、path、steps 等；排除明确 `foot=no/private` 及不允许步行的机动车专用道路；普通机动车单向标记不机械应用于行人，采用可解析的步行特定通行限制。各模式过滤规则固定在配置中，统计每个原因的边数。
5. **有向边展开**：双向物理段产生互逆边且共享 `segment_id`；`oneway=-1` 反向边的 u/v 和几何坐标序列同时翻转。原始 oneway 保存 TEXT/NULL（而非 BOOL，避免丢失 -1 与缺省语义）；mode 可用独立边层或同一边层加 `network_mode` 字段。后台两张静态图各保留正向和反向邻接表。当前数据中保留的1个 OSM 转向限制关系须在质检中记录；P0 为节点图，若没有实现边状态转向约束，应明确提示“未覆盖转向/条件规则，不可作为完整合法导航”。P1 可实现 via-node 转向约束，要求搜索状态（node,incoming_edge）、反向查询和所有测试同时升级，不仅过滤正向路线。
6. **悬挂边与连通性**：识别几何异常、重复、缺失引用、自环与度为1的断头边，输出诊断。度为1本身不是错误，不按30m阈值盲删真实尽端路或接入点。按模式计算 WCC/SCC 和孤立节点；原则上保留小连通分量和合法的单向入/出站分量，只有确证无效几何、禁行或明确记录的异常数据可排除，不能为了可达率删除居民点或真实单向可达区域。
7. **QA 输出**：`graph_qa.json` 应至少包含输入和输出的节点/物理段/有向边数、分类和方向统计、禁行/几何排除原因、弱/强连通分量占比、坡度缺失及边界截断数、转向约束支持情况；不将原始99.13%连通率当成新建图结果。

#### Step 4：04_export_db.py（点位吸附与标准库导出）

- 对每个可步行、驾车模式分别建立 `scipy.spatial.cKDTree`（用于最近合法路网节点）；人口格点采用 walk，医院可同时记录 walk/drive 接入，候选避难所采用 walk，禁止全图最近节点误吸到禁行道路。
- 默认最大吸附距离 **300m**，有效距离和超过阈值/无合法节点的原因均写入；可配置，但报告必须固定参数。不删除吸附失败的人口格点。若最近节点明显跨越水系、隔离设施，人工核验候选；代表点和直线接入非真实入口。
- 步行疏散模型使用直线接驳距离除以教学接驳速度（默认4.5km/h）形成估计接驳时间。覆盖判据同时计入人口端、设施端接驳。机动车路径时间只报告沿网络估计时间，接驳距离单列（不能把直线接驳冒充车道）。
- 保留全部11,096个有效需求格，含105个零值格；10,991个正值作为覆盖计算优化集合。固定分母为全部有效格估计人口和，4,456个 NoData 排除并报告。吸附失败、处于不同连通域的有效人口仍计入分母，覆盖为否。
- 医院3个实体、候选/参考44个实体原始保留；37个设为可初筛候选，仍须经过真实名称/重复实体/吸附及现场条件审核，最终有效候选数可能更少。7个普通遮蔽设施默认不参与；`capacity=NULL`，无资料不得填写推定容量。
- 生成5类标准化图层、图构建 QA 和数据版本清单，附源 SHA256 与构建配置。默认采用 GeoPackage，不需要网络数据库。写临时库、校验成功后原子替换，避免错误数据半写入。

### 2.4 标准化数据表结构（GeoPackage）

几何默认 EPSG:32648。所有 ID 稳定生成，保留原始来源标识；空名称、未核实属性允许 NULL。

| 图层 / 表 | 几何类型 | 核心字段 |
|---|---|---|
| nodes | Point | node_id (PK)、osm_node_id (可空，裁边节点为NULL)、x,y、lon,lat、is_boundary、source_ref |
| edges | LineString | edge_id (PK)、segment_id、osm_way_id、source_u/source_v、u、v、network_mode (drive/walk)、name、road_class、oneway_raw (TEXT/NULL)、direction、access tags、bridge/tunnel/layer、length_m、base_speed_kmh、terrain_slope_mean_deg、terrain_slope_max_deg、slope_missing、risk_proxy_level、eff_speed_base_kmh、weight_dist_m、weight_time_base_s、default_blocked |
| demand_points | Point | demand_id (源格心ID，PK)、population (DOUBLE，≥0)、nearest_walk_node_id (nullable)、walk_snap_dist_m、walk_access_time_s、snap_status、source |
| facilities | Point | fac_id (PK)、osm_type、osm_id、name (nullable)、fac_type (hospital/shelter_candidate/shelter_reference)、category、selection_eligible_default、verified_official (false/unknown)、capacity (nullable)、walk_node_id/drive_node_id (nullable)、两种模式 snap_dist_m、walk_access_time_s、snap_status |
| hazard_environment | 混合几何；或拆为 points/lines/polygons | source_osm_type、source_osm_id、hazard_id、name、category、source_tag、proxy_buffer_m、source_geometry；河道 LineString 必须保留，不限定为点面 |
| graph_meta / build_manifest | 无几何 | dataset_version、CRS、BBox、数据来源与 SHA256、risk/speed/snap 配置、mode counts、人口分母、QA 路径 |

`damage_factor`、`weight_time_s` 的情景值由请求级模型生成，不回写基础边表；可选独立情景配置表仅保存有明确标识的教学情景，不修改原始观测数据。`segment_id` 是前端点击物理道路的稳定键，`edge_id` 用于单向阻断和算法回溯。

---

## 三、核心算法数学建模与自主编码规范

> 所有核心计算放在 `backend/app/core/`。不使用第三方内置最短路、服务区或最大覆盖求解替代自主实现；允许在测试中使用独立参考算法校验结果。

### 3.1 图数据结构与四因子综合边权（core/graph.py）

#### 1. 道路等级与基准速度

下表是本次**教学参数**，不是交通部门发布的实测速度。距地表坡度、道路等级、路面条件及通行约束都有误差；不使用此系统作实际导航。

| road_class | 车行基准速度（km/h） | 步行基准（符合通行规则时，km/h） |
|---|---:|---:|
| motorway / motorway_link | 80 / 50 | 不允许 |
| trunk / trunk_link | 60 / 40 | 不默认通行；按明确步行权限 |
| primary / primary_link | 50 / 35 | 4.5（合法可步行时） |
| secondary / secondary_link | 40 / 30 | 4.5 |
| tertiary / tertiary_link | 30 / 25 | 4.5 |
| residential / unclassified / living_street | 20 | 4.5 |
| service | 15 | 4.5（非禁行） |
| footway / pedestrian / permitted cycleway | 车行排除 | 4.5 |
| path / track | 按模式和准入保守判断 | 3.5 |
| steps | 车行排除 | 2.5 |
| construction / proposed / 禁行 | 排除 | 排除 |

具体道路合法通行优先于表格。可解析的明确限速支持按基准和限速较小值处理；无法解析的特殊限速记录并使用已说明的基准参数。速度、坡度规则、模式对照、接驳速度集中存放于 `config/model.yaml` 并随实验保存。

#### 2. 四因子边权模型

原 PDF 要求综合道路等级、长度、坡度和灾损通行系数，并切换距离与时间阻抗。本实现将距离定义为折线实际投影长度，时间定义为透明的四因子估计值。

地表坡度参考折减（可复现的课堂参数）：

$$
 f_{\mathrm{slope}}(\theta_e)=
 \begin{cases}
     1& 0\le\theta_e\le5^\circ\\
     \max(0.45,1-0.035(\theta_e-5))&\theta_e>5^\circ
 \end{cases}
$$

其中 $\theta_e$ 取路段采样地表平均坡度。缺失时不伪造坡度值，按已声明的中性回退系数1处理，并记录。两种出行方式可共享折减形式，但初始速度不同；这不是机动车纵坡或人体能耗模型。可在参数敏感性实验中替换该函数。

情景灾损系数 $f_{\mathrm{damage}}(e)\in(0,1]$，基线为1；可配置0.75、0.45等表示通行能力下降。封路单独以 `blocked_edges` 排除，不以除零、超大伪权重或低速替代禁行。

$$
 v_{\rm eff}(e)=v_{\rm base}(\mathrm{class},\mathrm{mode})\,f_{\rm slope}(\theta_e)\,f_{\rm damage}(e),
 \qquad
 w_{\rm time}(e)=\frac{L_e}{v_{\rm eff}(e)/3.6},
 \qquad
 w_{\rm dist}(e)=L_e .
$$

单位：$v_{\rm eff}$ 为 km/h，$L_e$ 为 m，$w_{\rm time}$ 为 s。道路等级影响时间权重，纯几何距离模式只使用长度但仍服从模式/禁行/封路约束。所有可通行边的权重必须有限且严格正，不能出现 NaN、负权、零长度。

A* 的时间启发上界 $V_{\max}$ 为该模式基础图所有可通行边的最大基线有效速度（m/s）。因动态折减只允许≤1，且封路删除边，基线上界在所有这些情景中仍然有效。

#### 3. 内存图及场景结构

```python
@dataclass(frozen=True)
class Edge:
    edge_id: int
    segment_id: int
    u: int
    v: int
    length_m: float
    weight_time_base_s: float
    eff_speed_base_kmh: float
    road_class: str
    terrain_slope_mean_deg: float | None
    slope_missing: bool
    risk_proxy_level: int
    default_blocked: bool
    coords_proj: tuple[tuple[float, float], ...]

@dataclass(frozen=True)
class Scenario:
    blocked_edge_ids: frozenset[int]
    damage_factors: Mapping[int, float]  # 只读映射，0 < factor <= 1

class RoadGraph:
    mode: Literal["drive", "walk"]
    nodes: Mapping[int, tuple[float, float]]
    adj: Mapping[int, tuple[Edge, ...]]      # 正向 u -> v
    rev_adj: Mapping[int, tuple[Edge, ...]]  # 反向 v -> u, 保留原 edge_id
    edges_by_id: Mapping[int, Edge]
    segment_to_edges: Mapping[int, tuple[int, ...]]
    v_max_ms: float

    def get_weight(self, edge, impedance, scenario) -> float: ...
    def iter_edges(self, u, scenario, reverse=False): ...
```

- `RoadGraph` 对象和容器只读。反向图遍历仍使用原边权、原边的禁行标记和情景因素；返回几何时沿反向序列处理。
- `blocked_segment_ids` 解析成当前模式所有对应有向边；`blocked_edge_ids` 精确阻断单方向；多边形与线段的相交检查在米制投影下执行，纳入场景掩膜。每次请求重新解析并校验 ID。重复 ID 去重。
- `damage_factors` 只允许减慢，不更新全局图。基线时间权重除以该边情景系数得到时间阻抗。封路与折减同时作用于同边时封路优先。
- 平行边的回溯只能通过具体 `edge_id`，不能用唯一 (u,v) 假设。

### 3.2 优先队列 Dijkstra（core/dijkstra.py）

数学递推：

$$
d(v)=\min_{u\in N^-(v)}(d(u)+w(u,v)).
$$

自主实现步骤：

1. `heapq` 最小堆记录 `(g_cost,node_id)`，起点距离0，其余为无穷大；`dist`、`prev_edge`、已确定集合。
2. 出堆时跳过过期条目、已确定节点；首次确定时 `expanded_nodes += 1`（含终点首次有效出堆），随后若是目标即停止，否则遍历 `iter_edges`。同一统计口径用于 A*。
3. 对未确定邻接节点执行松弛，严格改进才更新并压入堆；并列路径保留一致的稳定顺序；按 `prev_edge` 回溯边序列，拼接方向正确的折线。
4. 无目标可达时清空路径字段，返回 `reachable=false`，代价/距离/时间为 null，不返回无穷大、伪路径或零耗时。起终点相同且有效时返回0网络代价和空边序列（几何用 Point 或空 Feature，不伪造线段）。
5. 基于原代价计算最短距离、网络时间、步行接驳估计和总时间；即使选择距离模式，也返回沿所选路径的时间估计。

`RouteResult`：reachable、network_mode、impedance、total_cost、network_distance_m、network_time_s、origin_snap_dist_m、destination_snap_dist_m、access_time_s（步行）、estimated_total_time_s、node_path、edge_ids、coords_proj、expanded_nodes、elapsed_ms。明确网络最优与接驳估计的范围。

### 3.3 可采纳启发式 A*（core/astar.py）

令 $f(n)=g(n)+h(n)$，节点投影欧氏距离：

$$
D(n,t)=\sqrt{(x_n-x_t)^2+(y_n-y_t)^2}.
$$

- 距离阻抗：$h_{\rm dist}(n)=D(n,t)$。每条道路折线实际长度≥端点欧氏距离，三角不等式保证一致性和可采纳性。
- 时间阻抗：$h_{\rm time}(n)=D(n,t)/V_{\max}$，单位为秒。每条边时间≥端点欧氏距离除以同模式安全速度上界，所以该启发也满足一致性；减慢和封闭路段不违反上界。

实施：

- `heapq` 存储 `(f_score,g_score,node_id)`，用 `g_score` 与固定 ID 做稳定并列处理，并与 Dijkstra 共用边权、场景、回溯和统计方法。
- 起终点先按模式吸附合法节点；对于固定起终点，接驳成本在两算法间相同，不影响网络内最优路线比较。
- 必测：同模式、同权重、同情景与 OD 的 Dijkstra/A* 可达性一致；可达时最优代价满足 `math.isclose(rel_tol=1e-9, abs_tol=1e-6)`，且回溯边序列连续、允许通行并与成本相符。最优值相同即可，等价最优路径不用强制同一边序列。
- **效率是实验观察，不是无条件保证。** 一致启发通常减少搜索量，但并列优先级、坐标重合、路网结构及统计口径会影响扩展数；禁止将 `expanded_astar <= expanded_dijkstra` 作为无条件所有输入硬断言。固定堆排序、明确解释等代价层的差异；出现明显退化需诊断。不得将 A* 固定加速比例写为已实测事实。

### 3.4 服务区分析与等时圈（core/isochrone.py）

#### 1. 截止阈值搜索与方向

- **outbound**：从救援设施的合法节点沿正向图搜索，默认 drive，回答从医院到哪里可达。
- **inbound**：从候选避难所的合法节点沿反向图搜索，默认 walk，回答哪些居民可以向该设施疏散。
- 方向与模式在请求中显式记录，不得以设施→居民的出站可达替代居民→设施的入站可达。
- 采用自主实现的时间阈值 Dijkstra，优先队列最小值>最大阈值时停止。一次搜索最大时间，派生5/10/15分钟多个阈值。步行中心接驳时间计入，搜索网络预算为总阈值扣除中心接驳；如果扣除后<0，覆盖为空。

#### 2. 跨阈值边线性截断

对当前遍历方向下可达节点 $u$，已用时 $t_u\le T$，沿许可出边 $e=(u\to v)$：

- 若 $t_u+w(e)\le T$，该边沿本方向完整可达。
- 若 $t_u<T<t_u+w(e)$，取 $\alpha=(T-t_u)/w(e)\in(0,1)$，用 Shapely `substring(line,0,alpha,normalized=True)` 构造完整的可达子线。不只保留终端点，也不因为目标节点经其他路径可达就误把整条当前边标为可达。
- 若 $T=t_u$，仅节点可达，不生成零长度线段。
- 反向搜索必须沿原始几何的反向截取；检查原边 ID 阻断与方向，不能将反向几何从错误端截断。相同位置的不同方向/边可能产生重叠子线，合并仅用于展示。

#### 3. 等时圈可视化与覆盖数值

- 默认路网可达子线缓冲溶解（教学参数80m，可配置）+ `unary_union` 生成 Polygon/MultiPolygon；可选 concave hull（标识为近似可视化）。阈值越大，可达子线集合单调扩张；使用累积并集保证等时圈嵌套，按需差分成环带渲染。
- 等时圈面积在 EPSG:32648 计算并换算 km²；返回 GeoJSON 转回4326。缓冲面会跨越实际不可通行空隙或水域，**不能把多边形包含人口等同于网络覆盖人口**。
- 计数优先按网络最短时间判断合法吸附的需求节点；步行还要加入需求端直线接驳估计时间；重复吸附同一节点的人口格 ID 分别唯一累加一次。outbound drive 的人口覆盖（若展示）应使用有明确驾车接入的需求点映射，P0 未配置人口 drive 接入时返回 `covered_population=null`，而不是混用 walk 节点的 ID。入站 walk 使用总人口分母及正确方向。
- 等时圈返回对应阈值、几何、完整/部分可达边数、覆盖人口（支持时）与面积；无可达时使用空 FeatureCollection 或 MultiPolygon，禁止造圆形替代网络结果。

### 3.5 最大覆盖选址模型 MCLP（core/mclp.py）

需求点集合 $J$ 取全部有效人口格点（包括零值、吸附失败），人口权重 $p_j\ge0$。候选集合 $I$ 为37个初筛候选经过 OSM 实体核实、重复记录处理及步行合法吸附后保留的可参与设施，**实际数量待预处理确认**。默认不包括医院、7个一般 shelter 参考点、无合法接入的候选或不得进入的场所。它们可在地图展示但不可默认选址。

令 $a_{ij}=1$ 当且仅当需求点 $j$ 可以在阈值 $T_{\rm cov}$ 内**入站到达**设施 $i$；否则0。对步行模式：

$$
 t_{ji}=a^{\rm access}_j+d^{\rm walk}_{j\to i}+a^{\rm access}_i,\qquad
 a_{ij}=\mathbf 1\{t_{ji}\le T_{\rm cov}\}.
$$

$a^{\rm access}$ 是直线接驳的教学估计，不是经过审核的实际出入口路径。无合法吸附/不可达时令 $t_{ji}=\infty$。

模型（引入覆盖变量防止重复计人口）：

$$
\max\sum_{j\in J}p_jz_j,\quad
z_j\le\sum_{i\in I}a_{ij}y_i,\quad
\sum_{i\in I}y_i=k,\quad y_i,z_j\in\{0,1\}.
$$

由于本期没有官方避难容量数据，不做容量约束的人流分配；覆盖是一项可达性估计而非设施能够容纳的真实人数，不得称为“最大实际疏散人数”。

自主贪婪算法：

1. 对每个候选点执行反向阈值 Dijkstra（扣除其接驳估计时间），生成需求 ID 集合 $C_i=\{j:t_{ji}\le T_{\rm cov}\}$；可按节点预聚合权重优化，但保留格 ID 并回映，避免漏计或重复计数。
2. 初始化 `selected=[]`、`covered_demands=set()`，固定 $P_{\rm total}=\sum_{j\in J}p_j$。不能按当前图连通比例或情景改变分母；原始 NoData 与失配有效格分开报告。
3. 对剩余设施计算新增覆盖 $\Delta P_i=\sum_{j\in C_i\setminus C_{\rm covered}}p_j$。选最大边际覆盖；并列则按固定 fac_id 稳定排序（可采用明确且稳定的次要准则，必须一致）。更新集合；记录第r轮新增/累计覆盖及覆盖率。
4. `0<k<=实际有效候选数`；即使全覆盖或新增值为0，仍按确定性规则选至k个，注明零边际增益。P_total=0 的特殊输入应返回空覆盖/不适用比例，不能除零或报告假100%。
5. 将已覆盖需求指派给能入站到达的选中设施中估计时间最短者，并列按固定 ID；未覆盖需求原因明确。输出固定分母、未吸附人口、覆盖人数、覆盖率、每轮边际增益、选址列表、需求点状态及入站时间。

贪婪法是最大覆盖近似求解，不保证真实路网上的全局最优。小规模测试以穷举所有k组合交叉核验近似结果；大规模以边际增益、覆盖去重、数量约束和实验对比验收。

---

## 四、后端服务架构与 RESTful API 接口契约

### 4.1 后端目录与启动机制

```text
backend/
  app/
    main.py
    config.py
    schemas.py
    data/
      gpkg_loader.py
      spatial_index.py
    core/
      graph.py
      dijkstra.py
      astar.py
      isochrone.py
      mclp.py
      scenario.py
    api/
      network.py
      route.py
      service_area.py
      siting.py
      scenario.py
  tests/
    test_toy_graph.py
    test_consistency.py
    test_topology.py
    test_scenario_isolation.py
    test_api.py
docs/
  api_contract.md
  algorithm_notes.md
  stage_reports/
  final_report/
  presentation/
```

FastAPI lifespan 启动时校验 GPKG 版本并一次加载两张只读 RoadGraph、分模式 KDTree、设施和需求点映射及空间查询索引。禁止启动时重复采集全省/全国数据。缺失或损坏文件时明确报错并返回未就绪。服务端提供 `/healthz`（进程/可用数据状态）、`/docs` 和 API 版本。

前端构建产物与本地矢量图层由服务端静态托管，同源运行，开发态允许配置有限 CORS 来源。所有路径计算在后端进行；CPU 密集分析不得阻塞所有并发请求，可用同步端点/有限线程池或并发限制，避免无界并行；先实际压测再确定参数。无须新增微服务。

**当前无性能实测。** 原 v1.0 的“小于50MB、小于20ms”改为可测量的探索目标，不承诺达标。建议体验目标（待测）为普通笔记本上路径规划交互 P95≤500ms、等时圈≤2s、k≤6 的选址≤5s；数据规模、实际计算时长、P50/P95、RSS、硬件和回归结果必须由最终实验给出。若未达标，保留真实数据并分析瓶颈，不编造指标。

### 4.2 统一响应与输入校验

统一前缀 `/api/v1`，响应：

```json
{"code":0,"message":"ok","data":{}}
```

HTTP 与业务码并存。不可达是合法业务结果（HTTP 200，`code=2001`），非法请求用4xx，数据未就绪用503。JSON 不返回 Infinity 或 NaN，缺失数值为 null。经纬度必须有限、在分析范围（起终点、设施选择）中；避灾多边形须 EPSG:4326、合法闭合、范围/规模有限，且不得改变坐标系。路网缓冲仅用于允许绕行，不能把范围外点击静默吸附到研究区。

所有 ID 来自 `network/meta` 或道路图层，场景多边形/ID 集合必须按模式映射：不存在于任何模式的 ID 报错；仅在另一模式存在的物理段可列为“该模式不适用”。`damage_factors` 值范围 (0,1]。基线没有人为折减或封路。

### 4.3 核心接口契约

以下请求中的坐标仅为接口格式举例（不是实测路径、入口或候选设施）。

下列 JSON 请求仅演示合法数据结构，经纬度为研究区内示例点击位置，**并未运行代码或确认 OD 可达**；ID 均由构建后的实际图动态返回，不硬编码文档示例。

#### 1. GET /api/v1/network/meta

用途：初始化研究范围、数据基线、分模式统计、设施、候选资格和实验参数。

返回 `data` 字段：

- `dataset_version`、`study_area`、`bbox_wgs84`、`routing_buffer_wgs84`、`crs_proj=EPSG:32648`；
- `graph_stats_by_mode`（真实构建后 nodes/edges/segments/WCC/SCC；原始提取统计单独字段，二者不混用）；
- `population`（total_valid_cells、positive_cells、nodata_cells、total_estimated_population、unsnappable_walk_population）；
- `facilities_geojson`（fac_id/category/eligible/status等）、`hazards_geojson` 或图层 URL；
- `available_modes`、`available_impedances`、`thresholds_sec`、snap/速度/风险参数及 `data_limits`。
- 图层清单、署名及元数据链接；不得为了初始化一次响应塞入全部边的冗余几何。

#### 2. GET /api/v1/network/roads?network_mode=drive

持续提供两种模式的物理路段 Leaflet 交互图层，GeoJSON Feature 属性包含稳定 `segment_id`、该模式有向 `edge_ids`、道路等级、通行状态、risk_proxy_level、长度，必要时按 bbox 分片和缓存版本。物理段展示去重复，但不能丢失有向边关联。可以提供独立风险层筛选。

#### 3. POST /api/v1/route/plan

请求（结构示例）：

```json
{
  "origin":{"lon":103.6300,"lat":30.9900},
  "destination":{"lon":103.6700,"lat":31.0150},
  "network_mode":"drive",
  "algorithm":"both",
  "impedance":"time",
  "blocked_segment_ids":[],
  "blocked_edge_ids":[],
  "damage_factors":{},
  "avoid_polygons":[]
}
```

`avoid_polygons` 为 GeoJSON Polygon/MultiPolygon 列表；`damage_factors` 为 edge_id→0–1 非零通行系数映射（精确到有向边）。封路通过场景操作显式触发。响应包含：

- `reachable`、`network_mode`、`impedance`、`scenario_version`；
- `snapped_origin` 和 `snapped_destination`：用户点击坐标、实际吸附 node_id 和坐标、snap_dist_m、valid/status；步行接驳时间为估计值；
- `route_geojson`、`summary`（network_distance_m、network_time_s、步行 access_time_s 与 estimated_total_time_s、优化代价、edge_count、edge_ids）；
- `metrics`：算法各自最优代价、expanded_nodes、elapsed_ms、cost_consistent、扩展数差异（分母正数时）；
- `affected_blocked_edges`、`not_applicable_segments`、`warnings`；
- `algorithm=both` 时保留两算法的路径/代价值供验证，默认展示稳定确定的主路径，不要求等成本路径几何完全相同。若算法最优代价不一致则判为系统错误并记录，不掩盖。

#### 4. POST /api/v1/service-area/isochrone

```json
{
  "center":{"lon":103.6300,"lat":30.9900},
  "facility_id":null,
  "network_mode":"walk",
  "thresholds_sec":[300,600,900],
  "direction":"inbound",
  "blocked_segment_ids":[],
  "blocked_edge_ids":[],
  "damage_factors":{},
  "avoid_polygons":[]
}
```

`center` 或 `facility_id` 至少一个且不能含糊；默认互斥选择，facility_id 需能够在指定模式接入。返回 `isochrones_geojson`（Polygon/MultiPolygon 各阈值；面积、可达线段数、支持时的网络覆盖人口）、`reachable_edges_geojson`（完整和截断线段、方向、原边 ID）、`snapped_center`、`warnings`；面积是近似可视化范围，人口必须独立从网络判断。

#### 5. POST /api/v1/siting/mclp

```json
{
  "k":3,
  "service_threshold_sec":600,
  "network_mode":"walk",
  "candidate_type":"shelter_candidate",
  "blocked_segment_ids":[],
  "blocked_edge_ids":[],
  "damage_factors":{},
  "avoid_polygons":[]
}
```

P0 默认只支持 walk 入站与真实候选集合，不混用医院选址。可选 `candidate_ids` 缩小经核验合规的教学候选全集；不允许把未确认入口/默认排除设施悄然加入。响应：

- `total_population`（固定有效格估计分母）、`covered_population`、`coverage_rate_pct`、`uncovered_population`、`unsnappable_population`；
- `available_candidate_count` 与 `selected_facilities`（fac_id、实际候选等级、轮次、边际人口、累计人口、累计率）；
- `demands_geojson` 或可分页的需求覆盖图层，含唯一 demand_id、population、covered、assigned_fac_id、estimated_arrival_time_s、uncovered_reason；
- `service_areas_geojson`（各选中设施的入站等时圈，仅视觉用途）、`warnings`（无真实容量、估计接驳、参数等）。

#### 6. POST /api/v1/scenario/compare

请求包含独立 `route_request` 与 `siting_request`（同上 OD/模式和 k/T 参数），以及两者共享的物理段编号或避灾多边形。阻断映射至各自模式的许可有向边；若请求包含 mode-specific edge_id，必须明确作用模式，不能把 drive edge ID 当作 walk edge ID。基线清空情景掩膜与折减。

计算并返回：

1. 同 OD、同模式、同阻抗、同吸附点的基线路径/情景路径、两者几何及代价、网络时间/距离增量。若不可达，标明可达性变化，增量为 null，不用0或无穷大充当数字。
2. 基线贪婪选址方案及覆盖；将**原选址集合保持不变**施加阻断，计算原址方案灾后覆盖；允许重新选择相同k个的候选设施以计算重选址方案。
3. `coverage_drop_pp`（百分点：基线覆盖率−沿用原址灾后覆盖率），可选 `coverage_drop_relative_pct`（相对变化，基线>0才计算）；`reselection_gain_pp`（重选覆盖率−沿用原址覆盖率），不保证该值一定为正；若贪婪近似重选结果更低应保留实测并解释，也可将可行原址作为备选策略进行择优。
4. `baseline_route_geojson`、`detour_route_geojson`、两种方案设施、覆盖点层、参数以及 `warnings`。不使用不同模式、变化分母或不同候选集制造虚假对比。

#### 7. 边界和错误码

| 业务码 | HTTP | 含义与处理 |
|---|---:|---|
| 0 | 200 | 成功 |
| 2001 | 200 | 当前模式/方向/阻断下无路线，reachable=false，空路径且代价 null |
| 4001 | 400 | 点不在 AOI、无合法吸附节点或吸附距离>300m（以记录的统一配置为准） |
| 4002 | 400 | k≤0、k>实际有效候选数、阈值非法或无候选 |
| 4003 | 400 | 模式、阻断 ID、系数或多边形不合法 |
| 4220 | 422 | 请求结构校验失败 |
| 5030 | 503 | 数据未就绪、版本不一致或预处理缺失 |
| 5001 | 500 | 算法一致性、图结构或内部计算错误，保留真实日志 |

---

## 五、WebGIS 前端交互与可视化

### 5.1 页面布局与运行

- 顶部状态栏：研究区、数据快照/模拟标签、当前出行情景、阻断数、撤销/清空、统计图切换。
- 左侧功能抽屉三个 Tab：
  1. 路径规划：车行/步行模式、起终点点选、最短距离/最快时间、Dijkstra/A*/双算法；道路点选封闭和避灾多边形。
  2. 服务区：地图点选/设施选择、救援出站/疏散入站、时间阈值5/10/15分钟、模式与参数。
  3. 选址：实际可用候选数、k、步行覆盖时间阈值、执行选址、沿用原址/重新选址情景比较。
- 主地图：Leaflet 自定义本地矢量背景（路网、水系、AOI、地形可选）；道路、候选/参考设施、医院、风险候选、人口图层开关。浅色/暗色样式可选，不依赖网络底图。
- 右侧分析面板：网络距离/时间、吸附偏移、算法扩展数/耗时、候选点各轮边际覆盖、未覆盖或未吸附原因、基线/情景数据。
- 数据包与页面都明确“课堂模拟”、“OSM候选设施，非官方避难所”、“人口为估计”。风险图层称“模拟易灾筛选”而非真实灾害预警。

### 5.2 六大必做交互闭环

1. **点选与吸附**：点击起终点后展示原点与合法吸附节点，偏移用虚线；超限时明确原因，不自动吸附至远处道路。模式切换后重新吸附，并清除旧结果。
2. **模拟道路阻断**：点选物理路段将 `segment_id` 放入场景，默认双向封闭；高级操作可选有向边 ID；绘制避灾区域后由后端计算实际相交路段。前端统一管理当前情景，提供撤销和清空，避免漏传场景 ID。
3. **最短/最快路径切换**：保持同 OD、模式和阻断条件，重新调用算法。最优目标和非最优指标分别显示。不可达时不残留上一次路径误导用户。
4. **等时圈填充**：5/10/15分钟多级嵌套或差分环带，区分出站和入站，展示被截断可达线及近似缓冲面；覆盖人数来源注明网络时间判据，不采用地图面内人口直接相加。
5. **候选选址与覆盖**：选中候选高亮、未选/参考设施另色、有名称与准入状态提示；已覆盖需求、未覆盖需求、无法吸附分开，k和分母可核验。显示原址、灾后沿用原址、重选址，正确标明覆盖率变化百分点。
6. **道路阻断即时重算（答辩核心）**：已展示路线时封闭其真实边 → 地图红色虚线标记模拟封路 → 重新请求 → 保留灰色基线路径与醒目情景新线路 → 对比最优代价及估计耗时。若没有替代路线，明确“当前条件不可达”，新路线为空。复位后同参数恢复基线。

### 5.3 前端状态、性能与断网

- 使用 store 管理 mode、origin/destination、场景边/多边形、阈值、API request version 与结果。请求版本号或 AbortController 防止旧情景结果覆盖新情景。加载、失败、空路线、缺失数据各有状态。
- local GeoJSON 使用 Canvas 或按范围分片；大量人口点可按缩放简化显示（统计始终使用原始格点）。图层开关不影响后端覆盖分母。
- Leaflet、图标、ECharts 和必要字体/样式均本地构建打包；离线断网演示不得向在线地图瓦片服务发出必需请求。保留 © OpenStreetMap contributors 等要求的归属信息，地图发布前按许可、地图合规和学校要求审核。
- 验收通过浏览器实际点击完成：加载、切换模式、点选、搜索、阻断、复位、等时圈入/出站、k选址和对比、刷新、断网。

---

## 六、算法校验、情景实验与验收指标

### 6.1 阶段二：小规模手算图（fixtures/toy_graph.json）

以下为**专用虚拟测试夹具**，只用来证明算法逻辑，不是都江堰数据，不得放到真实地图或报告为实测结果。投影坐标单位 m，全网速度上界10m/s；候选节点为1、2、4，测试接驳距离为0。

| 节点ID | 坐标(x,y) | 测试人口 | 角色 |
|---:|---|---:|---|
| 0 | (0,0) | 100 | 起点 |
| 1 | (100,100) | 80 | 候选 A |
| 2 | (100,-100) | 120 | 候选 B |
| 3 | (250,100) | 60 | 中间节点 |
| 4 | (250,-100) | 90 | 候选 C |
| 5 | (400,50) | 150 | 汇聚节点 |
| 6 | (500,0) | 70 | 终点 |

总人口670。

| 有向边 | 端点欧氏距离(m) | 折线长度(m) | 有效速度(m/s) | 时间(s) | 特性 |
|---|---:|---:|---:|---:|---|
| 0→1 | 141.42 | 150 |10 |15 | 快路 |
| 0→2 |141.42 |150 |7.5 |20 | 普通路 |
| 1→3 |150.00 |150 |10 |15 | 模拟关键阻断边 |
| 1→4 |250.00 |260 |5 |52 | 较慢路 |
| 2→4 |150.00 |150 |10 |15 | 平坦路 |
| 2→1 |200.00 |200 |8 |25 | 单向，无1→2 |
| 3→5 |158.11 |160 |8 |20 | 主通道 |
| 4→5 |212.13 |220 |10 |22 | 绕行通道 |
| 4→6 |269.26 |270 |5 |54 | 近距慢路 |
| 5→6 |111.80 |120 |10 |12 | 终端边 |

测试夹具中每条边应构造与指定长度一致的折线（可用确定性的中点偏移生成，或另设明确测试权重）；断言长度大于等于欧氏端点距离。不能把折线直接设置为端点直线却声称长度为不同值。

**必过手算用例：**

- T1 路径模式切换：0→6，时间最优为0→1→3→5→6，总62s、580m；距离最优为0→2→4→6，总570m、89s。Dijkstra/A* 分别验证最优代价。
- T2 单向性：1→2 不可达；2→1 可达25s，回溯方向正确。
- T3 阻断：封闭有向边1→3，时间最优改为0→2→4→5→6，总69s、640m；相对基线+7s、+60m。清空阻断恢复62s。
- T4 出站等时圈：0为中心、T=40s，完整可达节点{0(0s),1(15s),2(20s),3(30s),4(35s)}；3→5可达50%，4→5可达22.7273%，4→6可达9.2593%。此外1→4可达25/52=48.0769%，2→1可达20/25=80%（两个终点均经其他路可达，也不能误把这些边全部覆盖）。
- T5 **入站最大覆盖**（纠正原文出站用例）：候选{1,2,4}、T=25s、k=2。反向图计算：
  - 设施1可接收{0,1,2}，人口300。
  - 设施2可接收{0,2}，人口220。
  - 设施4可接收{2,4}，人口210（1→4=52s，0→2→4=35s，不可计入）。
  - 第一轮选1新增300；第二轮候选2新增0、候选4仅新增{4}=90，选4；最终选{1,4}，覆盖390/670，约**58.21%**，重复需求2只计一次。穷举所有两设施组合，核验该玩具例最优。
- T6 入站/出站不对称：单独以候选1、T=25s，入站300人；出站最多{1,3}=140人。服务区方向错误必须在测试中暴露。
- T7 接驳与阈值边界：需求或设施任一增加5s接驳，恰好到达阈值仍覆盖；超过1s则不覆盖。相同吸附节点的不同人口格分别保存需求 ID；未吸附人口仍留在总分母。
- T8 并行边/无路/错误输入：两条同端点、不同成本边回溯实际最低代价边；起点=终点；完全封闭路径；k越界；缺失权重；非法情景系数；零人口。不得获得 NaN/Infinity 或失真100%。

### 6.2 真实路网与 API 自动化测试矩阵

| 类别 | 验收要求 |
|---|---|
| 数据验收 | 重跑数据包验证；源哈希对应，人口统计一致，CRS 正确，POI/水系几何有效；导入失配、损坏或缺少文件明确失败。 |
| 拓扑与模式 | 原始 OSM 共节点连接、立交无共享ID不连接、-1反向几何、roundabout默认规则、禁行、walk不误用车行单向、并行边、边界裁剪、合法真实尽端保留；QA 与实际边数相符。 |
| 分模式可达性 | 每模式固定种子独立抽样至少100组真实 OD（短 <2km、中2–5km、长>5km 尽可能均衡）；保持不可达及分量边界样本，不能只挑可达成功案例；同时运行距离/时间及基线/模拟阻断，核对可达性与有限最优成本。 |
| A*/Dijkstra | 同条件 cost 一致（rel_tol=1e-9、abs_tol=1e-6），路径包含的边合法连续，无封闭边；并列路线允许不同；扩展数与耗时真实统计，保留负收益或零收益样本。 |
| 等时圈 | 正反方向、阈值嵌套、截断方向、平行边、接驳及边界；几何和覆盖分别验证；点在近似可视化面内但网络不可达时不计覆盖。 |
| 选址 | 固定人口分母、选择k个合法候选、集合去重、逐轮增益/累计单调（同一情景）、零增益、无可达分量、穷举微型结果；候选资格和吸附状态可追溯。 |
| 情景隔离 | 请求级阻断、反方向/单方向、双向segment映射、模拟降速、重置恢复；两个并发请求场景不同，结果互不污染；不修改基础图。 |
| API 与前端 | 所有端点正常/错误/不可达；坐标顺序、CRS、ID 合法；地图实际点选封闭、动态路线复位、候选选择和覆盖数值一致；异步旧响应不覆盖新情景；断网可演示。 |

对真实路网进行性能实验前记录环境（CPU、RAM、OS、Python版本、依赖、数据哈希、实际图节点和边数、网络模式、参数、样本种子、并发度）。同一 OD 比较应充分预热，重复至少5次，报告 P50/P95 或明确统计定义。算法计时不混入 HTTP/图渲染；接口计时独立。有条件时记录进程 RSS 和加载耗时。

`experiments/benchmark_efficiency.py` 保存 OD ID、模式、阻抗、情景、是否可达、最优代价、两个算法扩展数/耗时及重复轮次，导出 CSV、统计和图表，不预填假数据。

### 6.3 阶段四：道路阻断情景实验

基于实际提取路网的风险候选图层，为教学实验定具体场景。待真实图构建后再从图层选出有合法 ID、能复现的代表性路段。不能在未验证实际灾损资料的情况下称为已有滑坡或洪涝现场数据。

| 情景编号 | 定义（模拟） | 输出 |
|---|---|---|
| A 基线 | 无人为阻断、灾损系数1；仍遵守真实标记禁行、模式和坡度估计 | 代表性救援/疏散 OD 距离/时间；k=1..6且实际候选足够时的选址覆盖曲线；基线图 |
| B 单点阻断 | 按固定方法选择1–2条有实际图 ID 的高风险候选或桥梁连接路段，并将其设为模拟封闭（不是声称发生滑坡） | 原最佳路线和绕行/不可达；原选址集合受到影响的覆盖率变化 |
| C 复合阻断/降速 | 按固定参数选择3–5条实际存在路段或多边形，模拟封路或0.75/0.45折减 | 同 OD 与分母下的结果，沿用原址与重新选址对比，模拟专题图 |

约束：固定真实需求分母、候选初筛规则、阈值和吸附节点；固定随机种子/场景 ID；记录实际 segment_id、输入依据与受影响有向边列表。对同一图、同一 OD、同一优化目标，仅删除边或增加其阻抗不能改善最优代价；时间优化时非目标距离可能变小，距离优化时非目标时间可能变化，不能错误断言两指标都恶化。沿用固定设施集合且只封路/降速时，覆盖人口不能增加；重新运行贪婪不保证跨情景单调，报告实测及可行基线备选。

`experiments/scenario_blockage.py` 输出机器可复现的场景配置、原始 JSON/CSV、覆盖百分点变化、不可达标识、路径图、选址可达图和地图截图；报告注明模型与真实情况的差异。

### 6.4 课程要求对照与证据清单

| 课程任务目标 | 实现任务 | 验收证据 |
|---|---|---|
| 道路网、坡度与易灾路段、危险源、人口、医院与候选避难场所 | 五类真实数据、投影与预处理 | 已验收数据包；后续 GPKG、metadata.md、graph_qa.json |
| 拓扑打断、节点编号、连通性及悬挂边处理 | 基于 OSM 原始 ID，避免桥隧误连；完整 QA | pipeline/03_build_topology.py、test_topology.py、拓扑图与统计 |
| 综合道路等级、长度、坡度、灾损权重；单向/禁行与阻抗切换 | drive/walk 双图、透明权重配置、请求级情景 | core/graph.py、config、手算真值与场景日志 |
| Dijkstra/A* 自主实现及效率比较 | 相同输入最优代价一致，实际扩展数/耗时记录 | 两种算法源码、单元/真实路网测试、benchmark CSV/图表 |
| 服务区与等时圈 | 入/出站搜索、正确截断、等时圈几何 | core/isochrone.py、方向与边界用例、可达地图 |
| 最大覆盖贪婪选址 | 居民→候选设施，固定分母、k约束、覆盖去重 | core/mclp.py、手算入站真值、k覆盖率与边际增益曲线 |
| WebGIS 起终点点选、避灾绘制、实时重算和方案对比 | 前后端集成、模式切换、场景闭环、可视化 | API 契约、系统源码、实际浏览器验证截图/演示 |
| 四阶段实训与最终成果 | 阶段记录、算法原理、误差与边界、结果图、报告/PPT | docs/stage_reports、outputs、最终实训报告、答辩材料 |

**验收通过定义**：真实数据和 GPKG 完整；自研算法核心测试与真实基准通过；前端实际完整交互成功、断网不影响本地核心功能；实验指标可从源结果重现。若某项未完成或环境无法验证，如实标为未验收，不以计划或截图替代实测。

---

## 七、团队并行排期、Coding Agent 协同与交付

### 7.1 第2–10天里程碑（原课程四角色，按真实进度调整）

以下为计划，不表示分工、时间和功能已确认完成。数据采集已完成可缩短 Day 2，不跳过导入与质量验证。6–7人小组最终成员、真实分工、学校报告格式由小组填写。

| 天数 | 阶段 | 地学分析 | 算法实现 | 后端与数据库 | 前端与报告 | 每日验收 |
|---|---|---|---|---|---|---|
| Day 2 | 准备/阶段一 | 导入已验收都江堰数据包、核对来源与投影 | 修订入站玩具算例、测试骨架 | 定 API 契约及项目骨架 | 三栏地图壳子、离线资源 | 文件校验+QGIS叠图，Mock 明确标记 |
| Day 3 | 阶段一 | 分模式路网、坡度、吸附与 QA | graph、Dijkstra、A* | GPKG 加载和空间索引 | 区域及路段图层 | 空间库成功生成；手算路径通过 |
| Day 4–5 | 阶段二/三 | 核对风险代理、候选入口限制、人口分母 | 服务区、入站 MCLP、全部单元测试 | 封装真实接口 | 点选、路径、等时圈、选址渲染 | 单元测试和首次真实联调 |
| Day 6–7 | 阶段三 | 选实际图 ID、设计可复现模拟情景 | 分模式 OD 一致性测试及性能统计 | 阻断隔离和情景对比接口 | 动态重算、看板和不可达交互 | 功能闭环，形成可审核版本 |
| Day 8 | 阶段四 | 输出范围、风险说明与模拟地图 | 运行情景及性能实验、误差分析 | 本地一键启动、压力测试 | 撰写阶段及最终报告、导出图表 | 所有结果对应原始证据 |
| Day 9 | 收口演练 | 数据与投影核对 | 准备算法问答、核验边界测试 | 断网启动、版本冻结；按授权提交 | PPT、演示录像与预演 | 实际交互与断网验收 |
| Day 10 | 终期答辩 | 全员按学校安排提交源码、实训报告及成果，完成讲解、实操和教师问答 |  |  |  | 验收结果真实、可复现 |

### 7.2 拟写入根目录 AGENTS.md 的实施规则

以下为**拟议仓库编码规则**，目前未写入仓库。实际开发启动后，由项目负责人授权创建并维护。

1. `backend/app/core/` 禁止调用图算法库内置 Dijkstra/A*、服务区域或选址函数。独立参考算法只允许出现在测试/核验路径。
2. 投影统一 EPSG:32648；API GeoJSON 使用4326且经度在前。不得混入 GCJ-02/BD-09，不得用度数计算距离。
3. OSM 拓扑以原始 ID 为准，排除无共享节点的平面交叉误连；保留方向、access、模式、平行边、断头路及 QA，不隐瞒转向约束能力边界。
4. 真实底座固定为已验收数据，缺失则停止并告知。虚拟手算图独立隔离，不替代真实地图。保持真实/推导/模拟/待测分类，未验证结果不能写“实测”。
5. A* 启发函数使用投影欧氏下界、当前模式安全速度上界；相同情景成本一致性必测。统一扩展计数和稳定顺序，不把效率假设写成绝对保证。
6. 静态图只读，阻断、避灾绘制和减速系数为请求级覆盖层；正反图同时遵守场景，隔离并发，清空恢复基线。
7. 服务区区分出站与入站；疏散覆盖及 MCLP 必须居民→候选设施，固定总人口分母、唯一需求 ID 去重、k约束与未吸附记录；不声称容量无约束时的覆盖等于实际收容。
8. 预处理、单测、真实数据一致性、接口和浏览器端到端验证通过后才能标记完成；结果、参数、环境、哈希可重现。公开提交前审查数据许可和地图合规；只在用户授权的仓库/分支操作，不将未经核实的性能指标和真实地图数据直接写入公开仓库。

### 7.3 最终交付目录与答辩验收

拟采用以下工程结构：

```text
gis-emergency-routing/
  AGENTS.md
  README.md
  config/model.yaml
  data/
    metadata.md
    raw/                # 从私下提供的数据包导入；不默认提交公开仓库
    processed/          # GPKG、graph_qa、manifest
    fixtures/           # 隔离的手算夹具
  pipeline/01~04...
  backend/app/core/...
  backend/tests/...
  frontend/src/...
  experiments/
    benchmark_efficiency.py
    scenario_blockage.py
    outputs/
  docs/
    api_contract.md
    algorithm_notes.md
    stage_reports/
    final_report/
    presentation/
  scripts/
    setup / build / run / test
```

最终需提交：

- 完整、可读且自主实现核心算法的软件源码、数据导入脚本及一键本地运行说明。
- 真实数据包/校验来源（按授权方式提供）、GPKG 和路网质量报告。
- 自动化测试结果与真实路网实测原始日志、效率对比表、路径和选址图及情景对比指标。
- 课程要求的实训总报告（说明业务机理、数据处理、拓扑、数学公式、约束、系统架构、实验、局限与误差来源）以及答辩 PPT、演示步骤、离线备份。
- 任何未验证功能、数据或量化结论明确标识；使用实际教师要求的格式，真实团队贡献与分工不得代填编造。

**关键验收演示顺序**：对照数据源及研究区 → 同一 OD 切换最短/最快 + Dijkstra/A* → 封闭路径上的真实道路段并展示绕行/不可达 → 切换出站救援与入站疏散等时圈 → 改变k观察边际覆盖 → 对比未阻断、沿用原址、灾后重选址 → 清空情景恢复初始状态。

---

### 参考依据与数据许可

1. 本设计面向空间信息感知综合实训中的 GIS 网络分析教学任务，不是专业救援软件认证。
2. 已验收数据包 `Dujiangyan_GIS_Datasets_20261230.zip`：`prepared/metadata.md`、`source_manifest.json`、`stats.json`、`validation.json`、`SHA256SUMS.txt`。原始数据验证时间2026-12-30，路网构建后统计需另行实测。
3. [OpenStreetMap 数据许可与署名](https://www.openstreetmap.org/copyright)：© OpenStreetMap contributors；OSM 衍生矢量库遵循 ODbL 1.0；Geofabrik 日期快照源见2.1。
4. [Copernicus DEM AWS 数据与许可](https://registry.opendata.aws/copernicus-dem/)；[产品规格与许可](https://dataspace.copernicus.eu/explore-data/data-collections/copernicus-contributing-missions/collections-description/COP-DEM)。署名：produced using Copernicus WorldDEM-30 © DLR e.V. 2010-2014 and © Airbus Defence and Space GmbH 2014-2018 provided under COPERNICUS by the European Union and ESA; all rights reserved.
5. WorldPop, R2025A v1，[产品 DOI](https://doi.org/10.5258/SOTON/WP00839)，实际人口文件附 CC-BY-4.0 标签（[许可](https://creativecommons.org/licenses/by/4.0/)）。保留出处、模型年份和修改情况。
6. [EPSG:32648 投影定义](https://epsg.io/32648)。

**v1.1 修订完成后的下一步**：以本实施规范为基线开展代码开发，先交付真实数据构建、分模式拓扑 QA 与手算测试，再接入算法服务与前端。本文不是已运行软件或已通过真实算法压测的报告。
