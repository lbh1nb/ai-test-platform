"""v0.9.0 Flow 数据模型测试。"""

from app.models.schemas import (
    FlowDB,
    FlowStepDB,
    FlowRunDB,
    FlowRunStepDB,
    FlowDiffDB,
    Flow,
    FlowStep,
    FlowStepAssert,
    FlowLinkAssert,
    FlowRunItem,
    FlowRunResult,
)


def test_flow_db_tables_exist():
    """5 张 Flow 相关表都注册到 SQLModel metadata。"""
    assert FlowDB.__tablename__ == "flows"
    assert FlowStepDB.__tablename__ == "flow_steps"
    assert FlowRunDB.__tablename__ == "flow_runs"
    assert FlowRunStepDB.__tablename__ == "flow_run_steps"
    assert FlowDiffDB.__tablename__ == "flow_diffs"


def test_flow_pydantic_models():
    """Pydantic Schema 可正确实例化。"""
    step = FlowStep(step_id="S1", name="创建订单", order_index=1, method="POST", path="/api/orders")
    assert step.step_id == "S1"
    assert step.method == "POST"

    sa = FlowStepAssert(field_path="response.data.order_no", op="eq", expected="ORD001")
    assert sa.op == "eq"

    la = FlowLinkAssert(name="目的地一致", from_step="S1", from_field="data.dest_region", to_step="S10", to_field="data.delivery.region")
    assert la.from_step == "S1"

    flow = Flow(name="测试链路", steps=[step], link_asserts=[la])
    assert flow.flow_id is None
    assert len(flow.steps) == 1

    item = FlowRunItem(step_id="S1", name="创建订单", http_status=200, passed=True)
    assert item.http_status == 200

    result = FlowRunResult(run_id="run_001", flow_id="flow_001")
    assert result.status.value == "pending"
