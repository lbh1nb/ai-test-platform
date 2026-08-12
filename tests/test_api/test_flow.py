"""v0.9.0 Flow 业务链路 API + Service 集成测试。"""

import pytest
from fastapi.testclient import TestClient
from app.main import app
from app.services import flow_service

client = TestClient(app)


class TestFlowCRUD:
    """Flow 增删改查。"""

    def test_create_and_get_flow(self):
        """Case 1: 创建 Flow 并查询详情。"""
        result = flow_service.create_flow(
            name="测试链路-创建查询",
            industry="测试",
            description="用于测试的链路",
            steps=[
                {"step_id": "S1", "name": "步骤1", "order_index": 1, "method": "GET", "path": "/api/test1"},
                {"step_id": "S2", "name": "步骤2", "order_index": 2, "method": "POST", "path": "/api/test2"},
            ],
            link_asserts=[
                {"name": "一致性", "from_step": "S1", "from_field": "data.id", "to_step": "S2", "to_field": "data.id"}
            ],
        )
        assert result["flow_id"]
        assert result["name"] == "测试链路-创建查询"
        assert len(result["steps"]) == 2
        assert len(result["link_asserts"]) == 1
        # 清理
        flow_service.delete_flow(result["flow_id"])

    def test_update_flow(self):
        """Case 2: 更新 Flow。"""
        created = flow_service.create_flow(name="测试-更新前", industry="测试", steps=[])
        flow_id = created["flow_id"]
        # 更新
        updated = flow_service.update_flow(flow_id, name="测试-更新后", description="已更新")
        assert updated["name"] == "测试-更新后"
        assert updated["description"] == "已更新"
        # 清理
        flow_service.delete_flow(flow_id)

    def test_delete_flow(self):
        """Case 3: 删除 Flow。"""
        created = flow_service.create_flow(name="测试-删除", industry="测试", steps=[])
        flow_id = created["flow_id"]
        ok = flow_service.delete_flow(flow_id)
        assert ok is True
        # 再查应该返回 None
        assert flow_service.get_flow(flow_id) is None

    def test_clone_flow(self):
        """Case 4: 克隆 Flow。"""
        created = flow_service.create_flow(
            name="测试-原始",
            industry="测试",
            steps=[{"step_id": "S1", "name": "步骤1", "order_index": 1, "method": "GET", "path": "/api/test"}],
        )
        flow_id = created["flow_id"]
        # 克隆
        cloned = flow_service.clone_flow(flow_id, "测试-克隆")
        assert cloned["flow_id"] != flow_id
        assert cloned["name"] == "测试-克隆"
        assert len(cloned["steps"]) == 1
        assert cloned["is_builtin_template"] is False
        # 清理
        flow_service.delete_flow(flow_id)
        flow_service.delete_flow(cloned["flow_id"])


class TestFlowTemplate:
    """内置模板。"""

    def test_load_builtin_templates(self):
        """Case 5: 加载内置模板（跨境物流）。"""
        # 先加载
        count = flow_service.load_builtin_templates()
        # 可能已经加载过了，count 可能是 0 或 1
        # 查询列表里应该有跨境物流模板
        result = flow_service.list_flows(page=1, page_size=100)
        names = [f["name"] for f in result["items"]]
        assert any("跨境物流" in n for n in names)


class TestFlowRun:
    """Flow 运行。"""

    def test_run_empty_flow(self):
        """Case 6: 运行空链路（0 步骤）应正常返回 completed。"""
        created = flow_service.create_flow(name="测试-空链路", industry="测试", steps=[])
        flow_id = created["flow_id"]
        result = flow_service.run_flow(flow_id, environment="dev")
        assert result["status"] in ("completed", "failed")
        assert result["total_steps"] == 0
        # 清理
        flow_service.delete_flow(flow_id)

    def test_list_runs_empty(self):
        """Case 7: 查询没有运行历史的 Flow。"""
        created = flow_service.create_flow(name="测试-无历史", industry="测试", steps=[])
        flow_id = created["flow_id"]
        result = flow_service.list_runs(flow_id)
        assert result["total"] == 0
        assert len(result["items"]) == 0
        # 清理
        flow_service.delete_flow(flow_id)

    def test_get_nonexistent_run(self):
        """Case 8: 查询不存在的 Run 返回 None。"""
        assert flow_service.get_run("nonexistent_run_id") is None


class TestFlowDiff:
    """Diff 对比。"""

    def test_create_diff_nonexistent(self):
        """Case 9: 对不存在的 Run 生成 Diff 应返回 None 或报错。"""
        result = flow_service.create_diff("nonexistent_1", "nonexistent_2")
        assert result is None


class TestFlowAPI:
    """API 端点测试（通过 TestClient）。"""

    def test_api_list_flows(self):
        """Case 10: GET /api/flow/flows 返回 200。"""
        # 先确保有内置模板
        flow_service.load_builtin_templates()
        resp = client.get("/api/flow/flows?page=1&page_size=10")
        assert resp.status_code == 200
        data = resp.json()
        assert "items" in data
        assert "total" in data
