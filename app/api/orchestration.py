"""LangGraph 多 Agent 编排 API（v0.6.0）。

提供：
- POST /api/orchestration/run    端到端一站式编排（同步）
- GET  /api/orchestration/{task_id}  查询编排任务详情
- GET  /api/orchestration            分页查询编排历史
"""

from fastapi import APIRouter, HTTPException, Query

from app.models.schemas import OrchestrationRequest, OrchestrationResponse
from app.services import orchestration_service

router = APIRouter()


@router.post("/run", response_model=OrchestrationResponse)
async def run_orchestration(req: OrchestrationRequest):
    """端到端一站式编排（v0.6.0）。

    一次性传入需求文本 + Swagger JSON，LangGraph 状态机自动依次执行：
    1. 生成测试用例（v0.1.0）
    2. 生成 pytest 接口脚本（v0.2.0）
    3. [可选] 执行脚本并收集统计（v0.3.0）
    4. [可选] 若存在失败，自动失败分析（v0.4.0）
    5. 生成最终 HTML 测试报告（v0.5.0）

    返回所有子任务ID、统计数据、以及最终 HTML 报告下载地址。
    """
    if not req.requirement_text or not req.requirement_text.strip():
        raise HTTPException(status_code=422, detail="requirement_text 不能为空")
    if not req.swagger:
        raise HTTPException(status_code=422, detail="swagger 不能为空")
    return orchestration_service.run_end_to_end(req)


@router.get("/{task_id}")
async def get_orchestration(task_id: str):
    """查询编排任务详情，含各子任务ID、统计、HTML报告下载地址。"""
    detail = orchestration_service.get_detail(task_id)
    if not detail:
        raise HTTPException(status_code=404, detail="编排任务不存在")
    return detail


@router.get("")
async def list_orchestrations(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
):
    """分页查询端到端编排任务历史。"""
    return orchestration_service.list_tasks(page, page_size)
