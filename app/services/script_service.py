"""接口脚本生成业务服务层。

负责：
1. Swagger 文档解析（调用 parser）
2. 脚本生成任务管理（落库）
3. 调用 ScriptAgent 生成 pytest 脚本
4. 脚本文件落盘 + 打包下载
"""

import json
import uuid
import zipfile
from collections import Counter
from datetime import datetime
from pathlib import Path
from typing import Optional

from sqlmodel import Session, desc, select

from config import settings
from app.agents.script_agent import script_agent
from app.core.parser import doc_parser
from app.db.database import SessionLocal
from app.models.schemas import (
    ApiEndpoint,
    ScriptGenerateResponse,
    ScriptTaskDB,
    TaskStatus,
)


# ---------- 任务管理 ----------

def create_task(source_file: str, base_url: str) -> str:
    """创建脚本生成任务。"""
    task_id = f"script_{uuid.uuid4().hex[:12]}"
    with SessionLocal() as session:
        task = ScriptTaskDB(
            task_id=task_id,
            status=TaskStatus.RUNNING.value,
            source_file=source_file,
            base_url=base_url,
            created_at=datetime.now(),
        )
        session.add(task)
        session.commit()
    return task_id


def update_task_status(
    task_id: str,
    status: TaskStatus,
    total_endpoints: int = 0,
    generated_scripts: int = 0,
    script_files: list[str] = None,
    error_message: str = "",
) -> None:
    """更新任务状态。"""
    with SessionLocal() as session:
        stmt = select(ScriptTaskDB).where(ScriptTaskDB.task_id == task_id)
        task = session.exec(stmt).first()
        if task:
            task.status = status.value
            task.total_endpoints = total_endpoints
            task.generated_scripts = generated_scripts
            task.script_files_json = json.dumps(
                script_files or [], ensure_ascii=False
            )
            task.error_message = error_message
            if status in (TaskStatus.COMPLETED, TaskStatus.FAILED):
                task.finished_at = datetime.now()
            session.add(task)
            session.commit()


def get_task(task_id: str) -> Optional[ScriptTaskDB]:
    """查询脚本任务。"""
    with SessionLocal() as session:
        stmt = select(ScriptTaskDB).where(ScriptTaskDB.task_id == task_id)
        return session.exec(stmt).first()


# ---------- Swagger 解析 ----------

def parse_swagger_to_endpoints(swagger: dict) -> list[ApiEndpoint]:
    """把 Swagger JSON 解析为接口列表。"""
    raw_endpoints = doc_parser.extract_swagger_endpoints(swagger)
    return [
        ApiEndpoint(
            method=ep["method"],
            path=ep["path"],
            summary=ep.get("summary", ""),
            description=ep.get("description", ""),
            tags=ep.get("tags", []),
            parameters=ep.get("parameters", []),
        )
        for ep in raw_endpoints
    ]


# ---------- 脚本生成与落盘 ----------

def _save_script_file(task_id: str, script_code: str) -> str:
    """把脚本内容写入文件，返回相对路径。"""
    scripts_dir = settings.project_root / settings.data_dir / "scripts"
    scripts_dir.mkdir(parents=True, exist_ok=True)

    filename = f"{task_id}_test_api.py"
    file_path = scripts_dir / filename
    file_path.write_text(script_code, encoding="utf-8")
    return f"data/scripts/{filename}"


def _package_scripts(task_id: str, script_files: list[str]) -> str:
    """把生成的脚本文件打包成 zip，返回相对路径。"""
    reports_dir = settings.project_root / settings.data_dir / "reports"
    reports_dir.mkdir(parents=True, exist_ok=True)

    zip_name = f"{task_id}_scripts.zip"
    zip_path = reports_dir / zip_name

    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
        # 主脚本文件
        for rel_path in script_files:
            abs_path = settings.project_root / rel_path
            if abs_path.exists():
                zf.write(abs_path, abs_path.name)
        # 附带一个 conftest.py 模板
        conftest = '''"""pytest 配置文件。"""
import os

import pytest


@pytest.fixture(scope="session")
def base_url():
    """被测服务基础URL，优先读环境变量。"""
    return os.environ.get("BASE_URL", "http://localhost:8000")
'''
        zf.writestr("conftest.py", conftest)
        # 附带 requirements.txt
        zf.writestr(
            "requirements.txt",
            "requests>=2.31.0\\npytest>=8.0.0\\n",
        )
        # 附带 README
        readme = f"""# 接口测试脚本

由 AI测试效能平台 自动生成。

任务ID：{task_id}

## 运行

```bash
pip install -r requirements.txt
pytest -v
```
"""
        zf.writestr("README.md", readme)

    return f"data/reports/{zip_name}"


