"""Flow 业务链路服务层（v0.9.0）。

负责：
1. Flow CRUD（增删改查）
2. FlowStep 冗余表同步
3. FlowRun 触发和查询
4. FlowDiff 生成和查询
5. 内置模板加载（跨境物流等）
6. AI 影响分析（需求文本 → 受影响的 Flow + Steps）

实现说明：
- 企业配置通过 enterprise_config 单例访问（非 load_enterprise_config 函数）
- LLM 调用通过 llm_router.get_llm().invoke() 模式（非 call_llm 函数）
- 适配 app/core/enterprise_config.py 和 app/core/llm.py 的实际接口
"""

import hashlib
import json
import logging
import re
import uuid
from datetime import datetime
from pathlib import Path
from typing import Optional

from sqlmodel import desc, select

from app.core.enterprise_config import EnterpriseConfigLoader, enterprise_config
from app.core.flow_engine import diff_runs, run_flow_sync
from app.db.database import SessionLocal, init_db
from app.models.schemas import (
    Flow,
    FlowDB,
    FlowDiffDB,
    FlowLinkAssert,
    FlowRunDB,
    FlowRunItem,
    FlowRunResult,
    FlowRunStepDB,
    FlowStep,
    FlowStepDB,
    TaskStatus,
)

logger = logging.getLogger(__name__)

# LLM 消息类型延迟导入（避免未配置 langchain 时模块加载失败）
try:
    from langchain_core.messages import HumanMessage, SystemMessage
    from app.core.llm import llm_router
    _LLM_AVAILABLE = True
except Exception:  # pragma: no cover
    _LLM_AVAILABLE = False


# ==========================================
# 内部工具函数
# ==========================================

def _parse_json(raw: str, default=None):
    """安全解析 JSON 字符串，失败返回 default。"""
    if not raw:
        return default if default is not None else []
    try:
        return json.loads(raw)
    except (json.JSONDecodeError, TypeError):
        return default if default is not None else []


def _build_flow_from_db(db: FlowDB) -> Flow:
    """从 FlowDB 记录构建 Flow Pydantic 对象。"""
    steps_data = _parse_json(db.steps_json, [])
    link_asserts_data = _parse_json(db.link_asserts_json, [])
    tags = _parse_json(db.tags_json, [])
    return Flow(
        flow_id=db.flow_id,
        name=db.name,
        description=db.description,
        industry=db.industry,
        base_url_override=db.base_url_override,
        auth_profile=db.auth_profile,
        steps=[FlowStep(**s) for s in steps_data],
        link_asserts=[FlowLinkAssert(**la) for la in link_asserts_data],
        tags=tags,
    )


def _flow_db_to_dict(db: FlowDB) -> dict:
    """FlowDB 转 dict（含解析后的 steps/link_asserts/tags）。"""
    steps = _parse_json(db.steps_json, [])
    link_asserts = _parse_json(db.link_asserts_json, [])
    tags = _parse_json(db.tags_json, [])
    return {
        "flow_id": db.flow_id,
        "name": db.name,
        "description": db.description,
        "industry": db.industry,
        "base_url_override": db.base_url_override,
        "auth_profile": db.auth_profile,
        "steps": steps,
        "link_asserts": link_asserts,
        "tags": tags,
        "is_builtin_template": db.is_builtin_template,
        "created_at": db.created_at.isoformat() if db.created_at else "",
        "updated_at": db.updated_at.isoformat() if db.updated_at else "",
    }


def _sync_flow_steps(session, flow_id: str, steps: list[FlowStep]) -> None:
    """同步 FlowStepDB 冗余表：先删旧记录，再插入新记录。"""
    # 删除旧的步骤记录
    old_steps = session.exec(
        select(FlowStepDB).where(FlowStepDB.flow_id == flow_id)
    ).all()
    for old in old_steps:
        session.delete(old)
    # 插入新记录
    for step in steps:
        step_db = FlowStepDB(
            flow_id=flow_id,
            step_id=step.step_id,
            name=step.name,
            order_index=step.order_index,
            method=step.method,
            path=step.path,
            tags_json="[]",
            created_at=datetime.now(),
        )
        session.add(step_db)


