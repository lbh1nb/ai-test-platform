"""LangGraph 多 Agent 编排业务服务层（v0.6.0）。

负责：
1. 创建编排任务 → 调用 graph.run_orchestration → 把结果写回 OrchestrationTaskDB
2. 失败时标记任务为 FAILED，并记录 error_message
3. 查询任务详情、历史列表
"""

import uuid
from datetime import datetime
from typing import Optional

from sqlmodel import desc, select

from app.core.graph import OrchState, run_orchestration
from app.db.database import SessionLocal
from app.models.schemas import (
    OrchestrationRequest,
    OrchestrationResponse,
    OrchestrationStage,
    OrchestrationTaskDB,
    TaskStatus,
)


# ---------- 任务管理 ----------

def create_task(
    base_url: str,
    execute: bool,
    title: str,
) -> str:
    """创建编排任务，返回 task_id。"""
    task_id = f"orch_{uuid.uuid4().hex[:12]}"
    with SessionLocal() as session:
        task = OrchestrationTaskDB(
            task_id=task_id,
            status=TaskStatus.RUNNING.value,
            current_stage=OrchestrationStage.GENERATE_CASES.value,
            base_url=base_url,
            execute=execute,
            title=title,
            created_at=datetime.now(),
        )
        session.add(task)
        session.commit()
    return task_id


def _update_task_from_state(
    task_id: str,
    status: TaskStatus,
    state: OrchState,
    error_message: str = "",
) -> None:
    """把 graph 返回的 OrchState 批量更新到 OrchestrationTaskDB。"""
    with SessionLocal() as session:
        stmt = select(OrchestrationTaskDB).where(OrchestrationTaskDB.task_id == task_id)
        task = session.exec(stmt).first()
        if not task:
            return

        task.status = status.value
        if status == TaskStatus.COMPLETED:
            task.current_stage = OrchestrationStage.COMPLETED.value
        task.case_task_id = state.get("case_task_id", "") or ""
        task.script_task_id = state.get("script_task_id", "") or ""
        task.execution_task_id = state.get("execution_task_id", "") or ""
        task.analysis_task_id = state.get("analysis_task_id", "") or ""
        task.report_task_id = state.get("report_task_id", "") or ""
        task.case_count = int(state.get("case_count", 0) or 0)
        task.script_count = int(state.get("script_count", 0) or 0)
        task.total_executed = int(state.get("total_executed", 0) or 0)
        task.pass_rate = float(
            (task.passed / task.total_executed * 100)
            if task.total_executed > 0
            else 0.0
        )
        # 重新从 state 取统计，避免上面用 total_executed 计算时覆盖
        task.total_executed = int(state.get("total_executed", 0) or 0)
        task.passed = int(state.get("passed", 0) or 0)
        task.failed = int(state.get("failed", 0) or 0)
        task.errors = int(state.get("errors", 0) or 0)
        task.skipped = int(state.get("skipped", 0) or 0)
        task.duration = float(state.get("execute_duration", 0.0) or 0.0)
        task.risk_level = state.get("risk_level", "") or ""
        if error_message:
            task.error_message = error_message
        if status in (TaskStatus.COMPLETED, TaskStatus.FAILED):
            task.finished_at = datetime.now()

        # 统计字段更新后重算 pass_rate
        if task.total_executed > 0:
            task.pass_rate = round(task.passed / task.total_executed * 100, 1)

        session.add(task)
        session.commit()


def get_task(task_id: str) -> Optional[OrchestrationTaskDB]:
    """查询编排任务。"""
    with SessionLocal() as session:
        stmt = select(OrchestrationTaskDB).where(OrchestrationTaskDB.task_id == task_id)
        return session.exec(stmt).first()


# ---------- 主编排 ----------

def run_end_to_end(req: OrchestrationRequest) -> OrchestrationResponse:
    """端到端一站式编排（同步）。

    返回最终 OrchestrationResponse，含各子任务ID、统计和最终HTML报告URL。
    任何节点出错都会标记任务为 FAILED，error_message 非空。
    """
    task_id = create_task(
        base_url=req.base_url,
        execute=req.execute,
        title=req.title,
    )

    state: OrchState = {}
    try:
        state = run_orchestration(
            requirement_text=req.requirement_text,
            swagger=req.swagger,
            base_url=req.base_url,
            execute=req.execute,
            extra_context=req.extra_context,
            title=req.title,
        )
    except Exception as e:
        _update_task_from_state(task_id, TaskStatus.FAILED, state, error_message=str(e))
        return _build_response(
            task_id=task_id,
            status=TaskStatus.FAILED,
            state=state,
            error_message=str(e),
            title=req.title,
        )

    _update_task_from_state(task_id, TaskStatus.COMPLETED, state)
    return _build_response(
        task_id=task_id,
        status=TaskStatus.COMPLETED,
        state=state,
        title=req.title,
    )


