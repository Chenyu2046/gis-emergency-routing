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