def _get_base_url(flow: Flow, environment: str) -> str:
    """获取 base_url：Flow.base_url_override 优先，否则从环境配置读。"""
    if flow.base_url_override:
        return flow.base_url_override
    enterprise_config.ensure_loaded()
    env_cfg = enterprise_config.environments.get(environment)
    return env_cfg.base_url


def _get_auth_headers(auth_profile: str) -> dict:
    """获取鉴权 headers。

    auth_profile 非空时，尝试加载 config/templates/{auth_profile}/auth.yaml。
    否则使用全局 enterprise_config 的 auth 配置。
    auth 未启用时返回空 dict。
    """
    enterprise_config.ensure_loaded()
    if not auth_profile:
        return enterprise_config.auth.build_headers()
    # 尝试加载指定 profile 的 auth.yaml
    from config import settings
    profile_path = (
        settings.project_root / "config" / "templates" / auth_profile / "auth.yaml"
    )
    if profile_path.exists():
        # 复用 EnterpriseConfigLoader 的解析逻辑（_load_auth 不依赖实例状态）
        loader = EnterpriseConfigLoader()
        auth_cfg = loader._load_auth(profile_path)
        return auth_cfg.build_headers()
    # 找不到 profile 文件，回退到全局 auth
    return enterprise_config.auth.build_headers()


def _run_db_to_result(db: FlowRunDB) -> FlowRunResult:
    """从 FlowRunDB 构建 FlowRunResult 对象（供 diff_runs 使用）。"""
    items_data = _parse_json(db.items_json, [])
    link_asserts = _parse_json(db.link_asserts_json, [])
    # status 字符串转 TaskStatus 枚举
    valid_statuses = [e.value for e in TaskStatus]
    status = TaskStatus(db.status) if db.status in valid_statuses else TaskStatus.PENDING
    return FlowRunResult(
        run_id=db.run_id,
        flow_id=db.flow_id,
        status=status,
        started_at=db.started_at.isoformat() if db.started_at else "",
        finished_at=db.finished_at.isoformat() if db.finished_at else "",
        total_steps=db.total_steps,
        passed_steps=db.passed_steps,
        failed_steps=db.failed_steps,
        pass_rate=db.pass_rate,
        duration_ms=db.duration_ms,
        items=[FlowRunItem(**i) for i in items_data],
        link_assert_results=link_asserts,
        error=db.error,
    )


def _call_llm(prompt: str, system_prompt: str = "") -> str:
    """调用 LLM 返回文本内容。失败时抛异常。

    适配 app/core/llm.py 的 llm_router.get_llm().invoke() 模式。
    """
    if not _LLM_AVAILABLE:
        raise RuntimeError("langchain 未安装或 llm_router 不可用")
    messages = []
    if system_prompt:
        messages.append(SystemMessage(content=system_prompt))
    messages.append(HumanMessage(content=prompt))
    # 标记当前 Agent（供可观测性 Callback 记录）
    try:
        from app.core.callback import observability_callback
        observability_callback.set_current_agent("flow_service")
    except Exception:
        pass
    response = llm_router.get_llm().invoke(messages)
    return response.content


def _parse_llm_json_array(content: str) -> list[dict]:
    """解析 LLM 输出的 JSON 数组，兼容 markdown 代码块包裹。"""
    if not content:
        return []
    stripped = content.strip()
    # 去掉 ```json ... ``` 包裹
    if stripped.startswith("```"):
        first_nl = stripped.find("\n")
        if first_nl != -1:
            stripped = stripped[first_nl + 1:]
        if stripped.rstrip().endswith("```"):
            stripped = stripped.rstrip()[:-3]
        stripped = stripped.strip()
    # 尝试直接解析
    try:
        result = json.loads(stripped)
        if isinstance(result, list):
            return result
        if isinstance(result, dict):
            # 可能是 {"items": [...]} 或单个对象
            if "items" in result and isinstance(result["items"], list):
                return result["items"]
            return [result]
        return []
    except json.JSONDecodeError:
        pass
    # 尝试提取第一个 [...] 块
    m = re.search(r"\[[\s\S]*\]", stripped)
    if m:
        try:
            parsed = json.loads(m.group(0))
            return parsed if isinstance(parsed, list) else []
        except json.JSONDecodeError:
            pass
    return []


