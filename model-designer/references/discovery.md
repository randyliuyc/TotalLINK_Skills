# 需求问卷与模型任务书（discovery）

> 问卷的作用是**澄清需求**，不是收集配置。环境值（编号/连接/语言）沿用 SKILL.md 硬规则 1、2，不在问卷里重复问。
> 访谈纪律与门禁见文末。事实优先：能查到的（表字典、存量模型、`tools search`）不问用户。

## 门禁（硬规则）

1. **生成 XML 之前必须先落盘任务书**（`<ModelCode>#<ModelNum>-brief.md`），并得到用户确认。
2. 任务书未确认前，只允许做事实调查（字典查询、样例检索），不允许生成任何 XML。
3. 任务书即验收清单：交付时逐条核对（可执行断言 agent 跑，人工断言列给用户）。
4. **外部设计文档等价路径**（2026-11-25 定）：用户已提供完整设计文档（含列清单、参数、SQL、验收用例）且明确授权直接执行时，**视同任务书确认**——问卷跳过，仅做事实核查（`model dict` / 存量模型族）；落盘任务书简化为一页对照（编号、连接、验收断言三项）并引用外部文档路径，保留可追溯性。

## 访谈纪律（grilling 原则）

> 本节是 `model-interview` Skill（grilling 纪律）在模型设计场景的落地；完整纪律见该 Skill。

- **一次只问一个问题**，等回答再继续；每个问题附上你的推荐答案。
- 能通过环境查到的**事实**（列结构、已有模型、工具能力）直接查，不问；**决策**（要不要这个功能、叫什么、给谁用）逐个交给用户。
- 沿能力组逐个过，上一组的答案决定下一组问不问（能力组没命中就整组跳过）。
- 用户回答含糊时追问，直到该题的"完成判据"满足才进入下一题。

## 阶段 0：能力组判定（第一轮访谈）

先问目标，从答案圈定能力组（能力组定义见 `endpoints.md` 总表），后续只问命中组的问题：

| 问 | 命中能力组 | 产出的模型族构成 |
|---|---|---|
| 这个模型给谁用？（模型运行器 / APP / FB 网页 / AI 调用，**可多选**——一模型多端很常见） | — | 决定 H5 族字段是否必做；L2 的运行器专属题（L2-R）按是否含「模型运行器」过滤 |
| 用户在界面上要做什么？（查列表 / 看单据表单 / 编辑 / 新增 / 删除 / 行动作 / 前后置处理 / 打印 / 图表 / 挖掘 / 多级展开） | ①~⑦ | 主模型 + 附加模型编号段清单 |
| 数据是一个列表还是一张单据？ | ① vs ② | 列表模型 or FB 表单模型族 |
| **目标环境含「AI 调用」**（第五目标，2026-11-25 定） | ⑧ AI 调用 | **AI-only 模型族构成：主模型（+写脚本附加模型），无 500 伴生、H5 族留空、无防呆**——写脚本约束与验收见 `aiaction-authoring.md`；任务书用文末「AI-only 精简模板」；验收走实测（写库类无法干跑） |

AI-only 模型在能力组 ①~⑦ 里几乎无命中（界面形态、H5 克隆、JS 钩子全是空项）——命中⑧时直接切精简模板，不要在原模板里堆空节。

完成判据：能写出任务书的「能力清单」和「模型族构成」两节。

## 问题库（按层，命中才问）

每题格式：**问题 →（推荐）→ 答案映射的 XML 元素 → 消费端点 → 完成判据**。

### L1 数据面

