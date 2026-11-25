# SQL 运行期陷阱速查（sql-pitfalls）

> 适用场景：静态检查查不出、只能真跑才暴露的 SQL 错误。生成 XML 后先对照本文自查一遍，能省一轮「报错 → 改 → 重导入」。
> 与 `aiaction-authoring.md` 分工：那份写 AI 调用链路约束，这份写 SQL 本身的坑。
> 来源：2026-11-22 BROSCVF 落库实测（每条附最小修复）。

## 聚合与类型

- `MAX/MIN/SUM` 直接作用于 **bit 列**报「操作数数据类型 bit 对于 max 运算符无效」。先 CAST：

```sql
MAX(CAST(ISWASTE AS INT))          -- 反例：MAX(R.ISWASTE)
```

XML 不含列类型信息，validate 无法类型感知检查——写聚合前先 `model dict` 确认列类型。

## 日期空值

- 本平台日期空值用 **`1900-01-01` 表示**（不是 NULL）：`ISNULL(盘点日期, '1900-01-01')` 判空写 `= '1900-01-01'`，不要写 `IS NULL`。环境间约定可能有差异，不确定时问用户。

## CTE 前置分号

- `WITH` 跟在 SELECT/INSERT/UPDATE/DELETE/MERGE 之后必须前置 `;`，否则报「关键字 'with' 附近有语法错误」：

```sql
SELECT 1 FROM A;
;WITH X AS (SELECT 1 AS N) SELECT * FROM X   -- 反例：前句无分号
```

- 合法豁免：`WITH` 为脚本首条、或跟在 `BEGIN/END/ELSE` 之后——不需要分号（语料 7 处生产实证）。validate 报 `SQL_CTE_LEADING`（error）。

## 并发与长事务

- 重算/汇总类动作模型运行期长：同期间并发重跑会触发主键冲突（实测 `PK_HSTRXRMDTL…重复键值 (202606, JKBM, …)`）——**同期间禁并发**；重试前先查结果（详见 `aiaction-authoring.md`「动作模型」节）。
- 客户端超时/中断后服务端事务继续执行至完成——「再跑一次」之前先确认第一次是否已落库。

## 结果集形态

- 查询模型输出列 = 结果集列名，CubeSetting `COLNAME` 必须与之对齐（`--columns` 校验）；`SELECT *` 列集随表结构漂移，新模型不用。
- 动作模型尾部 SELECT 不回带结果（type 4 只回 `data=1`）——需要核对就配查询模型。
