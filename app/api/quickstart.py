"""一站式快速开始 API（v0.7.0+）。

提供：
- GET  /api/config/load           读取当前所有企业配置（auth/environments/assertions）
- POST /api/config/save           把前端表单保存到 yaml 文件
- POST /api/quickstart/run        一次性接收「需求+Swagger+所有配置」并执行
- GET  /api/quickstart/templates  返回 3 套企业模板配置

目标：让用户在前端页面就能跑通完整测试，不用改 yaml 文件。
"""

import json
import logging
from pathlib import Path
from typing import Any, Optional

import yaml
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from config import settings

logger = logging.getLogger(__name__)

router = APIRouter()


# ---------- 数据模型 ----------

class AuthConfigModel(BaseModel):
    """鉴权配置（前端表单结构）。"""
    enabled: bool = False
    type: str = "bearer"  # bearer / api_key / cookie / basic
    # bearer
    bearer_source: str = "static"  # static / env / login
    bearer_token: str = ""
    bearer_env_var: str = "TEST_AUTH_TOKEN"
    login_url: str = ""
    login_method: str = "POST"
    login_body: Any = Field(default_factory=dict)
    login_token_path: str = "data.token"
    # api_key
    api_key_header: str = "X-API-Key"
    api_key_value: str = ""
    # cookie
    cookie_str: str = ""
    # basic
    basic_username: str = ""
    basic_password: str = ""
    # 豁免路径
    exclude_paths: list[str] = Field(default_factory=list)


class EnvironmentModel(BaseModel):
    """单个环境配置。"""
    name: str
    base_url: str
    description: str = ""
    read_only: bool = False
    test_data: Any = Field(default_factory=dict)
    env_vars: Any = Field(default_factory=dict)


class EnvironmentsConfigModel(BaseModel):
    """环境隔离配置。"""
    default_env: str = "dev"
    environments: list[EnvironmentModel] = Field(default_factory=list)


class AssertionFieldModel(BaseModel):
    """单个字段断言。"""
    path: str = ""
    type: str = ""
    min: Optional[float] = None
    max: Optional[float] = None
    enum: list = Field(default_factory=list)
    description: str = ""


class AssertionPathRuleModel(BaseModel):
    """路径匹配的断言规则。"""
    path_pattern: str = ""
    method: str = ""
    assertions: list[AssertionFieldModel] = Field(default_factory=list)


class ResponseSchemaFieldModel(BaseModel):
    """通用响应结构字段。"""
    path: str = ""
    type: str = ""
    description: str = ""


class AssertionsConfigModel(BaseModel):
    """断言配置。"""
    enabled: bool = False
    max_response_time: float = 3.0
    success_codes_default: list[int] = Field(default_factory=lambda: [200, 201, 204])
    success_codes_by_method: dict[str, list[int]] = Field(default_factory=dict)
    field_assertions: list[AssertionPathRuleModel] = Field(default_factory=list)
    response_schema_enabled: bool = False
    response_schema_fields: list[ResponseSchemaFieldModel] = Field(default_factory=list)


class AllConfigModel(BaseModel):
    """前端配置根模型：包含 3 套配置。"""
    auth: AuthConfigModel
    environments: EnvironmentsConfigModel
    assertions: AssertionsConfigModel


class QuickstartRunRequest(BaseModel):
    """一站式执行请求：前端表单全部内容 + 需求 + Swagger。"""
    # 测试基本信息
    title: str = Field(default="快速测试", description="报告标题")
    requirement_text: str = Field(description="需求文本")
    swagger: dict = Field(description="Swagger/OpenAPI JSON 对象")

    # 执行控制
    execute: bool = Field(default=True, description="是否真的执行脚本")
    environment: str = Field(default="dev", description="用哪套环境（dev/test/...）")
    base_url: str = Field(default="", description="被测服务地址（为空时用环境的 base_url）")

    # 三套配置（直接传，不读 yaml）
    auth: Optional[AuthConfigModel] = None
    environments: Optional[EnvironmentsConfigModel] = None
    assertions: Optional[AssertionsConfigModel] = None

    # 是否把传过来的配置同步保存到 yaml 文件
    save_config: bool = Field(default=False, description="是否把配置保存到 yaml 文件")


# ---------- 配置读写：yaml <-> 模型 ----------

def _config_dir() -> Path:
    return settings.project_root / "config"


