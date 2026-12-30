# 验证口径与复现方法

## 已完成测试

2026-12-30 在 Linux x86_64、Python 3.12.16 的开发环境、固定数据版本上执行：

- pytest：14 passed，2 warnings；覆盖手算图、规则、拓扑、真实图及 API。
- 真实数据算法：两个模式，各 100 个分层 OD，距离/时间指标，正常 5 次重复，模拟封路 1 次重复；总 2,400 对、4,800 次搜索，Dijkstra/A* 可达与最优成本一致。另有独立 NetworkX MultiDiGraph 核验。
- 生产前端构建及真实 Chromium：实际控件/地图路段和多边形阻断、恢复、距离/Dijkstra 切换、3 档出站及入站服务区、3 处候选选址、情景对比、步行模式；外部网络请求与页面 JS 异常均为 0。
- 计时仅搜索过程，不是 REST 接口或浏览器端到端时延；基线车辆时间 A* 的 P95 大于 Dijkstra，不能推导 A* 在所有条件都更快。实际计时受机器负载、图结构和空间启发式影响。

执行 README 的测试/实验命令后，本地输出与私有交付包含原始证据。真实数据不随公开源码发布。若没有导入原始包，真实数据测试必须明确跳过，不宣称真实场景验收成功。

## 未验证或非范围

Windows 原生主机尚未现场运行；首次安装 Python 包需要联网，随后本地地图与分析不需要外网。路网为静态、保守边级规则模型，不完整实现转向/条件限制。人口、坡度和风险代理、速度/阻断均有数据或建模限制；候选避难所不是官方设施名录，未验证容量、安全性或入口。

## 课程专项最终回归
17 passed（2 warnings，22.18秒），真实数据未跳过。实际 Chromium 21 项记录全部通过。真实物理段系数0.5时，指定OD估计时间由561.6327644988661增至562.0871817402915秒，实际关闭该路段后增加90.02976856896953秒；解除恢复。扩展输入、无向拓扑、数据重建的独立证据见 experiments/published/course_*。原始五重复2400对实验仍为前一阶段效率实测，搜索算法核心未改写。

## 深度迭代验证
- 30 passed / 2 warnings / 23.16s，含全部有真实数据条件测试、8个合成多重图的独立路径与阈值验证、贪婪反例、真实API非法请求及18并发请求隔离、交付哈希负控。最终真实 Chromium 27项检查记录、0网络外联及JS异常。
- 真实 `sensitivity.json` 中24个k和阈值组合，九组小k穷举25419组合与贪婪一致、六种速度损伤状态双算法一致；并不宣称贪婪一般最优。
- NASA COOLR 可选只读历史参考数据3条，1km一条显示误差圈，25/50km两条不定位，零权重改动。
- `windows_wheel_resolution.json`：在 Linux 以 Win x64 CPython 3.12 目标进行 pip dry-run，19个锁定顶层依赖可解析出53个候选wheel（18个win_amd64，跨平台环境标记仍可能差异）。没有实际 Windows 安装或运行，不声称已通过 Windows 真机测试。
- 完整报告、20页私有答辩PPT与真实GIS图件由授权私有包交付；公共版可编辑20页PPT不含真实地理媒体。

公开源码 CI（若仓库支持 GitHub Actions）：Linux/Windows 两平台执行无私有数据测试，另前端构建；缺少授权数据测试的 skip 明确报告。不能据此代替私有完整包的 Windows 真机运行。

## P7 最终实测局部关卡
实际完整私有数据33项测试全部通过（23.45s，两依赖警告，无skip），34条真实Chromium操作记录均通过、0对外网络请求、0JS异常。源地形栅格和两个本地PNG经哈希和投影判定后显示；34条记录包含异常点选、多边形自交撤销和高k完整覆盖统计。静态层三组AB/BA/AB配对、同库语义一致，冷启动Python回环守卫的11个真实HTTP请求均通过。记录见 experiments/published/runtime_p7.json, offline_cold_p7.json, endpoint_gap_summary.json。此守卫仅覆盖Python应用出站，不是OS网络断网或真实Windows现场安装，首次依赖安装仍需要网络。

## P8 模型误差与课堂依赖
完整模型敏感性及边权复算见 experiments/published/model_uncertainty.json。原路网实际GPKG的SHA未变；21,423实际物理段投影长度与测地差最大0.02146%，不是原始OSM定位误差。两模式69,641边权数值复算完全一致，30m坡度复采样结果全同；1段缓冲边界和精确距离差异单独保留。可选Windows离线轮包全部官方PyPI SHA/RECORD/Win64标签与Windows依赖闭包核过，离线 pip dry-run 成功，Windows Native未实机。前端部署可使用分离运行依赖锁。

