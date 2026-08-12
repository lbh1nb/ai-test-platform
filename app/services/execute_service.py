"""测试执行业务服务层。

负责：
1. 创建执行任务（落库）
2. 调用 PytestRunner 执行脚本
3. 收集执行结果并存储
4. 查询执行历史
"""

import uuid
from datetime import datetime
from typing import Optional

from sqlmodel import desc, select

from app.db.database import SessionLocal
from app.executors.pytest_runner import ExecutionResult, pytest_runner
from app.models.schemas import (
    ExecutionResponse,
    ExecutionTaskDB,
    TaskStatus,
)


# ---------- 任务管理 ----------

def create_task(script_path: str, base_url: str) -> str:
    """创建执行任务，返回 task_id。"""
    task_id = f"exec_{uuid.uuid4().hex[:12]}"
    with SessionLocal() as session:
        task = ExecutionTaskDB(
            task_id=task_id,
            status=TaskStatus.RUNNING.value,
            script_path=script_path,
            base_url=base_url,
            created_at=datetime.now(),
        )
        session.add(task)
        session.commit()
    return task_id


def update_task_result(
    task_id: str,
    status: TaskStatus,
    result: ExecutionResult = None,
    error_message: str = "",
) -> None:
    """更新任务执行结果。"""
    with SessionLocal() as session:
        stmt = select(ExecutionTaskDB).where(ExecutionTaskDB.task_id == task_id)
        task = session.exec(stmt).first()
        if task:
            task.status = status.value
            if result:
                task.total = result.total
                task.passed = result.passed
                task.failed = result.failed
                task.errors = result.errors
                task.skipped = result.skipped
                task.duration = result.duration
                task.report_path = result.report_path
                # stdout 截断存储，避免超大日志撑爆数据库
                task.stdout_log = (result.stdout or "")[:10000]
                if result.error_message:
                    task.error_message = result.error_message
            if error_message:
                task.error_message = error_message
            if status in (TaskStatus.COMPLETED, TaskStatus.FAILED):
                task.finished_at = datetime.now()
            session.add(task)
            session.commit()


def get_task(task_id: str) -> Optional[ExecutionTaskDB]:
    """查询执行任务。"""
    with SessionLocal() as session:
        stmt = select(ExecutionTaskDB).where(ExecutionTaskDB.task_id == task_id)
        return session.exec(stmt).first()


# ---------- 主编排：执行脚本 ----------

def execute_script(
    script_path: str,
    base_url: str = "http://localhost:8000",
    timeout: int = 300,
    extra_args: Optional[list[str]] = None,
) -> ExecutionResponse:
    """完整流程：创建任务 → 执行 pytest → 存储结果 → 返回响应。"""
    task_id = create_task(script_path, base_url)

    try:
        # 调用执行器
        result = pytest_runner.run(
            script_path=script_path,
            base_url=base_url,
            timeout=timeout,
            extra_args=extra_args,
        )

        # 判断任务状态
        # exit_code == -1 且有 error_message：执行失败（文件不存在/超时等）
        # exit_code >= 0：执行完成（可能有失败用例，但任务本身完成了）
        if result.exit_code == -1 and result.error_message:
            update_task_result(task_id, TaskStatus.FAILED, result=result)
            return _build_response(task_id, TaskStatus.FAILED, result)

        # 执行完成
        status = TaskStatus.COMPLETED
        update_task_result(task_id, status, result=result)
        return _build_response(task_id, status, result)

    except Exception as e:
        update_task_result(task_id, TaskStatus.FAILED, error_message=str(e))
        return ExecutionResponse(
            task_id=task_id,
            status=TaskStatus.FAILED,
            error_message=str(e),
        )


def _build_response(
    task_id: str, status: TaskStatus, result: ExecutionResult
) -> ExecutionResponse:
    """把执行器结果转为 API 响应。"""
    total = result.total
    pass_rate = (result.passed / total * 100) if total > 0 else 0.0

    # stdout 预览：前 2000 字符
    stdout_preview = ""
    if result.stdout:
        stdout_preview = result.stdout[:2000]
        if len(result.stdout) > 2000:
            stdout_preview += "\n... (完整输出见数据库日志)"

    return ExecutionResponse(
        task_id=task_id,
        status=status,
        total=total,
        passed=result.passed,
        failed=result.failed,
        errors=result.errors,
        skipped=result.skipped,
        pass_rate=round(pass_rate, 1),
        duration=result.duration,
        failed_cases=result.failed_cases,
        report_url=f"/files/{result.report_path}" if result.report_path else "",
        stdout_preview=stdout_preview,
        error_message=result.error_message,
    )


# ---------- 历史查询 ----------

def list_execution_tasks(page: int = 1, page_size: int = 20) -> dict:
    """分页查询执行任务列表。"""
    with SessionLocal() as session:
        all_tasks = session.exec(select(ExecutionTaskDB).limit(1000)).all()
        offset = (page - 1) * page_size
        stmt = (
            select(ExecutionTaskDB)
            .order_by(desc(ExecutionTaskDB.created_at))
            .offset(offset)
            .limit(page_size)
        )
        items = session.exec(stmt).all()

    return {
        "total": len(all_tasks),
        "page": page,
        "page_size": page_size,
        "items": [
            {
                "task_id": t.task_id,
                "status": t.status,
                "script_path": t.script_path,
                "base_url": t.base_url,
                "total": t.total,
                "passed": t.passed,
                "failed": t.failed,
                "errors": t.errors,
                "skipped": t.skipped,
                "duration": t.duration,
                "created_at": t.created_at,
                "finished_at": t.finished_at,
            }
            for t in items
        ],
    }


def get_execution_detail(task_id: str) -> Optional[dict]:
    """查询执行任务详情，含 stdout 预览。"""
    task = get_task(task_id)
    if not task:
        return None

    pass_rate = (task.passed / task.total * 100) if task.total > 0 else 0.0

    return {
        "task_id": task.task_id,
        "status": task.status,
        "script_path": task.script_path,
        "base_url": task.base_url,
        "total": task.total,
        "passed": task.passed,
        "failed": task.failed,
        "errors": task.errors,
        "skipped": task.skipped,
        "duration": task.duration,
        "pass_rate": round(pass_rate, 1),
        "report_url": f"/files/{task.report_path}" if task.report_path else "",
        "stdout_preview": (task.stdout_log or "")[:3000],
        "error_message": task.error_message,
        "created_at": task.created_at,
        "finished_at": task.finished_at,
    }