| # | 问题 | 推荐 | 映射 | 消费端点 |
|---|---|---|---|---|
| L1-0 | **存量模型族核查**（2026-11-25 定，排在 `model dict` 之前） | 每个环境都有 `SEARCHLIST/10`（params：`["模型代码,可空,模糊搜索","搜索内容,可空,按内容模糊搜索","模型顺序号,可空"]`），即使未开放「数据模型-所有」类清单模型也可用——**按模型代码前缀拉全量存量模型族再判缺口**，返回含 `LINKROWID` 与各脚本列可直接当 export 前的筛选依据。`tools search` 关键字覆盖不到辅助模型，不作为族发现的充分依据 | — | — |
| L1-1 | 涉及哪些表？**各表在哪个连接（ConnString）上？** | — | — | **先跑 `tlk model dict` 把列清单拉进任务书，后续选列只准从清单选**（首次查询前先按 SKILL.md 硬规则 10 问用户要 dmCode/dmNum/conn/db 并 `--save` 落配置）；连接归属写进任务书 §1（环境常多库并存，跨连接不可 JOIN，见 `environments.md`） |
|---|---|---|---|---|
| L1-1 | 涉及哪些表？**各表在哪个连接（ConnString）上？** | — | — | **先跑 `tlk model dict` 把列清单拉进任务书，后续选列只准从清单选**（首次查询前先按 SKILL.md 硬规则 10 问用户要 dmCode/dmNum/conn/db 并 `--save` 落配置）；连接归属写进任务书 §1（环境常多库并存，跨连接不可 JOIN，见 `environments.md`） |
| L1-2 | 列表/表单展示哪些列？标题怎么来？ | 只展示业务需要的列；SQL 用表列名不写中文别名（早期样例风格，validate 报 `SQL_ALIAS_LEGACY` info），标题走 `CubeSetting` 多语言 CAPTION（运行器）/ H5 模板内联 label（APP） | `SEARCHSELECT` 输出列 + `CubeSetting`（COLNAME=结果集列名，列标题×语言） | ①② |
| L1-3 | 有哪些查询参数？各是什么类型、必填吗？ | 常用筛选 1~4 个；必填 `ParaDefVal` 写 `?` | `ParaLabel/ParaType/ParaSearchCode/ParaDefVal 01~10`、`UseParameter` | ①⑥ |
| L1-4 | 参数区在 APP/FB 上长什么样？（对照样例索引选形态） | 克隆最接近样例的 `H5PARA` 骨架 | `H5PARA` | ⑥ |
| L1-5 | 连接代码？（默认 LINKDB，按环境确认） | 问用户确认 | `ConnString` | 全部 |

完成判据：任务书的「列清单」（来自字典，含 name/type/desc/pk）与「参数表」两节填毕。

### 业务列默认语义（问卷时先按此理解，用户可覆盖）

单据状态类列（`DOCSTA` 等，X3 风格 `OPTID/OPTDES` 码表）默认语义：

| 取值 | 语义 |
|---|---|
| 1 | 计划的（草稿/初始） |
| 2 | 确认的（已提交/已确认） |
| 3 | 挂起的 |
| 4 | 完成的 |

用法：状态显示文案、防呆判据（如「仅 1 可改/可删」「提交后置 2」）默认按上表写；
用户环境码表不同时以用户给的 `OPTID/OPTDES` 为准，并写进任务书 §4。

另有并列的提交进度列（X3 风格）：`SUBSTA`（<3 = 未完成，提交时由动作脚本打批次号，见下）。

### 编号段语义补充（TAMPER 语料 2026-11-05，接 samples/README 编号表；2026-11-12 APP 壳源码核实）

