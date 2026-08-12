"""LLM 可观测性业务服务层（v0.7.0）。

负责：
1. 从 DB 查询 LLM 调用记录，计算总览统计 + 多维统计（Agent/Provider/Model）
2. 失败率告警判定（被动告警）
3. 调用记录查询（支持 limit + agent 过滤）
4. 清空内存记录（不影响 DB）

查询走 DB，保证重启后仍可查历史；告警阈值默认 10%，可通过参数覆盖。
"""

from collections import defaultdict
from typing import Optional

from sqlmodel import desc, select

from app.core.callback import observability_callback
from app.core.llm import llm_router
from app.db.database import SessionLocal
from app.models.schemas import (
    LLMCallDB,
    ObservabilityRecordItem,
    ObservabilityRecordsResponse,
    ObservabilityStatsResponse,
)


# 默认告警阈值（失败率百分比）
DEFAULT_ALERT_THRESHOLD = 10


def get_stats(threshold_percent: int = DEFAULT_ALERT_THRESHOLD) -> ObservabilityStatsResponse:
    """获取 LLM 调用统计（总览 + 多维 + 告警）。

    从 DB 查全量数据计算，保证重启后仍可查历史。
    """
    with SessionLocal() as session:
        rows = session.exec(select(LLMCallDB).limit(100000)).all()

    total = len(rows)
    if total == 0:
        return ObservabilityStatsResponse(
            mock_mode=llm_router.get_provider_info()["mock_mode"],
            alert_threshold_percent=threshold_percent,
        )

    # 总览统计
    success = sum(1 for r in rows if r.success)
    failed = total - success
    total_tokens = sum(r.total_tokens for r in rows)
    prompt_tokens = sum(r.prompt_tokens for r in rows)
    completion_tokens = sum(r.completion_tokens for r in rows)
    total_cost = round(sum(r.cost for r in rows), 4)
    avg_elapsed = round(sum(r.elapsed_seconds for r in rows) / total, 3)

    # 多维统计：by_agent / by_provider / by_model
    by_agent = _compute_dimension_stats(rows, key_func=lambda r: r.agent or "unknown")
    by_provider = _compute_dimension_stats(rows, key_func=lambda r: r.provider or "unknown")
    by_model = _compute_dimension_stats(rows, key_func=lambda r: r.model or "unknown")

    # 告警判定
    failed_rate = failed / total * 100
    alert = failed_rate > threshold_percent
    alert_message = ""
    if alert:
        alert_message = (
            f"失败率 {failed_rate:.1f}% 超过阈值 {threshold_percent}%，"
            f"共 {failed} 次失败，请检查 LLM 服务状态和 API Key 配置。"
        )

    return ObservabilityStatsResponse(
        total_calls=total,
        success_calls=success,
        failed_calls=failed,
        success_rate=round(success / total * 100, 2),
        total_tokens=total_tokens,
        prompt_tokens=prompt_tokens,
        completion_tokens=completion_tokens,
        total_cost=total_cost,
        avg_elapsed_seconds=avg_elapsed,
        by_agent=by_agent,
        by_provider=by_provider,
        by_model=by_model,
        alert=alert,
        alert_message=alert_message,
        alert_threshold_percent=threshold_percent,
        mock_mode=llm_router.get_provider_info()["mock_mode"],
    )


def _compute_dimension_stats(rows: list, key_func) -> dict:
    """按指定维度计算统计。返回 {key: {calls, success, failed, tokens, cost, avg_elapsed}}。"""
    groups: dict[str, list] = defaultdict(list)
    for r in rows:
        groups[key_func(r)].append(r)

    result = {}
    for key, items in groups.items():
        n = len(items)
        s = sum(1 for i in items if i.success)
        f = n - s
        result[key] = {
            "calls": n,
            "success": s,
            "failed": f,
            "success_rate": round(s / n * 100, 2) if n > 0 else 0.0,
            "total_tokens": sum(i.total_tokens for i in items),
            "prompt_tokens": sum(i.prompt_tokens for i in items),
            "completion_tokens": sum(i.completion_tokens for i in items),
            "total_cost": round(sum(i.cost for i in items), 4),
            "avg_elapsed_seconds": round(sum(i.elapsed_seconds for i in items) / n, 3) if n > 0 else 0.0,
        }
    return result


def get_records(
    limit: int = 50,
    agent: Optional[str] = None,
    success_only: Optional[bool] = None,
) -> ObservabilityRecordsResponse:
    """查询 LLM 调用记录（按时间倒序）。

    Args:
        limit: 最多返回条数
        agent: 按来源 Agent 过滤（可选）
        success_only: true=仅成功，false=仅失败，None=全部
    """
    with SessionLocal() as session:
        stmt = select(LLMCallDB).order_by(desc(LLMCallDB.created_at)).limit(limit * 3)
        if agent:
            stmt = stmt.where(LLMCallDB.agent == agent)
        if success_only is True:
            stmt = stmt.where(LLMCallDB.success == True)  # noqa: E712
        elif success_only is False:
            stmt = stmt.where(LLMCallDB.success == False)  # noqa: E712

        rows = session.exec(stmt).all()

    # 再限制一次（过滤后可能超过 limit）
    rows = rows[:limit]

    items = [
        ObservabilityRecordItem(
            timestamp=r.timestamp,
            provider=r.provider,
            model=r.model,
            agent=r.agent,
            elapsed_seconds=r.elapsed_seconds,
            prompt_tokens=r.prompt_tokens,
            completion_tokens=r.completion_tokens,
            total_tokens=r.total_tokens,
            cost=r.cost,
            success=r.success,
            error=r.error,
        )
        for r in rows
    ]

    return ObservabilityRecordsResponse(
        total=len(items),
        limit=limit,
        items=items,
    )


def clear_memory_records() -> dict:
    """清空内存中的调用记录（不影响 DB 持久化数据）。

    用于测试场景或释放内存。
    """
    before = len(observability_callback.records)
    observability_callback.clear()
    return {
        "cleared_memory_records": before,
        "db_records_preserved": True,
        "message": f"已清空 {before} 条内存记录，DB 数据不受影响。",
    }


def get_memory_stats() -> dict:
    """获取内存版快速统计（不查 DB，适用于高频调用场景）。"""
    return observability_callback.get_stats()
