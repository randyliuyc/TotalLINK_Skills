#!/usr/bin/env python3
"""模型 XML 静态诊断（零网络）。由 `tlk model validate` 调用，本身不提供命令行入口。

入口：
    validate_file(path, expect_code=None, expect_num=None, columns=None,
                  env=None) -> dict

诊断在导入之前完成：找出「导入会被拒」「模型必然跑不通」的硬错误，
以及「大概率不对」的警告。规则依据 references/ 与 43 个精选样例 + samples-corpus/
673 个语料（六个项目；盘点 2026-10-29 / 2026-11-04，2026-11-14 删除 1 个损坏语料）。

严重级别:
    error    导入会被拒 / 反序列化必然失败 / 必填项缺失
    warning  运行时大概率不对（旧分隔符、参数未定义、CubeSetting 未覆盖列等）
    info     写法提示，不影响执行

返回 dict：有 error 级诊断时带 error=VALIDATE，文件读不了带 error=IO，
其余情况不带 error 字段（与 base「含 error 即失败」的约定一致）。

columns 传 `tlk model run` 返回的 columns（列表），用于对齐
「CubeSetting 是否覆盖实际返回列」；不传则跳过该检查。

env 传目标环境标签（"app" / "fb"），启用模型族一致性检查（FAMILY_*）：
    app  H5LIST 或 H5GRIDHDR+H5GRIDDTL（成对）必须二选一、H5PARA 不得为空；
         H5EDIT/H5NEWREC 缺失而对应提交脚本存在时给 warning（不依赖服务端兜底）。
    fb   500 伴生模型（ModelNum=500）：H5PARA(formSetting) 须可解析为 JSON、
         SEARCHSELECT(formData) 非空、"#FORMDATA#" 必须写成带双引号的字面量
         （服务端按 '"#FORMDATA#"' 整体替换，SysDataModel2.vb:58）；
         formtemplate 缺失给 warning（语料 21 处全填）；formbtns/selectData
         非空给 info（语料 259 个 FB 模型恒空）。
"""

import json
import re
import xml.etree.ElementTree as ET

ROOT_TAG = "SysDataModelXML"

INT_FIELDS = {"ModelNum", "Ret1", "Ret2", "Ret3", "Ret4", "Ret5", "H5MaxLines"}
BOOL_FIELDS = {"UseParameter", "ShowInMenu", "SysModelFlag"}
LIST_FIELDS = {"CubeSetting": "DMCubeSetting", "DMUsage": "DMUsage"}

# 参与占位符/标记扫描的字段（顺序同 SysDataModelXML 属性序）
SCRIPT_FIELDS = (
    "SQLScript", "SQLUpdateScript", "SQLNew", "SQLRemove", "SQLClear",
    "CallFunction", "JavaScript", "ModelSetting",
)

# 行级替换（#列名#）有意义的字段：这些脚本执行时总有一行数据
ROW_SCRIPT_FIELDS = ("SQLUpdateScript", "SQLNew", "SQLRemove", "SQLClear",
                     "CallFunction", "ModelSetting")

# 经 string.Format 处理、字面花括号需转义的字段。
# CallFunction / ModelSetting 的花括号是 JSON 结构本身，转义反而破坏语义。
# JavaScript 不检查：语料 26 个非空 JS 全部含对象字面量且正常工作（FormatException 兜底为原系统设计）。
BRACE_FIELDS = ("SQLScript", "SQLUpdateScript", "SQLNew", "SQLRemove", "SQLClear")

# 权威词汇表：EParamType（旧库 GlobeEnum.vb:61-81），语料实证 DATEVAL（KEEWAYZUP10#10、TMESPUR01#9）
PARA_TYPES = {"DATEC8", "DATEC10", "DATEINT8", "DATEVAL", "DATETIME", "DEC",
              "STR", "SPEECHSTR", "PICKERSTR", "DROPDOWN", "DROPRELOAD", "MOREFUNC"}

# {N} 是 0 基：{0}~{9} 对应用户参数 01~10；
# {10} 不是第 11 个用户参数，系统会传入「调用的文本框本身的内容」，属合法写法。
SYSTEM_BOX_PARAM_INDEX = 10

CUBE_ATTRS = ("DMCODE", "DMNUM", "COLNAME", "CAPTION", "COLTYPE",
              "COLFORMAT", "COLAGGREGATE", "DISPORDER", "FORMULA")
CUBE_INT = {"DMNUM", "DISPORDER"}
USAGE_ATTRS = ("DMCODE", "DMNUM", "SCRIPT", "DMUSAGE")
USAGE_INT = {"DMNUM", "SCRIPT"}

# 行级占位符白名单：前缀命中即视为运行时占位符，不是「本模型的列名」
TOKEN_PREFIXES = ("LINKSCRIPTGET", "LINKSCRIPTRUN", "LINKRES", "LINKID_",
                  "SYSUSER", "LC.", "LINKDROP", "LINKLIST", "LINKTEXT", "LOAD",
                  "LINKFUNC", "LINKROWID", "LINK_")
TOKEN_EXACT = {"LINKROWID", "LOGIN_USER", "LOGIN_NAME", "LOGIN_LAN",
               "LOGIN_ID", "LINK_TODAY", "TAG"}
# 行级占位符大小写不敏感（脚本里既有 #LINKROWID# 也有 #LOGIN_USER#）
TOKEN_PREFIXES_UPPER = tuple(p.upper() for p in TOKEN_PREFIXES)