- **壳侧总纲（源码核实）**：APP 壳对 110/301/700/15xx 等**用户模型编号零特判**——菜单→模型路由是纯 `code/num/para` 透传（`menulist.js:315-334` → `menuTap` `linkshared.js:2758-2777`）；壳硬编码的只有平台系统模型编号（`_LINKSYS_` 10/20、`LINKBOOKMARK` 10、`LINKWFTASKPR` 110）。编号段语义是**服务端（引擎脚本生成逻辑）与建模/菜单侧约定**，不是壳侧路由。
- **#110 查询入口形态**：同 ModelCode 下的纯只读查询模型（H5Para+H5List、`DATEVAL` 参数、`LIKE N'%{n}%'` 模糊、自造关键字列）——APP 端「查询列表页」的实际载体，编号表未收录，属语料确立的惯例（TMESPUR01#110 同型）
- **#301 按钮控制**：MyRowData 段的 APP 用法——`SELECT '.PREPROCESS.501' AS LINKFUNCTIONLIST` 控制前端动作可用性（`link-flags.md` 结果标记表）。**源码核实**：`LINKFUNCTIONLIST`/`.PREPROCESS.` 字样在 APP 壳 0 命中——壳消费的是引擎生成的 `FunList` HTML 片段（`#linkfunlist.innerHTML`，`contentlist.js:476`），列表项自带 `linkquick`/`btnid` 属性进 linkquick 委托链；#301 语义完全在服务端 FunList 生成逻辑里
- **15xx 扫码解析服务段**：无界面模型（H5/JS 全空，仅 SQLScript）。惯例：1521 校验单据（返回 `提示`=OK/错误文案）、1522 拆二维码内容；跨模型传参靠 `#列#` 注入（`js-hooks.md` 扫码解析链）。**巧合提示**：壳源码有 `targetTagNum: 1521/1522`（`linkshared.js:391/495/530`），那是壳内部页面通讯标记，与本编号段无关，勿混淆
- **#700 双语义**：按钮防呆（`#LINKSCRIPTGET@连接:...#` 返回 `LINKPREVENT:...`）或数据源下拉/开窗（普通 SELECT）——按脚本内容区分，不按编号。**源码核实**：壳侧两种用法都只是透传——(a) 防呆走按钮 `api="3"`+`script` 属性上送（防呆弹窗由响应 `action`/`modelActionInfo` 三分支实现，`linkshared.js:5371-5401`）；(b) 开窗走 `.linkdatasearch` 按钮 `code/num/para/text-value/automatch` 属性（`linkshared.js:4264-4273`→`ape_linkpickData`→`openSearchWeb`→`linkdatasearch_local` 事件回填 + `autoMatching`）

### 单据编号的两种模式（按业务选型，任务书 §1 写明）

| 模式 | 写法 | 适用 |
|------|------|------|
| 即时取号 | `#LINKDOCNUM([已有单号,]规则码)#`（`placeholders.md`） | 单号在 INSERT 时即确定 |
| 延迟生成 | INSERT `'' AS DOCNUM` 占位 → 提交动作 UPDATE `BATCHID=#LINKID_ACTION#` → 存储过程赋号（TAMPERAPP #10+#21 标杆） | 单号在提交时才由后端生成 |

### L2 交互面（按命中能力组）

**① 列表/网格**

| # | 问题 | 推荐 | 映射 | 消费端点 |
|---|---|---|---|---|
| L2-1a | 列表形态：卡片列表还是表格？ | **默认卡片**（语料中表格是少数派：APP 139 个模型仅 2 个）；卡片用 `H5LIST`；表格模式用 `H5GRIDHDR`+`H5GRIDDTL`（两者必须成对） | `H5LIST` / `H5GRIDHDR`+`H5GRIDDTL` | ① |
| L2-1b | 每行要嵌明细吗？ | 有主从关系才用 | `--LINKDETAILLIST(code,num,para...)` + 子模型 `H5LIST` | ① |
| L2-1c | 每批多少行？ | 默认 100，不问 | `H5MAXLINES` | ① |

**② FB 表单**（模型族 = 主模型 + 500 附加模型）

| # | 问题 | 推荐 | 映射 | 消费端点 |
|---|---|---|---|---|
| L2-2a | 表单按什么键取单行？（必须过滤到单行） | 业务单号 | 主模型 `SEARCHSELECT`（WHERE 到单行） | ② |
| L2-2b | 表单里有哪些字段控件、哪些按钮？ | 从样例索引克隆 500 模板骨架 | 500 的 `H5PARA`(formSetting JSON) + `SEARCHSELECT`(formData，注意 `"#FORMDATA#"` 带引号字面量) | ② |
| L2-2c | 有子表/下拉吗？来源模型是？ | 复用已有明细/下拉模型 | formSetting `tableData` / `selectList`（引用 dmCode/dmNum） | ② |

