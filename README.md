# GIS 应急疏散与救援路径优化系统

空间信息感知综合实训 · 方案五。四川都江堰真实公开道路、DEM、人口模型和设施数据，结合自主算法实现课堂**模拟**的救援绕行、人员疏散、服务区和避难所候选选址。不是实际灾害指挥或合规导航系统。

## 运行

已交付的私有离线演示压缩包包含已处理 GeoPackage、前端构建产物、真实输入数据、实验结果和说明。Windows 解压后确保 64 位 Python 3.12 可用，双击 **start_demo.bat**；首次安装预构建演示依赖可联网，也可使用另行提供的Windows x64 CPython3.12原始wheel离线包（仅适配该平台），之后无需任何在线地图服务即可启动。Linux/macOS 用 bash start_demo.sh。浏览器打开 http://127.0.0.1:8000。运行服务仅监听本机地址。

从公共仓库重新构建需要用户已授权的 Dujiangyan_GIS_Datasets_20261230.zip（未上传公开仓库）：

    python -m venv .venv
    # 激活 .venv（Windows: .venv\Scripts\activate；Linux: source .venv/bin/activate）
    python -m pip install -r requirements-lock.txt
    python scripts/import_data.py PATH_TO_DATA_ZIP
    python -m pipeline.build_data
    python -m experiments.benchmark_efficiency --pairs 100 --repeats 5  # 生成固定演示 OD 和实验结果
    cd frontend
    npm ci
    npm run build
    cd ..
    python -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000

接口文档 http://127.0.0.1:8000/docs 。如果首次运行时完整数据文件缺失，会明确报错，不生成随机假数据。重新采集全省/全国数据需要额外 1.2GB，可按 pipeline/collect_source.py 所记录的固定源链接及 GDAL 工具执行，具体以获准数据包 README 为准。

## 功能

- 路径规划：车辆/步行模式，最短距离/最快时间，自主 Dijkstra/A*；真实路段点选封闭，支持多边形模拟阻断、物理路段非零灾损通行系数设置，清空后恢复原路线。
- 服务区：医院向外救援和居民向避难场所的入站疏散，独立正反图，5/10/15分钟等时圈。
- 最大覆盖：步行入站时间，锁定固定人口格网需求分母，贪婪选址和唯一 ID 去重；禁止把已覆盖人群重复统计。
- 情景比较：相同 OD 与同一人口分母的正常路线、模拟受阻路线、沿用原址及重新选址的估计覆盖率。

## 数据与边界

分析 BBox (lon,lat): 103.58,30.96,103.70,31.05；坐标投影 EPSG:32648；API GeoJSON EPSG:4326。固定 OSM/Geofabrik Sichuan 2026-12-01、Copernicus GLO-30 2021、WorldPop 2025 constrained R2025A v1。来源与许可见 [数据说明](data/README.md)；固定源文件及校验见 [source_manifest.json](data/source_manifest.json)，聚合拓扑 QA 见 [graph_qa_summary.json](data/graph_qa_summary.json)。完整地理输入、数据校验与GPKG仍在已验证的私有离线包。

OSM © OpenStreetMap contributors，ODbL: https://www.openstreetmap.org/copyright ；Copernicus WorldDEM-30、WorldPop 保留数据归属和许可。候选公园/学校/体育场等为教学初筛，非官方避难所，也没有假定容量。人口是格网模型估计；坡度是 DSM 地表坡度代理；风险筛选、阻断和速度折减是课堂模拟。当前节点图未覆盖完整转向/条件交通约束，不用于真实救援导航。

公共仓库包含完整源码、可运行的前端构建及第三方通知（仍需本地导入真实数据）、详细技术设计、公开版实训报告、答辩讲稿、非地图图表和去标识实测；实际地图数据、路段与设施坐标、原始场景定位明细、实景地图截图和原始答辩 PPT 仍在授权私有包，不进行未确认合规的公开分发。详见 [交付范围说明](docs/DELIVERY.md)。

## 验收与复现

    python scripts/doctor.py
    python -m pytest -q
    python -m experiments.benchmark_efficiency --pairs 100 --repeats 5
    python -m experiments.scenario_blockage
    python -m experiments.sensitivity

如私有数据未导入，真实数据测试明确 skip；虚拟手算夹具仍可测试，不能把 skip 算成真实数据验收。实验输出留本地 experiments/outputs。可用 Playwright Chromium 运行浏览器验收脚本 experiments/browser_e2e.py（需真实本地服务与 demo.json；安装 Playwright 浏览器或通过 CHROMIUM_BINARY 指定合法测试运行时）。

