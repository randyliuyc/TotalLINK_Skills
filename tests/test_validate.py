#!/usr/bin/env python3
"""模型静态诊断的回归测试。

语料即 golden set：674→673 个真实语料应当全部 0 error
（2026-11-14 校准前有 5 个，其中 4 个是级别误判、1 个是损坏数据已删除）。

pytest 可原样收集本文件；不装 pytest 时也可直接跑：
    python3 -m unittest discover tests
"""

import glob
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "model-designer", "scripts"))

import validate_model  # noqa: E402

CORPUS_DIR = os.path.join(ROOT, "model-designer", "references", "samples-corpus")
# 2026-11-14 删除 1 个损坏语料（ModelSetting 为 0x7F）后的基线
CORPUS_BASELINE = 673


def corpus_files():
    return sorted(
        glob.glob(os.path.join(CORPUS_DIR, "**", "*.xml"), recursive=True)
    )


def errors_of(result):
    return [d for d in result.get("diagnostics", []) if d["severity"] == "error"]


def codes_of(result, severity=None):
    return [
        d["code"]
        for d in result.get("diagnostics", [])
        if severity is None or d["severity"] == severity
    ]


def validate_text(xml):
    """把 XML 文本写成临时文件后校验（validate_file 只接受路径）。"""
    fd, path = tempfile.mkstemp(suffix=".xml")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(xml)
        return validate_model.validate_file(path)
    finally:
        os.unlink(path)


MINIMAL = """<SysDataModelXML>
  <ModelCode>TESTA01</ModelCode>
  <ModelNum>{num}</ModelNum>
  <ModelDesc>t</ModelDesc>
  <SysModelFlag>false</SysModelFlag>
  <ImageFile>#LINKRES#1</ImageFile>
  <MD5HASH></MD5HASH>
  {extra}
</SysDataModelXML>"""


class CorpusRegressionTest(unittest.TestCase):
    def test_corpus_not_empty(self):
        self.assertGreater(len(corpus_files()), 0, "语料目录为空")

    def test_corpus_count_matches_baseline(self):
        """语料数量变化应当是有意的：删/加语料时同步这个基线。"""
        self.assertEqual(len(corpus_files()), CORPUS_BASELINE)

    def test_no_error_on_real_corpus(self):
        for path in corpus_files():
            rel = os.path.relpath(path, ROOT)
            with self.subTest(corpus=rel):
                errs = errors_of(validate_model.validate_file(path))
                self.assertEqual(
                    errs, [], f"{rel} 出现 error 级诊断：{errs}"
                )