# ---------- 主编排：生成脚本 ----------

def generate_and_save(
    swagger: dict,
    base_url: str = "http://localhost:8000",
    source_file: str = "swagger.json",
    extra_context: str = "",
    environment: Optional[str] = None,
) -> ScriptGenerateResponse:
    """完整流程：解析Swagger → 生成脚本 → 落盘 → 打包。"""
    # 环境隔离：指定 environment 时从企业配置读取 base_url
    effective_base_url = base_url
    if environment:
        from app.core.enterprise_config import enterprise_config
        enterprise_config.ensure_loaded()
        env_cfg = enterprise_config.environments.get(environment)
        effective_base_url = env_cfg.base_url

    task_id = create_task(source_file, effective_base_url)

    try:
        # 1. 解析 Swagger
        endpoints = parse_swagger_to_endpoints(swagger)
        if not endpoints:
            raise ValueError("Swagger 文档中未找到任何接口")

        # 2. 调用 Agent 生成脚本
        script_code = script_agent.generate(
            endpoints=endpoints,
            base_url=effective_base_url,
            extra_context=extra_context,
            environment=environment,
        )

        # 3. 落盘
        script_files = [_save_script_file(task_id, script_code)]

        # 4. 打包
        zip_rel = _package_scripts(task_id, script_files)

        # 5. 统计
        by_method = dict(Counter(ep.method for ep in endpoints))

        # 6. 更新任务状态
        update_task_status(
            task_id,
            TaskStatus.COMPLETED,
            total_endpoints=len(endpoints),
            generated_scripts=len(script_files),
            script_files=script_files,
        )

        # 截取前 2000 字符做预览
        preview = script_code[:2000]
        if len(script_code) > 2000:
            preview += "\n\n# ... (完整内容请下载文件)"

        return ScriptGenerateResponse(
            task_id=task_id,
            status=TaskStatus.COMPLETED,
            total_endpoints=len(endpoints),
            generated_scripts=len(script_files),
            by_method=by_method,
            endpoints=endpoints,
            script_files=script_files,
            download_url=f"/files/{zip_rel}",
            script_preview=preview,
        )

    except Exception as e:
        update_task_status(
            task_id,
            TaskStatus.FAILED,
            error_message=str(e),
        )
        return ScriptGenerateResponse(
            task_id=task_id,
            status=TaskStatus.FAILED,
            error_message=str(e),
        )


# ---------- 历史查询 ----------

def list_script_tasks(page: int = 1, page_size: int = 20) -> dict:
    """查询脚本生成任务列表。"""
    with SessionLocal() as session:
        all_tasks = session.exec(select(ScriptTaskDB).limit(1000)).all()
        offset = (page - 1) * page_size
        stmt = (
            select(ScriptTaskDB)
            .order_by(desc(ScriptTaskDB.created_at))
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
                "source_file": t.source_file,
                "base_url": t.base_url,
                "total_endpoints": t.total_endpoints,
                "generated_scripts": t.generated_scripts,
                "created_at": t.created_at,
                "finished_at": t.finished_at,
            }
            for t in items
        ],
    }


def get_script_task_detail(task_id: str) -> Optional[dict]:
    """查询脚本任务详情，含脚本内容预览。"""
    task = get_task(task_id)
    if not task:
        return None

    script_files = json.loads(task.script_files_json or "[]")
    preview = ""
    if script_files:
        first_file = settings.project_root / script_files[0]
        if first_file.exists():
            content = first_file.read_text(encoding="utf-8")
            preview = content[:3000]
            if len(content) > 3000:
                preview += "\n\n# ... (完整内容请下载)"

    return {
        "task_id": task.task_id,
        "status": task.status,
        "source_file": task.source_file,
        "base_url": task.base_url,
        "total_endpoints": task.total_endpoints,
        "generated_scripts": task.generated_scripts,
        "script_files": script_files,
        "download_url": f"/files/data/reports/{task_id}_scripts.zip",
        "script_preview": preview,
        "created_at": task.created_at,
        "finished_at": task.finished_at,
        "error_message": task.error_message,
    }