**③ 编辑 / ④ 提交**

| # | 问题 | 推荐 | 映射 | 消费端点 |
|---|---|---|---|---|
| L2-3 | 能编辑哪些列？怎么定位行？编辑形态：弹窗（默认）/ 行内（`--LINKEDITMODE`）/ 直接加行（`--LINKADDNEWROWS`）？ | `WHERE 主键=0#LINKROWID#`；低频整单改=弹窗+`--LINKAUTOCLOSE` 保存后关窗，高频小改=行内编辑 | `SQLUpdateScript`（落库列 SEARCHWHERE）+ 编辑形态标记；必填列加 `--LINKREQUIRED:列1,列2`。三种形态的运行器界面差异见 `runner-behavior.md` §2 | ③④ |
| L2-4 | 能新增吗？默认值？要复制上一行吗？ | `#LOGIN_USER#`、`GETDATE()` | `SQLNew` + `--LINKADDNEWROWS`（编辑态加行；流水录入可加 `--LINKCOPYLINE` 复制上一行）或留空（按钮式新增） | ④ |
| L2-5 | 能删除吗？ | 软删/防呆时改走 1000 检查模型 | `SQLRemove` | ④ |
| L2-6 | 编辑列的下拉/联动？ | — | ModelSetting `EditValueList`（模型代码#序号）、`EditCols` | ③ |

**⑤ 动作/防呆**

| # | 问题 | 推荐 | 映射 | 消费端点 |
|---|---|---|---|---|
| L2-7 | 有哪些行级动作（右键菜单/按钮）？各做什么？ | 动作 SQL 写在附加模型的 `SQLCLEAR` | 附加 501~520 + `--LINKREFRESH` | ⑤ |
| L2-8 | 动作前要检查/确认什么？ | 防呆文案写脚本注释标记 | 附加 1000 + `LINKPREVENT`(阻止)/`LINKCONFIRM`(确认)/`LINKWARNING`(提示) | ⑤ |
| L2-9 | 有自动前/后置处理吗？要异步执行吗？ | 异步二选一：即时触发 `--LINKSERVERTASK.任务ID`（HTTP 发出即返回，不等待、不落任务表）；持久队列 `--LINKACTIONPUSH(优先级~JobKey~用户~模型,编号~参数)`（LinkTasks Quartz 消费） | 附加 11~20 / 31~40；手动版 21~30 / 41~50 | ④⑤ |
| L2-10 | 动作完成后跳哪 / 提示什么？ | — | `--LINKREFRESH`；提示模型 编号+2000 | ⑤ |

**运行器专属交互开关**（阶段 0 目标环境含「模型运行器」才问；APP/FB 无消费代码，写了也是无效载荷——见 `runner-behavior.md` §7）

| # | 问题 | 推荐 | 映射 | 消费端点 |
|---|---|---|---|---|
| L2-R1 | 离开网格时未保存的改动怎么办？ | 常规=默认弹确认框；流水作业=`--LINKDATAAUTOSAVE` 静默自动保存；纯查询=`--DISABLEAUTOSAVE` 既不保存也不弹 | 脚本标记（引擎级，优先级 AUTOSAVE > DISABLE > 默认确认） | linkDMData |
| L2-R2 | 要批量填写吗（头行填一次应用到多行）？ | 表格批量录入场景才用 | `--LINKBATCHEDIT` | linkDMData |
| L2-R3 | 要扫码输入框吗？ | 扫码枪接电脑场景才用；APP 扫码走 JS 钩子（L2-J1），两者是不同链路 | `--LINKINPUTBOX`（需要时加 `--DISABLEINPUTIMEMODE` 禁输入法） | linkDMData |
| L2-R4 | 表格要隐藏过滤行 / 禁止导出吗？ | 纯展示型才用；注意 NOEXPORT 仅禁 UI 按钮，数据照发 | `--LINKNOFILTER` / `--LINKNOEXPORT` | linkDMData |

**⑦ 图表/挖掘/多层级**

