"""LangGraph 多 Agent 编排 API 集成测试（v0.6.0）。

使用 FastAPI TestClient，覆盖：
1. /api/orchestration/run execute=false（快路径）
2. /api/orchestration/run execute=true（脚本执行降级，不中断）
3. 参数校验：空 requirement / 空 swagger → 422
4. /api/orchestration/{task_id} 详情查询
5. /api/orchestration 历史列表查询
"""

import pytest
from fastapi.testclient import TestClient

from app.main import app

MINI_SWAGGER = {
    "openapi": "3.0.0",
    "info": {"title": "Mini", "version": "1.0"},
    "paths": {
        "/api/ping": {
            "get": {
                "summary": "健康检查",
                "responses": {"200": {"description": "OK"}},
            }
        },
        "/api/login": {
            "post": {
                "summary": "用户登录",
                "requestBody": {
                    "required": True,
                    "content": {
                        "application/json": {
                            "schema": {
                                "type": "object",
                                "properties": {
                                    "username": {"type": "string"},
                                    "password": {"type": "string"},
                                },
                            }
                        }
                    },
                },
                "responses": {"200": {"description": "OK"}},
            }
        },
    },
}


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


class TestOrchestrationAPI_RunSkipExecute:
    """execute=false 路径（快，稳定）。"""

    def test_run_skip_execute_success(self, client):
        """正常请求：execute=false，应完整返回所有子任务ID和报告URL。"""
        req = {
            "requirement_text": "用户可以登录系统，登录失败返回错误。健康检查接口返回200。",
            "swagger": MINI_SWAGGER,
            "base_url": "http://localhost:9999",
            "execute": False,
            "title": "跳过执行-集成测试报告",
        }
        r = client.post("/api/orchestration/run", json=req)
        assert r.status_code == 200
        d = r.json()

        assert d["status"] == "completed"
        # 子任务
        assert d["case_task_id"], "必须有用例子任务ID"
        assert d["script_task_id"], "必须有脚本子任务ID"
        assert d["execution_task_id"] == ""  # execute=false
        assert d["report_task_id"], "必须有报告子任务ID"
        # 产物
        assert d["case_count"] > 0
        assert d["script_count"] >= 1
        assert d["total_executed"] == 0  # execute=false
        assert d["html_url"], "必须有HTML报告下载URL"
        assert "/files/" in d["html_url"]
        assert d["zip_download_url"] or True  # 可能为空但不强制
        assert d["risk_level"]  # 非空，至少是低/中/高/极高之一

    def test_run_skip_execute_response_model_fields(self, client):
        """响应结构：字段齐全。"""
        req = {
            "requirement_text": "简单需求：健康检查",
            "swagger": MINI_SWAGGER,
            "execute": False,
        }
        r = client.post("/api/orchestration/run", json=req)
        d = r.json()
        required_fields = [
            "task_id", "status", "current_stage",
            "case_task_id", "script_task_id", "report_task_id",
            "case_count", "script_count", "html_url",
            "passed", "failed", "errors", "skipped", "duration",
        ]
        for f in required_fields:
            assert f in d, f"响应缺少字段 {f}"

    def test_run_empty_requirement_fails_422(self, client):
        """空 requirement 返回 422。"""
        req = {"requirement_text": "   ", "swagger": MINI_SWAGGER}
        r = client.post("/api/orchestration/run", json=req)
        assert r.status_code == 422

    def test_run_empty_swagger_fails_422(self, client):
        """空 swagger 返回 422。"""
        req = {"requirement_text": "x", "swagger": None}
        r = client.post("/api/orchestration/run", json=req)
        assert r.status_code == 422


class TestOrchestrationAPI_RunWithExecute:
    """execute=true 路径（可能连不上服务，但流程不中断）。"""

    def test_run_with_unreachable_base_url_completes(self, client):
        """即使 BASE_URL 不可达，编排也应走完整个流程（脚本执行失败但不抛异常）。"""
        req = {
            "requirement_text": "登录接口，用户名密码校验。",
            "swagger": MINI_SWAGGER,
            "base_url": "http://localhost:19999",  # 不存在
            "execute": True,
            "title": "执行不可达-也应完成",
        }
        r = client.post("/api/orchestration/run", json=req)
        # 接口不抛异常，返回 200（status 可能 completed 或 failed，但 HTTP 应 200）
        assert r.status_code == 200
        d = r.json()
        assert d["task_id"].startswith("orch_")
        # 至少走过了用例和脚本阶段
        assert d["case_count"] > 0
        assert d["script_count"] >= 1


class TestOrchestrationAPI_Query:
    """详情和历史查询接口。"""

    def test_get_detail(self, client):
        """先 run 一个，再查详情。"""
        req = {
            "requirement_text": "用户可以查看个人资料。",
            "swagger": MINI_SWAGGER,
            "execute": False,
            "title": "详情查询测试",
        }
        r = client.post("/api/orchestration/run", json=req)
        task_id = r.json()["task_id"]

        r2 = client.get(f"/api/orchestration/{task_id}")
        assert r2.status_code == 200
        d = r2.json()
        assert d["task_id"] == task_id
        assert "status" in d
        assert "current_stage" in d
        assert d["case_count"] > 0
        assert d["script_count"] >= 1

    def test_get_detail_404(self, client):
        """不存在的任务返回 404。"""
        r = client.get("/api/orchestration/orch_NOT_EXIST_12345678")
        assert r.status_code == 404

    def test_list_history(self, client):
        """先跑一次再查列表，确保非空。"""
        req = {
            "requirement_text": "健康检查接口测试",
            "swagger": MINI_SWAGGER,
            "execute": False,
        }
        client.post("/api/orchestration/run", json=req)

        r = client.get("/api/orchestration", params={"page": 1, "page_size": 5})
        assert r.status_code == 200
        d = r.json()
        assert "total" in d
        assert "items" in d
        assert d["total"] >= 1
        assert len(d["items"]) <= 5
        if d["items"]:
            item = d["items"][0]
            assert "task_id" in item
            assert "status" in item
            assert "current_stage" in item
