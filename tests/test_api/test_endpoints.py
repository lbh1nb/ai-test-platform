"""API 层集成测试。

使用 FastAPI TestClient，不需要启动真实服务。
"""

import io
import json

import pytest
from fastapi.testclient import TestClient

from app.main import app


@pytest.fixture(scope="module")
def client():
    """测试客户端，整个模块共享。"""
    with TestClient(app) as c:
        yield c


class TestRootAPI:
    """首页和健康检查。"""

    def test_root_returns_version(self, client):
        """首页重定向到 /quickstart，版本信息通过 /api/info 获取。"""
        r = client.get("/", follow_redirects=False)
        assert r.status_code in (302, 307)
        # 版本信息在 /api/info
        r2 = client.get("/api/info")
        assert r2.status_code == 200
        data = r2.json()
        assert data["name"] == "AI测试效能平台"
        assert "version" in data
        assert "available_features" in data

    def test_health(self, client):
        """健康检查。"""
        r = client.get("/health")
        assert r.status_code == 200
        assert r.json() == {"status": "ok"}


class TestTestCaseAPI:
    """测试用例 API 测试。"""

    def test_generate_from_text(self, client):
        """POST /api/testcases/generate/text 生成用例。"""
        req = {
            "requirement_text": "用户登录功能：用户名密码登录，5次错误锁定",
            "target_count": 5,
        }
        r = client.post("/api/testcases/generate/text", json=req)
        assert r.status_code == 200
        data = r.json()
        assert data["status"] == "completed"
        assert data["total_count"] > 0
        assert len(data["testcases"]) > 0
        assert data["excel_url"]

    def test_generate_empty_text_returns_500_or_failed(self, client):
        """空需求文本应返回失败状态。"""
        req = {"requirement_text": "", "target_count": 5}
        r = client.post("/api/testcases/generate/text", json=req)
        # 服务层会捕获异常返回 failed 状态
        assert r.status_code == 200
        assert r.json()["status"] == "failed"

    def test_get_task_detail(self, client):
        """查询任务详情。"""
        # 先生成一个任务
        req = {"requirement_text": "登录功能", "target_count": 3}
        r = client.post("/api/testcases/generate/text", json=req)
        task_id = r.json()["task_id"]

        # 查询
        r2 = client.get(f"/api/testcases/{task_id}")
        assert r2.status_code == 200
        d = r2.json()
        assert d["task_id"] == task_id

    def test_get_nonexistent_task_returns_404(self, client):
        """查询不存在的任务返回 404。"""
        r = client.get("/api/testcases/nonexistent_task_id")
        assert r.status_code == 404

    def test_list_tasks(self, client):
        """任务列表分页。"""
        r = client.get("/api/testcases", params={"page": 1, "page_size": 5})
        assert r.status_code == 200
        d = r.json()
        assert "total" in d
        assert "items" in d
        assert len(d["items"]) <= 5

    def test_export_excel(self, client):
        """导出 Excel。"""
        # 先生成
        req = {"requirement_text": "登录", "target_count": 3}
        r = client.post("/api/testcases/generate/text", json=req)
        task_id = r.json()["task_id"]

        # 导出
        r2 = client.get(f"/api/testcases/{task_id}/export")
        assert r2.status_code == 200
        assert "spreadsheetml" in r2.headers.get("content-type", "")
        assert len(r2.content) > 0

    def test_generate_from_file_docx(self, client):
        """上传 docx 文件生成用例。"""
        # 用 python-docx 生成一个临时 docx
        from docx import Document

        doc = Document()
        doc.add_heading("登录需求", 0)
        doc.add_paragraph("用户通过用户名密码登录")

        buf = io.BytesIO()
        doc.save(buf)
        buf.seek(0)

        r = client.post(
            "/api/testcases/generate",
            files={"file": ("req.docx", buf, "application/vnd.openxmlformats-officedocument.wordprocessingml.document")},
            params={"target_count": 3},
        )
        assert r.status_code == 200
        assert r.json()["status"] == "completed"

    def test_generate_from_file_unsupported_format(self, client):
        """不支持的文件格式返回 400。"""
        buf = io.BytesIO(b"xxx")
        r = client.post(
            "/api/scripts/generate",
            files={"file": ("x.pdf", buf, "application/pdf")},
        )
        assert r.status_code == 400


class TestScriptAPI:
    """接口脚本 API 测试。"""

    SAMPLE_SWAGGER = {
        "openapi": "3.0.0",
        "paths": {
            "/api/users": {
                "get": {"summary": "获取用户列表", "tags": ["用户"]},
                "post": {"summary": "创建用户", "tags": ["用户"]},
            },
            "/api/users/{id}": {
                "get": {"summary": "获取用户详情", "tags": ["用户"]},
                "delete": {"summary": "删除用户", "tags": ["用户"]},
            },
        },
    }

    def test_generate_from_json(self, client):
        """POST /api/scripts/generate/json 生成脚本。"""
        req = {
            "swagger": self.SAMPLE_SWAGGER,
            "base_url": "http://localhost:8000",
        }
        r = client.post("/api/scripts/generate/json", json=req)
        assert r.status_code == 200
        data = r.json()
        assert data["status"] == "completed"
        assert data["total_endpoints"] == 4
        assert data["generated_scripts"] >= 1
        assert len(data["script_files"]) > 0
        assert data["download_url"]
        assert data["script_preview"]

    def test_generate_empty_swagger(self, client):
        """空 Swagger 返回失败。"""
        req = {"swagger": {"paths": {}}, "base_url": "http://x"}
        r = client.post("/api/scripts/generate/json", json=req)
        assert r.status_code == 200
        assert r.json()["status"] == "failed"

    def test_get_script_task_detail(self, client):
        """查询脚本任务详情。"""
        req = {"swagger": self.SAMPLE_SWAGGER, "base_url": "http://x"}
        r = client.post("/api/scripts/generate/json", json=req)
        task_id = r.json()["task_id"]

        r2 = client.get(f"/api/scripts/{task_id}")
        assert r2.status_code == 200
        d = r2.json()
        assert d["task_id"] == task_id
        assert d["total_endpoints"] == 4

    def test_get_nonexistent_script_task(self, client):
        """查询不存在的脚本任务返回 404。"""
        r = client.get("/api/scripts/nonexistent")
        assert r.status_code == 404

    def test_download_scripts(self, client):
        """下载脚本 zip。"""
        req = {"swagger": self.SAMPLE_SWAGGER, "base_url": "http://x"}
        r = client.post("/api/scripts/generate/json", json=req)
        task_id = r.json()["task_id"]

        r2 = client.get(f"/api/scripts/{task_id}/download")
        assert r2.status_code == 200
        assert "zip" in r2.headers.get("content-type", "")
        assert len(r2.content) > 0

    def test_list_script_tasks(self, client):
        """脚本任务列表。"""
        r = client.get("/api/scripts", params={"page": 1, "page_size": 5})
        assert r.status_code == 200
        d = r.json()
        assert "total" in d
        assert "items" in d
