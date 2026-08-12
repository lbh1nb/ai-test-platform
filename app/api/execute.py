"""测试执行 API（v0.3.0）。

提供：
- POST /api/execute/pytest    执行 pytest 脚本，返回执行结果
- GET  /api/execute/{task_id} 查询执行结果详情
- GET  /api/execute           分页查询执行历史
"""

from fastapi import APIRouter, HTTPException, Query

from app.models.schemas import ExecutionRequest, ExecutionResponse
from app.services import execute_service

router = APIRouter()


@router.post("/pytest", response_model=ExecutionResponse)
async def execute_pytest(req: ExecutionRequest):
    """执行 pytest 接口测试脚本。

    接收脚本路径和配置，调用 pytest 执行器运行脚本，
    返回通过/失败/错误/跳过统计 + 失败用例详情。
    """
    return execute_service.execute_script(
        script_path=req.script_path,
        base_url=req.base_url,
        timeout=req.timeout,
        extra_args=req.extra_args,
    )


@router.get("/{task_id}")
async def get_execution(task_id: str):
    """查询执行任务详情，含统计、通过率、stdout 预览。"""
    detail = execute_service.get_execution_detail(task_id)
    if not detail:
        raise HTTPException(status_code=404, detail="执行任务不存在")
    return detail


@router.get("")
async def list_executions(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
):
    """分页查询执行任务历史。"""
    return execute_service.list_execution_tasks(page, page_size)
