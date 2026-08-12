"""LLM 可观测性 Callback 模块（v0.7.0 增强）。

基于 LangChain Callback 机制，自动记录每次 LLM 调用的：
- 耗时（秒）
- Token 用量（prompt/completion/total）
- 成本估算（元）
- 成功/失败状态
- 时间戳
- 来源 Agent（v0.7.0 新增）

数据同时保存在内存和 SQLite（LLMCallDB 表），重启不丢失。
"""

import logging
import time
from datetime import datetime
from typing import Any, Optional
from uuid import UUID

from langchain_core.callbacks import BaseCallbackHandler
from langchain_core.outputs import LLMResult
from sqlmodel import select

from app.db.database import SessionLocal
from app.models.schemas import LLMCallDB

logger = logging.getLogger(__name__)


# 各模型的价格（元/千token），用于成本估算
# 数据来源：各厂商官网定价（2025年），仅供参考
MODEL_PRICING = {
    "deepseek-chat": {"input": 0.001, "output": 0.002},
    "deepseek-coder": {"input": 0.001, "output": 0.002},
    "qwen-plus": {"input": 0.004, "output": 0.012},
    "qwen-turbo": {"input": 0.002, "output": 0.006},
    "qwen-max": {"input": 0.02, "output": 0.06},
    "glm-4-plus": {"input": 0.05, "output": 0.05},
    "glm-4-flash": {"input": 0.001, "output": 0.001},
    "moonshot-v1-8k": {"input": 0.012, "output": 0.012},
    "moonshot-v1-32k": {"input": 0.024, "output": 0.024},
    "moonshot-v1-128k": {"input": 0.06, "output": 0.06},
    # Mock 模式
    "mock": {"input": 0.0, "output": 0.0},
}


def estimate_cost(model: str, prompt_tokens: int, completion_tokens: int) -> float:
    """估算单次调用的成本（元）。

    Args:
        model: 模型名称
        prompt_tokens: 输入 token 数
        completion_tokens: 输出 token 数

    Returns:
        成本（元），保留6位小数
    """
    pricing = MODEL_PRICING.get(model, {"input": 0.0, "output": 0.0})
    cost = (prompt_tokens / 1000) * pricing["input"] + (
        completion_tokens / 1000
    ) * pricing["output"]
    return round(cost, 6)


class LLMCallRecord:
    """单次 LLM 调用记录。"""

    def __init__(
        self,
        model: str = "",
        provider: str = "",
        agent: str = "unknown",
    ) -> None:
        self.model = model
        self.provider = provider
        self.agent = agent  # v0.7.0 新增：来源 Agent
        self.start_time: Optional[float] = None
        self.end_time: Optional[float] = None
        self.prompt_tokens: int = 0
        self.completion_tokens: int = 0
        self.total_tokens: int = 0
        self.cost: float = 0.0
        self.success: bool = False
        self.error: str = ""
        self.timestamp: str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    @property
    def elapsed_seconds(self) -> float:
        """耗时（秒）。"""
        if self.start_time and self.end_time:
            return round(self.end_time - self.start_time, 3)
        return 0.0

    def to_dict(self) -> dict:
        """转为字典。"""
        return {
            "timestamp": self.timestamp,
            "provider": self.provider,
            "model": self.model,
            "agent": self.agent,
            "elapsed_seconds": self.elapsed_seconds,
            "prompt_tokens": self.prompt_tokens,
            "completion_tokens": self.completion_tokens,
            "total_tokens": self.total_tokens,
            "cost": self.cost,
            "success": self.success,
            "error": self.error,
        }

    def to_db(self) -> LLMCallDB:
        """转为 DB 模型。"""
        return LLMCallDB(
            timestamp=self.timestamp,
            provider=self.provider,
            model=self.model,
            agent=self.agent,
            elapsed_seconds=self.elapsed_seconds,
            prompt_tokens=self.prompt_tokens,
            completion_tokens=self.completion_tokens,
            total_tokens=self.total_tokens,
            cost=self.cost,
            success=self.success,
            error=self.error,
        )


