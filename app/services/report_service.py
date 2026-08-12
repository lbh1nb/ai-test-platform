"""测试报告生成业务服务层。

负责：
1. 按 execution_task_id 查询执行任务 → 提取统计和失败用例
2. 自动调用 analysis_agent 做失败分析（整合 v0.4.0）
3. 调用 report_agent 生成报告内容（风险评估+改进建议）
4. 组装 HTML 报告并落盘
5. 存储报告任务 → 返回 ReportResponse
6. 查询历史、详情、下载 HTML
"""

import json
import re
import uuid
from datetime import datetime
from pathlib import Path
from typing import Optional

from sqlmodel import desc, select

from config import settings
from app.agents.analysis_agent import analysis_agent
from app.agents.report_agent import report_agent
from app.db.database import SessionLocal
from app.models.schemas import (
    AnalysisResultItem,
    ExecutionTaskDB,
    ReportMode,
    ReportResponse,
    ReportResultItem,
    ReportTaskDB,
    Severity,
    TaskStatus,
    TestCaseResult,
)


# ---------- 工具函数 ----------

def _serialize_failure_analysis(items: list[ReportResultItem]) -> str:
    """失败分析结果序列化为 JSON 存 DB。"""
    return json.dumps(
        [r.model_dump(mode="json") for r in items],
        ensure_ascii=False,
    )


def _deserialize_failure_analysis(raw: str) -> list[ReportResultItem]:
    """从 DB JSON 反序列化失败分析结果。"""
    if not raw:
        return []
    try:
        arr = json.loads(raw)
        return [ReportResultItem(**r) for r in arr]
    except Exception:
        return []


def _save_html_file(task_id: str, html_content: str) -> str:
    """把 HTML 报告写入文件，返回相对路径。"""
    reports_dir = settings.project_root / settings.data_dir / "reports"
    reports_dir.mkdir(parents=True, exist_ok=True)

    filename = f"{task_id}_report.html"
    file_path = reports_dir / filename
    file_path.write_text(html_content, encoding="utf-8")
    return f"data/reports/{filename}"


def _parse_stats_from_text(
    result_text: str,
    total: int = 0,
    passed: int = 0,
    failed: int = 0,
    errors: int = 0,
    skipped: int = 0,
) -> tuple[int, int, int, int, int]:
    """从原始结果文本中解析统计信息。

    如果用户传了非零统计，直接用；否则尝试从文本中解析 pytest 风格的统计行。
    返回 (total, passed, failed, errors, skipped)
    """
    # 用户已提供完整统计
    if total > 0:
        return total, passed, failed, errors, skipped

    # 尝试解析 pytest 摘要行，如：
    # "12 passed, 2 failed, 1 error, 0 skipped in 5.23s"
    # "=== 10 passed, 2 failed in 5.23s ==="
    if not result_text:
        return 0, 0, 0, 0, 0

    passed_match = re.search(r"(\d+)\s+passed", result_text, re.IGNORECASE)
    failed_match = re.search(r"(\d+)\s+failed", result_text, re.IGNORECASE)
    error_match = re.search(r"(\d+)\s+error", result_text, re.IGNORECASE)
    skipped_match = re.search(r"(\d+)\s+skipped", result_text, re.IGNORECASE)

    p = int(passed_match.group(1)) if passed_match else 0
    f = int(failed_match.group(1)) if failed_match else 0
    e = int(error_match.group(1)) if error_match else 0
    s = int(skipped_match.group(1)) if skipped_match else 0
    t = p + f + e + s

    return t, p, f, e, s


