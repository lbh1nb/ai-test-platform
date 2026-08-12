"""系统设置 API（LLM 接入配置）集成测试。

覆盖端点：
- GET  /api/settings/llm       读取配置（Key 脱敏）
- POST /api/settings/llm       保存配置（写 .env + 热更新单例）
- POST /api/settings/llm/test  连接测试（ChatOpenAI 用 monkeypatch 模拟，不调真实模型）

.env 写入测试通过 monkeypatch Settings.project_root 指向 tmp_path，
不触碰项目真实 .env；每个测试后恢复 settings/llm_router 原始状态。
"""

import pytest
from fastapi.testclient import TestClient

from app.core.llm import llm_router
from app.main import app
from config import Settings, settings


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


@pytest.fixture(autouse=True)
def restore_llm_state():
    """每个测试前后快照并恢复 settings 与 llm_router，避免测试间污染。"""
    snapshot = {
        "llm_provider": settings.llm_provider,
        "keys": {p: getattr(settings, f"{p}_api_key") for p in ("deepseek", "qwen", "zhipu", "kimi")},
        "router_provider": llm_router.provider,
        "router_config": dict(llm_router.config),
    }
    yield
    settings.llm_provider = snapshot["llm_provider"]
    for p, k in snapshot["keys"].items():
        setattr(settings, f"{p}_api_key", k)
    llm_router.provider = snapshot["router_provider"]
    llm_router.config = snapshot["router_config"]


@pytest.fixture
def tmp_env_root(monkeypatch, tmp_path):
    """把 .env 读写重定向到临时目录。"""
    monkeypatch.setattr(Settings, "project_root", property(lambda self: tmp_path))
    return tmp_path


def _unwrap(resp) -> dict:
    assert resp.status_code == 200
    payload = resp.json()
    assert payload["code"] == 0, payload.get("msg")
    return payload["data"]


class TestGetLlmSettings:
    """GET /api/settings/llm"""

    def test_get_returns_required_fields(self, client):
        """Case 1: 返回 provider/model/base_url/configured/providers 等必要字段。"""
        data = _unwrap(client.get("/api/settings/llm"))
        assert data["provider"] in ("deepseek", "qwen", "zhipu", "kimi")
        assert "base_url" in data and "model" in data
        assert "configured" in data and "api_key_masked" in data
        assert set(data["providers"].keys()) == {"deepseek", "qwen", "zhipu", "kimi"}

    def test_get_masks_api_key(self, client):
        """Case 2: 已配置 Key 时只返回脱敏形式，不泄露完整 Key。"""
        settings.deepseek_api_key = "sk-realkey1234567890abcd"
        llm_router.reload()
        data = _unwrap(client.get("/api/settings/llm"))
        assert data["api_key_masked"] == "sk-****abcd"
        assert "sk-realkey1234567890abcd" not in str(data)
        assert data["configured"] is True

    def test_get_placeholder_key_treated_unconfigured(self, client):
        """Case 3: .env.example 占位符 Key 视为未配置。"""
        settings.deepseek_api_key = "sk-your-deepseek-key"
        llm_router.reload()
        data = _unwrap(client.get("/api/settings/llm"))
        assert data["configured"] is False


