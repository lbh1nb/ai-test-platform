"""报告生成 Agent 单元测试（v0.5.0）。

在 Mock 模式下验证：
1. 风险等级判定（通过率+严重程度）
2. 风险评估内容
3. 改进建议生成
4. HTML 报告组装
5. JSON 容错解析

不依赖外部 LLM API Key。
"""

import pytest

from app.agents.report_agent import ReportAgent, _compute_mock_risk, build_html_report
from app.models.schemas import ReportResultItem, Severity


@pytest.fixture
def agent():
    return ReportAgent()


def _make_analysis(
    case_name: str = "test_case",
    failure_type: str = "HTTP_500",
    severity: Severity = Severity.CRITICAL,
) -> ReportResultItem:
    """快速构造一个失败分析条目。"""
    return ReportResultItem(
        case_name=case_name,
        failure_type=failure_type,
        root_cause="测试根因",
        fix_suggestion="测试修复建议",
        severity=severity,
    )


class TestRiskLevel_Mock:
    """风险等级判定测试。"""

    def test_all_pass_low_risk(self, agent):
        """全部通过：低风险。"""
        content = agent.generate(
            total=10, passed=10, failed=0, errors=0, skipped=0,
            failure_analysis=[],
        )
        assert content.risk_level == "低"
        assert content.mock_mode is True
        assert "全部用例通过" in content.risk_assessment

    def test_critical_failure_extreme_risk(self, agent):
        """有 Critical 级失败：极高风险（即使通过率不低）。"""
        analysis = [_make_analysis(severity=Severity.CRITICAL)]
        content = agent.generate(
            total=10, passed=9, failed=1, errors=0, skipped=0,
            failure_analysis=analysis,
        )
        assert content.risk_level == "极高"
        assert "Critical" in content.risk_assessment

    def test_high_failure_high_risk(self, agent):
        """有 High 级失败：高风险。"""
        analysis = [_make_analysis(failure_type="Connection", severity=Severity.HIGH)]
        content = agent.generate(
            total=10, passed=8, failed=2, errors=0, skipped=0,
            failure_analysis=analysis,
        )
        assert content.risk_level == "高"
        assert "High" in content.risk_assessment

    def test_medium_failure_medium_risk(self, agent):
        """只有 Medium 级失败：中风险。"""
        analysis = [_make_analysis(failure_type="HTTP_404", severity=Severity.MEDIUM)]
        content = agent.generate(
            total=10, passed=9, failed=1, errors=0, skipped=0,
            failure_analysis=analysis,
        )
        assert content.risk_level == "中"
        assert "Medium" in content.risk_assessment

    def test_low_pass_rate_extreme_risk(self, agent):
        """通过率 < 50%：极高风险（即使没有 Critical）。"""
        content = agent.generate(
            total=10, passed=4, failed=6, errors=0, skipped=0,
            failure_analysis=[_make_analysis(severity=Severity.MEDIUM)],
        )
        assert content.risk_level == "极高"


class TestSuggestions_Mock:
    """改进建议测试。"""

    def test_no_failure_suggestions(self, agent):
        """无失败时：建议关注持续优化。"""
        content = agent.generate(
            total=10, passed=10, failed=0, errors=0, skipped=0,
            failure_analysis=[],
        )
        assert "CI/CD" in content.improvement_suggestions
        assert "边界场景" in content.improvement_suggestions

    def test_connection_failure_suggestion(self, agent):
        """连接失败：建议检查 BASE_URL。"""
        analysis = [_make_analysis(failure_type="Connection", severity=Severity.HIGH)]
        content = agent.generate(
            total=10, passed=9, failed=1, errors=0, skipped=0,
            failure_analysis=analysis,
        )
        assert "BASE_URL" in content.improvement_suggestions or "网络" in content.improvement_suggestions

    def test_http_500_suggestion(self, agent):
        """500 错误：建议与后端协作。"""
        analysis = [_make_analysis(failure_type="HTTP_500", severity=Severity.CRITICAL)]
        content = agent.generate(
            total=10, passed=9, failed=1, errors=0, skipped=0,
            failure_analysis=analysis,
        )
        assert "500" in content.improvement_suggestions or "后端" in content.improvement_suggestions

    def test_syntax_failure_suggestion(self, agent):
        """脚本异常：建议修复脚本健壮性。"""
        analysis = [_make_analysis(failure_type="Syntax", severity=Severity.HIGH)]
        content = agent.generate(
            total=10, passed=9, failed=1, errors=0, skipped=0,
            failure_analysis=analysis,
        )
        assert "脚本" in content.improvement_suggestions or "健壮" in content.improvement_suggestions