def load_all_config() -> AllConfigModel:
    """从 yaml 文件读取所有配置，返回给前端。"""
    cfg_dir = _config_dir()
    return AllConfigModel(
        auth=_load_auth_yaml(cfg_dir / "auth.yaml"),
        environments=_load_env_yaml(cfg_dir / "environments.yaml"),
        assertions=_load_assertions_yaml(cfg_dir / "assertions.yaml"),
    )


def _load_auth_yaml(path: Path) -> AuthConfigModel:
    if not path.exists():
        return AuthConfigModel()
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    except Exception:
        return AuthConfigModel()
    bearer = data.get("bearer", {}) or {}
    login = bearer.get("login", {}) or {}
    api_key = data.get("api_key", {}) or {}
    cookie = data.get("cookie", {}) or {}
    basic = data.get("basic", {}) or {}
    return AuthConfigModel(
        enabled=bool(data.get("enabled", False)),
        type=data.get("type", "bearer"),
        bearer_source=bearer.get("source", "static"),
        bearer_token=bearer.get("token", ""),
        bearer_env_var=bearer.get("env_var", "TEST_AUTH_TOKEN"),
        login_url=login.get("url", ""),
        login_method=login.get("method", "POST"),
        login_body=login.get("body", {}),
        login_token_path=login.get("token_path", "data.token"),
        api_key_header=api_key.get("header_name", "X-API-Key"),
        api_key_value=api_key.get("key", ""),
        cookie_str=cookie.get("cookie_str", ""),
        basic_username=basic.get("username", ""),
        basic_password=basic.get("password", ""),
        exclude_paths=data.get("exclude_paths", []) or [],
    )


def _load_env_yaml(path: Path) -> EnvironmentsConfigModel:
    if not path.exists():
        return EnvironmentsConfigModel(
            default_env="dev",
            environments=[EnvironmentModel(name="dev", base_url="http://localhost:8000", description="开发环境")],
        )
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    except Exception:
        data = {}
    envs: list[EnvironmentModel] = []
    for name, cfg in (data.get("environments") or {}).items():
        cfg = cfg or {}
        envs.append(EnvironmentModel(
            name=name,
            base_url=cfg.get("base_url", ""),
            description=cfg.get("description", ""),
            read_only=bool(cfg.get("read_only", False)),
            test_data=cfg.get("test_data", {}) or {},
            env_vars=cfg.get("env_vars", {}) or {},
        ))
    return EnvironmentsConfigModel(
        default_env=data.get("default", "dev"),
        environments=envs,
    )


def _load_assertions_yaml(path: Path) -> AssertionsConfigModel:
    if not path.exists():
        return AssertionsConfigModel()
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    except Exception:
        return AssertionsConfigModel()

    sc = data.get("status_codes", {}) or {}
    by_method_raw = sc.get("by_method", {}) or {}
    by_method: dict[str, list[int]] = {}
    for method, cfg in by_method_raw.items():
        by_method[method.upper()] = list(cfg.get("success", []))

    path_rules: list[AssertionPathRuleModel] = []
    for item in data.get("field_assertions", []) or []:
        fields = [
            AssertionFieldModel(
                path=a.get("path", ""),
                type=a.get("type", ""),
                min=a.get("min"),
                max=a.get("max"),
                enum=a.get("enum", []) or [],
                description=a.get("description", ""),
            )
            for a in item.get("assertions", []) or []
        ]
        path_rules.append(AssertionPathRuleModel(
            path_pattern=item.get("path_pattern", ""),
            method=item.get("method", ""),
            assertions=fields,
        ))

    rs = data.get("response_schema", {}) or {}
    rs_fields = [
        ResponseSchemaFieldModel(
            path=f.get("path", ""),
            type=f.get("type", ""),
            description=f.get("description", ""),
        )
        for f in rs.get("fields", []) or []
    ]

    return AssertionsConfigModel(
        enabled=bool(data.get("enabled", False)),
        max_response_time=float(data.get("max_response_time", 3)),
        success_codes_default=sc.get("default", {}).get("success", [200, 201, 204]) if isinstance(sc.get("default"), dict) else [200, 201, 204],
        success_codes_by_method=by_method,
        field_assertions=path_rules,
        response_schema_enabled=bool(rs.get("enabled", False)),
        response_schema_fields=rs_fields,
    )


def save_all_config(cfg: AllConfigModel) -> None:
    """把前端配置写回 yaml 文件。"""
    cfg_dir = _config_dir()
    cfg_dir.mkdir(parents=True, exist_ok=True)
    _save_auth_yaml(cfg_dir / "auth.yaml", cfg.auth)
    _save_env_yaml(cfg_dir / "environments.yaml", cfg.environments)
    _save_assertions_yaml(cfg_dir / "assertions.yaml", cfg.assertions)