class RuleCalibrationTest(unittest.TestCase):
    """2026-11-14 与维护者逐条确认过的级别口径，改动需同步这里。"""

    def test_system_box_param_index_10_is_allowed(self):
        """{10} 是系统传入的调用方文本框内容，不是第 11 个用户参数。"""
        result = validate_text(
            MINIMAL.format(num=10, extra="<SQLScript>SELECT 1 WHERE A LIKE '%{10}%'</SQLScript>")
        )
        self.assertEqual(errors_of(result), [])
        self.assertNotIn("PARAM_INDEX_UNDEFINED", codes_of(result))

    def test_param_index_11_is_error(self):
        result = validate_text(
            MINIMAL.format(num=10, extra="<SQLScript>SELECT {11}</SQLScript>")
        )
        self.assertIn("PARAM_INDEX_UNDEFINED", codes_of(result, "error"))

    def test_unknown_para_type_is_info_not_error(self):
        """TEXTAREA / 字符型 等词表外取值：引擎不因此拒导入，只作提示。"""
        result = validate_text(
            MINIMAL.format(
                num=10,
                extra="<ParaLabel01>Scan</ParaLabel01><ParaType01>TEXTAREA</ParaType01>"
                      "<SQLScript>SELECT {0}</SQLScript>",
            )
        )
        self.assertIn("PARATYPE_ILLEGAL", codes_of(result, "info"))
        self.assertNotIn("PARATYPE_ILLEGAL", codes_of(result, "error"))

    def test_empty_cube_colname_is_warning_not_error(self):
        """空 COLNAME 条目无效，但语料里存在这种写法（模型标题行/设计器残留）。"""
        result = validate_text(
            MINIMAL.format(
                num=10,
                extra="<CubeSetting><DMCubeSetting>"
                      "<COLNAME></COLNAME><CAPTION>图片</CAPTION>"
                      "<COLTYPE>LANGUAGE-zh</COLTYPE>"
                      "</DMCubeSetting></CubeSetting>",
            )
        )
        self.assertIn("CUBE_COLNAME", codes_of(result, "warning"))
        self.assertNotIn("CUBE_COLNAME", codes_of(result, "error"))

    def test_sysmodel_flag_true_is_still_error(self):
        """硬规则不变：SysModelFlag=true 必须拦截。"""
        # 单独构造：MINIMAL 里已有 SysModelFlag，重复元素会掩盖本用例
        result = validate_text(
            "<SysDataModelXML>"
            "<ModelCode>TESTA01</ModelCode><ModelNum>10</ModelNum>"
            "<SysModelFlag>true</SysModelFlag>"
            "</SysDataModelXML>"
        )
        self.assertIn("SYSMODELFLAG", codes_of(result, "error"))

    def test_inline_flag_is_detected(self):
        """--LINKxxx 缀在语句行尾也要认出来（原先只扫行首）。"""
        result = validate_text(
            MINIMAL.format(
                num=10,
                extra="<SQLScript>SELECT 1 --LINKBADFLAG</SQLScript>",
            )
        )
        self.assertIn("FLAG_UNKNOWN", codes_of(result, "warning"))

    def test_inline_flag_wrong_field_is_detected(self):
        """行尾写法也要做「标记写错字段」判定。"""
        result = validate_text(
            MINIMAL.format(
                num=10,
                extra="<SQLUpdateScript>UPDATE T SET A=1 --LINKNOGROUP</SQLUpdateScript>",
            )
        )
        self.assertIn("FLAG_WRONG_FIELD", codes_of(result, "warning"))

    def test_bad_root_tag_is_error(self):
        result = validate_text("<NotAModel><ModelCode>X</ModelCode></NotAModel>")
        self.assertIn("ROOT_TAG", codes_of(result, "error"))

    def test_missing_file_returns_io_error(self):
        result = validate_model.validate_file(os.path.join(ROOT, "no-such-file.xml"))
        self.assertEqual(result.get("error"), "IO")