| # | 问题 | 推荐 | 映射 | 消费端点 |
|---|---|---|---|---|
| L2-11 | 要图表吗？数据从哪来？ | — | `H5CHART`（ECharts 脚本） | ⑦ |
| L2-12 | 要数据挖掘入口/下钻吗？ | — | `SYSDM` 行（DMLINE、PARA01~10） | ⑦ |
| L2-13 | 要多级/树形展开吗？ | — | ModelSetting `leveldatasetting` + `ConnString=MULTILEVELDATA` | ⑦ |

**JavaScript 钩子（跨能力组，APP 为主；钩子清单与签名见 `js-hooks.md`）**

| # | 问题 | 推荐 | 映射 | 消费端点 |
|---|---|---|---|---|
| L2-J1 | 有扫码输入吗？扫码后要自动查询/校验/跳焦点吗？ | 有扫码才写 `scan_para`（可选 `scanAfterAction`） | `JavaScript` | APP 链路 js |
| L2-J2 | 提交/更新/删除前有跨字段业务校验吗？ | 有才写 `beforeFunction`（返回 true 即中断） | `JavaScript` | APP 链路 js |
| L2-J3 | 动作完成后要自动刷新/通知列表页吗？ | SQL 脚本 `--LINKREFRESH` 不够时才写 `afterFunction`/`Save_Data` | `JavaScript` | APP 链路 js |

约 81% 的 APP 模型不需要 JS——三问都不命中就不写。FB 侧只有详情页行点击 `contextTap` 一种。

**文件上传**（若有）：附加模型承载上传记录脚本，脚本标记 `--LINKUPLOAD_FILETYPE:类型` / `--LINKUPLOAD_PATHASSIGN:路径` / `--LINKUPLOAD_KEEPFILENAME:1`（**必须带参**，非空=保留原名），端点 `linkDMFileUpload`（引擎级 IIS 同样生效；端点另有硬编码扩展名黑白名单先拦截）

### L3 验收面

| # | 问题 | 产出 |
|---|---|---|
| L3-1 | 「做对了」长什么样？逐条说出可观察的结果 | 任务书「验收断言」：可执行断言（agent 跑）+ 人工断言（用户在 APP/FB 实机确认） |
| L3-2 | 模型是否也要能被 AI 调用？ | 是 → `SEARCHSELECT` 必须参数自洽（`tools search` 描述可读）；写脚本约束见 `aiaction-authoring.md` |

## 任务书模板（`<ModelCode>#<ModelNum>-brief.md`）