def _save_auth_yaml(path: Path, auth: AuthConfigModel) -> None:
    data: dict[str, Any] = {
        "enabled": auth.enabled,
        "type": auth.type,
        "bearer": {
            "source": auth.bearer_source,
            "token": auth.bearer_token,
            "env_var": auth.bearer_env_var,
        },
        "api_key": {
            "header_name": auth.api_key_header,
            "key": auth.api_key_value,
        },
        "cookie": {"cookie_str": auth.cookie_str},
        "basic": {"username": auth.basic_username, "password": auth.basic_password},
        "exclude_paths": auth.exclude_paths,
    }
    if auth.bearer_source == "login":
        data["bearer"]["login"] = {
            "url": auth.login_url,
            "method": auth.login_method,
            "body": auth.login_body,
            "token_path": auth.login_token_path,
        }
    path.write_text(yaml.safe_dump(data, allow_unicode=True, sort_keys=False), encoding="utf-8")


def _save_env_yaml(path: Path, envs: EnvironmentsConfigModel) -> None:
    data: dict[str, Any] = {
        "default": envs.default_env,
        "environments": {},
    }
    for env in envs.environments:
        data["environments"][env.name] = {
            "base_url": env.base_url,
            "description": env.description,
            "read_only": env.read_only,
            "test_data": env.test_data,
            "env_vars": env.env_vars,
        }
    path.write_text(yaml.safe_dump(data, allow_unicode=True, sort_keys=False), encoding="utf-8")


def _save_assertions_yaml(path: Path, a: AssertionsConfigModel) -> None:
    by_method: dict[str, dict[str, list[int]]] = {}
    for method, codes in a.success_codes_by_method.items():
        by_method[method.upper()] = {"success": list(codes)}

    data: dict[str, Any] = {
        "enabled": a.enabled,
        "max_response_time": a.max_response_time,
        "status_codes": {
            "default": {"success": a.success_codes_default},
            "by_method": by_method,
        },
        "field_assertions": [
            {
                "path_pattern": r.path_pattern,
                "method": r.method,
                "assertions": [
                    {
                        "path": f.path,
                        "type": f.type,
                        **({"min": f.min} if f.min is not None else {}),
                        **({"max": f.max} if f.max is not None else {}),
                        **({"enum": list(f.enum)} if f.enum else {}),
                        "description": f.description,
                    }
                    for f in r.assertions
                ],
            }
            for r in a.field_assertions
        ],
        "response_schema": {
            "enabled": a.response_schema_enabled,
            "fields": [
                {"path": f.path, "type": f.type, "description": f.description}
                for f in a.response_schema_fields
            ],
        },
    }
    path.write_text(yaml.safe_dump(data, allow_unicode=True, sort_keys=False), encoding="utf-8")


# ---------- 把临时配置应用到全局单例 ----------

def _apply_runtime_config(req: QuickstartRunRequest) -> None:
    """把请求里的配置临时应用到 enterprise_config 全局单例，本次执行生效。

    这样不用改 yaml 文件也能让 script_agent 用上前端传来的配置。
    """
    from app.core import enterprise_config
    from app.core.enterprise_config import (
        AuthConfig,
        AssertionsConfig,
        EnvironmentConfig,
        EnvironmentsConfig,
        FieldAssertion,
        PathAssertionRule,
    )

    # 鉴权
    if req.auth:
        a = req.auth
        enterprise_config.enterprise_config.auth = AuthConfig(
            enabled=a.enabled,
            auth_type=a.type,
            bearer_source=a.bearer_source,
            bearer_token=a.bearer_token,
            bearer_env_var=a.bearer_env_var,
            login_url=a.login_url,
            login_method=a.login_method,
            login_body=a.login_body,
            login_token_path=a.login_token_path,
            api_key_header=a.api_key_header,
            api_key_value=a.api_key_value,
            cookie_str=a.cookie_str,
            basic_username=a.basic_username,
            basic_password=a.basic_password,
            exclude_paths=a.exclude_paths,
        )

    # 环境
    if req.environments:
        envs: dict[str, EnvironmentConfig] = {}
        for env in req.environments.environments:
            envs[env.name] = EnvironmentConfig(
                name=env.name,
                base_url=env.base_url,
                description=env.description,
                read_only=env.read_only,
                test_data=env.test_data,
                env_vars=env.env_vars,
            )
        enterprise_config.enterprise_config.environments = EnvironmentsConfig(
            default_env=req.environments.default_env,
            environments=envs,
        )

    # 断言
    if req.assertions:
        a = req.assertions
        path_rules: list[PathAssertionRule] = []
        for r in a.field_assertions:
            fields = [
                FieldAssertion(
                    path=f.path,
                    type=f.type,
                    min=f.min,
                    max=f.max,
                    enum=list(f.enum),
                    description=f.description,
                )
                for f in r.assertions
            ]
            path_rules.append(PathAssertionRule(
                path_pattern=r.path_pattern,
                method=r.method,
                assertions=fields,
            ))
        enterprise_config.enterprise_config.assertions = AssertionsConfig(
            enabled=a.enabled,
            max_response_time=a.max_response_time,
            success_codes={"default": a.success_codes_default, **{k.upper(): v for k, v in a.success_codes_by_method.items()}},
            path_rules=path_rules,
            response_schema_enabled=a.response_schema_enabled,
            response_schema_fields=[
                FieldAssertion(path=f.path, type=f.type, description=f.description)
                for f in a.response_schema_fields
            ],
        )

    enterprise_config.enterprise_config._loaded = True


