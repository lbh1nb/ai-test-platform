"""失败分析 API（v0.4.0）。

提供：
- POST /api/analysis/execution   按 v0.3.0 的执行任务 ID 做失败分析
- POST /api/analysis/text        按原始失败文本做分析（双入口）
- GET  /api/analysis/{task_id}   查询分析结果详情
- GET  /api/analysis             分页查询分析历史
"""

from fastapi import APIRouter, HTTPException, Query

from app.models.schemas import (
    AnalyzeExecutionRequest,
    AnalyzeTextRequest,
    AnalysisResponse,
)
from app.services import analysis_service

router = APIRouter()


@router.post("/execution", response_model=AnalysisResponse)
async def analyze_by_execution(req: AnalyzeExecutionRequest):
    """按 v0.3.0 执行任务 ID 做失败分析。

    自动从执行任务结果中提取失败用例，返回每条失败的根因分析和修复建议。
    """
    if not req.execution_task_id:
        raise HTTPException(status_code=422, detail="execution_task_id 不能为空")
    return analysis_service.analyze_execution_task(req.execution_task_id)


@router.post("/text", response_model=AnalysisResponse)
async def analyze_by_text(req: AnalyzeTextRequest):
    """按原始失败文本做分析（独立入口）。

    可以粘贴任意 pytest 失败日志、堆栈、断言信息来获得分析结果，
    不需要关联执行任务。
    """
    if not req.failure_text or not req.failure_text.strip():
        raise HTTPException(status_code=422, detail="failure_text 不能为空")
    return analysis_service.analyze_failure_text(req.failure_text, req.case_name)


@router.get("/{task_id}")
async def get_analysis(task_id: str):
    """查询失败分析任务详情，含逐条分析结果和总体摘要。"""
    detail = analysis_service.get_analysis_detail(task_id)
    if not detail:
        raise HTTPException(status_code=404, detail="分析任务不存在")
    return detail


@router.get("")
async def list_analyses(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
):
    """分页查询失败分析历史。"""
    return analysis_service.list_analysis_tasks(page, page_size)
