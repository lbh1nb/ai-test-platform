"""LLM 可观测性 API（v0.7.0）。

提供：
- GET  /api/observability/stats     总览统计 + 多维统计 + 告警
- GET  /api/observability/records   调用记录查询（支持 agent/success 过滤）
- GET  /api/observability/memory    内存版快速统计
- POST /api/observability/clear     清空内存记录
"""

from fastapi import APIRouter, Query
from typing import Optional

from app.models.schemas import (
    ObservabilityRecordsResponse,
    ObservabilityStatsResponse,
)
from app.services import observability_service

router = APIRouter()


@router.get("/stats", response_model=ObservabilityStatsResponse)
async def get_stats(
    threshold: int = Query(default=10, ge=0, le=100, description="失败率告警阈值百分比"),
):
    """获取 LLM 调用统计（总览 + 多维统计 + 告警判定）。

    返回总调用数、成功率、token 总量、总成本、平均耗时，
    以及按 Agent/Provider/Model 三个维度的细分统计。
    失败率超过阈值时 alert=true 并附带告警信息。
    """
    return observability_service.get_stats(threshold_percent=threshold)


@router.get("/records", response_model=ObservabilityRecordsResponse)
async def get_records(
    limit: int = Query(default=50, ge=1, le=500, description="最多返回条数"),
    agent: Optional[str] = Query(default=None, description="按来源Agent过滤：case_agent/script_agent等"),
    success: Optional[bool] = Query(default=None, description="true=仅成功，false=仅失败，不传=全部"),
):
    """查询 LLM 调用记录（按时间倒序）。

    支持按 Agent 和成功/失败状态过滤。
    """
    return observability_service.get_records(
        limit=limit,
        agent=agent,
        success_only=success,
    )


@router.get("/memory")
async def get_memory_stats():
    """获取内存版快速统计（不查 DB，适用于高频场景的即时概览）。"""
    return observability_service.get_memory_stats()


@router.post("/clear")
async def clear_memory():
    """清空内存中的调用记录（不影响 DB 持久化数据）。"""
    return observability_service.clear_memory_records()
