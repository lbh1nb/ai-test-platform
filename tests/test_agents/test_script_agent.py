"""脚本生成 Agent 测试。"""

import pytest

from app.agents.script_agent import ScriptAgent, script_agent
from app.models.schemas import ApiEndpoint


def make_endpoint(method: str, path: str, summary: str = "") -> ApiEndpoint:
    """构造测试用接口。"""
    return ApiEndpoint(
        method=method,
        path=path,
        summary=summary,
        description="",
        tags=["test"],
        parameters=[],
    )


class TestScriptAgentMockMode:
    """Mock 模式下的脚本生成测试。"""

    def test_generate_returns_string(self):
        """generate 返回 Python 代码字符串。"""
        endpoints = [make_endpoint("GET", "/api/users", "获取用户")]
        code = script_agent.generate(endpoints=endpoints, base_url="http://x")
        assert isinstance(code, str)
        assert len(code) > 0

    def test_generate_empty_endpoints_raises(self):
        """空接口列表应抛 ValueError。"""
        with pytest.raises(ValueError, match="不能为空"):
            script_agent.generate(endpoints=[], base_url="http://x")

    def test_generated_code_has_imports(self):
        """生成的代码包含 import 语句。"""
        endpoints = [make_endpoint("GET", "/api/users")]
        code = script_agent.generate(endpoints=endpoints, base_url="http://x")
        assert "import" in code
        assert "requests" in code
        assert "pytest" in code

    def test_generated_code_has_base_url(self):
        """生成的代码包含 BASE_URL。"""
        endpoints = [make_endpoint("GET", "/api/users")]
        code = script_agent.generate(endpoints=endpoints, base_url="http://test:9999")
        assert "http://test:9999" in code

    def test_generated_code_has_test_class(self):
        """生成的代码包含测试类。"""
        endpoints = [make_endpoint("GET", "/api/users")]
        code = script_agent.generate(endpoints=endpoints, base_url="http://x")
        assert "class Test" in code
        assert "def test_" in code

    def test_generated_code_compiles(self):
        """生成的代码能通过 compile()。"""
        endpoints = [
            make_endpoint("GET", "/api/users"),
            make_endpoint("POST", "/api/users"),
            make_endpoint("DELETE", "/api/users/{id}"),
        ]
        code = script_agent.generate(endpoints=endpoints, base_url="http://x")
        compile(code, "<test>", "exec")  # 不抛异常即通过


class TestScriptAgentCodeCleaning:
    """代码清理逻辑测试。"""

    def test_clean_code_strips_markdown(self):
        """清理掉 markdown 标记。"""
        content = "```python\nimport pytest\n```"
        result = ScriptAgent._clean_code(content)
        assert "```" not in result
        assert "import pytest" in result

    def test_clean_code_plain(self):
        """无标记的代码原样返回。"""
        content = "import pytest\n"
        result = ScriptAgent._clean_code(content)
        assert result == "import pytest"

    def test_clean_code_empty(self):
        """空内容返回空字符串。"""
        assert ScriptAgent._clean_code("") == ""


class TestScriptAgentMockFunctionBuilder:
    """Mock 测试函数生成器测试（覆盖各种 HTTP 方法）。"""

    def test_get_endpoint_has_three_tests(self):
        """GET 接口生成 3 个测试函数。"""
        from app.agents.script_agent import _build_mock_test_function

        ep = make_endpoint("GET", "/api/users", "获取用户列表")
        code = _build_mock_test_function(ep, 0)
        # 应包含 success / not_found / response_format 三个函数
        assert "def test_get" in code
        assert "_success" not in code  # GET 不带 _success 后缀
        assert "_not_found" in code
        assert "_response_format" in code

    def test_post_endpoint_has_three_tests(self):
        """POST 接口生成 success/missing_required/invalid_value 三个函数。"""
        from app.agents.script_agent import _build_mock_test_function

        ep = make_endpoint("POST", "/api/users", "创建用户")
        code = _build_mock_test_function(ep, 0)
        assert "_success" in code
        assert "_missing_required" in code
        assert "_invalid_value" in code

    def test_delete_endpoint_has_two_tests(self):
        """DELETE 接口生成 success/not_found 两个函数。"""
        from app.agents.script_agent import _build_mock_test_function

        ep = make_endpoint("DELETE", "/api/users/{id}", "删除用户")
        code = _build_mock_test_function(ep, 0)
        assert "_success" in code
        assert "_not_found" in code

    def test_root_path_no_double_slash(self):
        """根路径 / 不应产生 // 双斜杠。"""
        from app.agents.script_agent import _build_mock_test_function

        ep = make_endpoint("GET", "/", "首页")
        code = _build_mock_test_function(ep, 0)
        # 不应出现 //（除了 f-string 中的 {BASE_URL}/999999999 是合法的）
        assert "//999999999" not in code
        assert "{BASE_URL}/999999999" in code or "{BASE_URL}999999999" in code

    def test_path_param_replaced(self):
        """路径参数 {id} 被替换为 1。"""
        from app.agents.script_agent import _build_mock_test_function

        ep = make_endpoint("GET", "/api/users/{id}", "获取用户")
        code = _build_mock_test_function(ep, 0)
        assert "{id}" not in code
        assert "/api/users/1" in code

    def test_function_name_is_safe(self):
        """函数名只包含合法字符。"""
        from app.agents.script_agent import _build_mock_test_function

        ep = make_endpoint("GET", "/api/users-list", "x")
        code = _build_mock_test_function(ep, 0)
        # 提取函数名
        import re
        match = re.search(r"def (test_\w+)\(", code)
        assert match is not None
        func_name = match.group(1)
        # 只能包含字母数字下划线
        assert re.match(r"^test_[a-zA-Z0-9_]+$", func_name)