def _extract_failures_from_text(result_text: str) -> list[TestCaseResult]:
    """从原始结果文本中提取失败用例（用于触发失败分析）。"""
    if not result_text:
        return []

    failures: list[TestCaseResult] = []
    # pytest stdout: "FAILED test_xxx.py::TestClass::test_name - AssertionError: ..."
    failed_pattern = r"FAILED\s+[^\n]*::(?P<name>[^\s]+)\s+-\s+(?P<tail>[^\n]+)"
    for m in re.finditer(failed_pattern, result_text):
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

    # 如果没解析到 FAILED 行，但文本中包含 assert/Exception 等关键字，
    # 把整段文本作为一条失败信息
    if not failures:
        lower_text = result_text.lower()
        if any(kw in lower_text for kw in ["assert", "error", "exception", "failed", "失败"]):
            failures.append(TestCaseResult(
                name="文本分析",
                classname="",
                status="failed",
                duration=0,
                failure_message=result_text[:2000],
                failure_type="",
            ))

    return failures


def _convert_analysis_to_report(
    analysis_items: list[AnalysisResultItem],
) -> list[ReportResultItem]:
    """把 v0.4.0 的 AnalysisResultItem 转为 ReportResultItem。"""
    return [
        ReportResultItem(
            case_name=item.case_name,
            failure_type=item.failure_type,
            root_cause=item.root_cause,
            fix_suggestion=item.fix_suggestion,
            severity=item.severity,
        )
        for item in analysis_items
    ]


# ---------- 任务管理 ----------

def create_task(mode: ReportMode, reference_id: str = "") -> str:
    """创建报告任务，返回 task_id。"""
    task_id = f"rpt_{uuid.uuid4().hex[:12]}"
    with SessionLocal() as session:
        task = ReportTaskDB(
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
    title: str = "",
    total: int = 0,
    passed: int = 0,
    failed: int = 0,
    errors: int = 0,
    skipped: int = 0,
    duration: float = 0.0,
    risk_level: str = "低",
    html_path: str = "",
    failure_analysis: list[ReportResultItem] = None,
    risk_assessment: str = "",
    improvement_suggestions: str = "",
    error_message: str = "",
) -> None:
    """更新报告任务结果。"""
    with SessionLocal() as session:
        stmt = select(ReportTaskDB).where(ReportTaskDB.task_id == task_id)
        task = session.exec(stmt).first()
        if task:
            task.status = status.value
            if title:
                task.title = title
            task.total = total
            task.passed = passed
            task.failed = failed
            task.errors = errors
            task.skipped = skipped
            task.duration = duration
            task.risk_level = risk_level
            if html_path:
                task.html_path = html_path
            if failure_analysis is not None:
                task.failure_analysis_json = _serialize_failure_analysis(failure_analysis)
            task.risk_assessment = risk_assessment
            task.improvement_suggestions = improvement_suggestions
            if error_message:
                task.error_message = error_message
            if status in (TaskStatus.COMPLETED, TaskStatus.FAILED):
                task.finished_at = datetime.now()
            session.add(task)
            session.commit()


def get_task(task_id: str) -> Optional[ReportTaskDB]:
    """查询报告任务。"""
    with SessionLocal() as session:
        stmt = select(ReportTaskDB).where(ReportTaskDB.task_id == task_id)
        return session.exec(stmt).first()


# ---------- 主编排 ----------

