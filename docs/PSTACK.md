# PStack 验收账本（2026-12-30）

每一阶段以可运行产物、独立真值和真实证据为关卡。源码公开；实际研究区路网、坐标、地图截图、实验输出与详细报告在授权私有交付中。

| Gate | 验收条件 | 结果、证据与边界 |
|---|---|---|
| P0 | 冻结研究范围、数据包、设计、手算例和依赖 | PASS：输入包 SHA256 校验、来源/CRS 明确；手算夹具验证方向、阻断、平行边、覆盖去重与接驳。 |
| P1 | EPSG:32648、多源 GPKG、原始 OSM ID、车步双图、连通性、固定需求分母 | PASS：6 个空间图层；69,641 有向边；两图保留孤岛；缺失坡度、边界段、禁行排除与吸附失败记录。完整转向/条件限制不是当前边图的已实现能力。 |
| P2 | 自研 Dijkstra/A*、入/出站服务区、MCLP、阻断隔离，独立核验 | PASS：8 项手算图相关测试；真实 OD 与 NetworkX 独立多重图结果一致；两算法 2,400 配对比较全部一致。 |
| P3 | FastAPI 契约、输入错误、线段点选、并发隔离 | PASS：真实数据接口/场景自动化测试；独立阻断不污染基础图。 |
| P4 | Vue/Leaflet/ECharts 离线操作、封路-绕行-恢复、覆盖及场景对比 | PASS：生产构建成功；真实 Chromium 操作验证（点选封闭、区域封闭、算法/阻抗切换、正反向等时圈、选址、比较），通过全部 15 项记录，外部网络请求 0、JS 异常 0。浏览器端离线不等于所有主机均已安装依赖。 |
| P5 | 比较实测效率、覆盖曲线、阻断情景、归档材料与可复现安装 | PASS（算法/实验/演示）：最终 pytest 14/14；基线与两种模拟闭路策略的真实计算输出已保存。车辆时间 A* P95 反而较慢，未宣称全面提速。Windows 实机、真实灾情、官方容量未验证。 |

## 自迭代记录

1. 首次 pytest 暴露 GEOS 微小边界误差导致等时圈嵌套判断失败；按亚毫米显示容差修复，仅影响展示的多边形，不修改图上可达成本；成功回归。
2. Chromium 首次验证发现 Canvas 图层覆盖使道路点击失效；新增基于投影 STRtree 的最近路段接口，按指定距离点选并重新运行。封闭、绕行、恢复全部成功。
3. 普通模拟封路未使固定覆盖率下降，保留真实零变化记录；另设针对已选择候选接入路段的明确教学压力情景，报告固定选址与重选址真实差异，不冒充实际滑坡/洪水。
4. Playwright 公共浏览器下载受网络限制，改用可用的 Chromium 运行时进行真实无外网依赖验证，保留日志。
5. 扩展出站服务区浏览器测试暴露“大图先线网络 union 再 buffer”超时；改为对可达线几何先缓冲、向量化 dissolve（四象限采样参数），真实医院 5/10/15 分钟服务区计算 5.73 秒（单次服务函数计时），正反向图成本不变，完整重测通过。
6. 最终完整自动化测试 14 passed（2 条依赖警告），真实数据测试未 skip。重建命令及检查方式见 README；独立重新生成 GPKG，重建 QA 的全部字段逐项与原图一致，原始实验数据库未被覆盖。详细原始结果归档在私有交付。

## 课程验收索引

| 要求 | 实现 | 证据（私有文件路径） |
|---|---|---|
| 五类真实数据、投影、拓扑 | pipeline/build_data.py, rules.py | data/raw/metadata.md, data/processed/graph_qa.json |
| 道路长度、等级、地形及模拟阻断，距离/时间、多方式 | backend/app/core/graph.py | config/model.json、graph QA、test_topology.py |
| 自主双算法效率对比 | dijkstra.py, astar.py | experiments/outputs/benchmark.csv, benchmark_summary.json, environment.json |
| 服务区、方向、截断 | isochrone.py | test_toy_graph.py, e2e-expanded/03_isochrone.png |
| 最大覆盖候选选址、人口去重 | mclp.py | coverage_curve.json, e2e-expanded/04_siting.png |
| WebGIS 与模拟灾损对比 | frontend/src/App.vue, FastAPI | browser_checks.json、e2e 截图、scenario_results.csv |
| 实训报告与答辩 | docs/private/ | 实际报告、演示流程、答辩材料 |

真实地图数据未在公共仓库发布。该系统为教学原型、不用于真实救援。
