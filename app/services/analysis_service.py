"""失败分析业务服务层。

负责：
1. 按 execution_task_id 查询执行任务 → 提取失败用例 → 调用 AnalysisAgent
2. 按原始失败文本调用 AnalysisAgent
3. 存储分析结果 → 返回 AnalysisResponse
4. 查询历史、详情
"""

import json
import uuid
from datetime import datetime
from typing import Optional

from sqlmodel import desc, select

from app.agents.analysis_agent import analysis_agent
from app.db.database import SessionLocal
from app.models.schemas import (
    AnalysisMode,
    AnalysisResponse,
    AnalysisResultItem,
    AnalysisTaskDB,
    ExecutionTaskDB,
    TaskStatus,
    TestCaseResult,
)


# ---------- 工具 ----------

def _serialize_results(results: list[AnalysisResultItem]) -> str:
    """分析结果序列化为 JSON 存 DB。"""
    return json.dumps(
        [r.model_dump(mode="json") for r in results],
        ensure_ascii=False,
    )


def _deserialize_results(raw: str) -> list[AnalysisResultItem]:
    """从 DB JSON 反序列化分析结果。"""
    if not raw:
        return []
    try:
        arr = json.loads(raw)
        return [AnalysisResultItem(**r) for r in arr]
    except Exception:
        return []


# ---------- 任务管理 ----------

def create_task(mode: AnalysisMode, reference_id: str = "") -> str:
    """创建分析任务，返回 task_id。"""
    task_id = f"ana_{uuid.uuid4().hex[:12]}"
    with SessionLocal() as session:
        task = AnalysisTaskDB(
            task_id=task_id,
            status=TaskStatus.RUNNING.value,
            mode=mode.value,
            reference_id=reference_id,
            created_at=datetime.now(),
        )
        session.add(task)
        session.commit()
    return task_id


def update_task_result(
    task_id: str,
    status: TaskStatus,
    total_failures: int = 0,
    results: list[AnalysisResultItem] = None,
    summary: str = "",
    error_message: str = "",
) -> None:
    """更新分析任务结果。"""
    with SessionLocal() as session:
        stmt = select(AnalysisTaskDB).where(AnalysisTaskDB.task_id == task_id)
        task = session.exec(stmt).first()
        if task:
            task.status = status.value
            task.total_failures = total_failures
            if results:
                task.results_json = _serialize_results(results)
            task.summary = summary
            if error_message:
                task.error_message = error_message
            if status in (TaskStatus.COMPLETED, TaskStatus.FAILED):
                task.finished_at = datetime.now()
            session.add(task)
            session.commit()


def get_task(task_id: str) -> Optional[AnalysisTaskDB]:
    """查询分析任务。"""
    with SessionLocal() as session:
        stmt = select(AnalysisTaskDB).where(AnalysisTaskDB.task_id == task_id)
        return session.exec(stmt).first()


def _get_execution_failures(
    execution_task_id: str,
) -> tuple[list[TestCaseResult], str, str]:
    """查询执行任务，把失败用例信息拼出来返回。
    返回 (失败用例列表, stdout_log, base_url)
    """
    with SessionLocal() as session:
        stmt = select(ExecutionTaskDB).where(
            ExecutionTaskDB.task_id == execution_task_id
        )
        et = session.exec(stmt).first()
        if not et:
            raise ValueError(f"执行任务不存在: {execution_task_id}")

    failures: list[TestCaseResult] = []
    # v0.3.0 当前没有把每个用例的详情存 DB（只存总数）
    # 所以失败用例的详细信息需要从 execution_task 表的数据反推，或依赖 stdout_log 去解析
    # 这里我们使用简化策略：从 stdout_log 中提取 FAILED 的行作为失败用例
    stdout = et.stdout_log or ""

    # 解析 pytest stdout：形如 "FAILED test_xxx.py::TestClass::test_name - AssertionError: ..."
    failed_pattern = r"FAILED\s+[^\n]*::(?P<name>[^\s]+)\s+-\s+(?P<tail>[^\n]+)"
    for m in __import__("re").finditer(failed_pattern, stdout):
        name = m.group("name").strip()
        tail = m.group("tail").strip()
        failures.append(TestCaseResult(
            name=name,
            classname="",
            status="failed",
            duration=0,
            failure_message=tail,
            failure_type="",
        ))

    # 如果 stdout 解析不到（可能是报告路径方式），则根据 failed + errors 计数生成占位
    if not failures and (et.failed or et.errors):
        count = et.failed + et.errors
        # 兜底：结合 error_message 或 stdout 的摘要信息生成 1 条伪记录
        sample_msg = et.error_message or (stdout[:500] if stdout else "失败信息见执行报告")
        for i in range(min(count, 20)):
            failures.append(TestCaseResult(
                name=f"失败用例_{i+1}",
                status="failed",
                failure_message=sample_msg,
                failure_type="",
            ))

    return failures, stdout, et.base_url or ""