工程结构：pipeline/ 预处理、backend/app/core 自主算法、FastAPI API、frontend/ Vue/Leaflet/ECharts、experiments/ 实验、docs/ PStack 验收和接口契约。


详见 [PStack 验收账本](docs/PSTACK.md) 与 [验证口径](docs/verification.md)。

## 技术设计和可复核成果

- [技术设计 v1.1（设计基线）](docs/TDD_v1.1.md)
- [公开版实训报告](docs/report.md)
- [公开版20页可编辑答辩 PPT（无实际地图）](docs/GIS_Plan5_Defense_Public_20.pptx) 和 [答辩讲稿](docs/defense_script.md)
- [2,400 对去标识实测记录与图表](experiments/published/README.md)
- [数据来源、原始版本和许可](data/README.md)
- [完整交付范围、大小及发布限制](docs/DELIVERY.md)

### 原始课程方案五专项复核
见 [原始需求逐项复核与残余限制](docs/course_acceptance.md)。最新 61/61 Python 自动化测试、8/8 前端单元测试、47 条真实浏览器主链、3 条专项状态、9 条历史及 11 条候选筛选记录已通过；NetworkX 有向/无向拓扑审计及实际悬挂边、相交歧义诊断见 [拓扑审计](experiments/published/course_topology_audit.json)。

补充 [官方数据与相交复核](docs/official_data_review.md)、[PPT设计参考](docs/presentation_design.md)、[敏感性与独立穷举结果](experiments/published/sensitivity.json)。私有完整包可在安装前运行 `python scripts/doctor.py --manifest --no-runtime` 校验全部交付文件。

可选 NASA COOLR 历史报告层：公开官方接口查询3个历史名义点，定位1/25/50km。默认关闭，仅1km记录显示误差圈、另外两条标粗精度且不定位；不参与实际灾损权重。

### P7 交互与可复核补充
- 预处理附同源DEM地形阴影与坡度展示PNG，EPSG:3857仅供显示，原分析投影不变；选择图层与易灾参考可叠加查看。图层为本地真实数据，不依赖在线地图。
- 连通质量追加 [近邻悬挂端点诊断](experiments/published/endpoint_gap_summary.json)，保留不明关系不连线；[独立7节点手算图](docs/hand_calculation.md) 给出逐轮Dijkstra/A*、闭路、服务区和贪婪真值。
- 过大 k×阈值 仅限制服务多边形绘制、不减少覆盖优化；WebGIS自动切换完整统计。API 静态层优化的 [三对配对实测](experiments/published/runtime_p7.json)、[本地冷启动守卫](experiments/published/offline_cold_p7.json) 保留真实性能及限制；不承诺整体加速，非OS断网/Windows实机验证。

### P8 完整模型复核与Windows演示准备
- [真实模型误差与敏感性](experiments/published/model_uncertainty.json)：21,423物理路段的投影/测地长度误差、独立坡度采样、69,641边权复算，风险缓冲边界差异，240对实际OD反事实、6种接驳假设固定分母。口径为内部模型，不是现场观测精度。
- 预构建本地演示使用 `requirements-runtime-lock.txt` 13项直接运行依赖；重新预处理/测试/开发仍使用完整 `requirements-lock.txt`。启动脚本检查64位CPython3.12、精确直接依赖版本。
- 可选Win64离线依赖包未公开到仓库；实际下载31个原始PyPI wheel，逐文件官方SHA256、RECORD、平台标签、Windows标记依赖闭包以及无索引目标 pip dry-run 均通过，见 [验证记录](experiments/published/windows_runtime_wheel_verification.json)。已取得包时将其中 wheels/ 文件夹置于项目根目录，`start_demo.bat` 先校验wheel哈希并用--no-index安装。Python解释器仍需提前安装。此验证不是Windows实机运行。
- 区域绘制预先限制并校验几何数组，避免大/错误输入导致GEOS异常；合法地理输入及算法输出保持不变。

- 真正干净Linux首装复验：新venv、无原始数据及开发包、仅13直接运行锁，实际安装31运行包（另pip），launch脚本约66.15秒达到ready、pip check PASS、10项真实HTTP结果保持基线/绕行/覆盖。首轮实际发现shell引号错误并修复后重验通过；见 experiments/published/clean_linux_runtime.json。仍不能冒充Windows实机。

