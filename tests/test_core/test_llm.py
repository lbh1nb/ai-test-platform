"""LLM 统一路由模块测试。"""

import pytest

from config import settings
from app.core.llm import LLMRouter, MockChatModel, llm_router


class TestLLMRouter:
    """LLMRouter 测试。"""

    def test_get_provider_info_returns_dict(self):
        """get_provider_info 返回包含必要字段的字典。"""
        info = llm_router.get_provider_info()
        assert "provider" in info
        assert "model" in info
        assert "base_url" in info
        assert "mock_mode" in info

    def test_provider_is_configured_value(self):
        """provider 应该是配置中支持的值。"""
        info = llm_router.get_provider_info()
        assert info["provider"] in ("deepseek", "qwen", "zhipu", "kimi")

    def test_get_llm_returns_object(self):
        """get_llm 应该返回一个 LLM 实例。"""
        llm = llm_router.get_llm()
        assert llm is not None
        # 默认配置下应该是 MockChatModel（CI 环境无 API Key）
        info = llm_router.get_provider_info()
        if info["mock_mode"]:
            assert isinstance(llm, MockChatModel)

    def test_get_llm_with_custom_temperature(self):
        """get_llm 支持自定义 temperature。"""
        llm = llm_router.get_llm(temperature=0.1)
        assert llm is not None

    def test_reload_picks_up_settings_change(self):
        """reload() 后路由与 settings 单例保持一致（配置热更新）。"""
        old_provider = settings.llm_provider
        old_key = settings.kimi_api_key
        try:
            settings.llm_provider = "kimi"
            settings.kimi_api_key = "sk-test-hot-reload"
            llm_router.reload()
            assert llm_router.provider == "kimi"
            assert llm_router.is_configured() is True
        finally:
            settings.llm_provider = old_provider
            settings.kimi_api_key = old_key
            llm_router.reload()

    def test_placeholder_key_is_not_configured(self):
        """.env.example 占位符 Key 判定为未配置。"""
        old_provider = settings.llm_provider
        old_key = settings.deepseek_api_key
        try:
            settings.deepseek_api_key = "sk-your-deepseek-key"
            settings.llm_provider = "deepseek"
            llm_router.reload()
            assert llm_router.is_configured() is False
        finally:
            settings.llm_provider = old_provider
            settings.deepseek_api_key = old_key
            llm_router.reload()


class TestMockChatModel:
    """MockChatModel 测试。"""

    def test_invoke_with_string(self):
        """invoke 接收字符串，返回 AIMessage。"""
        model = MockChatModel()
        result = model.invoke("你好")
        assert hasattr(result, "content")
        assert "Mock" in result.content or "模拟" in result.content

    def test_invoke_with_empty_string(self):
        """invoke 接收空字符串也能返回结果。"""
        model = MockChatModel()
        result = model.invoke("")
        assert hasattr(result, "content")

    def test_ainvoke_returns_result(self):
        """ainvoke 异步调用也能返回结果（通过 asyncio.run 同步执行）。"""
        import asyncio

        model = MockChatModel()
        result = asyncio.run(model.ainvoke("test"))
        assert hasattr(result, "content")
