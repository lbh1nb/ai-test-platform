"""用例生成 Agent 测试。"""

import pytest

from app.agents.case_agent import CaseAgent, MOCK_TESTCASES, case_agent
from app.models.schemas import CaseType, Priority, TestCase


class TestCaseAgentMockMode:
    """Mock 模式下的用例生成测试。"""

    def test_generate_returns_list(self):
        """generate 返回 TestCase 列表。"""
        cases = case_agent.generate(
            requirement_text="用户登录功能",
            target_count=5,
        )
        assert isinstance(cases, list)
        assert len(cases) > 0
        assert all(isinstance(c, TestCase) for c in cases)

    def test_generate_empty_text_raises(self):
        """空需求文本应抛 ValueError。"""
        with pytest.raises(ValueError, match="不能为空"):
            case_agent.generate(requirement_text="", target_count=5)

    def test_generate_whitespace_text_raises(self):
        """纯空白文本应抛 ValueError。"""
        with pytest.raises(ValueError, match="不能为空"):
            case_agent.generate(requirement_text="   ", target_count=5)

    def test_generated_cases_have_valid_ids(self):
        """生成的用例编号格式为 TC-XXX。"""
        cases = case_agent.generate(
            requirement_text="用户登录",
            target_count=3,
        )
        for i, tc in enumerate(cases, start=1):
            assert tc.case_id == f"TC-{i:03d}"

    def test_generated_cases_have_required_fields(self):
        """每条用例包含必要字段。"""
        cases = case_agent.generate(
            requirement_text="用户登录",
            target_count=3,
        )
        for tc in cases:
            assert tc.title
            assert tc.expected
            assert isinstance(tc.priority, Priority)
            assert isinstance(tc.case_type, CaseType)
            assert isinstance(tc.steps, list)

    def test_generate_with_login_keyword(self):
        """包含登录关键词时生成登录相关用例。"""
        cases = case_agent.generate(
            requirement_text="用户登录模块",
            target_count=10,
        )
        # Mock 模式下应包含登录用例
        titles = " ".join(tc.title for tc in cases)
        assert "登录" in titles or "login" in titles.lower()

    def test_generate_with_order_keyword(self):
        """包含订单关键词时追加订单用例。"""
        cases = case_agent.generate(
            requirement_text="订单管理",
            target_count=15,
        )
        titles = " ".join(tc.title for tc in cases)
        assert "订单" in titles or "order" in titles.lower()

    def test_generate_target_count_truncation(self):
        """生成数量不超过 target_count。"""
        cases = case_agent.generate(
            requirement_text="用户登录 注册 订单 商品",
            target_count=5,
        )
        assert len(cases) <= 5

    def test_mock_testcases_are_valid(self):
        """Mock 测试用例样板本身是合法的 TestCase。"""
        for tc in MOCK_TESTCASES:
            assert tc.case_id
            assert tc.title
            assert tc.expected


class TestCaseAgentParsing:
    """Agent 内部解析逻辑测试。"""

    def test_extract_json_plain(self):
        """直接 JSON 数组能被提取。"""
        content = '[{"case_id": "TC-001", "title": "x"}]'
        result = CaseAgent._extract_json_from_response(content)
        assert result.startswith("[")
        assert result.endswith("]")

    def test_extract_json_with_markdown(self):
        """带 markdown 标记的 JSON 能被提取。"""
        content = '```json\n[{"a": 1}]\n```'
        result = CaseAgent._extract_json_from_response(content)
        assert "[" in result and "]" in result

    def test_extract_json_with_prefix_text(self):
        """JSON 前有说明文字时能被提取。"""
        content = '以下是生成的用例：\n[{"a": 1}]'
        result = CaseAgent._extract_json_from_response(content)
        assert "[" in result

    def test_extract_json_empty_raises(self):
        """空内容应抛 ValueError。"""
        with pytest.raises(ValueError):
            CaseAgent._extract_json_from_response("")

    def test_safe_steps_with_list(self):
        """list 输入转 steps。"""
        result = CaseAgent._safe_steps(["a", "b", "c"])
        assert result == ["a", "b", "c"]

    def test_safe_steps_with_string(self):
        """字符串输入按换行分割。"""
        result = CaseAgent._safe_steps("步骤1\n步骤2")
        assert result == ["步骤1", "步骤2"]

    def test_safe_steps_empty(self):
        """空输入返回空列表。"""
        assert CaseAgent._safe_steps(None) == []
        assert CaseAgent._safe_steps("") == []

    def test_safe_enum_known(self):
        """已知枚举值能匹配。"""
        result = CaseAgent._safe_enum(Priority, "P0", Priority.P2)
        assert result == Priority.P0

    def test_safe_enum_unknown(self):
        """未知值回退到默认。"""
        result = CaseAgent._safe_enum(Priority, "P9", Priority.P2)
        assert result == Priority.P2

    def test_safe_enum_none(self):
        """None 回退到默认。"""
        result = CaseAgent._safe_enum(Priority, None, Priority.P2)
        assert result == Priority.P2
