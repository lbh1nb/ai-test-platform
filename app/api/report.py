"""测试报告生成 API（v0.5.0）。

提供：
- POST /api/reports/execution   按 v0.3.0 执行任务 ID 生成 HTML 报告
- POST /api/reports/text        按原始结果文本生成 HTML 报告（双入口）
- GET  /api/reports/{task_id}   查询报告任务详情
- GET  /api/reports             分页查询报告历史
"""

from fastapi import APIRouter, HTTPException, Query

from app.models.schemas import (
    ReportRequest,
    ReportResponse,
    ReportTextRequest,
)
from app.services import report_service

router = APIRouter()


@router.post("/execution", response_model=ReportResponse)
async def generate_by_execution(req: ReportRequest):
    """按 v0.3.0 执行任务 ID 生成测试报告。

    自动汇总执行统计 + 调用失败分析 + 生成风险评估和改进建议，
    输出可在浏览器打开的 HTML 报告。
    """
    if not req.execution_task_id:
        raise HTTPException(status_code=422, detail="execution_task_id 不能为空")
    return report_service.generate_report_from_execution(req.execution_task_id)


@router.post("/text", response_model=ReportResponse)
async def generate_by_text(req: ReportTextRequest):
    """按原始结果文本生成测试报告（独立入口）。

    可粘贴 pytest 输出/统计行/失败日志，自动解析统计并生成报告。
    若提供 total/passed/failed 等字段则直接使用，否则从文本推断。
    """
    if not req.result_text or not req.result_text.strip():
        raise HTTPException(status_code=422, detail="result_text 不能为空")
    return report_service.generate_report_from_text(
        result_text=req.result_text,
        total=req.total,
        passed=req.passed,
        failed=req.failed,
        errors=req.errors,
        skipped=req.skipped,
        title=req.title,
    )


@router.get("/{task_id}")
async def get_report(task_id: str):
    """查询报告任务详情，含统计、风险评估、失败分析、HTML 下载地址。"""
    detail = report_service.get_report_detail(task_id)
    if not detail:
        raise HTTPException(status_code=404, detail="报告任务不存在")
    return detail


@router.get("")
async def list_reports(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
):
    """分页查询报告历史。"""
    return report_service.list_report_tasks(page, page_size)
