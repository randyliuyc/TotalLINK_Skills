# 复盘：项目状态报告 AI 维护模型设计

> 复盘对象：2026-11-22 晚，用 `model-designer` 设计并落库 `LINKFORM.TLPSR#100/#101`（项目状态报告表头/明细的 AI 维护模型）全过程。
> 基线仓库 HEAD `dd8a7fa`，实际部署副本 `~/.workbuddy/skills/totallink-base`（与仓库差异：仓库多 `references/errors.md`、`tests/`）。
> 说明：本文是复盘快照，记录当时的观察与建议。条目状态以 `BACKLOG.md` 为准；采纳后回填到文末「处置记录」。

## 一、过程概要

单条链路走完：`SEARCHLIST/1` 查模型族 → 导出 `BH#10`/`BL#10` 作骨架 → 落任务书 → 生成两个 XML → validate → import → AIAction 端到端验证 → 清理测试数据。

结果：8 条工具（`#100`/`#101` × type 0/1/2/3）注册成功，14 行明细与表头增删改全部实测通过，测试数据清理后报告数回到 229。

代价：**写脚本的语法问题完全靠真跑发现，来回 6 轮**（生成 → import → call → 报错 → 改 → 再 import）。每次调用还叠加服务端 20–30 秒降速。

## 二、建议条目

### R-20261122-01 `validate_model.py` 增加占位符静态检查

