"""页面感知 API 端点测试（不启动浏览器，覆盖校验逻辑和错误路径）。

浏览器交互端点（open/fill/click 等）需要真实 Playwright 实例，
此处只覆盖：会话不存在错误路径、路径安全校验、Word 生成。
"""

import pytest
from fastapi.testclient import TestClient

from app.api.page import _cookie_file, _safe_resolve
from app.main import app


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


class TestCookieFilePath:
    """_cookie_file：session_id 白名单校验 + 存放位置。"""

    def test_legal_session_id_lands_in_private(self):
        path = _cookie_file("page-12345")
        assert path.parent.name == "private"
        assert path.name == "cookies_page-12345.json"

    def test_path_traversal_rejected(self):
        with pytest.raises(ValueError):
            _cookie_file("../../evil")

    def test_backslash_traversal_rejected(self):
        with pytest.raises(ValueError):
            _cookie_file("..\\..\\evil")

    def test_slash_rejected(self):
        with pytest.raises(ValueError):
            _cookie_file("a/b")

    def test_space_rejected(self):
        with pytest.raises(ValueError):
            _cookie_file("a b")

    def test_empty_rejected(self):
        with pytest.raises(ValueError):
            _cookie_file("")


class TestSafeResolve:
    """_safe_resolve：路径越界校验。"""

    def test_normal_filename(self, tmp_path):
        target = _safe_resolve(tmp_path, "ok.png")
        assert target == (tmp_path / "ok.png").resolve()

    def test_traversal_rejected(self, tmp_path):
        with pytest.raises(ValueError):
            _safe_resolve(tmp_path, "../evil.png")

    def test_deep_traversal_rejected(self, tmp_path):
        with pytest.raises(ValueError):
            _safe_resolve(tmp_path, "../../etc/passwd")

    def test_subdirectory_allowed(self, tmp_path):
        target = _safe_resolve(tmp_path, "sub/ok.png")
        assert target == (tmp_path / "sub" / "ok.png").resolve()


class TestSessionNotFoundPaths:
    """未注册会话访问各端点：统一 code=1 且含 data 字段。"""

    def test_fill_no_session(self, client):
        r = client.post("/api/page/fill", json={"session_id": "nope", "field_values": {}})
        body = r.json()
        assert body["code"] == 1
        assert "data" in body
        assert "会话不存在" in body["msg"]

    def test_click_no_session(self, client):
        r = client.post("/api/page/click", json={"session_id": "nope", "button_selector": "#b"})
        assert r.json()["code"] == 1

    def test_capture_api_no_session(self, client):
        r = client.post("/api/page/capture-api", json={"session_id": "nope", "button_selector": "#b"})
        assert r.json()["code"] == 1

    def test_capture_screenshots_no_session(self, client):
        r = client.post("/api/page/capture-screenshots", json={"session_id": "nope", "operations": []})
        assert r.json()["code"] == 1

    def test_close_nonexistent_session_ok(self, client):
        r = client.post("/api/page/close/nope")
        assert r.json()["code"] == 0

    def test_confirm_login_traversal_rejected(self, client):
        # 会话不存在时先命中会话检查，返回会话不存在
        r = client.post("/api/page/confirm-login/bad..id")
        assert r.json()["code"] == 1


class TestGenerateWord:
    """Word 报告生成端点。"""

    def _case(self, **over):
        base = {
            "case_id": "TC1",
            "title": "测试用例",
            "precondition": "无",
            "steps": [{"action": "操作", "expected": "预期"}],
            "actual_result": "实际",
            "status": "passed",
            "screenshots": [],
        }
        base.update(over)
        return base

    def test_generate_success(self, client):
        r = client.post("/api/page/generate-word", json={
            "session_id": "x",
            "cases": [self._case()],
            "output_name": "单测验证",
        })
        body = r.json()
        assert body["code"] == 0
        assert body["data"]["download_url"].startswith("/files/data/reports/")
        assert body["data"]["filename"].endswith(".docx")

    def test_output_name_traversal_rejected(self, client):
        r = client.post("/api/page/generate-word", json={
            "session_id": "x",
            "cases": [self._case()],
            "output_name": "../../evil",
        })
        body = r.json()
        assert body["code"] == 1
        assert "路径越界" in body["msg"]

    def test_download_generated_file(self, client):
        r = client.post("/api/page/generate-word", json={
            "session_id": "x",
            "cases": [self._case()],
            "output_name": "下载验证",
        })
        url = r.json()["data"]["download_url"]
        dl = client.get(url)
        assert dl.status_code == 200
