"""接口脚本生成 API（v0.2.0）。

提供：
- POST /api/scripts/generate        上传 Swagger JSON 文件 → 生成 pytest 脚本
- POST /api/scripts/generate/json   直接传 Swagger JSON → 生成 pytest 脚本
- GET  /api/scripts                 查询任务列表
- GET  /api/scripts/{task_id}       查询任务详情（含脚本预览）
- GET  /api/scripts/{task_id}/download  下载脚本 zip 包
"""

import json
import pathlib
import shutil
import uuid

from fastapi import APIRouter, File, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse

from app.models.schemas import ScriptGenerateRequest, ScriptGenerateResponse
from app.services import script_service

router = APIRouter()


@router.post("/generate", response_model=ScriptGenerateResponse)
async def generate_from_swagger_file(
    file: UploadFile = File(..., description="Swagger JSON 文件"),
    base_url: str = Query(default="http://localhost:8000", description="被测服务URL"),
    extra_context: str = Query(default="", description="额外要求"),
    environment: str = Query(default="", description="企业环境名（dev/test/staging/prod），来自 config/environments.yaml，配置后覆盖 base_url"),
):
    """上传 Swagger JSON 文件，生成 pytest 接口测试脚本。"""
    if not file.filename:
        raise HTTPException(status_code=400, detail="未指定文件名")

    ext = pathlib.Path(file.filename).suffix.lower()
    if ext not in (".json", ".yaml", ".yml"):
        raise HTTPException(
            status_code=400,
            detail=f"不支持的文件格式：{ext}，仅支持 .json/.yaml",
        )

    # 读取文件内容
    content = await file.read()
    try:
        if ext == ".json":
            swagger = json.loads(content.decode("utf-8"))
        else:
            # YAML 暂不支持，提示用 JSON
            raise HTTPException(
                status_code=400,
                detail="暂不支持 YAML，请转换为 JSON 格式",
            )
    except json.JSONDecodeError as e:
        raise HTTPException(status_code=400, detail=f"JSON 解析失败：{e}")

    return script_service.generate_and_save(
        swagger=swagger,
        base_url=base_url,
        source_file=file.filename,
        extra_context=extra_context,
        environment=environment or None,
    )


@router.post("/generate/json", response_model=ScriptGenerateResponse)
async def generate_from_swagger_json(req: ScriptGenerateRequest):
    """直接传 Swagger JSON 对象，生成 pytest 脚本。"""
    return script_service.generate_and_save(
        swagger=req.swagger,
        base_url=req.base_url,
        source_file="inline_json",
        extra_context=req.extra_context,
        environment=getattr(req, "environment", None),
    )


@router.get("/{task_id}")
async def get_script_task(task_id: str):
    """查询脚本任务详情。"""
    detail = script_service.get_script_task_detail(task_id)
    if not detail:
        raise HTTPException(status_code=404, detail="任务不存在")
    return detail


@router.get("/{task_id}/download")
async def download_scripts(task_id: str):
    """下载脚本 zip 包。"""
    from config import settings

    zip_path = (
        settings.project_root
        / "data"
        / "reports"
        / f"{task_id}_scripts.zip"
    )
    if not zip_path.exists():
        raise HTTPException(status_code=404, detail="脚本包不存在或已被清理")

    return FileResponse(
        path=zip_path,
        filename=f"{task_id}_scripts.zip",
        media_type="application/zip",
    )


@router.get("")
async def list_tasks(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
):
    """查询脚本生成任务列表。"""
    return script_service.list_script_tasks(page, page_size)