# --LINKxxx 标记：实证标记 + 应所在字段（None = 多字段通用）
FLAG_FIELD = {
    "--LINKSAVEONENTERKEY": "SQLUpdateScript",
    "--LINKEDITMODE": "SQLUpdateScript",
    "--LINKREQUIRED": "SQLUpdateScript",
    "--LINKDATAAUTOSAVE": "SQLUpdateScript",   # KEEWAYZUP10#5 行内编辑三件套之一
    "--LINKADDNEWROWS": {"SQLNew", "SQLUpdateScript"},  # SysDataModel.vb:1106-1108（2023-12-14 起 UPDATESCRIPT 亦可）
    "--LINKNOGROUP": "SQLScript",
    "--LINKNOFILTER": "SQLScript",             # ERAQATSK10X#713
    "--LINKAUTOREPLACEEMPTYCOLUMNS": None,     # GlobalFormula.vb:708-713，任何经公式替换的脚本（TAMPERFB SQLUpdateScript 实证）
    "--LINKDETAILLIST": "SQLScript",           # KEEWAYZUP10#10 子表挂载
    "--LINKDATAMINELAYOUT": "SQLScript",
    "--LINKLOADDATAIMMEDIATE": "SQLScript",
    "--LINKDATAMINEOVERVIEW": "SQLScript",
    "--LINKREFRESH": None,   # 语料实证：SQLClear（#21 提交）与 SQLUpdateScript（#10 编辑保存）均出现
    "--LINKSCRIPTGET": None,
    "--LINKSCRIPTRUN": None,
    "--LINKMYROWDATA": "SQLScript",           # 主列表行数据脚本（MyRowData 链路）
    "--LINKAUTHORIZE": None,                  # 跨环境
    "--LINKNOEXPORT": None,                   # 跨环境
    "--LINKSHOWPROCESS": None,                # 仅运行器
    "--LINKCELLVALID": "SQLUpdateScript",     # 编辑时单元格合法性校验
    "--LINKROWVALID": "SQLUpdateScript",
    "--LINKCOPYLINE": "SQLNew",               # 添加记录时复制上一行
    "--LINKEXECOUTPUT": "SQLClear",           # EXEC 存储过程 OUTPUT 后 SELECT 回传结果集
    "--LINKNOSUBFILTER": "SQLScript",
    "--LINKTOPBANDHEADERONLY": "SQLScript",
    "--LINKSHOWACTION": "SQLScript",
    "--LINKSERVERTASK": "SQLScript",
    # 语料实证写在 SQLClear（KEEWAYZUPSCH1010X.JHZX10X#21 MRP 整段逻辑在 SQLClear）；
    # 超时是执行层参数，任何 SQL 脚本字段都可能携带 → 不检查字段，避免假阳性
    "--LINKTIMEOUT": None,
    "--LINKCONN": "SQLScript",
    "--LINKAUTOCLOSE": "SQLScript",
    # 前端/运行器消费或源码未定字段：不检查字段归属，宁可放弃 WRONG_FIELD
    "--LINKBATCHEDIT": None,
    "--LINKINPUTBOX": None,
    "--LINKJSONDATASUBMIT": None,
    "--LINKMULTIROWS": None,
    "--LINKUPLOAD_FILETYPE": None,
    "--LINKUPLOAD_PATHASSIGN": None,
    "--LINKUPLOAD_KEEPFILENAME": None,
    "--LINKROWDOUBLECLICK": None,
    "--LINKROWENTERACTION": None,
    "--LINKACTIONPUSH": None,
    "--LINKKEEPORIGINAL": None,
    "--DISABLEAUTOSAVE": None,
    "--DISABLEINPUTIMEMODE": None,
}
# 源码有解析、样例未实证：格式必须先去读源码确认
FLAG_UNEVIDENCED = {
    "--LINKADDNEWROWTOP",
    "--LINKGANTTVIEW", "--LINKCALENDARVIEW", "--LINKLOGICALDAY",
    "--LINKPIVOTGRID", "--LINKWAITTASKDONE",
    "--LINKCALLFUNCTION", "--LINKSHOWEXCEPTION",
    "--LINKUPDATESCRIPT", "--LINKDATATRANSPOSITION",
    "--LINKBACKFUNC", "--LINKWINDOWMODE",
}

# ModelSetting 运行时真实读取的键（大小写敏感，拼错即静默失效）
SETTING_KEYS = {
    "DataScript", "BaseScript", "CreateScript", "UpdateScript", "DeleteScript",
    "TreateScript", "EditCols", "EditValueList", "ColumnWidth",
    "DoubleClickDataMine", "GridDataSave", "leveldatasetting", "hidecols",
    "paraDisabled", "BeforeSaveAction", "AfterSaveAction", "Timeout",
    "LinkConn", "DataMineCondition", "WindowSize", "dataClear", "dataReplace",
    "dataFill", "filterRows", "columns", "fill", "find", "replace",
    "dmCode", "dmNum", "condition",
}
# 设计器转换器遗留键：没有运行时读取方，写了也不生效
SETTING_DEAD_KEYS = {
    "BatchEdit", "SaveOnEnterKey", "LinkEditMode", "AutoClose",
    "CopyPreviousLine", "LoadDataImmediate", "InputBox", "DeepAnalysisType",
    "LocationType", "RequiredCols", "DataMineOverview",
}

PARAM_INDEX_RE = re.compile(r"\{(\d{1,2})\}")
BRACE_TOKEN_RE = re.compile(r"\{\{|\}\}|\{\d{1,2}\}")
ROW_TOKEN_RE = re.compile(r"#([A-Za-z_][A-Za-z0-9_.]*)#")
FLAG_RE = re.compile(r"--(?:LINK[A-Z_]+|DISABLE[A-Z]+)")

# ---------------------------------------------------------------- 占位符配对（R-20261122-01 修正版）
# 引擎按 \#.+?\# / \@.+?\@ 宽松配对（GlobalFormula.vb:44-45，未开 Singleline，按行配对）；
# --LINKAUTOREPLACEEMPTYCOLUMNS 开启时未匹配跨度整体清空（GlobalFormula.vb:708-713）。
# 本节按同一语义做静态预检：跨度内容含引号/空白/SQL 语法字符即会被吞或污染。

# 参与占位符配对扫描的 SQL 脚本字段（引擎在这些字段上做行级替换 + 全局公式替换）
SQL_SCRIPT_FIELDS = ("SQLScript", "SQLUpdateScript", "SQLNew", "SQLRemove", "SQLClear")

PAIR_SPAN_RE = re.compile(r"#(.+?)#|@(.+?)@")
# 跨度内出现这些字符即判定会被引擎吞掉（合法占位符内容不会包含它们）
SPAN_ILLEGAL_RE = re.compile(r"""[\s'"(),=;%]""")
# 跨度内有结构化标点是语法一部分的合法占位符（按前缀豁免，大小写不敏感）
SPAN_LEGAL_PREFIXES = (
    "LINKDATE(", "LINKDOCNUM", "LINKARRAYITEM(", "LINKJSON{", "LINKJSONVALUE:",
    "LINKSCRIPTGET@", "LINKSCRIPTRUN@", "LINKFUNC.", "_LINKSYS_.", "SYSUSER.",
    "LINKCONN.", "LINKIOT.", "LINKINFLUX(", "LINKACTIVITY(",
    "LINKSIGNSTEPSETTING(", "LINKRSAENCRYPT(", "LINKENCRYPT(",
    "LINKSETVAL(", "LINKGETVAL(", "LINKTOKEN(", "LINKUSER(",
    "TOTALLINKSCRIPT.", "LINKRESTAPI",
)
# 0#列名# 防呆写法（合法惯用法，但列未传入时残留字面量）
NUM_PREFIX_RE = re.compile(r"(?<![A-Za-z0-9_#])0#([A-Za-z_][A-Za-z0-9_.]*)#")
# AI 写库未守卫的字符串拼接：N'#列#'
UNGUARDED_ROW_RE = re.compile(r"N'#")


def root_fields():
    names = ["ModelCode", "ModelNum", "ModelDesc", "KeyWords", "DataMineCode",
             "FunctionCode", "ChartType", "SQLScript", "SQLUpdateScript",
             "CUSCODE"]
    names += [f"Ret{i}" for i in range(1, 6)]
    names += ["UseParameter", "ConnString", "ModuleCode"]
    for i in range(1, 11):
        n = f"{i:02d}"
        names += [f"ParaLabel{n}", f"ParaType{n}",
                  f"ParaSearchCode{n}", f"ParaDefVal{n}"]
    names += ["SQLNew", "SQLRemove", "SQLClear", "H5List", "H5Detail", "H5Edit",
              "H5Chart", "H5MaxLines", "AllDataTreatTitle", "H5NewRec",
              "H5Para", "H5AttPara", "CallFunction", "JavaScript",
              "H5GridHeader", "H5GridDetail", "ImageFile", "ListPrint",
              "MD5HASH", "ModelSetting", "ShowInMenu", "SysModelFlag",
              "CubeSetting", "DMUsage"]
    return names