def _extract_keywords(text: str) -> list[str]:
    """从文本提取关键词（LLM 降级时用）。

    提取英文单词（3+ 字符）和中文连续字符（2+ 字符），去重后最多返回 20 个。
    """
    en_words = re.findall(r"[a-zA-Z]{3,}", text)
    cn_words = re.findall(r"[\u4e00-\u9fa5]{2,}", text)
    seen = set()
    keywords = []
    for w in en_words + cn_words:
        key = w.lower()
        if key not in seen:
            seen.add(key)
            keywords.append(w)
    return keywords[:20]


# ==========================================
# 内置模板加载
# ==========================================

def load_builtin_templates() -> int:
    """启动时从 config/templates/ 加载内置 Flow 模板。

    遍历 config/templates/*/flow_template.json，如 flow_id 已存在则跳过。
    返回新加载的模板数量。
    """
    # 确保数据库表已创建（兼容直接 python -c 调用，不依赖 FastAPI lifespan）
    init_db()

    from config import settings
    templates_dir = settings.project_root / "config" / "templates"
    if not templates_dir.exists():
        return 0

    count = 0
    # 遍历 config/templates/*/flow_template.json
    for template_path in templates_dir.glob("*/flow_template.json"):
        try:
            with template_path.open("r", encoding="utf-8") as f:
                tpl = json.load(f)

            flow_id = tpl.get("flow_id", "")
            if not flow_id:
                continue

            # 检查是否已存在
            with SessionLocal() as session:
                existing = session.exec(
                    select(FlowDB).where(FlowDB.flow_id == flow_id)
                ).first()
                if existing:
                    continue

                # 解析 steps 和 link_asserts
                steps_data = tpl.get("steps", [])
                link_asserts_data = tpl.get("link_asserts", [])
                tags = tpl.get("tags", [])

                # 转成 Pydantic 对象验证，再序列化为 JSON
                steps = [FlowStep(**s) for s in steps_data]
                link_asserts = [FlowLinkAssert(**la) for la in link_asserts_data]

                steps_json = json.dumps(
                    [s.model_dump(mode="json") for s in steps], ensure_ascii=False
                )
                link_asserts_json = json.dumps(
                    [la.model_dump(mode="json") for la in link_asserts],
                    ensure_ascii=False,
                )
                tags_json = json.dumps(tags, ensure_ascii=False)

                # 插入 FlowDB（标记为内置模板）
                flow_db = FlowDB(
                    flow_id=flow_id,
                    name=tpl.get("name", ""),
                    description=tpl.get("description", ""),
                    industry=tpl.get("industry", "通用"),
                    base_url_override=tpl.get("base_url_override", ""),
                    auth_profile=tpl.get("auth_profile", ""),
                    steps_json=steps_json,
                    link_asserts_json=link_asserts_json,
                    tags_json=tags_json,
                    is_builtin_template=True,
                    created_at=datetime.now(),
                    updated_at=datetime.now(),
                )
                session.add(flow_db)

                # 插入 FlowStepDB 冗余记录
                for step in steps:
                    step_db = FlowStepDB(
                        flow_id=flow_id,
                        step_id=step.step_id,
                        name=step.name,
                        order_index=step.order_index,
                        method=step.method,
                        path=step.path,
                        tags_json="[]",
                        created_at=datetime.now(),
                    )
                    session.add(step_db)

                session.commit()
                count += 1

        except Exception as e:
            logger.warning("[load_builtin_templates] 加载 %s 失败：%s", template_path, e)
            continue

    return count


# ==========================================
# Flow CRUD
# ==========================================

