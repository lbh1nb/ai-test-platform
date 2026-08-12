"""失败分析 Agent 单元测试（v0.4.0）。

在 Mock 模式下验证规则引擎的分类、根因、修复建议、严重程度等输出。
不依赖外部 LLM API Key。
"""

import pytest

from app.agents.analysis_agent import AnalysisAgent
from app.models.schemas import Severity, TestCaseResult


@pytest.fixture
def agent():
    return AnalysisAgent()


def _make(name: str, msg: str, ftype: str = "") -> TestCaseResult:
    """快速构造一个失败用例 TestCaseResult。"""
    return TestCaseResult(
        name=name,
        classname="test_api.TestApiEndpoints",
        status="failed",
        duration=1.5,
        failure_message=msg,
        failure_type=ftype,
    )


class TestAnalysisAgent_Mock:
    """Mock 规则引擎分类测试。"""

    def test_classify_connection_error(self, agent):
        """连接错误分类为 Connection + HIGH。"""
        case = _make("test_login", "Failed to establish a new connection: [Errno 111] Connection refused")
        results, summary = agent.analyze_failures([case])
        assert len(results) == 1
        assert results[0].failure_type == "Connection"
        assert results[0].severity == Severity.HIGH
        assert "服务未启动" in results[0].root_cause or "无法连接" in results[0].root_cause
        assert "BASE_URL" in results[0].fix_suggestion
        assert results[0].confidence >= 60

    def test_classify_http_500(self, agent):
        """HTTP 500 分类为 HTTP_500 + CRITICAL。"""
        case = _make("test_create_order", "AssertionError: assert 500 == 201")
        results, summary = agent.analyze_failures([case])
        assert len(results) == 1
        assert results[0].failure_type == "HTTP_500"
        assert results[0].severity == Severity.CRITICAL
        assert "500" in results[0].failure_type
        assert "后端" in results[0].root_cause

    def test_classify_http_404(self, agent):
        """404 分类为 HTTP_404 + MEDIUM。"""
        case = _make("test_get_user", "AssertionError: assert 404 == 200")
        results, summary = agent.analyze_failures([case])
        assert results[0].failure_type == "HTTP_404"
        assert results[0].severity == Severity.MEDIUM

    def test_classify_http_401(self, agent):
        """鉴权失败。"""
        case = _make("test_admin_route", "AssertionError: assert 401 == 200")
        results, summary = agent.analyze_failures([case])
        assert results[0].failure_type == "HTTP_401"

    def test_classify_http_422(self, agent):
        """参数校验失败。"""
        case = _make("test_post_user", "HTTP 422 Unprocessable Entity")
        results, summary = agent.analyze_failures([case])
        assert results[0].failure_type == "HTTP_422"

    def test_classify_timeout(self, agent):
        """响应超时。"""
        case = _make("test_slow_api", "Read timed out. (read timeout=3)")
        results, summary = agent.analyze_failures([case])
        assert results[0].failure_type == "Timeout"
        assert results[0].severity == Severity.MEDIUM

    def test_classify_syntax_runtime(self, agent):
        """脚本运行时异常。"""
        case = _make("test_bad", "AttributeError: 'dict' object has no attribute 'name'")
        results, summary = agent.analyze_failures([case])
        assert results[0].failure_type == "Syntax"
        assert results[0].severity == Severity.HIGH

    def test_classify_unknown_unknown(self, agent):
        """纯 Assertion 信息，匹配不到具体 HTTP 码。"""
        case = _make("test_compare", "AssertionError: expected a but got b")
        results, summary = agent.analyze_failures([case])
        # 匹配不到 HTTP 码、连接、超时等的情况下是 Unknown
        assert results[0].failure_type in ("Unknown", "Assertion")


class TestAnalysisAgent_InputVariants:
    """不同输入形态的测试。"""

    def test_empty_failures(self, agent):
        """空失败列表返回空+友好摘要。"""
        results, summary = agent.analyze_failures([])
        assert results == []
        assert "没有失败" in summary

    def test_analyze_text_entry(self, agent):
        """文本入口 analyze_text。"""
        results, summary = agent.analyze_text(
            failure_text="requests.exceptions.ConnectionError: Failed to establish a new connection",
            case_name="test_custom_case",
        )
        assert len(results) == 1
        assert results[0].case_name == "test_custom_case"
        assert results[0].failure_type == "Connection"

    def test_analyze_text_empty(self, agent):
        """文本为空。"""
        results, summary = agent.analyze_text("   ")
        assert results == []
        assert "没有提供" in summary


class TestAnalysisAgent_Summary:
    """摘要生成测试。"""

    def test_summary_contains_counts(self, agent):
        """多失败场景：摘要包含数量和严重程度分布。"""
        cases = [
            _make("t1", "assert 500 == 200"),
            _make("t2", "AssertionError: assert 404 == 200"),
        ]
        results, summary = agent.analyze_failures(cases)
        assert "2 个失败" in summary or "共分析 2" in summary
        # 有 500 应该提示 Critical
        assert "Critical" in summary or "立刻处理" in summary or "极高" in summary

    def test_all_medium_scenarios_summary(self, agent):
        """只有 Medium 场景。"""
        cases = [
            _make("t1", "assert 404 == 200"),
            _make("t2", "HTTP 422 Unprocessable Entity"),
        ]
        results, summary = agent.analyze_failures(cases)
        # 摘要里不应该有 Critical
        assert "立刻处理" not in summary