ROOT_FIELDS = set(root_fields())


class Diagnostics:
    def __init__(self):
        self.items = []

    def add(self, severity, code, path, message):
        self.items.append({
            "severity": severity,
            "code": code,
            "path": path,
            "message": message,
        })

    def error(self, code, path, message):
        self.add("error", code, path, message)

    def warning(self, code, path, message):
        self.add("warning", code, path, message)

    def info(self, code, path, message):
        self.add("info", code, path, message)

    def summary(self):
        summary = {"error": 0, "warning": 0, "info": 0}
        for item in self.items:
            summary[item["severity"]] += 1
        return summary


def text_of(root, tag):
    el = root.find(tag)
    if el is None or el.text is None:
        return ""
    return el.text.strip()


def field_text(el, tag):
    child = el.find(tag)
    if child is None or child.text is None:
        return ""
    return child.text.strip()


# ---------------------------------------------------------------- 结构

def check_structure(root, d):
    seen = {}
    for child in root:
        tag = child.tag
        seen[tag] = seen.get(tag, 0) + 1
        if tag not in ROOT_FIELDS:
            d.error("UNKNOWN_ELEMENT", tag,
                    f"<{tag}> 不是 SysDataModelXML 的字段，导入后会被静默丢弃")
            continue
        if tag in LIST_FIELDS:
            expect = LIST_FIELDS[tag]
            names = set()
            for sub in child:
                if sub.tag != expect:
                    d.error("UNKNOWN_ELEMENT", f"{tag}/{sub.tag}",
                            f"<{tag}> 的子元素必须是 <{expect}>，实际 <{sub.tag}>")
                names.add(sub.tag)
            if expect not in names and len(child) > 0:
                d.error("UNKNOWN_ELEMENT", tag,
                        f"<{tag}> 内部结构异常，无法反序列化为 List(Of {expect})")
            continue
        if tag in INT_FIELDS:
            try:
                int((child.text or "0").strip() or "0")
            except ValueError:
                d.error("BAD_INT", tag,
                        f"<{tag}> 必须是整数，实际 {(child.text or '').strip()!r}")
        elif tag in BOOL_FIELDS:
            value = (child.text or "").strip().lower()
            if value not in ("true", "false"):
                d.error("BAD_BOOL", tag,
                        f"<{tag}> 必须是 true/false，实际 {(child.text or '').strip()!r}")

    for tag, count in seen.items():
        if count > 1 and tag not in LIST_FIELDS:
            d.error("DUPLICATE_ELEMENT", tag,
                    f"<{tag}> 出现 {count} 次，反序列化会报重复元素")

    for required in ("ModelCode", "ModelNum"):
        if text_of(root, required) == "":
            d.error("MISSING_FIELD", required, f"<{required}> 不能为空")


def check_identity(root, d, expect_code, expect_num, env=None):
    code = text_of(root, "ModelCode")
    raw_num = text_of(root, "ModelNum")
    num = None
    try:
        num = int(raw_num) if raw_num != "" else None
    except ValueError:
        num = None

    if code and not re.fullmatch(r"[A-Z][A-Z0-9._]*", code):
        d.warning("MODELCODE_NAMING", "ModelCode",
                  f"模型代码 {code!r} 不是「系统缩写+模块缩写」的大写形式")

    if expect_code is not None and code and code != expect_code:
        d.error("EXPECT_MISMATCH", "ModelCode",
                f"XML 内 ModelCode={code!r} 与期望 {expect_code!r} 不一致")
    if expect_num is not None and num is not None and num != expect_num:
        d.error("EXPECT_MISMATCH", "ModelNum",
                f"XML 内 ModelNum={num} 与期望 {expect_num} 不一致")

    if text_of(root, "SysModelFlag").lower() == "true":
        d.error("SYSMODELFLAG", "SysModelFlag",
                "SysModelFlag=true 是系统级模型，导入会被服务端拒绝；必须 false")

    image = text_of(root, "ImageFile")
    if image == "":
        d.warning("IMAGEFILE_EMPTY", "ImageFile",
                  "ImageFile 恒非空，写 #LINKRES#<0~99>")
    elif not re.fullmatch(r"#LINKRES#\d+", image):
        d.warning("IMAGEFILE_FORMAT", "ImageFile",
                  f"ImageFile 格式应为 #LINKRES#数字，实际 {image!r}")

    if text_of(root, "MD5HASH") == "":
        d.info("MD5HASH_EMPTY", "MD5HASH",
               "MD5HASH 留空即可：导入时由服务端重算，不是文档哈希")

    cuscode = text_of(root, "CUSCODE")
    if cuscode:
        d.warning("CUSCODE_NONEMPTY", "CUSCODE",
                  f"CUSCODE 统一留空（2026-11-05 定）：客户归属由服务端按登录环境决定；"
                  f"model export 导出的参考模型可能带值，克隆时必须清空，实际 {cuscode!r}")

    for i in range(1, 6):
        tag = f"Ret{i}"
        if text_of(root, tag) not in ("", "0"):
            d.warning("RET_NONZERO", tag,
                      f"<{tag}> 样例恒为 0，语义无证据，保持 0")

    h5 = [t for t in ("H5List", "H5Detail", "H5Edit", "H5Chart", "H5NewRec",
                      "H5Para", "H5AttPara", "H5GridHeader", "H5GridDetail")
          if text_of(root, t) != ""]
    if h5 and env not in ("app", "fb"):
        d.warning("H5_NONEMPTY", ",".join(h5),
                  "目标环境不含 APP/FB 时 H5 字段应留空；确认目标环境"
                  "（--env app|fb 可启用对应检查）")

    return code, num


# ---------------------------------------------------------------- 参数

def param_slots(root):
    """返回 [{index, label, type, search, defval}]，index 从 1 开始。"""
    slots = []
    for i in range(1, 11):
        n = f"{i:02d}"
        slots.append({
            "index": i,
            "label": text_of(root, f"ParaLabel{n}"),
            "type": text_of(root, f"ParaType{n}"),
            "search": text_of(root, f"ParaSearchCode{n}"),
            "defval": text_of(root, f"ParaDefVal{n}"),
        })
    return slots


def check_params(root, slots, d):
    last = 0
    for slot in slots:
        i = slot["index"]
        if slot["label"]:
            last = i
        if slot["type"] and slot["type"] not in PARA_TYPES:
            # 词表取自源码枚举，语料里另有 TEXTAREA / 字符型 等写法；
            # 引擎不因取值在词表外而拒绝导入，故只作提示。
            d.info("PARATYPE_ILLEGAL", f"ParaType{i:02d}",
                   f"ParaType 不在已知词表（{'/'.join(sorted(PARA_TYPES))}），"
                   f"实际 {slot['type']!r}；词表可能不全，确认运行时是否生效")
        if slot["type"] in ("DROPDOWN", "DROPRELOAD") and not slot["search"]:
            d.warning("PARA_DROPDOWN_SOURCE", f"ParaType{i:02d}",
                      f"{slot['type']} 需要 ParaSearchCode{i:02d} 指定下拉来源模型代码")
        if slot["search"] and not slot["label"]:
            d.warning("PARA_ORPHAN", f"ParaSearchCode{i:02d}",
                      f"ParaSearchCode{i:02d} 有值但 ParaLabel{i:02d} 为空，参数位不会显示")
        if not slot["label"] and (slot["type"] or slot["search"] or slot["defval"]):
            d.warning("PARA_ORPHAN", f"ParaLabel{i:02d}",
                      f"参数 {i} 只填了类型/来源/默认值，标签为空")

    for slot in slots[:last]:
        if not slot["label"]:
            d.warning("PARA_GAP", f"ParaLabel{slot['index']:02d}",
                      f"参数 {slot['index']} 标签为空但后续参数有值，位置参数会错位")
    return last