# ---------- API 接口 ----------

@router.get("/load", response_model=AllConfigModel)
async def get_config():
    """读取当前 yaml 文件里的所有配置，返回给前端表单。"""
    return load_all_config()


@router.post("/save")
async def save_config(cfg: AllConfigModel):
    """把前端配置保存到 yaml 文件。"""
    try:
        save_all_config(cfg)
        # 让全局单例重新加载
        from app.core.enterprise_config import enterprise_config
        enterprise_config._loaded = False
        enterprise_config.ensure_loaded()
        return {"status": "ok", "message": "配置已保存到 config/*.yaml"}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"保存失败：{e}")


@router.post("/run")
async def quickstart_run(req: QuickstartRunRequest):
    """一站式执行：前端表单一次性提交所有内容，直接跑完整编排。

    流程：
    1. 把前端传来的鉴权/环境/断言配置临时应用到 enterprise_config 单例
    2. 如果 save_config=True，同时保存到 yaml 文件
    3. 解析 base_url：优先用请求里的，为空时用环境配置里的
    4. 调用 orchestration_service.run_end_to_end 执行完整流程
    """
    if not req.requirement_text or not req.requirement_text.strip():
        raise HTTPException(status_code=422, detail="requirement_text 不能为空")
    if not req.swagger:
        raise HTTPException(status_code=422, detail="swagger 不能为空")

    # 1. 应用临时配置
    _apply_runtime_config(req)

    # 2. 可选保存到 yaml
    if req.save_config and req.auth and req.environments and req.assertions:
        try:
            save_all_config(AllConfigModel(
                auth=req.auth,
                environments=req.environments,
                assertions=req.assertions,
            ))
        except Exception as e:
            # 保存失败不阻塞执行
            logger.warning("[quickstart] 配置保存失败（不阻塞执行）：%s", e)

    # 3. 解析 base_url
    from app.core.enterprise_config import enterprise_config
    effective_base_url = req.base_url
    if not effective_base_url and req.environment:
        env_cfg = enterprise_config.environments.get(req.environment)
        effective_base_url = env_cfg.base_url
    if not effective_base_url:
        effective_base_url = "http://localhost:8000"

    # 4. 环境只读保护
    execute = req.execute
    if req.environment:
        env_cfg = enterprise_config.environments.get(req.environment)
        if env_cfg.read_only and execute:
            execute = False  # 只读环境强制不执行

    # 5. 调用编排服务
    from app.models.schemas import OrchestrationRequest
    from app.services import orchestration_service

    orch_req = OrchestrationRequest(
        requirement_text=req.requirement_text,
        swagger=req.swagger,
        base_url=effective_base_url,
        execute=execute,
        title=req.title or "快速测试",
    )
    # orchestration_service 内部会调 script_agent，script_agent 会读 enterprise_config 单例
    # 这里指定环境名让 script_agent 用对应环境的 base_url
    # 注意：orchestration_service.run_end_to_end 不接受 environment 参数，
    # 我们通过 enterprise_config.environments.default_env 间接控制
    if req.environment:
        enterprise_config.environments.default_env = req.environment

    try:
        resp = orchestration_service.run_end_to_end(orch_req)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"执行失败：{e}")

    # 6. 在响应里附加 base_url 和 execute 信息，方便前端展示
    result = resp.model_dump() if hasattr(resp, "model_dump") else dict(resp)
    result["effective_base_url"] = effective_base_url
    result["actual_executed"] = execute
    result["environment"] = req.environment
    return result


