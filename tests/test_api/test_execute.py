"""测试执行 API 集成测试（v0.3.0）。

使用 FastAPI TestClient，不需要启动真实服务。
执行器在 subprocess 中运行 pytest，不影响主进程。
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
def sample_script():
    """创建一个简单的测试脚本到 data/scripts/，测试结束后清理。"""
    scripts_dir = settings.project_root / "data" / "scripts"
    scripts_dir.mkdir(parents=True, exist_ok=True)
    script_path = scripts_dir / "test_sample_for_execute.py"
    script_path.write_text(
        textwrap.dedent("""
            def test_pass_1():
                assert 1 + 1 == 2

            def test_pass_2():
                assert "hello" == "hello"

            def test_fail_1():
                assert 1 == 2, "故意失败"
        """),
        encoding="utf-8",
    )
    yield "data/scripts/test_sample_for_execute.py"
    # 清理
    if script_path.exists():
        script_path.unlink()


class TestExecuteAPI:
    """测试执行 API 测试。"""

    def test_execute_pytest(self, client, sample_script):
        """POST /api/execute/pytest 执行脚本。"""
        req = {
            "script_path": sample_script,
            "base_url": "http://localhost:8000",
            "timeout": 60,
        }
        r = client.post("/api/execute/pytest", json=req)
        assert r.status_code == 200
        data = r.json()
        assert data["status"] == "completed"
        assert data["total"] == 3
        assert data["passed"] == 2
        assert data["failed"] == 1
        assert len(data["failed_cases"]) == 1
        assert "故意失败" in data["failed_cases"][0]["failure_message"]
        assert data["pass_rate"] == 66.7
        assert data["report_url"]

    def test_execute_nonexistent_script(self, client):
        """执行不存在的脚本返回 failed。"""
        req = {"script_path": "data/scripts/nonexistent.py"}
        r = client.post("/api/execute/pytest", json=req)
        assert r.status_code == 200
        data = r.json()
        assert data["status"] == "failed"
        assert "不存在" in data["error_message"]

    def test_get_execution_detail(self, client, sample_script):
        """GET /api/execute/{task_id} 查询执行结果详情。"""
        # 先执行
        req = {"script_path": sample_script, "timeout": 60}
        r = client.post("/api/execute/pytest", json=req)
        task_id = r.json()["task_id"]

        # 查询
        r2 = client.get(f"/api/execute/{task_id}")
        assert r2.status_code == 200
        d = r2.json()
        assert d["task_id"] == task_id
        assert d["total"] == 3
        assert "pass_rate" in d
        assert "stdout_preview" in d

    def test_get_nonexistent_execution(self, client):
        """查询不存在的执行任务返回 404。"""
        r = client.get("/api/execute/nonexistent_task_id")
        assert r.status_code == 404

    def test_list_executions(self, client, sample_script):
        """GET /api/execute 分页查询执行历史。"""
        # 先执行一个确保列表非空
        req = {"script_path": sample_script, "timeout": 60}
        client.post("/api/execute/pytest", json=req)

        r = client.get("/api/execute", params={"page": 1, "page_size": 5})
        assert r.status_code == 200
        d = r.json()
        assert "total" in d
        assert "items" in d
        assert len(d["items"]) <= 5