### P9 分析结果与真实等时圈性能
- WebGIS右侧当前分析支持本地JSON/GeoJSON下载（不上传），米制比例尺与固定示例阻断/恢复按钮便于课堂验证；任意图上操作仍可用。见 [实机演示手册](docs/demo_runbook.md)、[答辩高频问答](docs/defense_qa.md)。
- GIS复核可运行 `python scripts/convert_export_gpkg.py 输入.geojson 输出.gpkg`，分层投影EPSG:32648；4份真实浏览器下载和2份JSON已独立核验（[验证统计](experiments/published/export_gpkg_verification.json)）。高k统计模式不虚构服务面。
- [七对独立进程](experiments/published/isochrone_geometry_ab.json)：六级计算中位41.47→10.58s、峰值823.3→479.3MiB，网络数据完全一致；展示面首对各级1cm互相包含，未压缩WKB增约22%。[HTTP单臂实际对比](experiments/published/http_geometry_p9.json)六级响应体21.15→7.89MB gzip（-62.70%），反而解码25.78MB；不做公网性能承诺。

### P10 独立真值与跨页状态回归
- [源栅格/POI/接驳复核](experiments/published/independent_source_audit.json)：11,096有效人口格、47实际POI逐项，207,981,340次直接点到模式节点距离检查，吸附ID/距离/接驳精确一致。
- [独立覆盖真值](experiments/published/independent_coverage_oracle.json)：SQLite原字段+SciPy反向CSR，四模拟场景、五阈值共8,211,040候选需求判定及504,154覆盖时间精确一致；独立贪婪不同k与原选址结果一致，不意味着真实容量或全局最优。
- [真实状态负控与回归](experiments/published/browser_state_regression_p10.json)：先在P9复现3类旧结果，P10修复后同一真实操作正控3/3。参数/场景切换时清除全部失效结果、返回同一OD自动重算、忽略旧中心迟到响应，导出必须匹配当前请求。

### P11 真实历史水体辅助参照
可选“遥感水体”本地真实图层使用实际JRC GSW v1.5 2024 occurrence官方瓦片，经裁剪与30m UTM分析；源数据和许可详见 [来源](data/water_reference_source.json)，[独立邻近核验](experiments/published/water_reference_audit.json)。21,423道路与真实水像元面/OSM主要水系独立比较，120m共同1,705、仅JRC803、仅OSM2,710。历史水体出现频率不是洪水概率/实际险情，独立参考未更改生产图或路权；原始GeoTIFF与逐段参考仅授权私有包。

### P12 独立来源拓扑与最短路真值

真实原始OSM XML/源GeoJSON及独立GEOS裁剪完整复核69,641合法有向边及预期排除；SciPy独立图核验全部2,400历史OD/4,800个算法成本、884组/1,768次重新搜索、174,934实际路径边及30,780,638弧—目标启发一致性检查。见 [源路网独立核验](experiments/published/independent_road_source_audit.json) 与 [最短路独立真值](experiments/published/independent_shortest_path_oracle.json)。静态模型不代表实地合法与安全。

### P13–P14 内核配对实测与真实场所轮廓复核

五对交替真实A/B保持全部路径和阈值结果精确一致，路线P95配对中位-5.93%、阈值总时长-24.12%，部分分组回退如实保留。重新校验源PBF中44候选/参考，37原候选中33个真实映射面/4仅点；独立36组替代筛选实验全部一致，非正式避难安全判断或容量。参见 [搜索内核A/B](experiments/published/search_kernel_ab.json) 和 [场所轮廓核验](experiments/published/candidate_site_review.json)。


### P15 真实历史地灾源与课堂情景
- 从 USGS GFDB 官方服务获取同一2008年汶川地震历史库存82点/354面，核对服务 count/IDs、固定SHA、源3857/查询4326/分析32648；430个真实滑坡点/面显示（6液化点原始保留、不混用）。两独立面积调查和21,423物理道路几何复核；Xu/Li相交90/71，交集21。
- 独立显示图层“历史滑坡”默认关闭、不改路权；车辆最快时间可明确选择“复现历史相交封路（模拟）”，替换当前OD及模拟情景。正常22.8→模拟62.3分钟，清空恢复；隐藏图层只关显示，当前模拟仍有效。不是实际2008封路或当前危险。
- 3套几何历史情景F1/F2/F3，600真实OD情景组，所有SciPy/Dijkstra/A*成本、可达性一致；k3/10分钟三套覆盖无变化。依据及限制见 [真实来源审计](docs/official_data_review.md)、[实际实验](experiments/published/ground_failure_inventory_audit.json)。可选私有数据 ground_failure_inventory/ 含原始库存、5个投影图层、源及派生哈希，不公开实际地理图件。


