# 项目交付与公共发布边界（2026-12-30）

初次完整授权离线 ZIP：18,198,051 bytes（约 18.2 MB），解压后 49,979,840 bytes（约 50.0 MB），127项条目。最大单个文件为真实 GeoPackage 27,766,784 bytes，未达到 GitHub 常规 50 MiB 警告/100 MiB 拒绝阈值。体积不是限制公开数据的原因。

| 类别 | 原始完整包含量（解压字节） | 公开仓库处理 |
|---|---:|---|
| 源码、配置及说明 | 234,939 | 全部源码已合并主分支，另附公开说明 |
| 已处理地理数据库 | 27,771,136 | 只公开汇总 QA，GeoPackage、真实路段/点位、演示坐标留私有 |
| 五类真实输入 | 12,072,293 | 仅数据来源、许可与哈希，原始图层留私有 |
| 报告、设计及验证记录 | 94,487 | 公开不含内部材料的设计文档、技术报告和汇总日志 |
| PPT 与预览 | 3,560,647 | 实景原始PPT及其地图预览留私有；公开演讲稿及经验证的去地图版11页可编辑PPT（无原地图媒体、带原生表图） |
| 实验与地图截图 | 5,432,701 | 公开去标识实测、纯统计图；实际地图截图与定位ID不公开 |
| 前端构建 | 813,637 | 公开原验证版本的静态编译产物及锁版本第三方许可证/NOTICE；不含真实地图数据 |

## 许可与合规

- OpenStreetMap 数据受 ODbL 1.0 规制，需要归属声明及合适的数据库共享条件；参阅 [OSM版权](https://www.openstreetmap.org/copyright)。
- Copernicus GLO-30 可免费访问，但须按产品规定保留适用署名；参阅 [官方数据及许可](https://dataspace.copernicus.eu/explore-data/data-collections/copernicus-contributing-missions/collections-description/COP-DEM)。
- WorldPop 的具体产品许可见 [官方 API](https://api.worldpop.org/v3/about) 及 [产品 DOI](https://doi.org/10.5258/SOTON/WP00839)，须核对该数据文件的具体许可与署名。
- 依据 [《地图管理条例》第15条](https://xzfg.moj.gov.cn/front/law/detail?LawID=421&Query=)，面向社会公开地图存在审核要求且有特定例外。当前未核验该项目详细路网、设施、危险环境、人口格网组合的公开地图或衍生数据库发布条件是否全部满足。因此不直接把详细地理数据和实际地图图件公开作为仓库文件；源数据开放许可不能自动替代中国地图公开发布条件。
- [GitHub 大文件规则](https://docs.github.com/en/repositories/working-with-files/managing-large-files/about-large-files-on-github)。

项目源码公开不等于项目所有材料自动采用同一许可。本仓库不为原始数据、第三方依赖或学校内部材料重授权，也不声明实际救援可使用。已授权私有 ZIP 原始文件与SHA256：4b24e2710e4c5b1dd7e736e955792390e859dce2012965b6389770276f6c9911。

最新课程专项修订已补充 NetworkX 双拓扑、悬挂边与相交审计、交互灾损通行系数、17/17测试及21项真实浏览器检查、重建图800对复算。新私有完整包随最终验收交付，地图发布边界不变。