class TestSaveLlmSettings:
    """POST /api/settings/llm"""

    def test_save_updates_singletons_and_router(self, client, tmp_env_root):
        """Case 4: 保存后 settings 与 llm_router 立即热更新，无需重启。"""
        data = _unwrap(client.post("/api/settings/llm", json={
            "provider": "qwen",
            "api_key": "sk-qwen-test-key-0001",
        }))
        assert data["saved"] is True and data["configured"] is True
        assert settings.llm_provider == "qwen"
        assert settings.qwen_api_key == "sk-qwen-test-key-0001"
        # 默认值回落
        assert settings.qwen_base_url == "https://dashscope.aliyuncs.com/compatible-mode/v1"
        assert settings.qwen_model == "qwen-plus"
        # 路由单例已同步
        assert llm_router.provider == "qwen"
        assert llm_router.is_configured() is True

    def test_save_writes_env_file_preserving_comments(self, client, tmp_env_root):
        """Case 5: .env 按行更新，已有注释和其他配置项保留。"""
        env_file = tmp_env_root / ".env"
        env_file.write_text("# 注释行\nAPP_PORT=8000\nQWEN_API_KEY=old-key\n", encoding="utf-8")
        _unwrap(client.post("/api/settings/llm", json={
            "provider": "qwen", "api_key": "sk-new-key-9999",
        }))
        content = env_file.read_text(encoding="utf-8")
        assert "# 注释行" in content
        assert "APP_PORT=8000" in content
        assert "QWEN_API_KEY=sk-new-key-9999" in content
        assert "old-key" not in content
        assert "LLM_PROVIDER=qwen" in content

    def test_save_creates_env_when_missing(self, client, tmp_env_root):
        """Case 6: .env 不存在时自动创建并追加配置。"""
        _unwrap(client.post("/api/settings/llm", json={
            "provider": "kimi", "api_key": "sk-kimi-key-7777",
        }))
        env_file = tmp_env_root / ".env"
        assert env_file.exists()
        content = env_file.read_text(encoding="utf-8")
        assert "KIMI_API_KEY=sk-kimi-key-7777" in content
        assert "LLM_PROVIDER=kimi" in content

    def test_save_masked_key_keeps_existing(self, client, tmp_env_root):
        """Case 7: 提交脱敏 Key（含 ****）时保留已保存的真实 Key。"""
        settings.zhipu_api_key = "zhipu-real-key-5555"
        _unwrap(client.post("/api/settings/llm", json={
            "provider": "zhipu", "api_key": "zhi****5555",
        }))
        assert settings.zhipu_api_key == "zhipu-real-key-5555"

    def test_save_invalid_provider_returns_422(self, client, tmp_env_root):
        """Case 8: 非法 provider 被 Pydantic 校验拦截。"""
        resp = client.post("/api/settings/llm", json={"provider": "openai"})
        assert resp.status_code == 422


class TestLlmConnection:
    """POST /api/settings/llm/test"""

    def test_test_without_key_fails_gracefully(self, client):
        """Case 9: 无 Key 时返回 ok=False 与明确错误信息，不抛 500。"""
        settings.deepseek_api_key = ""
        data = _unwrap(client.post("/api/settings/llm/test", json={"provider": "deepseek"}))
        assert data["ok"] is False
        assert "API Key" in data["error"]

    def test_test_success_with_mocked_openai(self, client, monkeypatch):
        """Case 10: 模拟 ChatOpenAI 成功响应，返回 ok=True 与延迟。"""
        from langchain_core.messages import AIMessage

        class _FakeLLM:
            def __init__(self, **kwargs):
                self.kwargs = kwargs

            def invoke(self, messages):
                return AIMessage(content="pong")

        monkeypatch.setattr("langchain_openai.ChatOpenAI", _FakeLLM)
        data = _unwrap(client.post("/api/settings/llm/test", json={
            "provider": "deepseek", "api_key": "sk-any-key-1234",
        }))
        assert data["ok"] is True
        assert data["reply"] == "pong"
        assert data["latency_ms"] >= 0

    def test_test_failure_returns_error(self, client, monkeypatch):
        """Case 11: 模拟 ChatOpenAI 抛异常（Key 无效），返回 ok=False 与错误详情。"""
        class _BrokenLLM:
            def __init__(self, **kwargs):
                pass

            def invoke(self, messages):
                raise ConnectionError("401 Unauthorized: invalid api key")

        monkeypatch.setattr("langchain_openai.ChatOpenAI", _BrokenLLM)
        data = _unwrap(client.post("/api/settings/llm/test", json={
            "provider": "deepseek", "api_key": "sk-bad-key",
        }))
        assert data["ok"] is False
        assert "401" in data["error"]