def list_flows(page: int = 1, page_size: int = 20, keyword: str = "", industry: str = "") -> dict:
    """分页查询 Flow 列表。

    返回 {total, page, page_size, items}。
    items 每个元素包含 flow_id, name, description, industry, tags,
    is_builtin_template, steps_count, created_at。
    支持 keyword 模糊搜索 name，industry 精确过滤。
    """
    with SessionLocal() as session:
        # 构建查询条件
        stmt = select(FlowDB)
        if keyword:
            stmt = stmt.where(FlowDB.name.contains(keyword))
        if industry:
            stmt = stmt.where(FlowDB.industry == industry)

        # 查总数
        all_flows = session.exec(stmt).all()
        total = len(all_flows)

        # 分页
        offset = (page - 1) * page_size
        stmt = stmt.order_by(desc(FlowDB.created_at)).offset(offset).limit(page_size)
        items_db = session.exec(stmt).all()

    items = []
    for db in items_db:
        steps = _parse_json(db.steps_json, [])
        tags = _parse_json(db.tags_json, [])
        items.append({
            "flow_id": db.flow_id,
            "name": db.name,
            "description": db.description,
            "industry": db.industry,
            "tags": tags,
            "is_builtin_template": db.is_builtin_template,
            "steps_count": len(steps),
            "created_at": db.created_at.isoformat() if db.created_at else "",
        })

    return {
        "total": total,
        "page": page,
        "page_size": page_size,
        "items": items,
    }


def get_flow(flow_id: str) -> Optional[dict]:
    """查询 Flow 详情，返回完整 Flow（含 steps 和 link_asserts）。"""
    with SessionLocal() as session:
        stmt = select(FlowDB).where(FlowDB.flow_id == flow_id)
        db = session.exec(stmt).first()
    if not db:
        return None
    return _flow_db_to_dict(db)


def create_flow(
    name: str,
    industry: str = "通用",
    description: str = "",
    steps: list[dict] = None,
    link_asserts: list[dict] = None,
    tags: list[str] = None,
    base_url_override: str = "",
    auth_profile: str = "",
) -> dict:
    """新建 Flow。

    flow_id 格式: f"flow_{uuid.uuid4().hex[:12]}"。
    steps 和 link_asserts 是 dict 列表，内部转成 Pydantic 再 JSON 序列化。
    同时往 FlowStepDB 写入冗余记录。
    返回完整 Flow 详情。
    """
    # 确保数据库表已创建
    init_db()

    steps = steps or []
    link_asserts = link_asserts or []
    tags = tags or []

    flow_id = f"flow_{uuid.uuid4().hex[:12]}"

    # dict -> Pydantic -> JSON
    step_models = [FlowStep(**s) for s in steps]
    link_assert_models = [FlowLinkAssert(**la) for la in link_asserts]

    steps_json = json.dumps(
        [s.model_dump(mode="json") for s in step_models], ensure_ascii=False
    )
    link_asserts_json = json.dumps(
        [la.model_dump(mode="json") for la in link_assert_models],
        ensure_ascii=False,
    )
    tags_json = json.dumps(tags, ensure_ascii=False)

    with SessionLocal() as session:
        flow_db = FlowDB(
            flow_id=flow_id,
            name=name,
            description=description,
            industry=industry,
            base_url_override=base_url_override,
            auth_profile=auth_profile,
            steps_json=steps_json,
            link_asserts_json=link_asserts_json,
            tags_json=tags_json,
            is_builtin_template=False,
            created_at=datetime.now(),
            updated_at=datetime.now(),
        )
        session.add(flow_db)

        # 同步 FlowStepDB 冗余表
        _sync_flow_steps(session, flow_id, step_models)

        session.commit()

    return get_flow(flow_id)