```markdown
# 模型任务书：<ModelCode>#<ModelNum> <ModelDesc>

## 1. 目标与环境
- 用途（一句话）：          目标环境：运行器 / APP / FB / AI
- ModelCode / ModelNum（编号段语义）：      ConnString：      语言集合：

## 2. 能力清单（命中的能力组）
- [ ] ① 列表/网格   [ ] ② FB 表单   [ ] ③ 编辑   [ ] ④ 新增/删除
- [ ] ⑤ 动作/防呆   [ ] ⑥ 参数区    [ ] ⑦ 图表/挖掘/多层级   [ ] 文件上传

## 3. 模型族构成
| 模型代码 | 编号 | 编号段职责 | 被哪个端点消费 |
|---|---|---|---|
| <主模型> | 10 | 主查询/列表 | linkDMH5Data / linkDMData |
| <主模型>10X | 500 | FB 表单定义（formSetting + formData） | linkDMFormData |
| <主模型>10X | 1000 | 删除防呆 | linkDMConditionAction |
| ... | | | |

## 4. 列清单（来自 tlk model dict，选列只准从这里选）
| 列名 | 类型 | 含义 | 用途（输出列/参数/编辑列/仅引用） |
|---|---|---|---|

## 5. 参数表
| 位 | ParaLabel | ParaType | ParaSearchCode | ParaDefVal | 必填 |
|---|---|---|---|---|---|

## 6. 界面形态与模板来源
- 列表形态 / 模板克隆自（样例文件或存量模型编号）：
- H5PARA / H5EDIT / H5NEWREC / 500 表单：各自克隆来源：
  - 500 的 `formtemplate` 指向的 FB 表单骨架若需**新建**，用 `formbuilder-json-generator` skill 生成（formbtns 默认空数组，按钮逻辑走模型 #501+）
  - APP H5 模板内的控件 class / link- 属性 / 取值提交约定，以 `totallink-app-help` 的 h5-guide / classes-ids / attributes 为准
- JS 钩子（L2-J 命中项）：scan_para / beforeFunction / afterFunction / contextTap / 无
- 关键交互行为开关（L2 访谈拍板的 `--LINK*` 标记，验收对照 `runner-behavior.md`）：＿＿＿

## 7. 动作清单
| 动作 | 承载位置（哪个模型的哪个脚本） | 防呆 | 完成后行为 |
|---|---|---|---|

## 8. 验收断言
### 可执行（agent 跑，全过才交付）
- [ ] validate 无 error（含族内一致性）
- [ ] model run scriptType=0 返回预期列 + 非空 rows（列与本表 §4 一致）
- [ ] 模板脚本 scriptType=101/103/106/108 formattedScript 无残留占位符
- [ ] 提交脚本 scriptType=1/2/3/4 formattedScript 格式正确
### 写库类模型：测试数据清理与回查（2026-11-25 定；写脚本验证只能真实写入，必然污染业务数据）
- [ ] 测试记录带可识别标记（如名称含「测试」字样）
- [ ] 删除后回查：总数与写入前一致，且清单中无标记记录（写「229 → 230 → 229」式前后对照）
- [ ] 清理脚本已在任务书预先写明
### 人工（用户实机确认）
- [ ] APP 列表/按钮/表单渲染        - [ ] FB 表单渲染与保存回写
- [ ] 动作与防呆提示                - [ ] 扫码/JS 钩子行为（若 L2-J 命中）
- [ ] 其他：＿＿＿

（只读模型：清理回查两条标注「不适用」。）
```

### AI-only 精简任务书模板（2026-11-25 定，命中阶段 0 第⑧目标时用；原模板不动）

```markdown
# 模型任务书：<ModelCode>#<ModelNum> <ModelDesc>（AI 调用）

## 1. 目标与连接
- 用途（一句话）：          调用方（AI 助手/第三方）：
- ModelCode / ModelNum（身份：独立主模型不受 eModelAttachNum 段语义限制 / 附加模型按段语义）：      ConnString：

## 2. 模型族与 script_type 分配
| 模型代码 | 编号 | scriptType | 脚本字段 | 职责 |
|---|---|---|---|---|

## 3. 列清单（来自 tlk model dict，选列只准从这里选）
| 列名 | 类型 | 含义 | 用途（输出列/参数/写列） |
|---|---|---|---|

## 4. 参数表
| 位 | ParaLabel | ParaType | ParaDefVal | 必填 |
|---|---|---|---|---|

## 5. 写脚本约束（逐条对照 aiaction-authoring.md）
- 占位符红线（每行至多一个裸 @、字面 # 用 CHAR(35)）：已对照
- 必填守卫（CHAR(35) 判据）／取号（#LINKDOCNUM 形态）：＿＿＿
- 多行批量（JSON 打包 + OPENJSON 三注意）：适用/不适用
- 动作模型四点（data=1、超时、中断续跑、禁并发）：适用/不适用

## 6. 验收断言（AI 类只能实测，写库类必带清理回查）
- [ ] 每条 scriptType 真实执行一次，结果用查询模型核对
- [ ] 写库类：测试记录带标记 → 删除 → 回查总数一致
```

## 流程位置（接 SKILL.md 工作流）

```
需求澄清（阶段 0 能力组判定 + 问题库 L1→L2→L3）
  → 落盘任务书 → 用户确认（门禁）
  → 生成 XML（按任务书 §6 克隆模板、§4 选列）
  → validate / import / run（两层验收，任务书 §8 逐条核对）
```
