# 都江堰 GIS 应急疏散与救援课程数据集

原始数据采集校验（UTC）：2026-12-30T13:13:51.629797+00:00；下载校验记录见 source_manifest.json。
研究区 BBox（经度、纬度顺序）：(103.58, 30.96, 103.7, 31.05)，路网/DEM 缓冲提取范围：(103.565, 30.95, 103.715, 31.06)。
工作投影 EPSG:32648（WGS84 / UTM 48N，米）；QGIS 中原始图层 EPSG:4326，GeoJSON 坐标为 lon,lat；均非 GCJ-02/BD-09。

## 真实数据来源及许可

| 类型 | 原始来源 | 源文件时点 | 原始 CRS/分辨率 | 登录 |
|---|---|---|---|---|
| 道路、医疗、候选避难点、水系、工业用地等 | [Geofabrik Sichuan](https://download.geofabrik.de/asia/china/sichuan/)；[sichuan-261201.osm.pbf](https://download.geofabrik.de/asia/china/sichuan/sichuan-261201.osm.pbf) | 2026-12-01 日期快照；PBF header: 2026-12-01T20:58:13Z | WGS84 / EPSG:4326；矢量无固定分辨率 | 否 |
| 高程 | [Copernicus GLO-30 AWS](https://registry.opendata.aws/copernicus-dem/)；[Copernicus_DSM_COG_10_N30_00_E103_00_DEM](https://copernicus-dem-30m.s3.amazonaws.com/Copernicus_DSM_COG_10_N30_00_E103_00_DEM/Copernicus_DSM_COG_10_N30_00_E103_00_DEM.tif)；[Copernicus_DSM_COG_10_N31_00_E103_00_DEM](https://copernicus-dem-30m.s3.amazonaws.com/Copernicus_DSM_COG_10_N31_00_E103_00_DEM/Copernicus_DSM_COG_10_N31_00_E103_00_DEM.tif) | 2021 release，2022-05-09 AWS 对象时间；非2026实测高程 | WGS84 / EPSG:4326、1弧秒，垂向 EGM2008 geoid | 否 |
| 人口估计 | [WorldPop 2025 constrained](https://worldpop-public-data.soton.ac.uk/GIS/Population/Global_2015_2030/R2025A/2025/CHN/v1/100m/constrained/chn_pop_2025_CN_100m_R2025A_v1.tif)；[产品 DOI](https://doi.org/10.5258/SOTON/WP00839) | 2025 模型估计，R2025A v1，非实时普查 | WGS84 / EPSG:4326、3弧秒（约100m，纬度影响经向大小）；人/格 | 否 |

OSM © OpenStreetMap contributors, ODbL 1.0: https://www.openstreetmap.org/copyright ; https://opendatacommons.org/licenses/odbl/1-0/ . OSM-derived vector datasets preserve source tags and IDs, and are subject to ODbL 1.0. Source processed by Geofabrik GmbH.
Copernicus DEM GLO-30 Public (DSM, includes vegetation/buildings), 2021 release, access: https://registry.opendata.aws/copernicus-dem/ ; license: https://dataspace.copernicus.eu/explore-data/data-collections/copernicus-contributing-missions/collections-description/COP-DEM .
produced using Copernicus WorldDEM-30 © DLR e.V. 2010-2014 and © Airbus Defence and Space GmbH 2014-2018 provided under COPERNICUS by the European Union and ESA; all rights reserved. Derived DEM and slope involve cropping, resampling and calculation.
WorldPop, School of Geography and Environmental Science, University of Southampton. Bondarenko et al. (2025), constrained estimates of 2015–2030 population count at 3 arcseconds, R2025A v1, DOI 10.5258/SOTON/WP00839. License details: https://hub.worldpop.org/geodata/summary?id=72922 ; Exact population TIFF copyright metadata is CC-BY-4.0 (https://creativecommons.org/licenses/by/4.0/); retain attribution and separate from OSM vector data. This release is an alpha model estimate.

## 已加工文件与实际检查（非人工编造）

- roads_complete.osm：保留相交于缓冲区的原始道路 way、完整节点引用/全部几何与相关限制关系。roads.geojson：原始 way 几何及 node_ids、高速等级、oneway 等原始 tag。统计 2717 ways、23442 nodes、25209 consecutive node pairs；弱连通最大组件 23239 nodes（仅形态校验，不代表机动车均可达）。缺省 oneway 未擅自填 yes/no；后续按道路类型、access、junction、oneway=-1、桥隧及 mode 解析。
- hospitals.geojson/.csv：3 个 OSM 医院实体（非官方医院名录，入口、重复实体、名称需现场校核）。
- shelter_candidates.geojson/.csv：44 个真实 OSM 候选实体；公园、学校、体育场、广场以及 OSM emergency/assembly 等标签均为选址参考，未经当地主管部门确认；普通 amenity=shelter 可能仅是遮雨棚，selection_eligible_default=false，不默认参与最大覆盖选址；其余候选也须人工核验准入、容量、安全性。不要标为官方避难所或宣称容量。
- hazard_environment.geojson：164 个实际环境参考实体。河流、水面、工业区、燃油站不等于实测隐患点，禁止由此直接判定现实危险性。
- dem_30m_wgs84.tif：缓冲范围原生分辨率裁剪，像元 0.0002777778°；有效高程范围 659.746–1621.94 m。dem_30m_utm48n.tif：米制 30m 双线性投影；slope_deg_utm48n.tif：从该投影 DSM 派生坡度（度）。勿对经纬度高程直接算米制坡度。
- population_2025_100m.tif：AOI 原生格网裁剪。population_cells.csv：格心位于研究区、数值≥0的 11096 个原生像元（正值 10991；排除 NoData 4456，格心出界 0）。总估计约 464,947.53 人；不要四舍五入每格或误用平均/双线性重采样作为人口总量。
- aoi.geojson：分析范围和路网缓冲范围（研究配置，不是行政界线）。stats.json：机器实际统计和 CRS；source_manifest.json：下载地址、源文件字节数和 SHA256。

## 实操注意点
- 用 QGIS 读取各图层或自行解析；EPSG:32648 计算距离、面积、路网边坡度和权重，原生经纬度仅用于地图显示/源数据保真。
- roads_complete.osm 保留完整相交道路，因此部分 way 可能延伸至缓冲界外；限制路网分析到缓冲范围并检查节点吸附；不要将几何相交但无共同 OSM 节点的桥隧错误打断/相连。路线边坡度在 DEM 采样缺失时应标记缺失，不能填假值；再扩展 DEM/路网缓冲。
- 医院/公园等面对象以其真实几何在 AOI 内的代表点输出，非实际入口；同一场所可能被 OSM 同时记录为 node/way/relation，保留原始 ID 便于核实去重。
- 最大覆盖以同一人口格心需求总数作为分母，并记录无法入网/无法到达需求，不把人口格网数值当作实际疏散人数。
- 所有公共数据仅供课程探索；没有认证的官方避难所容量、实时灾情、道路实时拥堵或真实滑坡洪涝分布，不应作为现实行动指挥依据。
- 原始 OSM 和其他数据许可分别保留；公开展示或发布前需遵守数据许可、地图合规与学校要求，不直接发布面向公众的实测地图。不要批量缓存 OSM 公共底图瓦片。

## 公共仓库数据范围
这里公开来源元数据、可复现采集/导入说明及数据来源校验哈希，不发布原始或衍生真实道路、栅格、POI、GPKG、具体示例路线。完整已验证数据仍在授权私有交付中。取得相应数据与合规许可后，导入本地 data/raw/ 并运行 `python -m pipeline.build_data`。

NASA COOLR Reports Points 可选补充历史参考：公开API实际查得3个名义点，定位精度1/25/50km，不作为当地官方或实时危险源；仅1km点可显示误差圈，粗数据只计数。`pipeline/collect_historical.py`可复现查询，冻结数据、来源、精确坐标及SHA仅保留授权私有目录，参见 `docs/official_data_review.md`。

## JRC 独立历史水体参考（P11，附加而不替换原五类输入）
实际获取EC JRC/Google Global Surface Water v1.5 2024 occurrence 瓦片，公开官方入口见 water_reference_source.json、docs/official_data_review.md。原生EPSG:4326 0.00025°（Landsat约30m），路由缓冲裁剪真实600×440，NEAREST投影EPSG:32648 30m并另生成EPSG:3857显示PNG。Source: EC JRC/Google。
实际裁剪与衍生GeoTIFF、PNG、逐段参考GPKG仅授权私有目录，原生产GPKG与路权保持SHA不变。历史检测水体不是洪水概率、积水深度、实时灾情或实际阻断，邻近差异留待现场核查。可独立运行 `python -m pipeline.collect_water_reference --download`（显式联网、目标新目录），再 `python -m experiments.water_reference_audit`（输出新私有参考GPKG，不覆盖旧文件）。

P14独立候选源轮廓审计：在已验证的完整四川2026-12-01 PBF上运行 python -m experiments.candidate_site_review --pbf /path/to/sichuan-261201.osm.pbf，哈希须与原data/raw/source_manifest.json完全相符。私有目录data/private_input/candidate_review/输出真实映射轮廓UTM48N、坡度代理和场所筛选36组复算，不增添虚构容量，也不改变GPKG/默认选址。

## P15 历史地灾编目（真实原始及投影派生均私有）
- 来源：官方 [USGS Earthquake-Triggered Ground-Failure Inventories](https://www.usgs.gov/tools/earthquake-triggered-ground-failure-inventories)；GFDB公共服务层1/2，真实查询2026-12-30；原生3857、查询4326、核心分析32648。
- data/private_input/ground_failure_inventory/source/：82点及354面原始GeoJSON、独立IDs、含URL/查询范围、时间、字节、SHA及作者的source_metadata.json。原GFDB汇编引用 Schmitt等 DOI 10.5066/F7H70DB4；原作者Xu/Li/Gorum/Cao各自保留。
- display_features.geojson 为430个真实滑坡几何（未混入6液化点），display_metadata.json 记录显示范围、CRS、统计、哈希；ground_failure_reference.gpkg 包含4个历史库存图层与21,423物理段参照图层，EPSG:32648。scenario_segments.json 为F1/F2/F3显式教学模拟，含实际空间及OD结果，仅私有使用。
- 无外网离线复现：python -m pipeline.collect_ground_failure_inventory --source-dir data/private_input/ground_failure_inventory/source --out-dir <新的私有目标目录> --summary <新的聚合JSON>。有网源采集用新的来源目录及 --fetch（公开服务内容未来可能变化，应用只接收目前固定源SHA，不能静默接受不同源；需要重新审计及版本更新）。再次用 python -m experiments.verify_ground_failure_delivery --recreated <新目录> --recreated-summary <新聚合JSON> --out <回执JSON> 复核所有非时值、真实几何、字段、固定源/显示/情景SHA。实际独立重建证据 experiments/published/ground_failure_rebuild_audit.json。
- 历史库存属同一2008地震，经不同团队调查可能重复，不是唯一灾害总数、现实路损或当前隐患概率。默认不改基础路权；只有显式教学模拟才封路，详见报告6.17。


P16 候选轮廓固定运行数据：candidate_review/ 中原P14三个文件（CSV、JSON、EPSG32648 GPKG）经来源、身份、字段、面积、范围、原生产库SHA核验，供可选本地只读图层与明确筛选政策。源PBF 2026-12-01固定SHA，与公开聚合审计对应；更新版本须重新验证。不需要改变原raw数据、基础道路或人口分母。候选报告及JSON、GeoJSON、转换后真实GPKG均只随私有包，公开仅脱敏验收和复现源码。