def check_placeholders(root, slots, last, is_main, d):
    """
    {N} / #列名# / 字面花括号。

    未定义的 {N} 只报 warning：附加模型（#501、#1000 等）本来就可能由调用方传参，
    样例 `ERAQA101010X501X#1000` 就是这样用 `{4}`/`{5}` 的，判 error 会误伤。
    行级占位符出现在 SQLScript 只对主模型（#10）提示——附加模型的检查脚本能拿到行数据。
    """
    defined = {s["index"] - 1: s for s in slots if s["label"]}
    used = set()

    for field in SCRIPT_FIELDS:
        text = text_of(root, field)
        if not text:
            continue

        for match in PARAM_INDEX_RE.finditer(text):
            idx = int(match.group(1))
            used.add(idx)
            if idx == SYSTEM_BOX_PARAM_INDEX:
                continue  # {10} 由系统传入（调用方文本框内容），不是用户参数位
            if idx > SYSTEM_BOX_PARAM_INDEX:
                d.error("PARAM_INDEX_UNDEFINED", field,
                        f"{{{idx}}} 超出参数上限（用户参数 {{0}}~{{{SYSTEM_BOX_PARAM_INDEX - 1}}}，"
                        f"{{{SYSTEM_BOX_PARAM_INDEX}}} 为系统传入的文本框内容）")
            elif idx not in defined:
                d.warning("PARAM_INDEX_UNDEFINED", field,
                          f"{{{idx}}} 没有对应参数（ParaLabel{idx + 1:02d} 为空）："
                          "主模型会把它原样留在脚本里；附加模型可能由调用方传参，确认调用链")

        leftover = BRACE_TOKEN_RE.sub("", text)
        # lang:{zh:...,vie:...} 多语言令牌是平台合法写法（TAMPER 语料 SQL 值内实证），花括号不算未转义
        leftover = re.sub(r"lang:\{[^{}]*\}", "", leftover)
        if field in BRACE_FIELDS and ("{" in leftover or "}" in leftover):
            # FB 500 的字段映照 JSON（语料 21 处一致写法）花括号是结构本身，不报
            if field == "SQLScript" and _is_json_object(text):
                pass
            else:
                d.warning("BRACE_UNESCAPED", field,
                          "脚本含未转义的字面花括号；经 string.Format 时会抛异常并回退逐参替换，"
                          "需要字面花括号时写 {{ }}")

        if field in ROW_SCRIPT_FIELDS:
            continue
        if field == "SQLScript" and is_main:
            # FB 页面族模型（ModelCode 含 "."，如 TMESEXC0510X.BH#10）在页面行上下文执行，行级占位符合法
            family = "." in (text_of(root, "ModelCode") or "")
            check_row_tokens(text, field, d,
                             severity="info" if family else "warning")

    for slot in slots:
        if slot["label"] and (slot["index"] - 1) not in used:
            d.warning("PARAM_UNUSED", f"ParaLabel{slot['index']:02d}",
                      f"参数 {slot['index']} 已定义但所有脚本都没引用 "
                      f"{{{slot['index'] - 1}}}")


def _is_json_object(text):
    try:
        return isinstance(json.loads(text), dict)
    except (json.JSONDecodeError, ValueError):
        return False


def _has_dmusage(root):
    """是否注册了 AI 工具（存在 DMUsage 条目）——PH_UNGUARDED_ROW 只查 AI 调用模型。"""
    el = root.find("DMUsage")
    if el is None:
        return False
    return any(u.tag == "DMUsage" for u in el)


def is_runtime_token(name):
    """运行时占位符（非本模型列名）：大小写不敏感匹配前缀与白名单。"""
    upper = name.upper()
    if upper in TOKEN_EXACT:
        return True
    return upper.startswith(TOKEN_PREFIXES_UPPER)


def check_row_tokens(text, field, d, severity="warning"):
    for match in ROW_TOKEN_RE.finditer(text):
        name = match.group(1)
        if is_runtime_token(name):
            continue
        if severity == "info":
            d.info("ROW_TOKEN_IN_QUERY", field,
                   f"#{name}# 是行级占位符：FB 页面族模型在页面行上下文执行属合法用法；"
                   "若为运行器主模型则不会被替换")
        else:
            d.warning("ROW_TOKEN_IN_QUERY", field,
                      f"主模型 SQLScript 没有当前行，#{name}# 不会被替换"
                      "（行级占位符只能用在编辑/新增/删除/动作脚本）")
        return


