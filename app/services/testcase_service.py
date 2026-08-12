"""测试用例业务服务层。

负责：
1. 用例生成的业务编排（Agent调用 + 落库 + 统计）
2. Excel 导出（标准测试用例模板）
3. 任务查询 / 历史用例管理
"""

import json
import uuid
from collections import Counter
from datetime import datetime
from pathlib import Path
from typing import Optional

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from sqlmodel import Session, select

from config import settings
from app.agents.case_agent import case_agent
from app.db.database import SessionLocal
from app.models.schemas import (
    CaseType,
    GenerateTaskDB,
    Priority,
    TaskStatus,
    TestCase,
    TestCaseDB,
    TestCaseGenerateResponse,
)


# ---------- 任务管理 ----------

def create_task(source_file: str = "") -> str:
    """创建生成任务，返回 task_id。"""
    task_id = f"task_{uuid.uuid4().hex[:12]}"
    with SessionLocal() as session:
        task = GenerateTaskDB(
            task_id=task_id,
            status=TaskStatus.RUNNING.value,
            source_file=source_file,
            created_at=datetime.now(),
        )
        session.add(task)
        session.commit()
    return task_id


def update_task_status(
    task_id: str,
    status: TaskStatus,
    total_count: int = 0,
    error_message: str = "",
) -> None:
    """更新任务状态。"""
    with SessionLocal() as session:
        stmt = select(GenerateTaskDB).where(GenerateTaskDB.task_id == task_id)
        task = session.exec(stmt).first()
        if task:
            task.status = status.value
            task.total_count = total_count
            task.error_message = error_message
            if status in (TaskStatus.COMPLETED, TaskStatus.FAILED):
                task.finished_at = datetime.now()
            session.add(task)
            session.commit()


def get_task(task_id: str) -> Optional[GenerateTaskDB]:
    """查询任务。"""
    with SessionLocal() as session:
        stmt = select(GenerateTaskDB).where(GenerateTaskDB.task_id == task_id)
        return session.exec(stmt).first()


# ---------- 用例落库 ----------

def save_testcases(task_id: str, testcases: list[TestCase]) -> None:
    """批量保存测试用例到数据库。"""
    with SessionLocal() as session:
        for tc in testcases:
            db_case = TestCaseDB(
                task_id=task_id,
                case_id=tc.case_id,
                title=tc.title,
                priority=tc.priority.value if isinstance(tc.priority, Priority) else str(tc.priority),
                case_type=tc.case_type.value if isinstance(tc.case_type, CaseType) else str(tc.case_type),
                module=tc.module,
                precondition=tc.precondition,
                steps_json=json.dumps(tc.steps, ensure_ascii=False),
                expected=tc.expected,
                created_at=datetime.now(),
            )
            session.add(db_case)
        session.commit()


def get_testcases_by_task(task_id: str) -> list[TestCase]:
    """按任务ID查询历史用例。"""
    with SessionLocal() as session:
        stmt = (
            select(TestCaseDB)
            .where(TestCaseDB.task_id == task_id)
            .order_by(TestCaseDB.case_id)
        )
        db_cases = session.exec(stmt).all()
        return [
            TestCase(
                case_id=c.case_id,
                title=c.title,
                priority=Priority(c.priority) if c.priority in [e.value for e in Priority] else Priority.P2,
                case_type=CaseType(c.case_type) if c.case_type in [e.value for e in CaseType] else CaseType.FUNCTIONAL,
                module=c.module,
                precondition=c.precondition,
                steps=json.loads(c.steps_json) if c.steps_json else [],
                expected=c.expected,
            )
            for c in db_cases
        ]


# ---------- 统计 ----------

def compute_stats(testcases: list[TestCase]) -> tuple[dict[str, int], dict[str, int]]:
    """计算按类型/优先级的统计分布。"""
    type_counter = Counter(
        tc.case_type.value if isinstance(tc.case_type, CaseType) else str(tc.case_type)
        for tc in testcases
    )
    priority_counter = Counter(
        tc.priority.value if isinstance(tc.priority, Priority) else str(tc.priority)
        for tc in testcases
    )
    return dict(type_counter), dict(priority_counter)