class LLMObservabilityCallback(BaseCallbackHandler):
    """LLM 可观测性 Callback（v0.7.0 增强：DB 持久化 + Agent 维度）。

    使用方式::

        from app.core.callback import observability_callback
        from app.core.llm import llm_router

        llm = llm_router.get_llm(callbacks=[observability_callback])
        response = llm.invoke("你好")

        # 查看调用统计
        stats = observability_callback.get_stats()
    """

    def __init__(self, persist_to_db: bool = True) -> None:
        self.records: list[LLMCallRecord] = []
        self._current: dict[int, LLMCallRecord] = {}  # run_id -> record
        self.persist_to_db = persist_to_db
        # 当前上下文的 Agent 名（由 set_current_agent 设置）
        self._current_agent: str = "unknown"

    # ----- Agent 维度跟踪 -----

    def set_current_agent(self, agent: str) -> None:
        """设置当前调用的 Agent 名（由各 Agent 在调用前设置）。"""
        self._current_agent = agent

    def get_current_agent(self) -> str:
        """获取当前 Agent 名。"""
        return self._current_agent

    # ----- LangChain Callback 接口实现 -----

    def on_llm_start(
        self,
        serialized: dict[str, Any],
        prompts: list[str],
        *,
        run_id: UUID,
        **kwargs: Any,
    ) -> None:
        """LLM 调用开始时触发。"""
        record = LLMCallRecord(agent=self._current_agent)
        # 从 serialized 中提取模型信息
        invocation_kwargs = kwargs.get("invocation_kwargs", {})
        record.model = (
            invocation_kwargs.get("model", "")
            or serialized.get("model_name", "")
            or serialized.get("name", "")
            or "unknown"
        )
        record.provider = serialized.get("name", "unknown")
        record.start_time = time.time()
        self._current[run_id.int] = record

    def on_llm_end(
        self,
        response: LLMResult,
        *,
        run_id: UUID,
        **kwargs: Any,
    ) -> None:
        """LLM 调用结束时触发。"""
        record = self._current.get(run_id.int)
        if not record:
            return

        record.end_time = time.time()
        record.success = True

        # 提取 token 用量
        if response.llm_output:
            token_usage = response.llm_output.get("token_usage", {})
            record.prompt_tokens = token_usage.get("prompt_tokens", 0)
            record.completion_tokens = token_usage.get("completion_tokens", 0)
            record.total_tokens = token_usage.get("total_tokens", 0)

        # 估算成本
        record.cost = estimate_cost(
            record.model, record.prompt_tokens, record.completion_tokens
        )

        self._finalize_record(record, run_id)

    def on_llm_error(
        self,
        error: BaseException,
        *,
        run_id: UUID,
        **kwargs: Any,
    ) -> None:
        """LLM 调用出错时触发。"""
        record = self._current.get(run_id.int)
        if not record:
            return

        record.end_time = time.time()
        record.success = False
        record.error = str(error)

        self._finalize_record(record, run_id)

    def _finalize_record(self, record: LLMCallRecord, run_id: UUID) -> None:
        """记录完成后的统一处理：内存保存 + DB 持久化。"""
        self.records.append(record)
        del self._current[run_id.int]

        if self.persist_to_db:
            self._persist_to_db(record)

    def _persist_to_db(self, record: LLMCallRecord) -> None:
        """把单条记录写入 DB。失败不影响主流程。"""
        try:
            with SessionLocal() as session:
                session.add(record.to_db())
                session.commit()
        except Exception as e:
            # DB 写入失败不影响 LLM 调用本身
            logger.error("[ObservabilityCallback] DB写入失败: %s", e)

    # ----- 统计查询接口（内存版，快速） -----

    def get_stats(self) -> dict:
        """获取调用统计（内存版，快速概览）。"""
        total = len(self.records)
        if total == 0:
            return {
                "total_calls": 0,
                "success_calls": 0,
                "failed_calls": 0,
                "success_rate": 0.0,
                "total_tokens": 0,
                "total_cost": 0.0,
                "avg_elapsed_seconds": 0.0,
            }

        success = sum(1 for r in self.records if r.success)
        failed = total - success
        total_tokens = sum(r.total_tokens for r in self.records)
        total_cost = sum(r.cost for r in self.records)
        avg_elapsed = sum(r.elapsed_seconds for r in self.records) / total

        return {
            "total_calls": total,
            "success_calls": success,
            "failed_calls": failed,
            "success_rate": round(success / total * 100, 2),
            "total_tokens": total_tokens,
            "total_cost": round(total_cost, 4),
            "avg_elapsed_seconds": round(avg_elapsed, 3),
        }

    def get_records(self, limit: int = 50) -> list[dict]:
        """获取最近的调用记录（内存版）。"""
        recent = self.records[-limit:]
        return [r.to_dict() for r in recent]

    def is_alert(self, threshold_percent: int = 10) -> bool:
        """检查失败率是否超过阈值。"""
        stats = self.get_stats()
        if stats["total_calls"] == 0:
            return False
        failed_rate = stats["failed_calls"] / stats["total_calls"] * 100
        return failed_rate > threshold_percent

    def clear(self) -> None:
        """清空内存记录（不影响 DB）。"""
        self.records.clear()
        self._current.clear()


# 全局 Callback 单例
observability_callback = LLMObservabilityCallback(persist_to_db=True)