def update_flow(flow_id: str, **kwargs) -> Optional[dict]:
    """编辑 Flow。

    可更新 name/description/industry/steps/link_asserts/tags/
    base_url_override/auth_profile。
    内置模板不可编辑（返回 None）。
    如果更新了 steps，同步更新 FlowStepDB。
    """
    with SessionLocal() as session:
        stmt = select(FlowDB).where(FlowDB.flow_id == flow_id)
        db = session.exec(stmt).first()
        if not db:
            return None
        if db.is_builtin_template:
            return None

        # 更新简单字段
        for field in ("name", "description", "industry",
                      "base_url_override", "auth_profile"):
            if field in kwargs and kwargs[field] is not None:
                setattr(db, field, kwargs[field])

        # 更新 tags
        if "tags" in kwargs and kwargs["tags"] is not None:
            db.tags_json = json.dumps(kwargs["tags"], ensure_ascii=False)

        # 更新 steps（需要同步 FlowStepDB）
        steps_updated = False
        if "steps" in kwargs and kwargs["steps"] is not None:
            step_models = [FlowStep(**s) for s in kwargs["steps"]]
            db.steps_json = json.dumps(
                [s.model_dump(mode="json") for s in step_models],
                ensure_ascii=False,
            )
            _sync_flow_steps(session, flow_id, step_models)
            steps_updated = True

        # 更新 link_asserts
        if "link_asserts" in kwargs and kwargs["link_asserts"] is not None:
            la_models = [FlowLinkAssert(**la) for la in kwargs["link_asserts"]]
            db.link_asserts_json = json.dumps(
                [la.model_dump(mode="json") for la in la_models],
                ensure_ascii=False,
            )

        db.updated_at = datetime.now()
        session.add(db)
        session.commit()

    return get_flow(flow_id)


def delete_flow(flow_id: str) -> bool:
    """删除 Flow。内置模板不可删（返回 False）。同时删除关联的 FlowStepDB。"""
    with SessionLocal() as session:
        stmt = select(FlowDB).where(FlowDB.flow_id == flow_id)
        db = session.exec(stmt).first()
        if not db:
            return False
        if db.is_builtin_template:
            return False

        # 删除关联的 FlowStepDB
        step_rows = session.exec(
            select(FlowStepDB).where(FlowStepDB.flow_id == flow_id)
        ).all()
        for row in step_rows:
            session.delete(row)

        # 删除 FlowDB
        session.delete(db)
        session.commit()

    return True


def clone_flow(flow_id: str, new_name: str) -> Optional[dict]:
    """克隆 Flow（单功能新增场景用）。

    新 Flow 的 is_builtin_template = False。
    新 flow_id = f"flow_{uuid.uuid4().hex[:12]}"。
    返回新 Flow 详情。
    """
    with SessionLocal() as session:
        stmt = select(FlowDB).where(FlowDB.flow_id == flow_id)
        src = session.exec(stmt).first()
        if not src:
            return None

        new_flow_id = f"flow_{uuid.uuid4().hex[:12]}"

        new_db = FlowDB(
            flow_id=new_flow_id,
            name=new_name,
            description=src.description,
            industry=src.industry,
            base_url_override=src.base_url_override,
            auth_profile=src.auth_profile,
            steps_json=src.steps_json,
            link_asserts_json=src.link_asserts_json,
            tags_json=src.tags_json,
            is_builtin_template=False,
            created_at=datetime.now(),
            updated_at=datetime.now(),
        )
        session.add(new_db)

        # 同步 FlowStepDB（复制原步骤，关联到新 flow_id）
        src_steps = _parse_json(src.steps_json, [])
        for s in src_steps:
            step_db = FlowStepDB(
                flow_id=new_flow_id,
                step_id=s.get("step_id", ""),
                name=s.get("name", ""),
                order_index=s.get("order_index", 0),
                method=s.get("method", "POST"),
                path=s.get("path", ""),
                tags_json="[]",
                created_at=datetime.now(),
            )
            session.add(step_db)

        session.commit()

    return get_flow(new_flow_id)


# ==========================================
# FlowRun 运行
# ==========================================

