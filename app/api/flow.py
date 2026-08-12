"""Flow 业务链路 API 路由（v0.9.0）。"""

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field
from typing import Any

from app.services import flow_service

router = APIRouter()


# ---------- 请求模型 ----------

class CreateFlowRequest(BaseModel):
    name: str
    industry: str = "通用"
    description: str = ""
    steps: list[dict] = Field(default_factory=list)
    link_asserts: list[dict] = Field(default_factory=list)
    tags: list[str] = Field(default_factory=list)
    base_url_override: str = ""
    auth_profile: str = ""

class UpdateFlowRequest(BaseModel):
    name: str | None = None
    industry: str | None = None
    description: str | None = None
    steps: list[dict] | None = None
    link_asserts: list[dict] | None = None
    tags: list[str] | None = None
    base_url_override: str | None = None
    auth_profile: str | None = None

class CloneFlowRequest(BaseModel):
    new_name: str

class RunFlowRequest(BaseModel):
    environment: str = "dev"
    version_label: str = ""

class CreateDiffRequest(BaseModel):
    base_run_id: str
    target_run_id: str

class ImpactAnalysisRequest(BaseModel):
    requirement_text: str
    swagger_tags: list[str] = Field(default_factory=list)


# ---------- 模板 ----------

@router.get("/templates")
async def list_templates():
    """返回内置模板列表。"""
    # 调用 flow_service.list_flows(industry=..., ) 过滤 is_builtin_template=True
    # 或者直接返回所有 builtin 的 flow
    result = flow_service.list_flows(page=1, page_size=100)
    templates = [f for f in result.get("items", []) if f.get("is_builtin_template")]
    return {"templates": templates}

@router.post("/templates/load")
async def load_templates():
    """加载内置模板到数据库。"""
    count = flow_service.load_builtin_templates()
    return {"loaded": count}


# ---------- Flow CRUD ----------

@router.get("/flows")
async def list_flows(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    keyword: str = Query(""),
    industry: str = Query(""),
):
    return flow_service.list_flows(page=page, page_size=page_size, keyword=keyword, industry=industry)

@router.get("/flows/{flow_id}")
async def get_flow(flow_id: str):
    result = flow_service.get_flow(flow_id)
    if not result:
        raise HTTPException(status_code=404, detail=f"Flow {flow_id} 不存在")
    return result

@router.post("/flows")
async def create_flow(req: CreateFlowRequest):
    return flow_service.create_flow(
        name=req.name, industry=req.industry, description=req.description,
        steps=req.steps, link_asserts=req.link_asserts, tags=req.tags,
        base_url_override=req.base_url_override, auth_profile=req.auth_profile,
    )

@router.put("/flows/{flow_id}")
async def update_flow(flow_id: str, req: UpdateFlowRequest):
    # 只传非 None 的字段
    kwargs = {k: v for k, v in req.model_dump().items() if v is not None}
    result = flow_service.update_flow(flow_id, **kwargs)
    if result is None:
        raise HTTPException(status_code=400, detail=f"Flow {flow_id} 不存在或为内置模板不可编辑")
    return result

@router.delete("/flows/{flow_id}")
async def delete_flow(flow_id: str):
    ok = flow_service.delete_flow(flow_id)
    if not ok:
        raise HTTPException(status_code=400, detail=f"Flow {flow_id} 不存在或为内置模板不可删除")
    return {"deleted": True}

@router.post("/flows/{flow_id}/clone")
async def clone_flow(flow_id: str, req: CloneFlowRequest):
    result = flow_service.clone_flow(flow_id, req.new_name)
    if not result:
        raise HTTPException(status_code=404, detail=f"Flow {flow_id} 不存在")
    return result


# ---------- FlowRun ----------

@router.get("/flows/{flow_id}/runs")
async def list_runs(
    flow_id: str,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
):
    return flow_service.list_runs(flow_id=flow_id, page=page, page_size=page_size)

@router.post("/flows/{flow_id}/runs")
async def run_flow(flow_id: str, req: RunFlowRequest):
    result = flow_service.run_flow(flow_id=flow_id, environment=req.environment, version_label=req.version_label)
    return result

@router.get("/runs/{run_id}")
async def get_run(run_id: str):
    result = flow_service.get_run(run_id)
    if not result:
        raise HTTPException(status_code=404, detail=f"Run {run_id} 不存在")
    return result


# ---------- FlowDiff ----------

@router.post("/diffs")
async def create_diff(req: CreateDiffRequest):
    result = flow_service.create_diff(base_run_id=req.base_run_id, target_run_id=req.target_run_id)
    if not result:
        raise HTTPException(status_code=400, detail="无法生成 Diff，请检查 run_id 是否存在")
    return result

@router.get("/diffs/{diff_id}")
async def get_diff(diff_id: str):
    result = flow_service.get_diff(diff_id)
    if not result:
        raise HTTPException(status_code=404, detail=f"Diff {diff_id} 不存在")
    return result


# ---------- AI 影响分析 ----------

@router.post("/impact-analysis")
async def impact_analysis(req: ImpactAnalysisRequest):
    result = flow_service.impact_analysis(requirement_text=req.requirement_text, swagger_tags=req.swagger_tags)
    return {"impacts": result}