def check_placeholder_pairs(root, d, is_ai):
    """占位符配对静态检查（R-20261122-01 修正版，纯文本扫描）。

    引擎语义：\\#.+?\\# / \\@.+?\\@ 按行非贪婪配对（GlobalFormula.vb:44-45）；
    --LINKAUTOREPLACEEMPTYCOLUMNS 开启时未匹配跨度整体清空（GlobalFormula.vb:708-713）。
    语料实证（TMESPUR20#10 等）：不带该标记且 DM 非空时，一行多个裸 @ 的 T-SQL
    变量写法**不会被吞**，可正常工作。因此严格检查只在「清理会激活」的场景报 error：
    AI 调用模型（有 DMUsage，AIAction 链路实测会清理，TLPSR 事故）或脚本自带
    --LINKAUTOREPLACEEMPTYCOLUMNS 标记。
    """
    for field in SQL_SCRIPT_FIELDS:
        text = text_of(root, field)
        if not text:
            continue
        strict = "--LINKAUTOREPLACEEMPTYCOLUMNS" in text
        in_embedded = False  # --LINKSCRIPTGET/RUN 内嵌脚本体内，@/# 由标记语法消费
        num_prefix_reported = False
        unguarded_reported = 0
        for line in text.splitlines():
            if "--LINKSCRIPTGET" in line or "--LINKSCRIPTRUN" in line:
                in_embedded = True
                continue
            if in_embedded:
                if line.strip() == "#":
                    in_embedded = False
                continue

            # PH_HASH_ODD：无法配对的 #（warning——语料校准：色值字面量 #E0AFA1、
            # 标记模式下奇数 # 行均有生产存活反例，非必然事故；跨行吞内容属
            # BROSDEV AIAction 实测，机制版本差异待 LINK #13 一并查证）
            if strict and line.count("#") % 2 == 1:
                tail = line[line.rfind("#") + 1:].strip()
                d.warning("PH_HASH_ODD", field,
                          f"本行有奇数个 #，存在无法配对的残留：引擎按 #…# 宽松配对，"
                          f"残留 # 可能与后续占位符错配吞掉内容；含 # 的 SQL 字面量建议改用 "
                          f"CHAR(35) 拼接；本行残留片段 {tail[:40]!r}")

            # PH_AT_ILLEGAL_SPAN：#…# / @…@ 跨度内容非法（error，仅严格模式）
            if strict:
                for match in PAIR_SPAN_RE.finditer(line):
                    content = match.group(1) if match.group(1) is not None else match.group(2)
                    if not content:
                        continue
                    upper = content.upper()
                    if upper.startswith(SPAN_LEGAL_PREFIXES):
                        continue
                    if SPAN_ILLEGAL_RE.search(content):
                        delim = "@" if match.group(2) is not None else "#"
                        d.error("PH_AT_ILLEGAL_SPAN", field,
                                f"{delim}…{delim} 跨度 {content[:40]!r} 内含引号/空白/SQL 语法字符："
                                f"本模型经占位符清理层，引擎按 {delim}…{delim} 宽松配对会把它当"
                                "占位符吞掉（T-SQL 局部变量请每行至多一个裸 @，或改用 CHAR(35) 拼接）；"
                                "若确属合法占位符请在 SPAN_LEGAL_PREFIXES 登记")

            # PH_NUM_PREFIX：0#列名#（info：合法惯用法、语料 81 处在用；
            # 但列未传入时残留字面量报「非布尔类型表达式」——语料校准降级 2026-11-25）
            if not num_prefix_reported:
                for match in NUM_PREFIX_RE.finditer(line):
                    col = match.group(1)
                    d.info("PH_NUM_PREFIX", field,
                           f"0#{col}# 是数字列防呆惯用法（列必有值时合法），"
                           f"但 {col} 未传入时会残留字面量 0#{col}#，"
                           "报「非布尔类型表达式」；确认列必然在行数据中，"
                           f"或改用 CASE WHEN ISNUMERIC('#{col}#')=1 THEN CAST('#{col}#' AS DECIMAL) ELSE 0 END")
                    num_prefix_reported = True
                    break

            # PH_UNGUARDED_ROW：AI 模型里未守卫的 N'#列#'（warning）
            if is_ai and unguarded_reported < 3 and UNGUARDED_ROW_RE.search(line):
                up = line.upper()
                if "CHAR(35)" not in up and "ISNULL" not in up:
                    d.warning("PH_UNGUARDED_ROW", field,
                              "N'#列#' 在列未传入时残留字面量，AI 写库会把字符串 #列# 写进库；"
                              "同行加 CHAR(35) 判据守卫，例："
                              "CASE WHEN N'#CLIENT#'='' OR N'#CLIENT#' LIKE "
                              "CHAR(35)+'%'+CHAR(35) THEN ... ")
                    unguarded_reported += 1


# ---------------------------------------------------------------- 分隔符与标记

def check_separators(root, d):
    call = text_of(root, "CallFunction")
    if call:
        if "~<!>~" in call:
            if "~" in call.replace("~<!>~", ""):
                d.warning("SEPARATOR_MIXED", "CallFunction",
                          "同时出现 ~<!>~ 与单字符 ~，分段结果不可预期")
        elif "~" in call:
            d.warning("OLD_SEPARATOR", "CallFunction",
                      "使用旧单字符 ~ 分隔符；产出必须用 ~<!>~（读旧容忍）")

    script = text_of(root, "SQLScript")
    if re.search(r"LINKDATAMINE(?!~<!>~)~", script):
        d.warning("OLD_SEPARATOR", "SQLScript",
                  "LINKDATAMINE 用旧单字符 ~；产出必须写 LINKDATAMINE~<!>~<行号>")


def check_flags(root, d):
    for field in SCRIPT_FIELDS:
        text = text_of(root, field)
        if not text or not re.search(r"--(?:LINK|DISABLE)", text):
            continue
        for line in text.splitlines():
            # 只看 `--` 之后的部分：SQL 里 `--` 到行尾都是注释，标记既可能单独成行，
            # 也可能缀在语句行尾（`SELECT ... --LINKSAVEONENTERKEY`），两种都要认。
            pos = line.find("--")
            if pos < 0:
                continue
            comment = line[pos:]
            for flag in FLAG_RE.findall(comment):
                if flag in FLAG_UNEVIDENCED:
                    d.info("FLAG_UNEVIDENCED", field,
                           f"{flag} 源码有解析但样例无证据，参数格式须读源码确认")
                    continue
                if flag not in FLAG_FIELD:
                    d.warning("FLAG_UNKNOWN", field,
                              f"{flag} 不在已知标记表内，可能是拼写错误")
                    continue
                expected = FLAG_FIELD[flag]
                if expected:
                    allowed = expected if isinstance(expected, (set, frozenset)) else {expected}
                    if field not in allowed:
                        d.warning("FLAG_WRONG_FIELD", field,
                                  f"{flag} 应写在 {'/'.join(sorted(allowed))}，写在 {field} 不会被解析")

                if flag == "--LINKREQUIRED":
                    value = comment.split(flag, 1)[1].strip()
                    if not value.startswith(":") or not value[1:].strip():
                        d.warning("FLAG_FORMAT", field,
                                  "--LINKREQUIRED 格式为 --LINKREQUIRED:列1,列2")
                elif flag == "--LINKDATAMINELAYOUT":
                    value = comment.split(flag, 1)[1].strip()
                    parts = value.lstrip(":").split(",")
                    if not value.startswith(":") or len(parts) != 2 \
                            or not all(p.strip().isdigit() for p in parts):
                        d.warning("FLAG_FORMAT", field,
                                  "--LINKDATAMINELAYOUT 格式为 --LINKDATAMINELAYOUT:比例1,比例2")

        for flag in ("--LINKSCRIPTGET", "--LINKSCRIPTRUN"):
            if flag not in text:
                continue
            for line in text.splitlines():
                if flag not in line:
                    continue
                value = line.split(flag, 1)[1]
                if not re.match(r"@[^:\s]+:", value):
                    d.warning("FLAG_FORMAT", field,
                              f"{flag} 格式为 {flag}@连接代码:脚本，末尾单独一行 # 结束")
            tail = text.rsplit(flag, 1)[1]
            if not re.search(r"(?m)^#\s*$", tail):
                d.warning("FLAG_FORMAT", field,
                          f"{flag} 内嵌脚本缺少结束行（单独一行的 #）")


# ---------------------------------------------------------------- CubeSetting