def run_flow(flow_id: str, environment: str = "dev", version_label: str = "") -> dict:
    """触发一次 Flow Run。

    1. 从 FlowDB 读取 Flow（含 steps + link_asserts）
    2. 从 enterprise_config 读取环境的 base_url 和 auth headers
    3. 调用 flow_engine.run_flow_sync() 执行
    4. 把结果写入 FlowRunDB + FlowRunStepDB
    5. 返回 FlowRunResult 的 dict 形式
    """
    # 1. 读取 Flow
    with SessionLocal() as session:
        stmt = select(FlowDB).where(FlowDB.flow_id == flow_id)
        db = session.exec(stmt).first()
        if not db:
            raise ValueError(f"Flow 不存在: {flow_id}")
        flow = _build_flow_from_db(db)

    # 2. 获取 base_url 和 auth_headers
    base_url = _get_base_url(flow, environment)
    auth_headers = _get_auth_headers(flow.auth_profile)

    # 3. extra_vars（注入环境变量到 context）
    extra_vars = {"env": {"environment": environment}}

    # 4. 执行
    result = run_flow_sync(flow, base_url, auth_headers, extra_vars)

    # 5. 存 FlowRunDB + FlowRunStepDB
    started_dt = (
        datetime.fromisoformat(result.started_at)
        if result.started_at
        else datetime.now()
    )
    finished_dt = (
        datetime.fromisoformat(result.finished_at)
        if result.finished_at
        else datetime.now()
    )

    items_json = json.dumps(
        [i.model_dump(mode="json") for i in result.items], ensure_ascii=False
    )
    link_asserts_json = json.dumps(
        result.link_assert_results, ensure_ascii=False
    )

    with SessionLocal() as session:
        run_db = FlowRunDB(
            run_id=result.run_id,
            flow_id=result.flow_id,
            version_label=version_label,
            status=result.status.value,
            started_at=started_dt,
            finished_at=finished_dt,
            total_steps=result.total_steps,
            passed_steps=result.passed_steps,
            failed_steps=result.failed_steps,
            pass_rate=result.pass_rate,
            duration_ms=result.duration_ms,
            items_json=items_json,
            link_asserts_json=link_asserts_json,
            environment=environment,
            error=result.error,
        )
        session.add(run_db)

        # 存 FlowRunStepDB（每个 step 一条记录）
        for item in result.items:
            response_hash = ""
            if item.response_snippet:
                response_hash = hashlib.md5(
                    item.response_snippet.encode()
                ).hexdigest()[:16]
            step_db = FlowRunStepDB(
                run_id=result.run_id,
                step_id=item.step_id,
                name=item.name,
                http_status=item.http_status,
                duration_ms=item.duration_ms,
                passed=item.passed,
                response_hash=response_hash,
                created_at=datetime.now(),
            )
            session.add(step_db)

        session.commit()

    return result.model_dump(mode="json")


def list_runs(flow_id: str, page: int = 1, page_size: int = 20) -> dict:
    """分页查询某 Flow 的 Run 历史。"""
    with SessionLocal() as session:
        # 总数
        all_runs = session.exec(
            select(FlowRunDB).where(FlowRunDB.flow_id == flow_id)
        ).all()
        total = len(all_runs)

        # 分页
        offset = (page - 1) * page_size
        stmt = (
            select(FlowRunDB)
            .where(FlowRunDB.flow_id == flow_id)
            .order_by(desc(FlowRunDB.started_at))
            .offset(offset)
            .limit(page_size)
        )
        runs_db = session.exec(stmt).all()

    items = []
    for db in runs_db:
        items.append({
            "run_id": db.run_id,
            "flow_id": db.flow_id,
            "version_label": db.version_label,
            "status": db.status,
            "started_at": db.started_at.isoformat() if db.started_at else "",
            "finished_at": db.finished_at.isoformat() if db.finished_at else "",
            "total_steps": db.total_steps,
            "passed_steps": db.passed_steps,
            "failed_steps": db.failed_steps,
            "pass_rate": db.pass_rate,
            "duration_ms": db.duration_ms,
            "environment": db.environment,
            "error": db.error,
        })

    return {
        "total": total,
        "page": page,
        "page_size": page_size,
        "items": items,
    }