class PlaceholderPairTest(unittest.TestCase):
    """R-20261122-01（2026-11-25 修正版）：占位符配对静态检查。

    反例是本次 AI 调用模型实测的故障脚本片段（2026-11-22 复盘）。
    严格模式（error 级）仅由 --LINKAUTOREPLACEEMPTYCOLUMNS 标记激活——
    语料实证：不带标记时（含 AI 模型），一行多个裸 @ 的 T-SQL 写法存活。
    """

    FLAGGED = "<SQLScript>{sql} --LINKAUTOREPLACEEMPTYCOLUMNS</SQLScript>"

    def validate_flagged(self, sql):
        return validate_text(MINIMAL.format(num=10, extra=self.FLAGGED.format(sql=sql)))

    def test_at_pair_swallows_tsql_variable(self):
        """反例①：@LINTYP 与同行下一个 @ 配对，吞掉中间 SQL 语法。"""
        result = self.validate_flagged("IF ISNULL(@LINTYP,'')='' SET @LINTYP='WOD';")
        self.assertIn("PH_AT_ILLEGAL_SPAN", codes_of(result, "error"))

    def test_sharp_literal_pairs_with_placeholder(self):
        """反例②：'#CURPHA#' 后的字面 '#' 与后续占位符错配（本行 # 数为奇数）。

        语料校准：PH_HASH_ODD 为 warning（色值字面量等存活反例，非必然事故）。
        """
        result = self.validate_flagged("SELECT LEFT('#CURPHA#',1)='#'")
        self.assertIn("PH_HASH_ODD", codes_of(result, "warning"))
        self.assertNotIn("PH_HASH_ODD", codes_of(result, "error"))

    def test_like_hash_percent_is_illegal_span(self):
        """反例③：LIKE '#%#' 中 #%# 被当成名为 % 的占位符。"""
        result = self.validate_flagged("SELECT 1 WHERE A LIKE '#%#'")
        self.assertIn("PH_AT_ILLEGAL_SPAN", codes_of(result, "error"))

    def test_without_flag_multi_at_is_clean(self):
        """正例：不带标记时，一行多个裸 @ 的 T-SQL 变量写法存活（语料 TMESPUR 实证）。"""
        result = validate_text(MINIMAL.format(
            num=10,
            extra="<SQLScript>DECLARE @STADAT DATE='{1}';\n"
                  "AND ( D.REQDAT BETWEEN @STADAT AND @ENDDAT )</SQLScript>"))
        self.assertNotIn("PH_AT_ILLEGAL_SPAN", codes_of(result))
        self.assertNotIn("PH_HASH_ODD", codes_of(result))

    def test_hash_at_odd_line_stays_clean(self):
        """正例：每行至多一个裸 @ 的 T-SQL 变量声明不会误报。"""
        result = validate_text(MINIMAL.format(
            num=10,
            extra="<SQLScript>DECLARE @GRDCOD VARCHAR(30)='{0}';\n"
                  "SELECT * FROM T WHERE GRDCOD=@GRDCOD</SQLScript>"))
        self.assertNotIn("PH_AT_ILLEGAL_SPAN", codes_of(result))
        self.assertNotIn("PH_HASH_ODD", codes_of(result))

    def test_legal_row_placeholder_spans_not_flagged(self):
        """正例：#列名# / @列名@ / @列1@…@列2@ 与白名单占位符不报。"""
        result = validate_text(MINIMAL.format(
            num=10,
            extra="<SQLUpdateScript>UPDATE T SET A=N'#COLA#', B=N'@COLB@', "
                  "C=N'@COLC@' WHERE D=N'#LINKDATE(0,0,-7,yyyy-MM-dd)#'</SQLUpdateScript>"))
        self.assertNotIn("PH_AT_ILLEGAL_SPAN", codes_of(result))
        self.assertNotIn("PH_HASH_ODD", codes_of(result))

    def test_embedded_scriptget_block_skipped(self):
        """正例：--LINKSCRIPTGET 内嵌脚本体内的裸 @ 与结尾 lone # 由标记语法消费。"""
        result = validate_text(MINIMAL.format(
            num=10,
            extra="<SQLScript>SELECT dbo.F(GET) --LINKSCRIPTGET@LINK01:\n"
                  "SELECT ISNULL(@X,'') FROM Y\n"
                  "#</SQLScript>"))
        self.assertNotIn("PH_AT_ILLEGAL_SPAN", codes_of(result))
        self.assertNotIn("PH_HASH_ODD", codes_of(result))

    def test_num_prefix_is_info(self):
        """语料 81 处在用的合法惯用法 → info（2026-11-25 校准）。"""
        result = validate_text(MINIMAL.format(
            num=10, extra="<SQLUpdateScript>UPDATE T SET ELESEQ=0#ELESEQ#</SQLUpdateScript>"))
        self.assertIn("PH_NUM_PREFIX", codes_of(result, "info"))
        self.assertNotIn("PH_NUM_PREFIX", codes_of(result, "error"))

    def test_unguarded_row_only_for_ai_models(self):
        """PH_UNGUARDED_ROW 只查 AI 模型（有 DMUsage）。"""
        guarded = "<SQLUpdateScript>UPDATE T SET A=N'#CLIENT#' WHERE B=ISNULL(C,'')</SQLUpdateScript>"
        no_usage = validate_text(MINIMAL.format(num=10, extra=guarded))
        self.assertNotIn("PH_UNGUARDED_ROW", codes_of(no_usage))
        with_usage = MINIMAL.format(num=10, extra=(
            "<SQLUpdateScript>UPDATE T SET A=N'#CLIENT#'</SQLUpdateScript>"
            "<DMUsage><DMUsage><DMCODE>TESTA01</DMCODE><DMNUM>10</DMNUM>"
            "<SCRIPT>4</SCRIPT><DMUSAGE>AI</DMUSAGE></DMUsage></DMUsage>"))
        result = validate_text(with_usage)
        self.assertIn("PH_UNGUARDED_ROW", codes_of(result, "warning"))


