# 复盘建议索引（BACKLOG）

> 用途：跨会话累积「对 skill 的改进建议」，作为**统一审查的唯一入口**。审查时只读本页，逐条处置。
> 这里是候选清单，不是现行规则——未标「已实施」的条目不得当作 skill 的约定。
> 每条详情的证据、触发条件与具体改法在 `docs/retro/<日期>-<主题>.md` 里。

## 状态取值

| 状态 | 含义 |
|---|---|
| 待审 | 已记录，尚未决定 |
| 采纳 | 决定实施，尚未改动 |
| 驳回 | 不实施，详情文件里写了理由（保留以防重复提） |
| 延后 | 认可但排到后续批次 |
| 已实施 @commit | 已落地，附提交号 |

## 待审清单

| ID | 一句话 | 目标 | 类别 | 严重度 | 状态 |
|---|---|---|---|---|---|
| R-20261122-01 | `validate_model.py` 增加 5 类占位符静态检查 | `model-designer/scripts/validate_model.py` | automated checks | 高 | 采纳（2026-11-25 判据修正：`PH_AT_LINE_PAIR`→`PH_AT_ILLEGAL_SPAN`；引擎收紧立 [LINK #13](https://github.com/randyliuyc/LINK/issues/13)） |
| R-20261122-02 | 新增 `references/aiaction-authoring.md`，按分支写 AI 调用写法 | `model-designer/references/` | navigation | 高 | 采纳（2026-11-25；R-14 挂入该文件） |
| R-20261122-03 | 环境事实（字典模型可用性、登录用户来源、script_type 约定）需要沉淀位置 | `model-designer/references/environments.md` | information access | 中 | 采纳（2026-11-25 从简版；`model dict` 报错兜底=SYSTEMCODE/30 三参调用，不走 SQL 反推） |
| R-20261122-04 | 工作流补「AI 调用」作为阶段 0 的第五个目标分支 | `model-designer/SKILL.md`、`references/discovery.md` | navigation | 中 | 采纳（2026-11-25） |
| R-20261122-05 | 补 `tableData` 批量行写入的实测结论 | `model-designer/references/endpoints.md` | tool economy | 中 | 采纳（2026-11-25 方案替换：JSON 打包进 rowData 单字段 + 服务端 OPENJSON 展开，写入 aiaction-authoring.md，tableData 实测待办撤销） |
| R-20261122-06 | `USAGE_SCRIPT` 对 SCRIPT=1/2 的告警降级为 info 或按环境约定判定 | `model-designer/scripts/validate_model.py` | coding standards | 中 | 采纳（2026-11-25：合法域=eModelScriptType 0~4，越界 error，1/2 降 info） |
| R-20261122-07 | 为 AI-only 模型提供精简版任务书模板 | `model-designer/references/discovery.md` | tool economy | 低 | 采纳（2026-11-25） |
| R-20261122-08 | 补「编号不在 `eModelAttachNum` 表内」的处理规则 | `model-designer/SKILL.md` | coding standards | 低 | 采纳（2026-11-25） |
| R-20261122-09 | `SKILL.md` 顶部「传输安全」段下沉到 references | `SKILL.md` | no-ops | 低 | 驳回（2026-11-25 已过时：仓库与部署副本均无该段） |
| R-20261122-10 | 验收断言模板补「测试数据清理与回查」 | `model-designer/references/discovery.md` | automated checks | 低 | 采纳（2026-11-25） |
| R-20261122-11 | 模型族发现缺「查存量模型族」入口（清单模型先于 tools search） | `model-designer/SKILL.md`、`references/discovery.md` | navigation | 高 | 采纳（2026-11-25；补充：SEARCHLIST/10 各环境均有，无条件先查，params 见处置记录） |
| R-20261122-12 | validate 增加 `SQL_CTE_LEADING`（CTE 前置分号）检查 | `model-designer/scripts/validate_model.py` | automated checks | 中 | 采纳（2026-11-25） |
| R-20261122-13 | 新增 `references/sql-pitfalls.md`（bit 聚合等运行期陷阱） | `model-designer/references/` | navigation | 中 | 采纳（2026-11-25） |
| R-20261122-14 | 补「动作模型执行行为」（data=1、中断续跑、禁并发） | `model-designer/references/`（aiaction-authoring.md 内） | information access | 中 | 采纳（2026-11-25，并入 R-02 文档） |
| R-20261122-15 | `tlk call` 增加 `--head/--columns/--count` 精简输出 | `scripts/tlk.py` | tool economy | 中 | 采纳（2026-11-25） |
| R-20261122-16 | 补「表内编号但语义不符」的处理规则 | `model-designer/SKILL.md` | coding standards | 低 | 采纳（2026-11-25 定性修正：段语义只约束附加模型，主模型不受限） |
| R-20261122-17 | 任务书门禁与「用户已确认设计文档」场景的衔接 | `model-designer/references/discovery.md` | tool economy | 低 | 采纳（2026-11-25） |

## 复盘文件

| 日期 | 主题 | 文件 | 条目 |
|---|---|---|---|
| 2026-11-22 | 项目状态报告 AI 维护模型设计（model-designer） | [`2026-11-22-model-designer.md`](2026-11-22-model-designer.md) | 10 |
| 2026-11-22 | 海关核销 BROSCVF 模型设计与落库（model-designer） | [`2026-11-22-cvf-models.md`](2026-11-22-cvf-models.md) | 7 |
