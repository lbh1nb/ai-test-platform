"""Flow 运行引擎单元测试。"""
import pytest
from app.core.flow_engine import render_template, diff_runs
from app.models.schemas import FlowRunResult, FlowRunItem, FlowStep, Flow, TaskStatus


def test_render_template_simple():
    """简单变量替换。"""
    ctx = {"S1": {"response": {"data": {"order_no": "ORD001"}}}}
    assert render_template("{{S1.response.data.order_no}}", ctx) == "ORD001"


def test_render_template_nested_dict():
    """嵌套 dict 递归渲染。"""
    ctx = {"S1": {"response": {"data": {"order_no": "ORD001", "amount": 100}}}}
    tpl = {"order_no": "{{S1.response.data.order_no}}", "amount": "{{S1.response.data.amount}}"}
    result = render_template(tpl, ctx)
    assert result == {"order_no": "ORD001", "amount": "100"}


def test_render_template_missing_path():
    """路径不存在时保留原始 {{...}}。"""
    ctx = {"S1": {"response": {"data": {}}}}
    result = render_template("{{S1.response.data.not_exist}}", ctx)
    assert result == "{{S1.response.data.not_exist}}"


def test_render_template_in_list():
    """list 里的变量也能渲染。"""
    ctx = {"S1": {"response": {"data": {"sku": "SKU001"}}}}
    tpl = ["{{S1.response.data.sku}}", "fixed_value"]
    result = render_template(tpl, ctx)
    assert result == ["SKU001", "fixed_value"]


def test_diff_runs_basic():
    """两次 Run 的 Diff 对比。"""
    base = FlowRunResult(
        run_id="run_001", flow_id="flow_001", status=TaskStatus.COMPLETED,
        total_steps=2, passed_steps=2,
        items=[
            FlowRunItem(step_id="S1", name="步骤1", http_status=200, passed=True),
            FlowRunItem(step_id="S2", name="步骤2", http_status=200, passed=True),
        ],
        link_assert_results=[{"name": "一致性", "passed": True}],
    )
    target = FlowRunResult(
        run_id="run_002", flow_id="flow_001", status=TaskStatus.COMPLETED,
        total_steps=3, passed_steps=2,
        items=[
            FlowRunItem(step_id="S1", name="步骤1", http_status=200, passed=True),
            FlowRunItem(step_id="S2", name="步骤2", http_status=500, passed=False),
            FlowRunItem(step_id="S3", name="步骤3", http_status=200, passed=True),
        ],
        link_assert_results=[{"name": "一致性", "passed": False}],
    )
    result = diff_runs(base, target)
    assert result["summary"]["total"] == 2  # base 里的步骤数
    assert result["summary"]["new_steps"] == 1  # S3 是新增
    assert result["summary"]["diff"] == 1  # S2 有变化
    assert result["summary"]["same"] == 1  # S1 相同
    # link_assert_diffs 有变化
    assert any(d["changed"] for d in result["link_assert_diffs"])


def test_render_template_preserves_non_string():
    """非字符串类型（int/bool/None）原样返回。"""
    from app.core.flow_engine import render_template
    assert render_template(42, {}) == 42
    assert render_template(True, {}) is True
    assert render_template(None, {}) is None


def test_render_template_multiple_vars_in_string():
    """一个字符串里有多个变量。"""
    from app.core.flow_engine import render_template
    ctx = {"S1": {"response": {"data": {"a": "AAA", "b": "BBB"}}}}
    result = render_template("{{S1.response.data.a}}_{{S1.response.data.b}}", ctx)
    assert result == "AAA_BBB"


def test_diff_runs_empty_items():
    """两次空 Run 的 Diff。"""
    from app.core.flow_engine import diff_runs
    from app.models.schemas import FlowRunResult
    base = FlowRunResult(run_id="r1", flow_id="f1")
    target = FlowRunResult(run_id="r2", flow_id="f1")
    result = diff_runs(base, target)
    assert result["summary"]["total"] == 0
    assert result["summary"]["same"] == 0
    assert result["summary"]["diff"] == 0
