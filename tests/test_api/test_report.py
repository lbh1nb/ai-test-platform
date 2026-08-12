"""测试报告生成 API 集成测试（v0.5.0）。

使用 FastAPI TestClient，不启动真实服务。
测试双入口、详情查询、历史列表。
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
    """创建一个必定有失败的脚本，供执行+报告测试使用。"""
    scripts_dir = settings.project_root / "data" / "scripts"
    scripts_dir.mkdir(parents=True, exist_ok=True)
    p = scripts_dir / "test_failing_for_report.py"
    p.write_text(
        textwrap.dedent("""
            def test_pass_ok():
                assert 1 + 1 == 2

            def test_fail_500():
                assert 500 == 200, "HTTP 500 Internal Server Error: /api/orders"

            def test_fail_404():
                assert 404 == 200, "HTTP 404 Not Found"
        """),
        encoding="utf-8",
    )
    yield "data/scripts/test_failing_for_report.py"
    if p.exists():
        p.unlink()


@pytest.fixture(scope="module")
def execution_task_id(client, failing_script):
    """先执行脚本拿到执行任务ID，供报告接口使用。"""
    req = {"script_path": failing_script, "timeout": 60}
    r = client.post("/api/execute/pytest", json=req)
    assert r.status_code == 200
    return r.json()["task_id"]


class TestReportAPI_Text:
    """按文本生成报告的 API 测试。"""

    def test_generate_report_from_text_with_stats(self, client):
        """用户提供完整统计，生成报告。"""
        req = {
            "result_text": "=== 10 passed, 2 failed in 5.23s ===\nFAILED test_x.py::test_a - AssertionError",
            "total": 12,
            "passed": 10,
            "failed": 2,
            "errors": 0,
            "skipped": 0,
            "title": "回归测试报告",
        }
        r = client.post("/api/reports/text", json=req)
        assert r.status_code == 200
        d = r.json()
        assert d["status"] == "completed"
        assert d["mode"] == "text"
        assert d["title"] == "回归测试报告"
        assert d["total"] == 12
        assert d["passed"] == 10
        assert d["failed"] == 2
        assert d["pass_rate"] == pytest.approx(83.3, abs=0.1)
        assert d["risk_level"]  # 非空
        assert d["risk_assessment"]  # 非空
        assert d["improvement_suggestions"]  # 非空
        assert d["html_url"]  # 有 HTML 下载地址
        assert "/files/" in d["html_url"]

    def test_generate_report_from_text_infer_stats(self, client):
        """用户不提供统计，从文本推断。"""
        req = {
            "result_text": "8 passed, 2 failed in 3.5s\nFAILED test_x.py::test_a - assert 500 == 200",
        }
        r = client.post("/api/reports/text", json=req)
        assert r.status_code == 200
        d = r.json()
        assert d["status"] == "completed"
        assert d["total"] == 10  # 8+2
        assert d["passed"] == 8
        assert d["failed"] == 2

    def test_generate_report_text_empty_fails_422(self, client):
        """result_text 为空返回 422。"""
        r = client.post("/api/reports/text", json={"result_text": "   "})
        assert r.status_code == 422

    def test_generate_report_all_pass(self, client):
        """全部通过的报告。"""
        req = {
            "result_text": "10 passed in 2.0s",
            "total": 10,
            "passed": 10,
            "failed": 0,
            "errors": 0,
            "skipped": 0,
        }
        r = client.post("/api/reports/text", json=req)
        assert r.status_code == 200
        d = r.json()
        assert d["pass_rate"] == 100.0
        assert d["risk_level"] == "低"
        assert d["failure_analysis"] == []  # 无失败分析


class TestReportAPI_Execution:
    """按执行任务生成报告的 API 测试（端到端）。"""

    def test_generate_report_by_execution(self, client, execution_task_id):
        """按真实执行任务生成报告。"""
        req = {"execution_task_id": execution_task_id}
        r = client.post("/api/reports/execution", json=req)
        assert r.status_code == 200
        d = r.json()
        assert d["status"] == "completed"
        assert d["mode"] == "execution"
        assert d["reference_id"] == execution_task_id
        assert d["total"] >= 1
        assert d["html_url"]
        # 有失败应该有失败分析
        if d["failed"] > 0:
            assert len(d["failure_analysis"]) >= 1

    def test_generate_report_nonexistent_execution(self, client):
        """不存在的执行任务返回 failed。"""
        req = {"execution_task_id": "exec_NOT_EXIST_999999999"}
        r = client.post("/api/reports/execution", json=req)
        assert r.status_code == 200
        d = r.json()
        assert d["status"] == "failed"
        assert "不存在" in d["error_message"]

    def test_generate_report_empty_execution_id_fails_422(self, client):
        """execution_task_id 为空返回 422。"""
        r = client.post("/api/reports/execution", json={"execution_task_id": ""})
        assert r.status_code == 422


class TestReportAPI_Query:
    """查询接口测试。"""

    def test_get_report_detail(self, client):
        """先生成报告，再查详情。"""
        r = client.post(
            "/api/reports/text",
            json={
                "result_text": "5 passed, 1 failed\nFAILED test_x::test_a - assert 500==200",
                "total": 6,
                "passed": 5,
                "failed": 1,
            },
        )
        task_id = r.json()["task_id"]

        r2 = client.get(f"/api/reports/{task_id}")
        assert r2.status_code == 200
        d = r2.json()
        assert d["task_id"] == task_id
        assert "risk_level" in d
        assert "risk_assessment" in d
        assert "improvement_suggestions" in d
        assert "failure_analysis" in d
        assert "html_url" in d

    def test_get_report_404(self, client):
        """不存在的任务返回 404。"""
        r = client.get("/api/reports/not_exist_rpt_123")
        assert r.status_code == 404

    def test_list_reports(self, client):
        """先生成一个再查列表，确保非空。"""
        client.post(
            "/api/reports/text",
            json={"result_text": "3 passed in 1.0s", "total": 3, "passed": 3},
        )
        r = client.get("/api/reports", params={"page": 1, "page_size": 5})
        assert r.status_code == 200
        d = r.json()
        assert "total" in d
        assert "items" in d
        assert len(d["items"]) <= 5
        if d["items"]:
            item = d["items"][0]
            assert "task_id" in item
            assert "status" in item
            assert "risk_level" in item