def _build_response(
    task_id: str,
    status: TaskStatus,
    state: OrchState,
    title: str,
    error_message: str = "",
) -> OrchestrationResponse:
    """从 OrchState + DB task 组装 OrchestrationResponse。"""

    # 从 state 取字段
    total = int(state.get("total_executed", 0) or 0)
    passed = int(state.get("passed", 0) or 0)
    failed = int(state.get("failed", 0) or 0)
    errors = int(state.get("errors", 0) or 0)
    skipped = int(state.get("skipped", 0) or 0)
    duration = float(state.get("execute_duration", 0.0) or 0.0)
    pass_rate = round(passed / total * 100, 1) if total > 0 else 0.0

    # 当前 stage：根据 report_task_id 是否存在判断
    if status == TaskStatus.FAILED:
        current = OrchestrationStage.GENERATE_CASES
        # 根据已有子任务推断失败发生的大致阶段
        if state.get("report_task_id"):
            current = OrchestrationStage.GENERATE_REPORT
        elif state.get("analysis_task_id"):
            current = OrchestrationStage.ANALYZE_FAILURES
        elif state.get("execution_task_id") is not None:
            current = OrchestrationStage.EXECUTE_TESTS
        elif state.get("script_task_id"):
            current = OrchestrationStage.GENERATE_SCRIPTS
    elif state.get("report_task_id"):
        current = OrchestrationStage.COMPLETED
    elif state.get("analysis_task_id"):
        current = OrchestrationStage.ANALYZE_FAILURES
    elif state.get("execution_task_id") is not None:
        current = OrchestrationStage.EXECUTE_TESTS
    elif state.get("script_task_id"):
        current = OrchestrationStage.GENERATE_SCRIPTS
    else:
        current = OrchestrationStage.GENERATE_CASES

    return OrchestrationResponse(
        task_id=task_id,
        status=status,
        current_stage=current,
        case_task_id=state.get("case_task_id", "") or "",
        script_task_id=state.get("script_task_id", "") or "",
        execution_task_id=state.get("execution_task_id", "") or "",
        analysis_task_id=state.get("analysis_task_id", "") or "",
        report_task_id=state.get("report_task_id", "") or "",
        case_count=int(state.get("case_count", 0) or 0),
        script_count=int(state.get("script_count", 0) or 0),
        total_executed=total,
        pass_rate=pass_rate,
        risk_level=state.get("risk_level", "") or "",
        html_url=state.get("html_url", "") or "",
        zip_download_url=state.get("script_zip_url", "") or "",
        excel_url=state.get("case_excel_url", "") or "",
        passed=passed,
        failed=failed,
        errors=errors,
        skipped=skipped,
        duration=duration,
        error_message=error_message,
    )


# ---------- 历史查询 ----------

def list_tasks(page: int = 1, page_size: int = 20) -> dict:
    """分页查询编排任务历史。"""
    with SessionLocal() as session:
        all_rows = session.exec(select(OrchestrationTaskDB).limit(1000)).all()
        offset = (page - 1) * page_size
        stmt = (
            select(OrchestrationTaskDB)
            .order_by(desc(OrchestrationTaskDB.created_at))
            .offset(offset)
            .limit(page_size)
        )
        items = session.exec(stmt).all()

    return {
        "total": len(all_rows),
        "page": page,
        "page_size": page_size,
        "items": [
            {
                "task_id": t.task_id,
                "status": t.status,
                "current_stage": t.current_stage,
                "case_count": t.case_count,
                "script_count": t.script_count,
                "total_executed": t.total_executed,
                "pass_rate": t.pass_rate,
                "risk_level": t.risk_level,
                "html_url": f"/files/{t.execution_task_id}" if False else "",  # 由详情返回
                "created_at": t.created_at,
                "finished_at": t.finished_at,
            }
            for t in items
        ],
    }


def get_detail(task_id: str) -> Optional[dict]:
    """查询编排任务详情（含所有子任务ID、统计、html_url等）。"""
    t = get_task(task_id)
    if not t:
        return None

    # html_url 需要 report_task 查出来，但我们把 html_path 存到 report_task
    # 和 orchestration 表不直接关联，用 report_task_id 查详情来取 html_url
    html_url = ""
    try:
        from app.services.report_service import get_report_detail
        if t.report_task_id:
            rd = get_report_detail(t.report_task_id)
            if rd:
                html_url = rd.get("html_url", "")
    except Exception:
        pass

    return {
        "task_id": t.task_id,
        "status": t.status,
        "current_stage": t.current_stage,
        "case_task_id": t.case_task_id,
        "script_task_id": t.script_task_id,
        "execution_task_id": t.execution_task_id,
        "analysis_task_id": t.analysis_task_id,
        "report_task_id": t.report_task_id,
        "case_count": t.case_count,
        "script_count": t.script_count,
        "total_executed": t.total_executed,
        "pass_rate": t.pass_rate,
        "risk_level": t.risk_level,
        "passed": t.passed,
        "failed": t.failed,
        "errors": t.errors,
        "skipped": t.skipped,
        "duration": t.duration,
        "base_url": t.base_url,
        "execute": t.execute,
        "title": t.title,
        "html_url": html_url,
        "error_message": t.error_message,
        "created_at": t.created_at,
        "finished_at": t.finished_at,
    }