- **目标**：`model-designer/scripts/validate_model.py`
- **类别**：automated checks ｜ **严重度**：高
- **现象与触发条件**：validate 现有约 90 个诊断码，覆盖 XML 结构、`{N}` 参数、CubeSetting、H5 族、SQL 别名，但对 `#`／`@` 占位符零校验。写脚本时的 5 类错误全部漏到运行期才暴露。
- **证据（本次实测）**
  - `IF ISNULL(@LINTYP,'')='' SET @LINTYP='WOD';` 被改成 `IF ISNULL(LINTYP = 'WOD';`，报「`;` 附近有语法错误」。【2026-11-25 审查修正定性】非作者写法问题，是引擎机制：`@列名@` 本是合法占位符（行数据列替换，`SysDataModel.vb:6157-6158/6180`），未匹配清理正则 `\@.+?\@` 不校验跨度内容（`GlobalFormula.vb:44-45`），`--LINKAUTOREPLACEEMPTYCOLUMNS` 开启时把 `@LINTYP,'')='' SET @` 整段清空（:708-713）。正则收紧已立 LINK issue [#13](https://github.com/randyliuyc/LINK/issues/13)。
  - `LEFT('#CURPHA#',1)='#'` 里落单的 `'#'` 与下一个占位符配对，导致后续 9 个列表达式全部被吞，报「`END` 附近有语法错误」。
  - `LIKE '#%#'` 中的 `#%#` 被当成名为 `%` 的占位符替换成空串（实际生成 `LIKE ''`）。
  - `0#DOCLIN#` 在 rowData 未传 DOCLIN 时留下字面量，报「非布尔类型表达式」。
  - 未传 CLIENT 时 `CASE WHEN '#CLIENT#'=''` 判不出「未传入」，首版会把字符串 `#CLIENT#` 写进库。
- **建议改法**：新增 5 个检查码，均为纯文本扫描，不依赖数据库。

  | 检查码 | 判据 | 级别 |
  |---|---|---|
  | `PH_HASH_ODD` | 按 `#…#` 顺序扫描，存在无法配对的 `#`，报告残留片段原文 | error |
  | `PH_NAME_ILLEGAL` | `#…#` 内不是合法标识符（`#%#`、含引号或空格） | error |
  | `PH_AT_ILLEGAL_SPAN`（合并原 `PH_NAME_ILLEGAL`） | `@…@`/`#…#` 跨度内含空格、引号或 SQL 语法字符即报（2026-11-25 审查修正：原「同行 ≥2 个 `@`」计数判据会误报合法的 `@列1@…@列2@`，改为跨度内容合法性检查） | error |
  | `PH_NUM_PREFIX` | `0#列名#` 形式，提示改用 `CASE WHEN ISNUMERIC('#列#')=1 THEN CAST(...) ELSE 0 END` | warning |
  | `PH_UNGUARDED_ROW` | AI 模型（DMUsage 含 `SCRIPT=1/2`）里出现 `N'#列#'` 且同行无 `CHAR(35)` 或 `ISNULL` 守卫 | warning |

- **影响面**：只增不减诊断码；`PH_NUM_PREFIX`、`PH_UNGUARDED_ROW` 要确认对 640 个存量语料不产生大批新告警，必要时按 `--env` 或模型类型分流。
- **验收方式**：`tests/test_validate.py` 各补一组正反例（含本次 5 个真实故障脚本片段）；`pytest` 通过；用现有语料全量跑一遍确认告警增量可解释。

### R-20261122-02 新增 `references/aiaction-authoring.md`

- **目标**：`model-designer/references/`，并在 `SKILL.md` 工作流第 4 步加 pointer
- **类别**：navigation ｜ **严重度**：高
- **现象与触发条件**：`references/` 13 个文件里，`linkDMAIAction` 仅 `endpoints.md:11` 一句（「scriptType=0 只执行 SEARCHSELECT」）；`@列名@` 的三处记载（`placeholders.md:72`、`fb-page-families.md:75`、`runner-behavior.md:100`）全部框在 FB／运行器语境。AI 调用链路的四条约束在任何文件都查不到。
- **建议改法**：按分支组织四节——查询（`{N}` 参数、输出列与 CubeSetting 对齐）、新增（`#LINKDOCNUM(,规则码)#` 取号、必填守卫）、修改（部分字段更新、`CHAR(35)` 判据、只 UPDATE 不隐式建单）、删除（单号或行标识定位、级联顺序）。每节附一个可复制的最小脚本与本次真实反例。
- **影响面**：新增文件，不改现有正文；`SKILL.md` 只加一行 pointer，trigger 写「目标环境含 AI 调用」。
- **验收方式**：按文档写出的脚本能通过 R-20261122-01 新增的检查；用本文 §二 的 5 个反例做回归样例。

### R-20261122-03 环境事实需要沉淀位置

- **目标**：`model-designer/references/environments.md`（或 skill 支持的项目级环境档案）
- **类别**：information access ｜ **严重度**：中
- **现象与触发条件**：三个环境事实只能写进项目侧 `MEMORY.md`，skill 层无落点，换项目会重踩。
  - `model dict` 依赖的 `SYSTEMCODE/30` 在该环境返回 HTTP 500；`tools search "表结构"` 检索为空；错误提示的兜底路径（③「请用户开放该功能」）没有覆盖「走 SQL 反推列清单并标注推断」这条。
  - `#LOGIN_USER#` 实际解析为 `RANDY.LIU`，而 `SYSINFOMATION/220` 的 `USR` 是池账户 `TotalLINK`——两者不同名，排查额度问题时会误导。
  - 本环境 `DMUsage.SCRIPT` 实际用 `0/1/2/3`（TLDTRP、TLPBR、TLPSR 一致）。
- **建议改法**：定义环境档案的字段集（连接码、字典模型可用性、登录用户来源、script_type 约定、日期空值表示），由 validate 与任务书模板读取；`model dict` 的 500 提示补一条 fallback：「搜索为空即该环境未开放，改用现有模型 SQL 反推列清单，并在任务书标注『推断』」。
- **影响面**：新增文档与配置项；不改变现有模型行为。
- **验收方式**：换到一个未配置的环境，按档案流程能一次问清所需事实，不再逐项试错。

### R-20261122-04 工作流补「AI 调用」分支

- **目标**：`model-designer/SKILL.md`（阶段 0）、`references/discovery.md`
- **类别**：navigation ｜ **严重度**：中
- **现象与触发条件**：能力组是 ①列表 ②FB表单 ③编辑 ④新增删除 ⑤动作 ⑥参数 ⑦图表，AI 调用只在 L3-2 一句「是 → SEARCHSELECT 必须参数自洽」。本次模型是 AI-only（无 H5、无动作、无防呆），在能力组里几乎无处安放，任务书 §6「界面形态」只能写「全空」。
- **建议改法**：阶段 0 的「这个模型给谁用」增加第五个目标「AI 调用」，作为独立分支写明：模型族构成（主模型 + 无 500 伴生）、H5 族留空、写脚本适用 R-20261122-02 的约束、验收走实测而非设计态运行。
- **影响面**：只改分支判定与模板，不影响现有 FB/APP 路径。
- **验收方式**：再遇到 AI-only 需求时，任务书 §2/§6 不再出现大面积空项。

### R-20261122-05 补 `tableData` 批量行写入结论

- **目标**：`model-designer/references/endpoints.md`
- **类别**：tool economy ｜ **严重度**：中
- **现象与触发条件**：本次 14 行明细串行发了 14 次 `linkDMAIAction`。`--table-data` 参数存在，但文档未说明 AIAction 是否支持一次提交多行、上限多少、与 `rowData` 的优先级如何。批量明细（状态报告、BOM）是常态场景。
- **建议改法**：实测单行 / 多行 `tableData` 的行为，把结论与示例写入 endpoints.md 的 AIAction 一节。
- **影响面**：纯文档；若支持批量，任务书与 DMUSAGE 的写法约定需同步。
- **验收方式**：一次调用写入 ≥3 行，查询结果与逐行写入一致。

### R-20261122-06 `USAGE_SCRIPT` 告警降噪

- **目标**：`model-designer/scripts/validate_model.py`
- **类别**：coding standards ｜ **严重度**：中
- **现象与触发条件**：`SCRIPT=1/2` 报 warning「不在样例取值 0/3/4 内」，但本环境 TLDTRP、TLPBR、TLPSR 三个模型的 AI 工具全部以 1/2 注册且工作正常（本次 8 条工具均可见可调用）。语料无此项 ≠ 平台不支持。
- **建议改法**：把该诊断降为 info，或按 R-20261122-03 的环境档案判定；措辞改为「语料未见此取值，若本环境约定为 0/1/2/3 可忽略」。
- **影响面**：仅诊断级别与文案；若降级，需确认没有真实错用被掩盖（例如 SCRIPT=7 这类非法值仍应 error）。
- **验收方式**：validate 三个现有 AI 模型，warning 归零且无新增 error。

### R-20261122-07 为 AI-only 模型提供精简任务书模板

- **目标**：`model-designer/references/discovery.md`
- **类别**：tool economy ｜ **严重度**：低
- **现象与触发条件**：现有任务书模板为 FB/APP 设计，§6 界面形态、H5 克隆来源、JS 钩子对 AI 模型全是空项。本次产出约 5000 字任务书、6 个澄清问题，有效信息不到一半。
- **建议改法**：增加「AI 调用」精简模板：目标与连接、模型族与 script_type 分配、列清单、参数表、写脚本约束、验收断言（含实测步骤）。
- **影响面**：新增模板分支，原模板不动。
- **验收方式**：同类需求的任务书篇幅与澄清问题数明显下降，且不缺决策项。

### R-20261122-08 编号不在编号表内时的处理规则

- **目标**：`model-designer/SKILL.md` 硬规则 1 附近
- **类别**：coding standards ｜ **严重度**：低
- **现象与触发条件**：用户指定 `#100`，但 `eModelAttachNum` 只定义 0、1~10、11~20、21~30、31~40、41~50、61~70、81~90、121~130、141~150、161~170、181~190、201~220、221、301、302、404、500、501~520、601~650、700~999、1000、1001~1020、1021、1501~1520、1521、1522、2000、2021、2041。硬规则只要求「向用户索取并附语义」，未规定表外编号如何处理，本次由 agent 临时判断（拆成 100 表头 / 101 明细并请用户选）。
- **建议改法**：补一句规则——表外编号按「独立 AI 工具身份」登记，不套附加模型语义；任务书 §1 注明该判断，避免后续被误认为 500/1000 一类的伴生模型。
- **影响面**：仅规则表述。
- **验收方式**：下次遇到表外编号时判断一致，无需再问。

### R-20261122-09 `SKILL.md` 顶部「传输安全」段下沉

- **目标**：`SKILL.md`（现 154 行）
- **类别**：no-ops ｜ **严重度**：低
- **现象与触发条件**：「默认 HTTP 明文、token 随请求体明文传输」段落每次运行都进入 context，本次对行为无影响（地址由用户给定、内网环境）。
- **建议改法**：移到 `references/environments.md`，`SKILL.md` 保留一句 pointer；或在切换环境时由用户显式确认。
- **影响面**：context load 减少约 8 行；需确认新环境首次配置时仍会看到提示。
- **验收方式**：`SKILL.md` 行数下降，环境配置流程不缺该提示。

### R-20261122-10 验收断言补「测试数据清理与回查」

- **目标**：`model-designer/references/discovery.md` §8
- **类别**：automated checks ｜ **严重度**：低
- **现象与触发条件**：现有验收断言只有 validate / run / 人工三类，没有写库类模型的数据清理步骤。写脚本的验证只能靠真实写入（`model run --script-type != 0` 对这类模型返回空 `formattedScript`，无法干跑），必然污染业务数据。本次的清理与总数回查（229 → 230 → 229）是 agent 自己加的。
- **建议改法**：§8 增加两条固定断言——「测试记录带可识别标记（如项目名含『测试』）」「删除后回查总数与写入前一致，且清单中无标记记录」；任务书里预先写明清理脚本。
- **影响面**：仅模板；对只读模型可标注不适用。
- **验收方式**：写库类模型的每次验收都能给出前后总数对照。

## 三、处置记录

（审查后逐条回填：采纳 / 驳回理由 / 延后批次 / 已实施提交号）

| ID | 处置 | 说明 | 审查日期 |
|---|---|---|---|
| R-20261122-01 | 采纳（判据修正版，已实施） | `PH_AT_LINE_PAIR` 改为 `PH_AT_ILLEGAL_SPAN`（`@…@`/`#…#` 跨度内容合法性检查，合并 `PH_NAME_ILLEGAL`）；「@ 吞内容」定性修正为引擎机制，正则收紧立 [LINK issue #13](https://github.com/randyliuyc/LINK/issues/13)；`placeholders.md` 已补 `@列名@` 语法与 T-SQL 冲突说明。【2026-11-25 语料校准】①`PH_AT_ILLEGAL_SPAN`（error）仅由 `--LINKAUTOREPLACEEMPTYCOLUMNS` 标记激活——语料实证不带标记时（含 AI 模型）一行多个裸 @ 的 T-SQL 写法存活（TMESPUR20#10 等）；②`PH_HASH_ODD` 降为 warning（`#E0AFA1` 色值字面量等存活反例）；③`PH_NUM_PREFIX` 降为 info（语料 81 文件在用的合法惯用法）；④`PH_UNGUARDED_ROW` 仅 AI 模型（有 DMUsage）报 warning。语料回归 0 error，告警增量：PH_HASH_ODD×6 / PH_NUM_PREFIX×114 / PH_UNGUARDED_ROW×6，全部可解释 | 2026-11-25 |
| R-20261122-06 | 采纳（按枚举域判定） | 合法域 = `eModelScriptType`（`LinkDefine.cs:427-436`，0~4，AI 执行允许 0~4）：越界报 error；1/2（合法但语料未见）降为 info，措辞改为「语料未见此取值，平台定义见 eModelScriptType 0~4，可忽略」；0/3/4 不告警。不引入环境档案联动 | 2026-11-25 |
| R-20261122-02 | 采纳 | 按建议四分支（查询/新增/修改/删除）各附最小脚本与本次真实反例；R-14 的「动作模型」节挂入该文件不独立成文；SKILL.md 工作流第 4 步加 pointer（trigger「目标环境含 AI 调用」） | 2026-11-25 |
| R-20261122-04 | 采纳 | 阶段 0 增第五目标「AI 调用」分支（模型族构成/H5 留空/写脚本走 R-02 约束/验收走实测）；discovery.md 同步判定与模板指引，与 R-07 精简模板衔接 | 2026-11-25 |
| R-20261122-03 | 采纳（从简版，兜底路径修正） | 从简：`references/environments.md` 按环境填写的最小字段集（连接码、字典模型可用性、登录用户来源、script_type 惯用值备注、日期空值表示），不引入新配置机制。【2026-11-25 用户修正兜底路径】`model dict`（SYSTEMCODE/30）报错时**不走 SQL 反推列清单**——该模型各环境都有，即使未开放成 AI 能力也可调用，三参 `params: ["链接代码","数据库名","表名"]` 询问用户后直接调用；仍有错误则直接要求用户解决。script_type 项降级为备注（Q3 已改按 eModelScriptType 枚举全域判定） | 2026-11-25 |
| R-20261122-07 | 采纳 | discovery.md 增「AI 调用」精简模板（目标与连接/模型族与 script_type 分配/列清单/参数表/写脚本约束指向 R-02/验收断言含实测步骤）；原 FB/APP 模板不动；与 R-04 分支同批落地 | 2026-11-25 |
| R-20261122-05 | 采纳（方案替换） | 【2026-11-25 用户拍板】多行批量走「JSON 打包进 rowData 单字段 + 服务端 OPENJSON 展开」，不依赖 AIAction 原生 tableData 批量，原实测待办撤销。写入 aiaction-authoring.md 新增「多行批量写入」节（打包范式 + OPENJSON 展开模板），含三条注意：①payload 内容不含裸 `#`/`@`（值替换进脚本后仍过全局占位符层，必要时编码/CHAR(35)）；②HTTP 请求体与单字段长度，大批量分批；③OPENJSON 用显式 WITH 列定义 | 2026-11-25 |
| R-20261122-08 | 采纳 | SKILL.md 硬规则 1 附近补：表外编号按「独立 AI 工具身份」登记，不套附加模型语义；任务书 §1 注明该判断（实施时与 R-16 的主/附加模型身份事实统一措辞） | 2026-11-25 |
| R-20261122-09 | 驳回（已过时） | 2026-11-25 核查：仓库 SKILL.md 与部署副本 `~/.workbuddy/skills/TotalLINK/model-designer/SKILL.md` 均无「传输安全」段落（复盘基线 dd8a7fa 后已变动），无下沉对象。另注：复盘所写部署副本 `totallink-base` 已不存在，现为 `~/.workbuddy/skills/TotalLINK` | 2026-11-25 |
| R-20261122-10 | 采纳 | discovery.md §8 增两条固定断言（测试记录带可识别标记；删除后回查总数一致且清单无标记记录），任务书预写清理脚本，只读模型标注不适用 | 2026-11-25 |