def check_cube(root, d, columns):
    el = root.find("CubeSetting")
    model_code = text_of(root, "ModelCode")
    model_num = text_of(root, "ModelNum")

    lang_of = {}
    formula_cols = []
    if el is not None:
        for cube in el:
            if cube.tag != "DMCubeSetting":
                continue
            for tag in cube:
                if tag.tag not in CUBE_ATTRS:
                    d.error("UNKNOWN_ELEMENT", f"CubeSetting/{tag.tag}",
                            f"<DMCubeSetting> 无 {tag.tag} 字段，导入后会被丢弃")
                elif tag.tag in CUBE_INT:
                    try:
                        int((tag.text or "0").strip() or "0")
                    except ValueError:
                        d.error("BAD_INT", f"CubeSetting/{tag.tag}",
                                f"{tag.tag} 必须是整数，实际 {(tag.text or '').strip()!r}")

            col = field_text(cube, "COLNAME")
            coltype = field_text(cube, "COLTYPE")
            formula = field_text(cube, "FORMULA")
            dm_code = field_text(cube, "DMCODE")
            dm_num = field_text(cube, "DMNUM")

            if not col:
                # 空 COLNAME 的条目确实无效，但语料里存在这种写法（模型标题行 /
                # 设计器残留），且同列另有正常语言行时不影响标题，故只提示不阻断。
                d.warning("CUBE_COLNAME", "CubeSetting",
                          "DMCubeSetting 缺 COLNAME，该条设置无效（若是模型标题行可忽略）")
                continue
            if not coltype.startswith("LANGUAGE-"):
                d.warning("CUBE_COLTYPE", f"CubeSetting/{col}",
                          f"COLTYPE 应为 LANGUAGE-<语言代码>，实际 {coltype!r}")
            else:
                lang_of.setdefault(col, set()).add(coltype)
            if formula:
                formula_cols.append(col)
            if (dm_code and dm_code != model_code) or (dm_num and dm_num != model_num):
                d.warning("CUBE_DMKEY", f"CubeSetting/{col}",
                          f"DMCODE/DMNUM={dm_code}#{dm_num} 与模型 "
                          f"{model_code}#{model_num} 不一致，导入时按实例编号覆盖")

    if formula_cols:
        d.warning("CUBE_FORMULA", "CubeSetting",
                  f"{len(formula_cols)} 列填了 FORMULA（历史遗留），生成时一律留空："
                  + ",".join(formula_cols[:10]))

    all_langs = set()
    for langs in lang_of.values():
        all_langs |= langs
    if len(all_langs) > 1:
        for col, langs in lang_of.items():
            missing = all_langs - langs
            if missing:
                d.info("CUBE_LANG_GAP", f"CubeSetting/{col}",
                       f"{col} 缺少 {'/'.join(sorted(missing))}，该语言下标题回落列名"
                       "（存量模型常见；新模型按每列×每语言补齐）")

    if not columns:
        d.info("CUBE_UNCHECKED", "CubeSetting",
               "未提供 --columns，跳过「覆盖实际返回列」检查（可用 tlk model run 的 columns）")
        return

    cube_cols = set(lang_of)
    skip = lambda c: c.upper() == "LINKROWID" or c.upper().startswith("LINKRESERVE_")
    for col in columns:
        if col and not skip(col) and col not in cube_cols:
            d.warning("CUBE_UNCOVERED", f"CubeSetting/{col}",
                      f"返回列 {col} 没有 CubeSetting，标题回落为列名")
    for col in cube_cols:
        if not skip(col) and col not in columns:
            d.warning("CUBE_STALE", f"CubeSetting/{col}",
                      f"CubeSetting 里的 {col} 不在本次返回列中（列名已改？）")


# ---------------------------------------------------------------- DMUsage

def check_usage(root, d):
    el = root.find("DMUsage")
    if el is None:
        return
    model_code = text_of(root, "ModelCode")
    model_num = text_of(root, "ModelNum")
    for usage in el:
        if usage.tag != "DMUsage":
            continue
        for tag in usage:
            if tag.tag not in USAGE_ATTRS:
                d.error("UNKNOWN_ELEMENT", f"DMUsage/{tag.tag}",
                        f"<DMUsage> 无 {tag.tag} 字段，导入后会被丢弃")
            elif tag.tag in USAGE_INT:
                try:
                    int((tag.text or "0").strip() or "0")
                except ValueError:
                    d.error("BAD_INT", f"DMUsage/{tag.tag}",
                            f"{tag.tag} 必须是整数，实际 {(tag.text or '').strip()!r}")
        script = field_text(usage, "SCRIPT")
        if script:
            # 合法域 = eModelScriptType（LinkDefine.cs:427-436：BaseScript=0/CreateScript=1/
            # UpdateScript=2/DeleteScript=3/TreateScript=4），AI 执行允许 0~4（2026-11-25 审查定）。
            sc = int(script)  # USAGE_INT 已保证为整数
            if not 0 <= sc <= 4:
                d.error("USAGE_SCRIPT", "DMUsage",
                        f"SCRIPT={sc} 超出 eModelScriptType 合法域 0~4，运行时无法解析")
            elif sc in (1, 2):
                d.info("USAGE_SCRIPT", "DMUsage",
                       f"SCRIPT={sc}（新增/编辑）语料未见此取值，平台定义见 "
                       "eModelScriptType 0~4，本环境如此使用可忽略")
        if not field_text(usage, "DMUSAGE"):
            d.info("USAGE_EMPTY", "DMUsage", "DMUSAGE 为空，该条使用说明不生效")
        dm_code = field_text(usage, "DMCODE")
        dm_num = field_text(usage, "DMNUM")
        if (dm_code and dm_code != model_code) or (dm_num and dm_num != model_num):
            d.warning("USAGE_DMKEY", "DMUsage",
                      f"DMCODE/DMNUM={dm_code}#{dm_num} 与模型 "
                      f"{model_code}#{model_num} 不一致")


# ---------------------------------------------------------------- ModelSetting

def walk_keys(obj, path, visit):
    if isinstance(obj, dict):
        for key, value in obj.items():
            visit(key, path)
            walk_keys(value, f"{path}.{key}", visit)
    elif isinstance(obj, list):
        for item in obj:
            walk_keys(item, path, visit)


def check_modelsetting(root, d):
    text = text_of(root, "ModelSetting")
    if not text:
        return
    try:
        data = json.loads(text)
    except json.JSONDecodeError as e:
        if "{" in text and (PARAM_INDEX_RE.search(text) or ROW_TOKEN_RE.search(text)):
            d.warning("MODELSETTING_JSON_DYNAMIC", "ModelSetting",
                      f"占位符替换后才能解析（当前 {e.msg}），确认替换后是合法 JSON")
        else:
            d.error("MODELSETTING_JSON", "ModelSetting",
                    f"JSON 解析失败（{e.msg}），运行时静默当作空配置")
        return

    lower_map = {k.lower(): k for k in SETTING_KEYS}

    def visit(key, path):
        if key in SETTING_DEAD_KEYS:
            d.warning("MODELSETTING_DEAD_KEY", f"ModelSetting{path}",
                      f"{key} 没有运行时读取方，行为由 --LINKxxx 脚本标记控制")
            return
        if key in SETTING_KEYS:
            return
        official = lower_map.get(key.lower())
        if official:
            d.warning("MODELSETTING_CASE", f"ModelSetting{path}",
                      f"键名大小写错误：{key!r} 应为 {official!r}，写错即静默失效")
        elif not key.isupper():
            d.warning("MODELSETTING_UNKNOWN_KEY", f"ModelSetting{path}",
                      f"{key!r} 不在运行时读取的键表内，确认拼写")

    walk_keys(data, "", visit)


# ---------------------------------------------------------------- 模型族一致性（--env）