def generate_report_from_execution(execution_task_id: str) -> ReportResponse:
    """入口1：按执行任务 ID 生成报告。

    流程：查询执行任务 → 提取统计和失败用例 → 调用 analysis_agent →
         调用 report_agent → 组装 HTML → 落盘 → 返回
    """
    task_id = create_task(ReportMode.EXECUTION, reference_id=execution_task_id)

    try:
        # 1. 查询执行任务
        with SessionLocal() as session:
            stmt = select(ExecutionTaskDB).where(
                ExecutionTaskDB.task_id == execution_task_id
            )
            et = session.exec(stmt).first()
            if not et:
                raise ValueError(f"执行任务不存在: {execution_task_id}")

        total = et.total
        passed = et.passed
        failed = et.failed
        errors = et.errors
        skipped = et.skipped
        duration = et.duration
        stdout = et.stdout_log or ""

        # 2. 从 stdout 提取失败用例
        failures = _extract_failures_from_text(stdout)

        # 3. 调用 v0.4.0 analysis_agent 自动做失败分析
        if failures:
            analysis_results, _ = analysis_agent.analyze_failures(failures, stdout)
            report_analysis = _convert_analysis_to_report(analysis_results)
        else:
            report_analysis = []

        # 4. 调用 report_agent 生成报告内容
        content = report_agent.generate(
            total=total,
            passed=passed,
            failed=failed,
            errors=errors,
            skipped=skipped,
            failure_analysis=report_analysis,
        )

        # 5. 组装 HTML
        title = f"测试报告 - 执行任务 {execution_task_id}"
        html = report_agent.build_html(
            title=title,
            total=total,
            passed=passed,
            failed=failed,
            errors=errors,
            skipped=skipped,
            duration=duration,
            content=content,
            failure_analysis=report_analysis,
        )

        # 6. HTML 落盘
        html_rel = _save_html_file(task_id, html)

        # 7. 更新任务
        update_task_result(
            task_id,
            TaskStatus.COMPLETED,
            title=title,
            total=total,
            passed=passed,
            failed=failed,
            errors=errors,
            skipped=skipped,
            duration=duration,
            risk_level=content.risk_level,
            html_path=html_rel,
            failure_analysis=report_analysis,
            risk_assessment=content.risk_assessment,
            improvement_suggestions=content.improvement_suggestions,
        )

        # 8. 返回响应
        pass_rate = (passed / total * 100) if total > 0 else 0.0
        return ReportResponse(
            task_id=task_id,
            status=TaskStatus.COMPLETED,
            mode=ReportMode.EXECUTION,
            reference_id=execution_task_id,
            title=title,
            total=total,
            passed=passed,
            failed=failed,
            errors=errors,
            skipped=skipped,
            pass_rate=round(pass_rate, 1),
            duration=duration,
            risk_level=content.risk_level,
            risk_assessment=content.risk_assessment,
            improvement_suggestions=content.improvement_suggestions,
            failure_analysis=report_analysis,
            html_url=f"/files/{html_rel}",
        )

    except ValueError as e:
        update_task_result(task_id, TaskStatus.FAILED, error_message=str(e))
        return ReportResponse(
            task_id=task_id,
            status=TaskStatus.FAILED,
            mode=ReportMode.EXECUTION,
            reference_id=execution_task_id,
            error_message=str(e),
        )
    except Exception as e:
        update_task_result(task_id, TaskStatus.FAILED, error_message=str(e))
        return ReportResponse(
            task_id=task_id,
            status=TaskStatus.FAILED,
            mode=ReportMode.EXECUTION,
            reference_id=execution_task_id,
            error_message=str(e),
        )