# ---------- 主编排 ----------

def analyze_execution_task(execution_task_id: str) -> AnalysisResponse:
    """入口1：按执行任务 ID 分析。"""
    task_id = create_task(AnalysisMode.EXECUTION, reference_id=execution_task_id)

    try:
        failures, stdout, _ = _get_execution_failures(execution_task_id)
        if not failures:
            results = []
            summary = "该执行任务没有失败或错误的用例，无需分析。"
            resp = AnalysisResponse(
                task_id=task_id,
                status=TaskStatus.COMPLETED,
                mode=AnalysisMode.EXECUTION,
                reference_id=execution_task_id,
                total_failures=0,
                results=[],
                summary=summary,
            )
            update_task_result(task_id, TaskStatus.COMPLETED, 0, [], summary)
            return resp

        results, summary = analysis_agent.analyze_failures(failures, stdout)

        update_task_result(
            task_id,
            TaskStatus.COMPLETED,
            total_failures=len(failures),
            results=results,
            summary=summary,
        )
        return AnalysisResponse(
            task_id=task_id,
            status=TaskStatus.COMPLETED,
            mode=AnalysisMode.EXECUTION,
            reference_id=execution_task_id,
            total_failures=len(failures),
            results=results,
            summary=summary,
        )

    except ValueError as e:
        update_task_result(task_id, TaskStatus.FAILED, error_message=str(e))
        return AnalysisResponse(
            task_id=task_id,
            status=TaskStatus.FAILED,
            mode=AnalysisMode.EXECUTION,
            reference_id=execution_task_id,
            error_message=str(e),
        )
    except Exception as e:
        update_task_result(task_id, TaskStatus.FAILED, error_message=str(e))
        return AnalysisResponse(
            task_id=task_id,
            status=TaskStatus.FAILED,
            mode=AnalysisMode.EXECUTION,
            reference_id=execution_task_id,
            error_message=str(e),
        )


def analyze_failure_text(failure_text: str, case_name: str = "自定义分析") -> AnalysisResponse:
    """入口2：按原始失败文本分析。"""
    task_id = create_task(AnalysisMode.TEXT)

    try:
        if not failure_text or not failure_text.strip():
            msg = "failure_text 不能为空"
            update_task_result(task_id, TaskStatus.FAILED, error_message=msg)
            return AnalysisResponse(
                task_id=task_id,
                status=TaskStatus.FAILED,
                mode=AnalysisMode.TEXT,
                error_message=msg,
            )

        results, summary = analysis_agent.analyze_text(failure_text, case_name)
        total = len(results)

        update_task_result(
            task_id,
            TaskStatus.COMPLETED,
            total_failures=total,
            results=results,
            summary=summary,
        )
        return AnalysisResponse(
            task_id=task_id,
            status=TaskStatus.COMPLETED,
            mode=AnalysisMode.TEXT,
            total_failures=total,
            results=results,
            summary=summary,
        )

    except Exception as e:
        update_task_result(task_id, TaskStatus.FAILED, error_message=str(e))
        return AnalysisResponse(
            task_id=task_id,
            status=TaskStatus.FAILED,
            mode=AnalysisMode.TEXT,
            error_message=str(e),
        )


# ---------- 历史查询 ----------

def list_analysis_tasks(page: int = 1, page_size: int = 20) -> dict:
    """分页查询分析任务历史。"""
    with SessionLocal() as session:
        all_tasks = session.exec(select(AnalysisTaskDB).limit(1000)).all()
        offset = (page - 1) * page_size
        stmt = (
            select(AnalysisTaskDB)
            .order_by(desc(AnalysisTaskDB.created_at))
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
                "mode": t.mode,
                "reference_id": t.reference_id,
                "total_failures": t.total_failures,
                "summary": t.summary[:200] + ("..." if len(t.summary) > 200 else ""),
                "created_at": t.created_at,
                "finished_at": t.finished_at,
            }
            for t in items
        ],
    }


def get_analysis_detail(task_id: str) -> Optional[dict]:
    """查询分析任务详情。"""
    t = get_task(task_id)
    if not t:
        return None

    return {
        "task_id": t.task_id,
        "status": t.status,
        "mode": t.mode,
        "reference_id": t.reference_id,
        "total_failures": t.total_failures,
        "results": [r.model_dump(mode="json") for r in _deserialize_results(t.results_json)],
        "summary": t.summary,
        "error_message": t.error_message,
        "created_at": t.created_at,
        "finished_at": t.finished_at,
    }