def check_family(root, env, d):
    """目标环境为 APP / FB 时的模型族一致性检查。规则依据 references/endpoints.md。"""
    if env == "app":
        hdr = text_of(root, "H5GridHeader")
        dtl = text_of(root, "H5GridDetail")
        if bool(hdr) != bool(dtl):
            d.error("FAMILY_GRID_PAIR", "H5GridHeader/H5GridDetail",
                    "表格模式要求 H5GRIDHDR 与 H5GRIDDTL 成对出现（H5GRIDHDR 非空即表格模式，"
                    "行模板为空则只剩表头与分页行）")
        if not text_of(root, "H5Para"):
            d.error("FAMILY_H5PARA_EMPTY", "H5Para",
                    "APP 参数区必须有显式 H5PARA 模板；服务端兜底已删除，留空即无参数区")
        if not text_of(root, "H5List") and not hdr:
            d.error("FAMILY_LIST_TEMPLATE", "H5List/H5GridHeader",
                    "APP 列表无内容模板：H5List（卡片列表）与 H5GridHeader（表格模式）必须二选一")
        if text_of(root, "SQLUpdateScript") and not text_of(root, "H5Edit"):
            d.warning("FAMILY_EDIT_TEMPLATE", "H5Edit",
                      "有编辑脚本但 H5Edit 为空：新服务端不再兜底生成编辑表单，"
                      "APP 编辑页将无内容")
        if text_of(root, "SQLNew") and "--LINKADDNEWROWS" not in text_of(root, "SQLNew") \
                and not text_of(root, "H5NewRec"):
            d.warning("FAMILY_NEWREC_TEMPLATE", "H5NewRec",
                      "有新增脚本（按钮式新增）但 H5NewRec 为空：新服务端不再兜底生成新增表单")

    elif env == "fb":
        raw_num = text_of(root, "ModelNum")
        if raw_num != "500":
            return  # 500 伴生模型的检查；主模型侧无可静态判定的族约束
        if text_of(root, "ConnString").upper() == "LINKMENUITEM":
            return  # 菜单/列表注册模型走 LINKMENUITEM 独立链路，不是 linkDMFormData 表单定义
        setting = text_of(root, "H5Para")
        if not setting:
            d.error("FAMILY_H5PARA_EMPTY", "H5Para",
                    "500 伴生模型的 H5Para 即表单设置(formSetting JSON)，为空则表单无定义")
            return
        if "{" in setting:
            try:
                setting_obj = json.loads(setting)
            except json.JSONDecodeError as e:
                d.error("FAMILY_FORMSETTING_JSON", "H5Para",
                        f"formSetting 不是合法 JSON（{e.msg}）；formtemplate/"
                        "formData/tableData/selectList 都从这里读取")
            else:
                if isinstance(setting_obj, dict):
                    if not setting_obj.get("formtemplate"):
                        d.warning("FAMILY_FORMTEMPLATE_MISSING", "H5Para",
                                  "formSetting 缺 formtemplate（LINKFORMMOD 骨架编号，"
                                  "语料 21 个 #500 全部填写）；缺它表单骨架无从加载")
                    for key in ("formbtns", "selectData"):
                        if setting_obj.get(key) not in (None, [], {}):
                            d.info("FAMILY_FORMSETTING_FIELD", f"H5Para.{key}",
                                   f"{key} 非空：语料 259 个 FB 模型恒空，按钮逻辑通常由 "
                                   "#501+ 动作模型与骨架 btns 承担，确认是否有意使用")
        if '"#FORMDATA#"' in setting:
            pass  # 正确写法：带双引号的字面量
        elif "#FORMDATA#" in setting:
            d.error("FAMILY_FORMDATA_QUOTES", "H5Para",
                    '#FORMDATA# 必须写成带双引号的字面量 "#FORMDATA#"——服务端按 '
                    "完整 '\"#FORMDATA#\"' 替换（SysDataModel2.vb:58），缺引号则 formData 替换不上，"
                    "静默返回空表单")
        if not text_of(root, "SQLScript"):
            d.error("FAMILY_FORMDATA_EMPTY", "SQLScript",
                    "500 伴生模型的 SEARCHSELECT 承载 formData 定义，为空则表单无数据结构")


# ---------------------------------------------------------------- 入口

def _mask_sql(sql):
    """注释与字符串字面量内容置空（保持长度），避免其内逗号/括号干扰扫描。"""
    out = list(sql)
    i, n = 0, len(sql)
    while i < n:
        c = sql[i]
        if c == "'":
            i += 1
            while i < n:
                if sql[i] == "'":
                    if i + 1 < n and sql[i + 1] == "'":
                        out[i] = out[i + 1] = " "
                        i += 2
                        continue
                    break
                out[i] = " "
                i += 1
            i += 1
        elif c == "-" and i + 1 < n and sql[i + 1] == "-":
            while i < n and sql[i] != "\n":
                out[i] = " "
                i += 1
        elif c == "/" and i + 1 < n and sql[i + 1] == "*":
            while i + 1 < n and not (sql[i] == "*" and sql[i + 1] == "/"):
                out[i] = " "
                i += 1
            i += 2
        else:
            i += 1
    return "".join(out)


def _split_top_level(s):
    """按顶层逗号切分（括号深度归零处才切），过滤空段。"""
    out, depth, cur = [], 0, ""
    for ch in s:
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
        if ch == "," and depth == 0:
            out.append(cur.strip())
            cur = ""
        else:
            cur += ch
    out.append(cur.strip())
    return [x for x in out if x]


def _balanced(sql, i):
    """sql[i] 必须是 '('，返回与它配对的 ')' 下标。"""
    depth = 0
    n = len(sql)
    while i < n:
        if sql[i] == "(":
            depth += 1
        elif sql[i] == ")":
            depth -= 1
            if depth == 0:
                return i
        i += 1
    return -1


def _iter_inserts(sql):
    """逐条产出 (列清单文本, VALUES 值文本)。INSERT..SELECT 不产出。"""
    for m in re.finditer(r"INSERT\s+INTO\s+[\w.\[\]]+", sql, re.I):
        i = m.end()
        while i < len(sql) and sql[i].isspace():
            i += 1
        if i >= len(sql) or sql[i] != "(":
            continue
        j = _balanced(sql, i)
        if j < 0:
            continue
        cols_txt = sql[i + 1:j]
        mv = re.match(r"\s*VALUES\s*\(", sql[j + 1:], re.I)
        if not mv:
            continue  # INSERT..SELECT / 其他形态，静态比对待人工
        k0 = j + 1 + mv.end() - 1
        k = _balanced(sql, k0)
        if k < 0:
            continue
        yield cols_txt, sql[k0 + 1:k], m