def generate_report_from_text(
    result_text: str,
    total: int = 0,
    passed: int = 0,
    failed: int = 0,
    errors: int = 0,
    skipped: int = 0,
    title: str = "测试报告",
) -> ReportResponse:
    """入口2：按原始结果文本生成报告。

    流程：解析统计 → 提取失败用例 → 调用 analysis_agent →
         调用 report_agent → 组装 HTML → 落盘 → 返回
    """
    task_id = create_task(ReportMode.TEXT)

    try:
        if not result_text or not result_text.strip():
            msg = "result_text 不能为空"
            update_task_result(task_id, TaskStatus.FAILED, error_message=msg)
            return ReportResponse(
                task_id=task_id,
                status=TaskStatus.FAILED,
                mode=ReportMode.TEXT,
                error_message=msg,
            )

        # 1. 解析统计信息
        t, p, f, e, s = _parse_stats_from_text(
            result_text, total, passed, failed, errors, skipped
        )

        # 2. 提取失败用例
        failures = _extract_failures_from_text(result_text)

        # 3. 调用 v0.4.0 analysis_agent 自动做失败分析
        if failures:
            analysis_results, _ = analysis_agent.analyze_text(
                result_text, case_name="文本分析"
            )
            report_analysis = _convert_analysis_to_report(analysis_results)
        else:
            report_analysis = []

        # 4. 调用 report_agent 生成报告内容
        content = report_agent.generate(
            total=t,
            passed=p,
            failed=f,
            errors=e,
            skipped=s,
            failure_analysis=report_analysis,
        )

        # 5. 组装 HTML
        html = report_agent.build_html(
            title=title,
            total=t,
            passed=p,
            failed=f,
            errors=e,
            skipped=s,
            duration=0.0,
            content=content,
            failure_analysis=report_analysis,
        )

        # 6. HTML 落盘
        html_rel = _save_html_file(task_id, html)

        # 7. 更新任务
        update_task_result(
            task_id,
            TaskStatus.COMPLETED,
            title=title,
            total=t,
            passed=p,
            failed=f,
            errors=e,
            skipped=s,
            duration=0.0,
            risk_level=content.risk_level,
            html_path=html_rel,
            failure_analysis=report_analysis,
            risk_assessment=content.risk_assessment,
            improvement_suggestions=content.improvement_suggestions,
        )

        # 8. 返回响应
        pass_rate = (p / t * 100) if t > 0 else 0.0
        return ReportResponse(
            task_id=task_id,
            status=TaskStatus.COMPLETED,
            mode=ReportMode.TEXT,
            title=title,
            total=t,
            passed=p,
            failed=f,
            errors=e,
            skipped=s,
            pass_rate=round(pass_rate, 1),
            duration=0.0,
            risk_level=content.risk_level,
            risk_assessment=content.risk_assessment,
            improvement_suggestions=content.improvement_suggestions,
            failure_analysis=report_analysis,
            html_url=f"/files/{html_rel}",
        )

    except Exception as e:
        update_task_result(task_id, TaskStatus.FAILED, error_message=str(e))
        return ReportResponse(
            task_id=task_id,
            status=TaskStatus.FAILED,
            mode=ReportMode.TEXT,
            error_message=str(e),
        )


# ---------- 历史查询 ----------

def list_report_tasks(page: int = 1, page_size: int = 20) -> dict:
    """分页查询报告任务历史。"""
    with SessionLocal() as session:
        all_tasks = session.exec(select(ReportTaskDB).limit(1000)).all()
        offset = (page - 1) * page_size
        stmt = (
            select(ReportTaskDB)
            .order_by(desc(ReportTaskDB.created_at))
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
                "title": t.title,
                "total": t.total,
                "passed": t.passed,
                "failed": t.failed,
                "risk_level": t.risk_level,
                "html_url": f"/files/{t.html_path}" if t.html_path else "",
                "created_at": t.created_at,
                "finished_at": t.finished_at,
            }
            for t in items
        ],
    }


def get_report_detail(task_id: str) -> Optional[dict]:
    """查询报告任务详情。"""
    t = get_task(task_id)
    if not t:
        return None

    pass_rate = (t.passed / t.total * 100) if t.total > 0 else 0.0

    return {
        "task_id": t.task_id,
        "status": t.status,
        "mode": t.mode,
        "reference_id": t.reference_id,
        "title": t.title,
        "total": t.total,
        "passed": t.passed,
        "failed": t.failed,
        "errors": t.errors,
        "skipped": t.skipped,
        "duration": t.duration,
        "pass_rate": round(pass_rate, 1),
        "risk_level": t.risk_level,
        "risk_assessment": t.risk_assessment,
        "improvement_suggestions": t.improvement_suggestions,
        "failure_analysis": [
            r.model_dump(mode="json")
            for r in _deserialize_failure_analysis(t.failure_analysis_json)
        ],
        "html_url": f"/files/{t.html_path}" if t.html_path else "",
        "error_message": t.error_message,
        "created_at": t.created_at,
        "finished_at": t.finished_at,
    }
