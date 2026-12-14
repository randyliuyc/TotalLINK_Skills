# AI 调用模型写作指南（aiaction-authoring）

> 适用范围：目标环境含 **AI 调用**（`linkDMAIAction`）的模型——AI-only 工具模型、AI+运行器混合模型。
> 事实来源：2026-11-22 两次落库实测（TLPSR AI 维护模型、BROSCVF 5 模型）+ 旧库源码。
> 配套：占位符冲突详见 `placeholders.md`；validate 的 `PH_*`/`USAGE_SCRIPT`/`SQL_CTE_LEADING` 检查与本文对应。

## 调用契约

- `linkDMAIAction` 的 `scriptType` 合法域 = `eModelScriptType`（`LinkDefine.cs:427-436`：BaseScript=0 / CreateScript=1 / UpdateScript=2 / DeleteScript=3 / TreateScript=4），**AI 执行允许 0~4**。
  - `scriptType=0` 只执行 `SEARCHSELECT`，**不读任何 `H5*` 字段**（`DataModelController.cs:151,157`）——查询脚本必须独立自洽。
  - 非 0 转发提交链路：1=新增（SQLNew）、2=编辑（SQLUpdateScript）、3=删除（SQLRemove）、4=动作（SQLClear）。
- `DMUsage` 是 AI 工具清单注册（`DMCODE/DMNUM/SCRIPT/DMUSAGE`）；**未注册的模型 AIAction 也可直接调用**（实测），注册用于工具可见性与说明。
- 返回 Table 结构（列定义 + rows）；**动作模型（type 4）只回 `data=1`**，结果核对走查询模型。
- 写库验证只能真实执行（`model run --script-type≠0` 只回 `formattedScript`，不碰库）——验收断言必须含「测试数据清理与回查」（`discovery.md` §8）。

## 查询（scriptType=0）

- `{N}` 参数自洽：每个 `{N}` 有对应 `ParaLabel`；输出列与 CubeSetting 对齐（`--columns` 校验）。
- 不用行级占位符 `#列名#`（查询无当前行；FB 页面族除外）。

## 新增（scriptType=1）

- **必填守卫**：列可能未传入时，占位符会残留**字面量**而非空串，`CASE WHEN '#CLIENT#'=''` 判不出「未传入」。守卫判据用 `CHAR(35)`：

```sql
-- 未传入时 #CLIENT# 原样残留，用 CHAR(35) 识别
IF N'#CLIENT#' = '' OR N'#CLIENT#' LIKE CHAR(35) + '%' + CHAR(35)
    RAISERROR('缺少必填参数 CLIENT', 16, 1);
```

- **取号**：`#LINKDOCNUM(,规则码)#` 空则取新号、非空幂等回填（三形态详见 `placeholders.md`「单据编号」节）。
- **只 INSERT，不隐式建单**：新增脚本不触发取号以外的隐式行为，重复调用会产生重复行——AI 侧重试前先查询。

## 修改（scriptType=2）

- 部分字段更新：只 SET 传入的列，未传列不要覆盖为空（守卫判据同上）。
- **只 UPDATE，不隐式建单**：编辑脚本里不要顺手 INSERT 缺失行，幂等性由 UPDATE 保证。
- 行级占位符 `#列名#` / `@列名@` 在此上下文合法；但每行至多一个裸 `@`（见文末红线）。

## 删除（scriptType=3）

- 定位：用单号或行标识（`#LINKROWID#`/主键）过滤，禁止无条件 DELETE。
- 级联顺序：先删明细（子表按外键），后删表头；或显式声明只删表头由数据库级联。

## 动作模型（scriptType=4）

1. **返回形态**：只回 `{"isSuccess":"true","data":1}` 成功标记，SQLClear 尾部的结果集 SELECT **不回带**——执行摘要设计会落空，结果核对走查询模型。
2. **长事务与超时**：`--timeout` 须大于脚本最长执行时长；客户端超时/中断**服务端事务继续执行至完成**。
3. **中断后重试**：被中断的调用服务端会跑完（实测：重试成功后快照仅 UPDTIM 差异）——**重试前先查结果再决定**，不要盲发。
4. **禁并发**：长事务与同期间重跑并发会触发主键冲突（实测 `PK_HSTRXRMDTL…重复键值为 (202606, JKBM, …)`）；重算类动作尤其要串行。

## 多行批量写入（JSON 打包 + OPENJSON）

一次调用写多行：把行集组装成 JSON 字符串放进 rowData 的**一个字段**，服务端脚本用 `OPENJSON` 展开（SQL Server 2016+）：

```sql
-- rowData: {"PAYLOAD": "[{\"ITEM\":\"A\",\"QTY\":10},…]"} → #PAYLOAD# 替换进脚本
INSERT INTO T (ITEM, QTY, DOCNUM)
SELECT item, qty, '{0}'
FROM OPENJSON(N'#PAYLOAD#')
WITH (item VARCHAR(50) '$.item', qty DECIMAL(18,3) '$.qty');
```

三条注意：

1. **payload 内容不含裸 `#`/`@`**：值替换进脚本后仍过全局占位符层，JSON 文本里出现 `#…#`/`@…@` 配对样式的字面内容会被吞——必要时 Base64 编码或 `CHAR(35)` 拼接。
2. **HTTP 请求体与单字段长度**：大批量分批打包，不要一次塞满。
3. **OPENJSON 显式列定义**：`WITH (… '$.path')` 优于嵌套对象默认展开，行数大时成本可控。
- 花括号 `{}` 在 payload 值里安全：`{N}` 替换发生在行级替换之前，payload 是后插入的。

## 占位符写作红线

占位符宽松配对、`CHAR(35)` 字面量与 `0#列#` 守卫的完整红线与实测反例见 `placeholders.md:75-81`（「`@` / `#` 与 T-SQL 语法冲突」节），此处不再复述。
