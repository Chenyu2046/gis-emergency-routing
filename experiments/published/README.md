# 公开实验数据（真实实测的去标识导出）

这不是随机合成的示例数据。保留 2026-12-30 实测 2,400 对搜索（每对 Dijkstra 和 A* 各一次）的可达性、最优成本、节点扩展、耗时、模式、阻抗、情景、分层和重复号。benchmark_anonymized.csv 从原始 CSV 唯一删除真实节点 u/v 和精确直线距离 straight_m，以各模式内稳定的匿名 sample_id 标记同一 OD；不改动测量值。原始路线节点、实际封路/候选 ID、坐标与地图截图仅保留授权的私有离线包。覆盖曲线和情景 JSON/CSV 只删除 selected、segment_ids、fixed_facilities、reselected_facilities、simulated_access_fac_id 等定位字段；汇总测量与原始实验完全一致。

复现实测命令见仓库 README。首次验证、最终浏览器扩展验证、出站单次服务函数计时、pytest、独立重建QA，以及生成图表均按实际结果记录。不得将教学模拟当作真实灾害记录；人口是模型估计，候选不是正式避难场所。

## 深度迭代证据（2026-12-30）
- `final_pytest.txt`：30/30，真实数据未skip；`final_browser_checks.json`：27项真实浏览器记录，0外网/JS错误。
- `sensitivity.json`：24个真实覆盖格、25,419个穷举组合（9组小k全等最优）、6种灾损系数。所有输出为非定位统计，不公开原始道路与设施IDs。
- `windows_wheel_resolution.json`：19项锁定依赖的Win64 CPython3.12目标wheel dry-run解析通过（53个候选）。未在Windows安装或运行。
- NASA历史报告的非空间可公开统计与源入口见 `docs/official_data_review.md`；详细坐标单独留私有授权包，无需网上地图即可分析。

## P7 追加（实测）
- `final_pytest.txt` 与 `final_browser_checks.json` 更新为33/33与34条记录，原阶段为历史结果。
- `runtime_p7.json`：同源数据库AB/BA/AB三对，静态GeoJSON及完整等时圈语义全一致；路线中位数轻微回退，不作全部加速声明。
- `endpoint_gap_summary.json`：真实非边界度1节点0.5/1/3/5m邻近非关联物理段的聚合诊断，不自动连线、不公开坐标与ID。
- 合成7节点手算图见 `docs/hand_calculation.md`，不是实际研究区道路。

## P8 新实测证据
- `model_uncertainty.json`：真实空间投影误差/坡度复采样/边权重算、缓冲阈值边界差异，实际240对OD模型反事实和6组接驳假设敏感性；非现场观测值。
- `windows_runtime_wheel_verification.json`：真实下载31个Win64 CPython3.12 wheel并核对官方PyPI SHA、内部RECORD、兼容标签与独立Windows依赖标记闭包；单独离线运行依赖包不公开，目标--no-index dry-run不等于Windows实体安装。

- `turn_restriction_audit.json`：实际唯一no_u_turn正权互逆环的源/生产图独立审查，真实480次搜索及440可达路线的验证；不是一般转向法规。
- `endurance_p8.json`：4客户端10周期120次真实HTTP混合请求，均与空闲基准语义等值；额外37候选60min统计、60min单级等时圈均实际通过，资源峰值与负载耗时如实记录。

- `endurance_p8_long.json`：4客户端60轮720真实HTTP请求、167.106秒，语义完全一致且基线不变；六级最大阈值真实正确但41.88秒/21.15MB/峰值930.53MiB，保留这个负向极限几何事实。

- `clean_linux_runtime.json`：真正新venv从PyPI安装精简运行依赖、实际launch和10个HTTP；独立证明演示不依赖已有开发环境或原始数据。

## P9 验证
- final_pytest.txt 43/43真实Python（两警告、无跳过）及6/6前端单测；final_browser_checks.json 43条真实操作记录，0站外/JS异常。
- isochrone_geometry_ab.json：3+2+2七对独立进程，实际网络完全一致、近似显示面差异有量化边界；保留未压缩WKB增长的负向事实。
- http_geometry_p9.json：同一GPKG、真实P8/P9 HTTP对照，协商压缩且解码语义相同，分别记录 wire 和 decoded 大小。
- export_gpkg_verification.json：实际本地下载并独立复算4个GeoJSON/GPKG及2个JSON；仅聚合与SHA，不公开地理内容。
- endurance_p9_long.json：同样720真实混合业务，语义一致；极限六级耗时/峰值/静置内存下降，但混合总时长与路线尾延迟回退，保留负向事实。

## P10 验真
- independent_source_audit.json：独立逐像元及47设施源核对，207,981,340次实际Euclidean点到节点穷举；吸附与接驳全一致。
- independent_coverage_oracle.json：SQLite独立读取+SciPy逆邻接，8211040候选-需求判断全同，504154可覆盖时长差0；独立贪婪四种k，并保留D模拟限制。
- browser_state_regression_p10.json：3个实际P9旧结果问题先复现后修复，P10同真实操作3/3；主链43、前端7/7、Python43/43；export_gpkg_verification_p10.json对新导出复核。

## P11 真实历史水体参考
- water_reference_audit.json：实际官方JRC 2024频率瓦片、真裁剪/30m UTM、21,423段 vs历史水体像元面与75 OSM水系，50/120m邻近比较；非洪水危险度，不改原生产数据。
- water_reference_rebuild.json：从同一已实际下载验证的完整官方源独立复做，原生裁剪、UTM栅格、显示PNG SHA全部一致。
- clean_linux_runtime_p11.json：实际最新干净Linux运行锁31包、67.12s首次安装到ready、11本机HTTP含JRC；无开发包及原始数据，非Windows实机。