class TestHtmlReport:
    """HTML 报告组装测试。"""

    def test_build_html_basic(self, agent):
        """HTML 包含关键 section。"""
        content = agent.generate(
            total=10, passed=8, failed=2, errors=0, skipped=0,
            failure_analysis=[_make_analysis()],
        )
        html = agent.build_html(
            title="测试报告",
            total=10, passed=8, failed=2, errors=0, skipped=0,
            duration=5.23,
            content=content,
            failure_analysis=[_make_analysis()],
        )
        assert "<!DOCTYPE html>" in html
        assert "测试报告" in html
        assert "执行统计" in html
        assert "风险评估" in html
        assert "失败用例分析" in html
        assert "改进建议" in html
        assert "80.0%" in html  # 通过率

    def test_build_html_no_failure(self, agent):
        """无失败用例的 HTML。"""
        content = agent.generate(
            total=5, passed=5, failed=0, errors=0, skipped=0,
            failure_analysis=[],
        )
        html = agent.build_html(
            title="全通过报告",
            total=5, passed=5, failed=0, errors=0, skipped=0,
            duration=2.0,
            content=content,
            failure_analysis=[],
        )
        assert "无失败用例" in html
        assert "100.0%" in html

    def test_html_escape_special_chars(self, agent):
        """HTML 特殊字符被正确转义。"""
        special_analysis = ReportResultItem(
            case_name="<script>alert(1)</script>",
            failure_type="Unknown",
            root_cause="x < y & z > w",
            fix_suggestion="fix it",
            severity=Severity.LOW,
        )
        content = agent.generate(
            total=1, passed=0, failed=1, errors=0, skipped=0,
            failure_analysis=[special_analysis],
        )
        html = agent.build_html(
            title="测试",
            total=1, passed=0, failed=1, errors=0, skipped=0,
            duration=1.0,
            content=content,
            failure_analysis=[special_analysis],
        )
        # 不应出现裸的 <script>（应被转义）
        assert "<script>alert" not in html
        assert "&lt;script&gt;" in html


class TestJsonParsing:
    """LLM 输出 JSON 解析测试。"""

    def test_parse_plain_json(self):
        """纯 JSON。"""
        out = ReportAgent._parse_json_output('{"risk_level": "中", "risk_assessment": "测试"}')
        assert out["risk_level"] == "中"

    def test_parse_markdown_wrapped(self):
        """```json 包裹。"""
        raw = '```json\n{"risk_level": "高", "risk_assessment": "x"}\n```'
        out = ReportAgent._parse_json_output(raw)
        assert out["risk_level"] == "高"

    def test_parse_with_extra_text(self):
        """前后有说明文字。"""
        raw = '好的，以下是分析结果：\n{"risk_level": "低"}\n以上是分析。'
        out = ReportAgent._parse_json_output(raw)
        assert out["risk_level"] == "低"

    def test_parse_invalid_raises(self):
        """无法解析时抛 ValueError。"""
        with pytest.raises(ValueError):
            ReportAgent._parse_json_output("not a json at all")


class TestComputeMockRisk:
    """直接测试规则函数。"""

    def test_zero_total(self):
        """total=0 不报错，通过率 0。"""
        level, _, _ = _compute_mock_risk(0, 0, 0, 0, [])
        assert level == "低"

    def test_critical_dominates(self):
        """有 Critical 时，即使通过率高也是极高。"""
        analysis = [_make_analysis(severity=Severity.CRITICAL)]
        level, _, _ = _compute_mock_risk(99, 98, 1, 0, analysis)
        assert level == "极高"