def get_run(run_id: str) -> Optional[dict]:
    """查询 Run 详情，返回完整 FlowRunResult。"""
    with SessionLocal() as session:
        stmt = select(FlowRunDB).where(FlowRunDB.run_id == run_id)
        db = session.exec(stmt).first()
    if not db:
        return None

    items = _parse_json(db.items_json, [])
    link_asserts = _parse_json(db.link_asserts_json, [])

    return {
        "run_id": db.run_id,
        "flow_id": db.flow_id,
        "version_label": db.version_label,
        "status": db.status,
        "started_at": db.started_at.isoformat() if db.started_at else "",
        "finished_at": db.finished_at.isoformat() if db.finished_at else "",
        "total_steps": db.total_steps,
        "passed_steps": db.passed_steps,
        "failed_steps": db.failed_steps,
        "pass_rate": db.pass_rate,
        "duration_ms": db.duration_ms,
        "items": items,
        "link_assert_results": link_asserts,
        "environment": db.environment,
        "error": db.error,
    }


# ==========================================
# FlowDiff 对比
# ==========================================

def create_diff(base_run_id: str, target_run_id: str) -> Optional[dict]:
    """生成两次 Run 的 Diff。

    1. 读取两次 Run 的 FlowRunResult
    2. 调用 flow_engine.diff_runs() 计算差异
    3. 存入 FlowDiffDB
    4. 返回 diff 详情 dict
    """
    with SessionLocal() as session:
        base_db = session.exec(
            select(FlowRunDB).where(FlowRunDB.run_id == base_run_id)
        ).first()
        target_db = session.exec(
            select(FlowRunDB).where(FlowRunDB.run_id == target_run_id)
        ).first()

    if not base_db or not target_db:
        return None

    # 构建 FlowRunResult
    base_result = _run_db_to_result(base_db)
    target_result = _run_db_to_result(target_db)

    # 计算差异
    diff = diff_runs(base_result, target_result)

    # 存 FlowDiffDB
    diff_id = f"diff_{uuid.uuid4().hex[:12]}"
    with SessionLocal() as session:
        diff_db = FlowDiffDB(
            diff_id=diff_id,
            base_run_id=base_run_id,
            target_run_id=target_run_id,
            status="completed",
            step_diffs_json=json.dumps(diff["step_diffs"], ensure_ascii=False),
            link_assert_diffs_json=json.dumps(
                diff["link_assert_diffs"], ensure_ascii=False
            ),
            summary_json=json.dumps(diff["summary"], ensure_ascii=False),
            created_at=datetime.now(),
        )
        session.add(diff_db)
        session.commit()

    return {
        "diff_id": diff_id,
        "base_run_id": base_run_id,
        "target_run_id": target_run_id,
        "status": "completed",
        "summary": diff["summary"],
        "step_diffs": diff["step_diffs"],
        "link_assert_diffs": diff["link_assert_diffs"],
        "created_at": datetime.now().isoformat(),
    }


def get_diff(diff_id: str) -> Optional[dict]:
    """查询 Diff 详情。"""
    with SessionLocal() as session:
        stmt = select(FlowDiffDB).where(FlowDiffDB.diff_id == diff_id)
        db = session.exec(stmt).first()
    if not db:
        return None

    return {
        "diff_id": db.diff_id,
        "base_run_id": db.base_run_id,
        "target_run_id": db.target_run_id,
        "status": db.status,
        "summary": _parse_json(db.summary_json, {}),
        "step_diffs": _parse_json(db.step_diffs_json, []),
        "link_assert_diffs": _parse_json(db.link_assert_diffs_json, []),
        "html_url": db.html_url,
        "created_at": db.created_at.isoformat() if db.created_at else "",
    }


# ==========================================
# AI 影响分析
# ==========================================

