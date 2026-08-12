"""测试用例相关 API。

提供：
- POST /api/testcases/generate    上传文档 → 生成用例
- POST /api/testcases/generate/text  直接传需求文本 → 生成用例
- GET  /api/testcases              查询任务列表
- GET  /api/testcases/{task_id}    查询某任务的用例
- GET  /api/testcases/{task_id}/export  导出Excel
"""

from fastapi import APIRouter, File, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse

from app.core.parser import doc_parser
from app.models.schemas import TaskStatus, TestCaseGenerateRequest, TestCaseGenerateResponse
from app.services import testcase_service

router = APIRouter()


@router.post("/generate", response_model=TestCaseGenerateResponse)
async def generate_from_file(
    file: UploadFile = File(..., description="需求文档，支持 .docx/.md/.txt"),
    target_count: int = Query(default=30, ge=1, le=200, description="期望生成的用例数量"),
    extra_context: str = Query(default="", description="额外上下文"),
):
    """上传需求文档文件，自动生成测试用例。"""
    # 检查文件格式
    allowed_ext = {".docx", ".md", ".txt"}
    if not file.filename:
        raise HTTPException(status_code=400, detail="未指定文件名")
    import pathlib
    ext = pathlib.Path(file.filename).suffix.lower()
    if ext not in allowed_ext:
        raise HTTPException(
            status_code=400,
            detail=f"不支持的文件格式：{ext}，仅支持 {', '.join(allowed_ext)}",
        )

    # 保存到 uploads 暂存
    from config import settings
    import shutil
    upload_dir = settings.project_root / settings.data_dir / "uploads"
    upload_dir.mkdir(parents=True, exist_ok=True)

    import uuid
    temp_name = f"{uuid.uuid4().hex[:12]}{ext}"
    temp_path = upload_dir / temp_name
    with temp_path.open("wb") as f:
        shutil.copyfileobj(file.file, f)

    try:
        # 解析文档
        text = doc_parser.parse(temp_path)
    except Exception as e:
        temp_path.unlink(missing_ok=True)
        raise HTTPException(status_code=400, detail=f"文档解析失败：{e}")

    # 清理临时文件
    temp_path.unlink(missing_ok=True)

    # 生成用例
    if not isinstance(text, str):
        raise HTTPException(status_code=400, detail="Swagger JSON 不支持此接口，请使用 /generate/text")

    return testcase_service.generate_and_save(
        requirement_text=text,
        source_file=file.filename,
        target_count=target_count,
        extra_context=extra_context,
    )


@router.post("/generate/text", response_model=TestCaseGenerateResponse)
async def generate_from_text(req: TestCaseGenerateRequest):
    """直接上传需求文本内容，生成测试用例。"""
    return testcase_service.generate_and_save(
        requirement_text=req.requirement_text,
        source_file="text_input",
        target_count=req.target_count,
        extra_context=req.extra_context,
    )


@router.get("/{task_id}")
async def get_task_testcases(task_id: str):
    """查询指定任务生成的测试用例。"""
    task = testcase_service.get_task(task_id)
    if not task:
        raise HTTPException(status_code=404, detail="任务不存在")

    testcases = testcase_service.get_testcases_by_task(task_id)
    by_type, by_priority = testcase_service.compute_stats(testcases)

    return {
        "task_id": task_id,
        "status": task.status,
        "source_file": task.source_file,
        "created_at": task.created_at,
        "finished_at": task.finished_at,
        "error_message": task.error_message,
        "total_count": len(testcases),
        "by_type": by_type,
        "by_priority": by_priority,
        "testcases": testcases,
        "excel_url": f"/files/data/reports/{task_id}_testcases.xlsx",
    }


@router.get("/{task_id}/export")
async def export_excel(task_id: str):
    """下载指定任务的测试用例 Excel。"""
    from config import settings
    from pathlib import Path

    file_path = settings.project_root / "data" / "reports" / f"{task_id}_testcases.xlsx"
    if not file_path.exists():
        # 不存在就临时生成
        task = testcase_service.get_task(task_id)
        if not task:
            raise HTTPException(status_code=404, detail="任务不存在")
        testcases = testcase_service.get_testcases_by_task(task_id)
        if not testcases:
            raise HTTPException(status_code=404, detail="该任务未生成任何用例")
        rel = testcase_service.export_to_excel(task_id, testcases)
        file_path = settings.project_root / rel

    return FileResponse(
        path=file_path,
        filename=f"{task_id}_testcases.xlsx",
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )


@router.get("")
async def list_tasks(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
):
    """查询生成任务列表。"""
    from sqlmodel import Session, select, desc
    from app.db.database import SessionLocal
    from app.models.schemas import GenerateTaskDB

    with SessionLocal() as session:
        total = session.exec(
            select(GenerateTaskDB).limit(1000)
        ).all()

        offset = (page - 1) * page_size
        stmt = (
            select(GenerateTaskDB)
            .order_by(desc(GenerateTaskDB.created_at))
            .offset(offset)
            .limit(page_size)
        )
        items = session.exec(stmt).all()

    return {
        "total": len(total),
        "page": page,
        "page_size": page_size,
        "items": [
            {
                "task_id": t.task_id,
                "status": t.status,
                "source_file": t.source_file,
                "total_count": t.total_count,
                "created_at": t.created_at,
                "finished_at": t.finished_at,
            }
            for t in items
        ],
    }
