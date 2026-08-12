"""失败分析 API 集成测试（v0.4.0）。

使用 FastAPI TestClient，不启动真实服务。
先执行一个有失败用例的脚本，再做按执行任务分析；
同时测试按文本分析的独立入口。
"""

import textwrap

import pytest
from fastapi.testclient import TestClient

from app.main import app
from config import settings


@pytest.fixture(scope="module")
def client():
    """测试客户端，整个模块共享。"""
    with TestClient(app) as c:
        yield c


@pytest.fixture(scope="module")
def failing_script():
    """创建一个必定有失败的脚本，供执行+分析测试使用。"""
    scripts_dir = settings.project_root / "data" / "scripts"
    scripts_dir.mkdir(parents=True, exist_ok=True)
    p = scripts_dir / "test_failing_for_analysis.py"
    p.write_text(
        textwrap.dedent("""
            def test_pass_ok():
                assert 1 + 1 == 2

            def test_fail_500():
                import requests
                # 不用真实请求，直接断言 500==200，模拟 HTTP 500 失败
                assert 500 == 200, "HTTP 500 Internal Server Error: /api/orders"

            def test_fail_connection():
                assert "Connection refused" in "requests.exceptions.ConnectionError: Connection refused"
        """),
        encoding="utf-8",
    )
    yield "data/scripts/test_failing_for_analysis.py"
    if p.exists():
        p.unlink()


@pytest.fixture(scope="module")
def execution_task_id(client, failing_script):
    """先执行脚本拿到执行任务ID，供分析接口使用。"""
    req = {"script_path": failing_script, "timeout": 60}
    r = client.post("/api/execute/pytest", json=req)
    assert r.status_code == 200
    return r.json()["task_id"]


class TestAnalysisAPI_Text:
    """按文本分析的 API 测试。"""

    def test_analyze_text_500(self, client):
        """HTTP 500 失败信息：分类 HTTP_500 + Critical。"""
        req = {
            "failure_text": "AssertionError: assert 500 == 201 - HTTP 500 at POST /api/orders",
            "case_name": "test_create_order",
        }
        r = client.post("/api/analysis/text", json=req)
        assert r.status_code == 200
        d = r.json()
        assert d["status"] == "completed"
        assert d["mode"] == "text"
        assert d["total_failures"] == 1
        assert len(d["results"]) == 1
        assert d["results"][0]["case_name"] == "test_create_order"
        assert d["results"][0]["failure_type"] == "HTTP_500"
        assert d["results"][0]["severity"] == "Critical"
        assert d["summary"]  # 摘要不为空

    def test_analyze_text_connection(self, client):
        """连接错误信息。"""
        req = {"failure_text": "requests.exceptions.ConnectionError: Failed to establish a new connection"}
        r = client.post("/api/analysis/text", json=req)
        assert r.status_code == 200
        d = r.json()
        assert d["results"][0]["failure_type"] == "Connection"

    def test_analyze_text_empty_fails_422(self, client):
        """failure_text 为空返回 422。"""
        r = client.post("/api/analysis/text", json={"failure_text": "   "})
        assert r.status_code == 422


class TestAnalysisAPI_Execution:
    """按执行任务分析的 API 测试（端到端）。"""

    def test_analyze_by_execution(self, client, execution_task_id):
        """分析真实执行任务，返回结构正确。"""
        req = {"execution_task_id": execution_task_id}
        r = client.post("/api/analysis/execution", json=req)
        assert r.status_code == 200
        d = r.json()
        assert d["status"] == "completed"
        assert d["mode"] == "execution"
        assert d["reference_id"] == execution_task_id
        # failing_script 有 2 个失败
        assert d["total_failures"] >= 1
        assert len(d["results"]) == d["total_failures"]
        assert d["summary"]

    def test_analyze_nonexistent_execution(self, client):
        """不存在的执行任务返回 failed。"""
        req = {"execution_task_id": "exec_NOT_EXIST_1234567890123"}
        r = client.post("/api/analysis/execution", json=req)
        assert r.status_code == 200
        d = r.json()
        assert d["status"] == "failed"
        assert "不存在" in d["error_message"]


class TestAnalysisAPI_Query:
    """查询接口。"""

    def test_get_analysis_detail(self, client):
        """先创建分析，再查询详情。"""
        r = client.post(
            "/api/analysis/text",
            json={"failure_text": "AssertionError: assert 500 == 200"},
        )
        task_id = r.json()["task_id"]

        r2 = client.get(f"/api/analysis/{task_id}")
        assert r2.status_code == 200
        d = r2.json()
        assert d["task_id"] == task_id
        assert "results" in d
        assert d["results"]  # 有结果
        assert "summary" in d

    def test_get_analysis_404(self, client):
        r = client.get("/api/analysis/not_exist_ana_123")
        assert r.status_code == 404

    def test_list_analyses(self, client):
        """先创建一个再查列表，确保非空。"""
        client.post(
            "/api/analysis/text",
            json={"failure_text": "HTTP 404 Not Found"},
        )
        r = client.get("/api/analysis", params={"page": 1, "page_size": 5})
        assert r.status_code == 200
        d = r.json()
        assert "total" in d
        assert "items" in d
        assert len(d["items"]) <= 5
