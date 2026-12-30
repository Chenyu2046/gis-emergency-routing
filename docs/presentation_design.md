# 20页答辩PPT设计与证据说明

## GitHub 技能与视觉依据（实查，2026-12-30）

- [Anthropic skills: pptx/SKILL.md](https://github.com/anthropics/skills/blob/main/skills/pptx/SKILL.md)：公开技能中关于单页主要信息、分层排版、设计意图、色彩与字体、实际渲染QA。参考原则，不下载运行陌生脚本。
- [JetBrains skills: slides/SKILL.md](https://github.com/JetBrains/skills/blob/main/slides/SKILL.md)：公开的 slide 技能范式，来源说明与 OpenAI 旧版 skill 相关。参考原生图表/表格、明确尺寸、字体、逐页渲染复验。实际使用当前已安装的官方 Presentations/Artifact Tool 技能；不宣称已读到无法访问的历史 OpenAI 源文件。
- [Esri ArcGIS Dashboards: Designing Effective Dashboards](https://www.esri.com/content/dam/esrisites/en-us/events/conferences/2022/midwest-uc/arcgis-dashboards-designing-effective-dashboards.pdf) 第6、12页：中心地图与简洁指标、一屏内层级清晰、低饱和度背景及高亮。
- [Esri Emergency Management: Prepare, Respond, Recover](https://www.esri.com/content/dam/esrisites/en-us/events/conferences/2020/imgis/137-emergency-management-prepare-respond-recover.pdf) 第10页：深色应急调度界面、高亮核心状态与路径，与浅色研究分析页形成对比。
- [Esri Santa Cruz County SAFER 应急应用案例](https://www.esri.com/en-us/lg/industry/public-safety/stories/how-santa-cruz-countys-safer-app-enhances-emergency-response)：中心地图与状态指标、前后对照的视觉思路。
- [kepler.gl Map Settings](https://github.com/keplergl/kepler.gl/blob/master/docs/user-guides/m-map-settings.md)：并列地图/图层的对照思路。以上资料仅用于视觉研究；没有复制第三方演示页或素材。

## 本项目设计与内容

16:9、20页，深墨色封面与结尾、低饱和绿灰正文、高对比青色主题、橙红风险和变化，中文 Noto Sans CJK SC。章节叙事为研究任务→多源数据与拓扑→四类自主算法→四层实现→实际实验和验收。尽量使用可编辑文本、原生图表、原生表格与几何示意，原始数值来自固定的真实计算证据，所有负结果/假设均保留。私有版地图使用 `experiments/presentation_maps.py` 渲染真实授权经纬度源、已有实际Chromium生产界面截图；公共版用明确标注的非地理原理示意替代，不公开实景地图、路线ID/点位或个人资料。

演示脚本源 `docs/presentation_build.mjs`；它以项目根目录和实际结果文件为输入，需合法可用的官方 Artifact Tool 运行时、对应 helper 和 CJK 字体。仅在开发者需要重新生成时使用；普通用户直接打开已经导出的 PPTX，不需安装 Node。所有关键比例、计数、路径与日期均可在 `experiments/published/` 的去标识参数和私有 `experiments/outputs/` 的明细复核。正式上台前按学生真实姓名、组内实际分工和教师要求填写，不伪造贡献。

P7复现：从项目根目录确保安装/可解析相应公开可用的演示文稿authoring runtime，再将环境变量 PRESENTATION_HELPERS 指向该安装提供的 artifact_tool_utils.mjs。运行 node docs/presentation_build.mjs --private（私有数据/图件必需）或 --public；随后运行 docs/normalize_chart_workbooks.py，使用支持PPTX原生图表/表格的结构与布局验证器、逐页渲染复核。作者工具不属于WebGIS运行依赖。P7最终20页、4原生图表、3原生表格、20页讲稿；私有9媒体，公开0实际地理媒体。


P15 展示设计复验：沿用官方 GitHub slide skill 与三栏GIS仪表盘、现代信息图的布局参考（见上），使用真正本机生产UI及独立USGS历史来源投影图，非套模板伪造。第17页与第20页为真实实测值，未虚构图表；四原生图表及三原生表格逐值验证，全部20页带讲者备注；公开版无真实地图媒体。第15页突出实际F1模型结果与“非实际封路”边界。 

P17逐项读取实际结果与报告/PPT原生XML，核对关键数值、原生表格与20页备注；最终再次逐页渲染。

P18真实Windows CI发现系统编码差异并修复，第20页和报告最终测试数字统一更新为61。来自真实回归，不提高虚构验收数字。

P19保持61项真实测试，并新增Windows真实句柄错误因果解释于第20页备注，演示数字及实际GIS截图不变。
