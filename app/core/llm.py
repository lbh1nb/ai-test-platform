"""LLM 统一路由模块。

一套代码兼容 DeepSeek / 通义千问 / 智谱GLM / Kimi，
通过 OpenAI 兼容 API 接入，未配置 Key 时自动切换 Mock 模式。
"""

import logging
from typing import Any

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage
from langchain_openai import ChatOpenAI

from config import settings

logger = logging.getLogger(__name__)

# .env.example 中的占位符 Key，视为未配置
PLACEHOLDER_KEYS = frozenset({
    "sk-your-deepseek-key", "sk-your-qwen-key",
    "your-zhipu-key", "sk-your-kimi-key", "",
})


class MockChatModel:
    """Mock LLM，未配置 API Key 时使用，保证系统可完整跑通。

    实现了 LangChain ChatModel 的核心方法 invoke，
    返回固定的模拟响应，便于本地开发与演示。
    """

    def invoke(
        self, input: Any, config: Any = None, **kwargs: Any
    ) -> AIMessage:
        """返回模拟响应。"""
        # 根据输入内容返回不同的模拟结果，方便开发调试
        if isinstance(input, str):
            preview = input[:100]
            content = (
                f"[Mock模式] 这是模拟响应。\n"
                f"未配置真实的 LLM API Key，返回固定内容用于开发调试。\n"
                f"请求预览：{preview}..."
            )
        elif isinstance(input, list) and len(input) > 0:
            # 处理消息列表
            last_msg = input[-1]
            if isinstance(last_msg, BaseMessage):
                preview = last_msg.content[:100] if isinstance(last_msg.content, str) else str(last_msg.content)[:100]
            else:
                preview = str(last_msg)[:100]
            content = (
                f"[Mock模式] 这是模拟响应。\n"
                f"请配置真实的 API Key（在 .env 文件中）以启用 AI 功能。\n"
                f"请求预览：{preview}..."
            )
        else:
            content = "[Mock模式] 模拟响应，请配置真实 API Key。"

        return AIMessage(content=content)

    async def ainvoke(
        self, input: Any, config: Any = None, **kwargs: Any
    ) -> AIMessage:
        """异步调用，直接复用同步实现。"""
        return self.invoke(input, config, **kwargs)


class LLMRouter:
    """LLM 统一路由器。

    根据 settings.llm_provider 返回对应的 ChatOpenAI 实例，
    支持 DeepSeek / 通义千问 / 智谱GLM / Kimi 四个提供方。
    所有提供方均通过 OpenAI 兼容 API 接入。

    使用示例::

        from app.core.llm import llm_router

        llm = llm_router.get_llm()
        response = llm.invoke("你好")
    """

    def __init__(self) -> None:
        self.provider = settings.llm_provider
        self.config = settings.get_llm_config()

    def reload(self) -> None:
        """从 settings 重新读取 provider 与配置。

        前端保存 LLM 配置后调用，实现不重启进程的热更新。
        ChatOpenAI 实例在每次 get_llm() 时新建，无实例缓存，更新属性即生效。
        """
        self.provider = settings.llm_provider
        self.config = settings.get_llm_config()
        logger.info(
            "[LLM路由] 配置已热更新：provider=%s, model=%s, key_configured=%s",
            self.provider, self.config.get("model"), self._is_key_configured(),
        )

    def _is_key_configured(self) -> bool:
        """检查当前 provider 的 API Key 是否已配置（非空且非占位符）。"""
        key = self.config.get("api_key", "")
        return bool(key) and key not in PLACEHOLDER_KEYS

    def is_configured(self) -> bool:
        """公开方法：当前 provider 的 API Key 是否已配置。"""
        return self._is_key_configured()

    def get_llm(
        self,
        temperature: float = 0.7,
        streaming: bool = False,
        callbacks: list | None = None,
        **kwargs: Any,
    ) -> BaseChatModel | MockChatModel:
        """获取 LLM 实例。

        Args:
            temperature: 温度参数，控制输出随机性
            streaming: 是否启用流式输出
            callbacks: 额外的 Callback 列表（v0.7.0 可观测性 Callback 会自动注入）
            **kwargs: 其他传递给 ChatOpenAI 的参数

        Returns:
            ChatOpenAI 实例，或 MockChatModel（未配置 Key 时）

        Raises:
            ValueError: 未配置 Key 且未启用 Mock 模式时
        """
        if not self._is_key_configured():
            if settings.enable_mock:
                logger.warning(
                    "[LLM路由] 未配置 %s 的 API Key，"
                    "已切换到 Mock 模式。请在 .env 中配置真实 Key。",
                    self.provider,
                )
                return MockChatModel()
            raise ValueError(
                f"未配置 {self.provider} 的 API Key，"
                f"且 Mock 模式未启用。请在 .env 中配置。"
            )

        # v0.7.0: 自动注入可观测性 Callback
        from app.core.callback import observability_callback
        all_callbacks = [observability_callback]
        if callbacks:
            all_callbacks.extend(callbacks)

        return ChatOpenAI(
            api_key=self.config["api_key"],
            base_url=self.config["base_url"],
            model=self.config["model"],
            temperature=temperature,
            streaming=streaming,
            callbacks=all_callbacks,
            **kwargs,
        )

    def get_provider_info(self) -> dict:
        """返回当前 provider 的信息（脱敏，不含 API Key）。"""
        return {
            "provider": self.provider,
            "model": self.config["model"],
            "base_url": self.config["base_url"],
            "mock_mode": not self._is_key_configured(),
        }


# 全局路由单例
llm_router = LLMRouter()
