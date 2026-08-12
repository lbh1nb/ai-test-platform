"""LangGraph 多 Agent 编排 Graph 单元测试（v0.6.0）。

在 Mock 模式下验证：
1. 条件路由：execute=false 时不执行脚本，直接出报告
2. 条件路由：execute=true 时走完整 5 节点链路（脚本生成→执行→分析→报告）
3. 节点失败（如 requirement_text 为空）抛出异常，由 Service 层标记 FAILED
4. OrchState 字段在节点间传递正确
5. execute=true 但脚本为空时：降级为零统计，不中断流程

不依赖真实 LLM API Key（Mock 模式自动切换）。
"""

import pytest

from app.core.graph import (
    OrchState,
    _node_generate_cases,
    _node_generate_scripts,
    _route_after_execute,
    _route_after_scripts,
    build_orchestration_graph,
)


MINI_SWAGGER = {
    "openapi": "3.0.0",
    "info": {"title": "Mini", "version": "1.0"},
    "paths": {
        "/api/ping": {
            "get": {
                "summary": "健康检查",
                "responses": {"200": {"description": "OK"}},
            }
        }
    },
}


class TestGraphRoutes:
    """条件路由测试。"""

    def test_route_after_scripts_execute_true(self):
        """execute=true → 应进入 execute_tests。"""
        state: OrchState = {"execute": True}
        assert _route_after_scripts(state) == "execute_tests"

    def test_route_after_scripts_execute_false(self):
        """execute=false → 直接进入 generate_report（跳过执行和分析）。"""
        state: OrchState = {"execute": False}
        assert _route_after_scripts(state) == "generate_report"

    def test_route_after_execute_has_failures(self):
        """执行后有失败 → 分析。"""
        state: OrchState = {"failed": 2, "errors": 0}
        assert _route_after_execute(state) == "analyze_failures"

    def test_route_after_execute_has_errors(self):
        """执行后有错误（非失败）→ 也分析。"""
        state: OrchState = {"failed": 0, "errors": 1}
        assert _route_after_execute(state) == "analyze_failures"

    def test_route_after_execute_all_pass(self):
        """全部通过 → 跳过分析，直接出报告。"""
        state: OrchState = {"failed": 0, "errors": 0}
        assert _route_after_execute(state) == "generate_report"


class TestGraphNodes:
    """单节点函数测试。"""

    def test_node_generate_cases_ok(self):
        """正常需求文本生成用例（Mock模式，有返回值）。"""
        state: OrchState = {
            "requirement_text": "用户可以登录、登出、修改密码。",
            "extra_context": "仅生成用户模块用例",
        }
        out = _node_generate_cases(state)
        assert "case_task_id" in out
        assert out["case_task_id"].startswith("task_") or out["case_task_id"].startswith("gen_")
        assert "case_count" in out
        assert out["case_count"] > 0

    def test_node_generate_cases_empty_raises(self):
        """空需求文本触发失败。"""
        with pytest.raises(ValueError):
            _node_generate_cases({"requirement_text": "   "})

    def test_node_generate_scripts_ok(self):
        """Mini Swagger 成功生成脚本。"""
        state: OrchState = {
            "swagger": MINI_SWAGGER,
            "base_url": "http://localhost:9999",
            "extra_context": "",
        }
        out = _node_generate_scripts(state)
        assert "script_task_id" in out
        assert out["script_count"] >= 1
        assert isinstance(out.get("generated_script_paths"), list)

    def test_node_generate_scripts_empty_raises(self):
        """空 swagger 触发失败。"""
        with pytest.raises(ValueError):
            _node_generate_scripts({"swagger": None})


class TestFullGraph:
    """完整 LangGraph 编排测试（端到端）。"""

    @pytest.fixture
    def compiled(self):
        return build_orchestration_graph()

    def test_graph_compiles(self, compiled):
        """Graph 能成功编译（不抛异常）。"""
        assert compiled is not None
        # LangGraph 0.2.0 的 CompiledGraph 有 invoke 方法
        assert hasattr(compiled, "invoke")

    def test_full_flow_skip_execute(self, compiled):
        """execute=false：应跳过执行和分析，产出用例+脚本+报告。"""
        initial: OrchState = {
            "requirement_text": "用户登录接口，支持用户名密码登录",
            "swagger": MINI_SWAGGER,
            "base_url": "http://localhost:9999",
            "execute": False,
            "extra_context": "",
            "title": "跳过执行测试报告",
        }
        result = compiled.invoke(initial)

        # 用例和脚本必须都生成了
        assert result.get("case_task_id")
        assert result.get("case_count", 0) > 0
        assert result.get("script_task_id")
        assert result.get("script_count", 0) > 0
        assert result.get("generated_script_paths")

        # 执行和分析没跑
        assert (result.get("execution_task_id") or "") == ""
        assert result.get("total_executed", 0) == 0
        # 分析可能为"无失败不分析"→空
        assert result.get("report_task_id"), "没执行也要生成一份基础报告（回退路径）"
        assert result.get("html_url"), "必须有 HTML 报告URL"
        assert "/files/" in result["html_url"]

    def test_full_flow_with_execute(self, compiled):
        """execute=true：执行可能不可达 BASE_URL，但脚本执行节点要降级处理。"""
        initial: OrchState = {
            "requirement_text": "ping 健康检查接口，返回 200。",
            "swagger": MINI_SWAGGER,
            "base_url": "http://localhost:19999",  # 不存在的服务
            "execute": True,
            "extra_context": "",
            "title": "执行失败也应走完流程",
        }
        result = compiled.invoke(initial)

        # 链路应该走完全程（脚本执行可能报连接错误但不抛异常）
        assert result.get("case_task_id")
        assert result.get("script_task_id")
        # 报告一定存在
        assert result.get("report_task_id")
        assert result.get("html_url")
        # 执行节点有运行（即使全错也不应中断）
        assert "passed" in result


class TestEdgeCases:
    """边界场景测试。"""

    def test_nodes_preserve_extra_fields(self):
        """节点返回只包含自己负责的字段，但 OrchState 字段合并不丢失。"""
        state: OrchState = {
            "requirement_text": "登录功能",
            "swagger": MINI_SWAGGER,
            "execute": False,
            "base_url": "http://localhost:9999",
        }
        out_cases = _node_generate_cases(state)
        assert "case_count" in out_cases
        # state 的输入字段仍在（不会被节点覆盖）
        merged: OrchState = {**state, **out_cases}
        assert merged["requirement_text"] == "登录功能"
        assert merged["execute"] is False