@router.get("/templates")
async def list_templates():
    """返回 3 套企业模板的配置，供前端「一键加载模板」。"""
    templates_dir = _config_dir() / "templates"
    result: dict[str, dict] = {}
    if not templates_dir.exists():
        return {"templates": {}}

    for tpl_name in ["ecommerce", "internal-oa", "open-platform"]:
        tpl_dir = templates_dir / tpl_name
        if not tpl_dir.exists():
            continue
        try:
            result[tpl_name] = {
                "auth": _load_auth_yaml(tpl_dir / "auth.yaml").model_dump(),
                "environments": _load_env_yaml(tpl_dir / "environments.yaml").model_dump(),
                "assertions": _load_assertions_yaml(tpl_dir / "assertions.yaml").model_dump(),
            }
        except Exception as e:
            result[tpl_name] = {"error": f"加载失败：{e}"}

    return {"templates": result}


# ==========================================
# 配置方案管理（Profiles）：用户可保存多套命名方案
# ==========================================

class ProfileModel(BaseModel):
    """单个配置方案。"""
    name: str = Field(description="方案名称，唯一标识")
    description: str = ""
    auth: AuthConfigModel
    environments: EnvironmentsConfigModel
    assertions: AssertionsConfigModel


class ProfileListItem(BaseModel):
    """方案列表项（不含完整配置，用于前端展示）。"""
    name: str
    description: str
    updated_at: str


def _profiles_file() -> Path:
    return _config_dir() / "profiles.yaml"


def _read_profiles() -> dict:
    """读取 profiles.yaml，文件不存在返回空 dict。"""
    f = _profiles_file()
    if not f.exists():
        return {}
    try:
        with f.open("r", encoding="utf-8") as fp:
            data = yaml.safe_load(fp)
        return data or {}
    except Exception as e:
        logger.warning("[profiles] 读取失败：%s", e)
        return {}


def _write_profiles(data: dict) -> None:
    """写入 profiles.yaml。"""
    f = _profiles_file()
    f.parent.mkdir(parents=True, exist_ok=True)
    with f.open("w", encoding="utf-8") as fp:
        yaml.safe_dump(data, fp, allow_unicode=True, sort_keys=False)


@router.get("/profiles", response_model=list[ProfileListItem])
async def list_profiles():
    """列出所有已保存的配置方案。"""
    raw = _read_profiles()
    items: list[ProfileListItem] = []
    for name, cfg in raw.items():
        cfg = cfg or {}
        items.append(ProfileListItem(
            name=name,
            description=cfg.get("description", ""),
            updated_at=str(cfg.get("updated_at", "")),
        ))
    items.sort(key=lambda x: x.updated_at, reverse=True)
    return items


@router.get("/profiles/{name}", response_model=ProfileModel)
async def get_profile(name: str):
    """按名称加载单个配置方案的完整内容。"""
    raw = _read_profiles()
    if name not in raw:
        raise HTTPException(status_code=404, detail=f"方案「{name}」不存在")
    cfg = raw[name] or {}
    auth = AuthConfigModel(**(cfg.get("auth") or {}))
    env = EnvironmentsConfigModel(**(cfg.get("environments") or {}))
    ass = AssertionsConfigModel(**(cfg.get("assertions") or {}))
    return ProfileModel(
        name=name,
        description=cfg.get("description", ""),
        auth=auth,
        environments=env,
        assertions=ass,
    )


@router.post("/profiles/{name}")
async def save_profile(name: str, cfg: AllConfigModel, description: str = ""):
    """保存/覆盖一个配置方案。"""
    if not name or not name.strip():
        raise HTTPException(status_code=422, detail="方案名不能为空")
    from datetime import datetime
    raw = _read_profiles()
    raw[name.strip()] = {
        "description": description,
        "auth": cfg.auth.model_dump(),
        "environments": cfg.environments.model_dump(),
        "assertions": cfg.assertions.model_dump(),
        "updated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    }
    _write_profiles(raw)
    return {"status": "ok", "message": f"方案「{name.strip()}」已保存"}


@router.delete("/profiles/{name}")
async def delete_profile(name: str):
    """删除一个配置方案。"""
    raw = _read_profiles()
    if name not in raw:
        raise HTTPException(status_code=404, detail=f"方案「{name}」不存在")
    del raw[name]
    _write_profiles(raw)
    return {"status": "ok", "message": f"方案「{name}」已删除"}