def impact_analysis(
    requirement_text: str, swagger_tags: list[str] = None
) -> list[dict]:
    """AI 影响分析：需求变更文本 → 受影响的 Flow + Steps。

    1. 先用 LLM 分析需求文本，判断它会影响哪些 Swagger tag/接口路径
    2. 在 FlowStepDB 里按 path 或 tags 做模糊匹配
    3. 返回 [{flow_id, flow_name, step_ids: [...], reason: "..."}]

    如果 LLM 调用失败，降级为纯关键词匹配。
    """
    swagger_tags = swagger_tags or []

    # 1. LLM 分析受影响的 tag/keyword
    affected_items: list[dict] = []
    llm_ok = False
    try:
        system_prompt = "你是资深测试工程师，擅长分析需求变更对接口的影响。"
        if swagger_tags:
            tags_str = "\n".join(f"- {t}" for t in swagger_tags)
            prompt = (
                "以下需求变更可能影响哪些接口？请从给定的 Swagger tag 列表中选出受影响的，"
                "并说明原因。\n\n"
                f"【Swagger tag 列表】\n{tags_str}\n\n"
                f"【需求变更】\n{requirement_text}\n\n"
                '返回 JSON 数组，格式：[{"tag": "tag名", "reason": "影响原因"}]，只返回 JSON。'
            )
        else:
            prompt = (
                "从以下需求变更中提取可能受影响的接口关键词"
                "（中文功能名/英文路径片段）。\n\n"
                f"【需求变更】\n{requirement_text}\n\n"
                '返回 JSON 数组，格式：[{"keyword": "关键词", "reason": "影响原因"}]，只返回 JSON。'
            )

        content = _call_llm(prompt, system_prompt)
        affected_items = _parse_llm_json_array(content)
        llm_ok = True
    except Exception as e:
        logger.warning("[impact_analysis] LLM 调用失败，降级为关键词匹配：%s", e)
        affected_items = []

    # 2. 降级：从需求文本提取关键词
    if not llm_ok or not affected_items:
        keywords = _extract_keywords(requirement_text)
        affected_items = [
            {"keyword": kw, "reason": "关键词匹配（LLM 降级）"}
            for kw in keywords
        ]

    # 3. 在 FlowStepDB 里匹配
    with SessionLocal() as session:
        all_steps = session.exec(select(FlowStepDB)).all()

    # flow_id -> {flow_name, step_ids, reasons}
    flow_map: dict[str, dict] = {}

    for item in affected_items:
        tag_or_keyword = item.get("tag") or item.get("keyword") or ""
        reason = item.get("reason", "")
        if not tag_or_keyword:
            continue

        kw_lower = tag_or_keyword.lower()
        for step in all_steps:
            tags = _parse_json(step.tags_json, [])
            matched = False
            # 精确匹配 Swagger tag
            if swagger_tags and tag_or_keyword in tags:
                matched = True
            # 模糊匹配 path
            if kw_lower in step.path.lower():
                matched = True
            # 模糊匹配 name
            if tag_or_keyword in step.name:
                matched = True

            if matched:
                if step.flow_id not in flow_map:
                    flow_map[step.flow_id] = {
                        "flow_name": "",
                        "step_ids": [],
                        "reasons": [],
                    }
                if step.step_id not in flow_map[step.flow_id]["step_ids"]:
                    flow_map[step.flow_id]["step_ids"].append(step.step_id)
                if reason and reason not in flow_map[step.flow_id]["reasons"]:
                    flow_map[step.flow_id]["reasons"].append(reason)

    # 4. 查 flow_name
    if flow_map:
        with SessionLocal() as session:
            flow_ids = list(flow_map.keys())
            stmt = select(FlowDB).where(FlowDB.flow_id.in_(flow_ids))
            for db in session.exec(stmt).all():
                if db.flow_id in flow_map:
                    flow_map[db.flow_id]["flow_name"] = db.name

    # 5. 组装结果
    results = []
    for flow_id, info in flow_map.items():
        results.append({
            "flow_id": flow_id,
            "flow_name": info["flow_name"],
            "step_ids": info["step_ids"],
            "reason": "; ".join(info["reasons"]) if info["reasons"] else "",
        })

    return results