### P16 候选场所真实轮廓与教学筛选
- 真实OSM 44场所参考（37初筛、33映射面、4仅点；7初筛外）可选图层。选址范围可选全部37、已映射面面积>1000m²的32、代表点DSM坡度≤10°的36、联合筛选29；这是教学敏感性，不是避难所容量、安全或准入认证。
- 同一固定分母：k3/10分钟四种均7.27%；k6/15分钟全部24.50%、联合23.21%。旧/迟到结果不得导出；自动限制k；服务器拒绝重复/非初筛ID；比较固定当前候选范围。真实本机JSON/GeoJSON标记经请求推导的候选源和条件，独立GPKG复核。 
- 最新真实运行：55/55 Python、8/8前端、70条实际浏览器记录；Linux真正新安装67.25秒/16HTTP，回环限制17HTTP无站外尝试。原项目真正Windows实体执行仍未验证，离线轮包可用但不等于实测。


## P17 安装与证据闭环

P17 阶段验收：60/60 Python（21.72秒、2条依赖警告、0跳过），8/8 Node，70条真实浏览器交互记录（47主链+3状态+9历史+11候选，0外网请求/0页面异常）。真实新Linux x86_64 CPython3.12在中文和空格路径下用启动脚本实际安装31个运行依赖（另pip），57.21秒达到健康状态、16项HTTP通过；已安装应用Python回环守卫17项HTTP通过，非回环尝试0。可选离线Windows x64 CPython3.12轮包在中文/空格目录实际解包校验31个SHA，确认运行锁一致、重复启动复用及目标平台无索引dry-run；启动脚本和归档拒绝不匹配/篡改/非法路径并保留已有文件。没有实体Windows执行，Linux首次安装使用PyPI。

最终完整授权包解压后可运行 `python scripts/check_course_evidence.py --manifest` 交叉核验每个文件、公开Git blobs、真实空间数据、模型输出、实验记录、20页PPT和可编辑报告的证据一致性（不是重新跑空间模型）。原始课程全文逐条私有矩阵及学生提交检查清单位于 `docs/private/`。


## P18 实际 Windows CI 暴露的编码兼容修复

P18 通过实际 hosted Windows-latest CI 暴露的 CP1252 默认编码错误补齐跨平台缺口：原P17公开测试收集失败，Ubuntu及前端成功；修复项目源/配置/实验文本I/O显式UTF-8并以.gitattributes锁定运行锁LF、batch CRLF。真实原UTF-8配置使用CP1252明确失败；模拟非UTF-8默认下正控成功，强制ASCII文件文本编码的拓扑子集4/4通过。P18全量61/61真实Python（22.35秒、2警告、0跳过）。最终托管CI实际结果单独记录，公开CI不含完整私有空间数据，不等同实体Windows全应用验收。 再次修复后实际P18全新Linux中文/空格路径首装63.32秒、16项HTTP，回环守卫17项HTTP且非回环尝试0；真实证据 `experiments/published/clean_linux_runtime_p18.json`。


## P19 实际 Windows GeoPackage 句柄兼容修复

P19 实际Windows hosted CI 第二次发现GeoPackage原子替换的句柄问题：P18 Windows 42通过、18预期私有数据跳过、1失败（WinError 32），Ubuntu/前端成功。修复 SQLite 事务结束后显式关闭连接，确保导出、数据构建器及所有同类读取都释放句柄。实际句柄负控证明 sqlite3.Connection 上下文并不关闭；严格关闭时点正控通过；真实源全库独立重建，两连接在替换前关闭、25个原QA字段及新增2个诊断核验、六投影图层全部属性及几何WKB一致；原库哈希不变。新GeoPackage转换器实际复核四个浏览器下载GeoJSON、两分析JSON、严格候选11,096格/6设施/6面和历史F1路线。最终61/61测试（20.45秒、2警告、0skip），实际公开源43通过/18预期skip（2.52秒）。最终hosted CI回执另附，不能当作Windows实体完整私有数据应用通过。 P19再次真正独立Linux中文/空格路径首装60.17秒、16项HTTP，安装后回环守卫17项HTTP且非回环尝试0；实际 `experiments/published/clean_linux_runtime_p19.json`。