class CteLeadingTest(unittest.TestCase):
    """R-20261122-12：CTE 前置分号检查，反例为 BROSCVF30/20 初版脚本形态。

    语料校准（2026-11-25）：批内首条 WITH 合法（语料 7 处生产实证），
    仅「前有语句且未以 ; 结尾」报 error。
    """

    def test_cte_after_unterminated_statement_is_error(self):
        result = validate_text(MINIMAL.format(
            num=20,
            extra="<SQLScript>SELECT 1 FROM A\n"
                  "WITH X AS (SELECT 1 AS N)\n"
                  "SELECT * FROM X</SQLScript>"))
        self.assertIn("SQL_CTE_LEADING", codes_of(result, "error"))

    def test_batch_leading_cte_is_clean(self):
        """语料实证：WITH 为脚本首条语句不报。"""
        result = validate_text(MINIMAL.format(
            num=20,
            extra="<SQLScript>WITH X AS (SELECT 1 AS N)\n"
                  "SELECT * FROM X</SQLScript>"))
        self.assertNotIn("SQL_CTE_LEADING", codes_of(result))

    def test_semicolon_before_cte_is_clean(self):
        result = validate_text(MINIMAL.format(
            num=20,
            extra="<SQLScript>SELECT 1 FROM A;\n"
                  ";WITH X AS (SELECT 1 AS N)\n"
                  "SELECT * FROM X</SQLScript>"))
        self.assertNotIn("SQL_CTE_LEADING", codes_of(result))

    def test_cte_in_string_or_comment_not_flagged(self):
        result = validate_text(MINIMAL.format(
            num=10,
            extra="<SQLScript>SELECT '-- with 注释' AS A, 'WITH' AS B</SQLScript>"))
        self.assertNotIn("SQL_CTE_LEADING", codes_of(result))


class UsageScriptDomainTest(unittest.TestCase):
    """R-20261122-06：SCRIPT 合法域 = eModelScriptType 0~4。"""

    def _usage(self, script):
        return MINIMAL.format(num=10, extra=(
            f"<DMUsage><DMUsage><DMCODE>TESTA01</DMCODE><DMNUM>10</DMNUM>"
            f"<SCRIPT>{script}</SCRIPT><DMUSAGE>AI</DMUSAGE></DMUsage></DMUsage>"))

    def test_out_of_domain_is_error(self):
        result = validate_text(self._usage(7))
        self.assertIn("USAGE_SCRIPT", codes_of(result, "error"))

    def test_1_2_is_info_not_warning(self):
        for script in ("1", "2"):
            result = validate_text(self._usage(script))
            self.assertIn("USAGE_SCRIPT", codes_of(result, "info"))
            self.assertNotIn("USAGE_SCRIPT", codes_of(result, "warning"))
            self.assertNotIn("USAGE_SCRIPT", codes_of(result, "error"))

    def test_0_3_4_clean(self):
        for script in ("0", "3", "4"):
            result = validate_text(self._usage(script))
            self.assertNotIn("USAGE_SCRIPT", codes_of(result))


if __name__ == "__main__":
    unittest.main(verbosity=2)