# ---------- Excel 导出 ----------

EXCEL_HEADERS = [
    "用例编号", "用例标题", "优先级", "用例类型",
    "所属模块", "前置条件", "测试步骤", "预期结果",
]


def export_to_excel(task_id: str, testcases: list[TestCase]) -> str:
    """导出为 Excel 文件，返回文件相对路径（用于 URL）。

    文件保存在 data/reports/{task_id}_testcases.xlsx
    """
    reports_dir = settings.project_root / settings.data_dir / "reports"
    reports_dir.mkdir(parents=True, exist_ok=True)

    filename = f"{task_id}_testcases.xlsx"
    file_path = reports_dir / filename

    wb = Workbook()
    ws = wb.active
    ws.title = "测试用例"

    # --- 样式 ---
    header_font = Font(bold=True, color="FFFFFF")
    header_fill = PatternFill("solid", fgColor="4472C4")
    center = Alignment(horizontal="center", vertical="center", wrap_text=True)
    wrap = Alignment(vertical="center", wrap_text=True)

    # --- 写表头 ---
    for col_idx, header in enumerate(EXCEL_HEADERS, start=1):
        cell = ws.cell(row=1, column=col_idx, value=header)
        cell.font = header_font
        cell.fill = header_fill
        cell.alignment = center

    # --- 写内容 ---
    for row_idx, tc in enumerate(testcases, start=2):
        steps_text = "\n".join(
            f"{i+1}. {s}" for i, s in enumerate(tc.steps)
        )
        values = [
            tc.case_id,
            tc.title,
            tc.priority.value if isinstance(tc.priority, Priority) else str(tc.priority),
            tc.case_type.value if isinstance(tc.case_type, CaseType) else str(tc.case_type),
            tc.module,
            tc.precondition,
            steps_text,
            tc.expected,
        ]
        for col_idx, val in enumerate(values, start=1):
            cell = ws.cell(row=row_idx, column=col_idx, value=val)
            cell.alignment = wrap

    # --- 列宽 ---
    col_widths = [12, 30, 8, 12, 18, 30, 50, 40]
    for col_idx, width in enumerate(col_widths, start=1):
        ws.column_dimensions[ws.cell(row=1, column=col_idx).column_letter].width = width

    # --- 首行冻结 ---
    ws.freeze_panes = "A2"

    wb.save(file_path)
    return f"data/reports/{filename}"


# ---------- 主编排：生成用例 ----------

def generate_and_save(
    requirement_text: str,
    source_file: str = "",
    target_count: int = 30,
    extra_context: str = "",
) -> TestCaseGenerateResponse:
    """完整流程：生成用例 → 落库 → 导出Excel → 返回响应。"""
    task_id = create_task(source_file)

    try:
        # 1. 调用 Agent 生成
        testcases = case_agent.generate(
            requirement_text=requirement_text,
            target_count=target_count,
            extra_context=extra_context,
        )

        # 2. 落库
        save_testcases(task_id, testcases)

        # 3. 导出 Excel
        excel_path = export_to_excel(task_id, testcases)

        # 4. 统计
        by_type, by_priority = compute_stats(testcases)

        # 5. 更新任务状态
        update_task_status(
            task_id,
            TaskStatus.COMPLETED,
            total_count=len(testcases),
        )

        return TestCaseGenerateResponse(
            task_id=task_id,
            status=TaskStatus.COMPLETED,
            total_count=len(testcases),
            by_type=by_type,
            by_priority=by_priority,
            testcases=testcases,
            excel_url=f"/files/{excel_path}",
        )

    except Exception as e:
        # 失败也更新状态
        update_task_status(
            task_id,
            TaskStatus.FAILED,
            error_message=str(e),
        )
        return TestCaseGenerateResponse(
            task_id=task_id,
            status=TaskStatus.FAILED,
            error_message=str(e),
        )