def check_sql_lint(root, d):
    """脚本轻量 lint（best-effort，复杂形态保守跳过）：
    ① SQL_CTE_LEADING（error）：独立成行的 WITH 前一语句不以 ; 结尾（R-20261122-12）；
    ② INSERT INTO .. (列) VALUES (..) 列/值数目比对（括号平衡扫描，逐 INSERT 语句）；
    ③ CubeSetting 列级 COLNAME 与 SQLScript 输出别名对齐（仅对纯投影 SQL 检查，
       含 CASE/子查询等复杂形态整体跳过，避免误报）。"""
    for tag in ("SQLScript", "SQLUpdateScript", "SQLNew", "SQLRemove", "SQLClear"):
        sql = text_of(root, tag)
        if not sql:
            continue
        masked = _mask_sql(sql)

        # SQL_CTE_LEADING：注释/字符串已置空，独立成行的 WITH 才会被看到
        offset = 0
        for line in masked.splitlines(True):
            if re.match(r"\s*WITH\b", line, re.I):
                prev = masked[:offset].rstrip()
                # 批内首条 / 跟在 BEGIN/END/ELSE 后的 WITH 合法（语料实证）；
                # 仅跟在数据语句（SELECT/INSERT/UPDATE/DELETE/MERGE）后且缺 ; 时报
                if prev and prev[-1] != ";" \
                        and not re.search(r"\b(BEGIN|END|ELSE)\s*$", prev, re.I):
                    d.error("SQL_CTE_LEADING", tag,
                            "WITH 的前一语句（SELECT/INSERT/UPDATE/DELETE/MERGE 类）"
                            "不以 ; 结尾：T-SQL 报「关键字 'with' 附近有语法错误」；"
                            "写成 ;WITH 或给前一语句补分号")
                    break
            offset += len(line)

        for cols_txt, vals_txt, m in _iter_inserts(masked):
            cols = _split_top_level(cols_txt)
            groups = _split_top_level(vals_txt)
            # 单行：groups == [内容]；多行：groups == ['(...)', '(...)', ...]
            if len(groups) > 1 and all(g.startswith("(") and g.endswith(")") for g in groups):
                rows = [g[1:-1] for g in groups]
            else:
                rows = [vals_txt]
            for ri, row in enumerate(rows, 1):
                nv = len(_split_top_level(row))
                if len(cols) != nv:
                    d.warning("INSERT_COLVAL_MISMATCH", tag,
                              f"INSERT INTO 列数 {len(cols)} 与 VALUES 值数 {nv} 不一致"
                              f"（第 {ri} 组；CONVERT(...) 等函数内逗号已按括号深度处理）；"
                              f"实机报「列的数目大于 VALUES 子句中指定的值的数目」即此类问题")

    # CubeSetting COLNAME vs SQLScript 别名（保守：仅纯投影 SQL 检查）
    cube = root.find("CubeSetting")
    colnames = []
    if cube is not None:
        for el in cube.iter("DMCubeSetting"):
            cn = field_text(el, "COLNAME")
            if cn and not cn.startswith("LINKRESERVE_") and not cn.startswith("LANGUAGE-"):
                colnames.append(cn)
    if colnames:
        sql = _mask_sql(text_of(root, "SQLScript") or "")
        names, legacy_alias, reliable = set(), False, True
        for seg in re.split(r"\bUNION ALL\b|\bUNION\b", sql, flags=re.I):
            mm = re.search(r"\bSELECT\b(.*?)(?:\bFROM\b|$)", seg, re.S | re.I)
            if not mm:
                reliable = False
                break
            head = mm.group(1)
            if re.search(r"\bCASE\b|\bTOP\b|\(", head, re.I):
                reliable = False
                break  # 复杂投影：整体放弃，不误报
            for item in _split_top_level(head):
                m2 = re.match(r"^(\S+)\s+AS\s+(\w+)$", item, re.I)
                if not m2:
                    parts = item.split()
                    if len(parts) == 2 and re.match(r"^[\w\u4e00-\u9fff]+$", parts[1]):
                        m2 = re.match(r"^(\S+)\s+(\w+)$", item)
                if m2:
                    expr, alias = m2.group(1), m2.group(2)
                    names.add(alias)
                    if re.search(r"[\u4e00-\u9fff]", alias):
                        legacy_alias = True
                    # 底层列名候选：简单列引用取其名（带前缀取末段）
                    if re.match(r"^\w+(\.\w+)*$", expr):
                        names.add(expr.split(".")[-1])
                    continue
                if re.match(r"^\w+(\.\w+)*$", item):
                    names.add(item.split(".")[-1])
                else:
                    reliable = False
                    break
            if not reliable:
                break
        if reliable and names:
            stale = [c for c in colnames if c not in names]
            if stale:
                d.warning("CUBE_COLNAME_UNMATCHED", "CubeSetting",
                          f"列级 COLNAME {stale} 未出现在 SQLScript 结果集列名"
                          f"（别名或底层列名）中——开窗/列表按 COLNAME 匹配结果集，"
                          f"对不上会渲染空行（见 datasearch-windows.md）")
        if legacy_alias:
            d.info("SQL_ALIAS_LEGACY", "SQLScript",
                   "SELECT 含中文显示别名（早期样例风格）。新模型推荐：SQL 直接用表列名，"
                   "多语言标题走 CubeSetting（COLNAME=结果集列名，运行器翻译）/"
                   "H5 模板内联 label（APP）；计算列可用英文标识符别名。存量模型可保留不迁移。")


def validate_tree(root, expect_code=None, expect_num=None, columns=None, env=None):
    d = Diagnostics()

    if root.tag != ROOT_TAG:
        d.error("ROOT_TAG", root.tag,
                f"根元素必须是 <{ROOT_TAG}>，实际 <{root.tag}>")
        return d, "", None

    check_structure(root, d)
    code, num = check_identity(root, d, expect_code, expect_num, env)
    # 主模型 = 编号 10，或自带列表/表头模板的模型（索引自证 KEEWAYZUP10#5、
    # TMESPUR01#9 也是主模型）；其余每个 ModelNum 是附加模型
    is_main = num == 10 or bool(text_of(root, "H5List") or text_of(root, "H5GridHeader"))
    slots = param_slots(root)
    last = check_params(root, slots, d)
    check_placeholders(root, slots, last, is_main, d)
    check_placeholder_pairs(root, d, _has_dmusage(root))
    check_separators(root, d)
    check_flags(root, d)
    check_sql_lint(root, d)
    check_cube(root, d, columns)
    check_usage(root, d)
    check_modelsetting(root, d)
    check_family(root, env, d)
    return d, code, num


def validate_file(path, expect_code=None, expect_num=None, columns=None, env=None):
    try:
        with open(path, encoding="utf-8-sig") as f:
            raw = f.read()
    except OSError as e:
        return {"error": "IO", "message": f"读取失败：{e}", "file": path}

    try:
        root = ET.fromstring(raw)
    except ET.ParseError as e:
        diag = Diagnostics()
        diag.error("XML_PARSE", "", f"XML 解析失败：{e}")
        return _result(path, "", None, diag)

    diag, code, num = validate_tree(root, expect_code, expect_num, columns, env)
    return _result(path, code, num, diag)


def _result(path, code, num, diag):
    summary = diag.summary()
    result = {
        "file": path,
        "model": {"code": code, "num": num},
        "summary": summary,
        "diagnostics": diag.items,
    }
    if summary["error"]:
        result = {
            "error": "VALIDATE",
            "message": f"发现 {summary['error']} 个 error 级诊断，先修再导入",
            **result,
        }
    return result


def parse_columns(raw):
    """把 `--columns COL1,COL2` 的原始字符串转成列名列表。"""
    if not raw:
        return None
    return [c.strip() for c in raw.split(",") if c.strip()]