- 真正干净Linux首装复验：新venv、无原始数据及开发包、仅13直接运行锁，实际安装31运行包（另pip），launch脚本约66.15秒达到ready、pip check PASS、10项真实HTTP结果保持基线/绕行/覆盖。首轮实际发现shell引号错误并修复后重验通过；见 experiments/published/clean_linux_runtime.json。仍不能冒充Windows实机。

## P9 真实优化与导出复核
- 实际完整真实数据 `43 passed, 2 warnings in 22.52s`，Node前端6/6，Chromium生产构建43项记录，0站外网络、0页面错误。
- 同一真实GPKG的7对独立进程等时圈视觉优化，网络输出精确一致；几何展示首对各级1cm相互包含，全部对称差比例最大1.06×10^-6。六级中位41.47→10.58秒、峰值823.3→479.3MiB；未压缩WKB变大约22%。实际HTTP单臂gzip体21.15→7.89 MB，P9解码25.78MB反而增大；不声称生产SLA。
- 实际4份浏览器下载GeoJSON投影到GeoPackage、SQLite和每层EPSG验证，独立复算路线6582.722579m、3级面积、全部11,096格的固定分母及7.2697%覆盖；高k统计导出没有伪造面。另真实2份JSON核对模拟阻断和比较。结果及复核脚本见 experiments/published/export_gpkg_verification.json 与 experiments/verify_exported_results.py；具体空间输出私有。

- 重复和P8相同的4客户端60周期720实际HTTP混合负载，P9全部与本阶段空闲输出语义匹配并回归原路线。P8总时长167.11秒，P9 176.99秒（单次观测约+5.91%）；围堵路线P95 654.68→859.64ms，基线路线P95 396.62→561.03ms，不能声称全量吞吐或一般路径延迟改善。极限六级请求41.88→13.29秒，响应体21.15→7.89 MB（P9解码25.78MB）；整个混合+极限阶段观测峰值930.53→675.59MiB，8秒静置后876.28→549.53MiB。P9混合期间首尾四分位采样窗RSS中位469.78/478.25MiB，不能由一次有限时长运行推断长时间无泄漏；高k37/60分钟完整统计仍实际得到97.2157%覆盖。完整证据为 experiments/published/endurance_p9_long.json，与此前P8相同业务场景但展示几何经有界优化，不做性能SLA保证。

## P10 完整独立源与覆盖结果、真实状态负控
- independent_source_audit.json：源人口全部11,096格ID/权重/几何、47 POI、207,981,340点对节点穷举。
- independent_coverage_oracle.json：独立SciPy反向图4场景×5阈值×37×11,096=8,211,040布尔，504,154可覆盖对时长最大差0秒，独立选择/增益/分母全部相同。
- browser_state_regression_p10.json：P9三项真实负控与P10三项真实正控，0外网/JS错误；主链43真实Chromium记录、前端7/7、真实Python43/43 (26.20秒,2警告,0skip)。另实际新导出GeoJSON/JSON转换复验，见 export_gpkg_verification_p10.json。

## P11 真实水体参照与全功能回归
- 实际 JRC 2024官方源固定完整瓦片SHA，原生WGS84裁剪/UTM30m/显示PNG实际两次重生成逐SHA一致；独立21,423道路环境邻近统计与私有UTM GeoPackage读回验证。原生产GPKG SHA不变，历史水体不代表灾害概率。
- 45项真实Python（28.37s、2依赖警告，无skip）、7前端单测、47项真实Chromium主链另3项状态专项；全部站外/JS异常0，实际四GeoJSON/二JSON重新校验。新增真实JRC PNG SHA、归属、图例、风险叠加/关闭及412px布局；原指标保持。

- 最新P11在真正新Linux x86_64 CPython3.12环境中再次从公共PyPI实际安装精简运行依赖31个包（另pip），无复用开发环境、无原始全量空间数据、无pytest/httpx/osmium/Playwright/制图开发依赖；约67.12秒到健康状态，pip check 无坏依赖，11项实际HTTP含新增JRC本地PNG、正常/绕行/等时圈/选址全部通过。文件见 experiments/published/clean_linux_runtime_p11.json。未在Windows实体上执行，首次Linux依赖安装使用网络；本地运行与地图仍离线。
