"""系统设置 API：LLM 接入配置。

- GET  /api/settings/llm       读取当前配置（API Key 脱敏返回）
- POST /api/settings/llm       保存配置到 .env 并热更新（无需重启进程）
- POST /api/settings/llm/test  用所填配置真实调用一次模型，验证连通性

统一返回格式：{"code": 0, "data": ..., "msg": ""}。
"""

import asyncio
import logging
import threading
import time
from pathlib import Path
from typing import Any, Literal

from fastapi import APIRouter
from pydantic import BaseModel, Field

from app.core.llm import PLACEHOLDER_KEYS, llm_router
from config import Settings, settings

logger = logging.getLogger(__name__)

router = APIRouter()

# .env 写入锁：避免并发保存时行替换交错
_env_lock = threading.Lock()

Provider = Literal["deepseek", "qwen", "zhipu", "kimi"]
_PROVIDERS: tuple[str, ...] = ("deepseek", "qwen", "zhipu", "kimi")


def _provider_defaults(provider: str) -> dict:
    """从 Settings 模型字段默认值取 base_url/model，避免硬编码重复。"""
    fields = Settings.model_fields
    return {
        "base_url": fields[f"{provider}_base_url"].default,
        "model": fields[f"{provider}_model"].default,
    }


def _mask_key(key: str) -> str:
    """API Key 脱敏：只留前 3 后 4，中间打码；短 key 全打码。"""
    if not key:
        return ""
    if len(key) <= 8:
        return "****"
    return f"{key[:3]}****{key[-4:]}"


def _current_key(provider: str) -> str:
    """读取 settings 单例中指定 provider 的 Key；占位符视为未配置返回空。"""
    key = getattr(settings, f"{provider}_api_key", "")
    return "" if key in PLACEHOLDER_KEYS else key


class LlmConfigIn(BaseModel):
    """LLM 配置入参。api_key 留空或带 **** 时保留已保存的 Key。"""

    provider: Provider = Field(description="模型提供方")
    api_key: str = Field(default="", description="API Key（留空/脱敏值表示不修改）")
    base_url: str = Field(default="", description="留空用该 provider 默认值")
    model: str = Field(default="", description="留空用该 provider 默认值")


def _resolve_config(req: LlmConfigIn) -> dict:
    """把入参补全为完整配置：空字段回落到已保存值/默认值。"""
    defaults = _provider_defaults(req.provider)
    key = req.api_key.strip()
    if not key or "****" in key:
        key = _current_key(req.provider)
    return {
        "api_key": key,
        "base_url": req.base_url.strip() or defaults["base_url"],
        "model": req.model.strip() or defaults["model"],
    }


def _update_env_file(updates: dict[str, str]) -> None:
    """按行更新 .env：存在的 KEY 原位替换，不存在追加到末尾。

    逐行处理以保留注释和其他配置项，不全量重写文件。
    """
    env_path = Path(settings.project_root) / ".env"
    lines: list[str] = []
    if env_path.exists():
        lines = env_path.read_text(encoding="utf-8").splitlines()

    remaining = dict(updates)
    for i, line in enumerate(lines):
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            continue
        key = stripped.split("=", 1)[0].strip()
        if key in remaining:
            lines[i] = f"{key}={remaining.pop(key)}"
    for key, value in remaining.items():
        lines.append(f"{key}={value}")

    env_path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _ok(data: Any) -> dict:
    return {"code": 0, "data": data, "msg": ""}


@router.get("/llm")
async def get_llm_settings():
    """读取当前 LLM 配置（Key 脱敏），供前端设置弹窗回显。"""
    provider = settings.llm_provider
    cfg = settings.get_llm_config()
    return _ok({
        "provider": provider,
        "base_url": cfg["base_url"],
        "model": cfg["model"],
        "api_key_masked": _mask_key(cfg["api_key"]),
        "configured": llm_router.is_configured(),
        "providers": {p: _provider_defaults(p) for p in _PROVIDERS},
    })


@router.post("/llm")
async def save_llm_settings(req: LlmConfigIn):
    """保存 LLM 配置：写 .env → 更新 settings 单例 → 热更新 llm_router。"""
    cfg = _resolve_config(req)
    provider = req.provider

    updates = {
        "LLM_PROVIDER": provider,
        f"{provider.upper()}_API_KEY": cfg["api_key"],
        f"{provider.upper()}_BASE_URL": cfg["base_url"],
        f"{provider.upper()}_MODEL": cfg["model"],
    }
    try:
        with _env_lock:
            _update_env_file(updates)
    except OSError as e:
        logger.error("[settings] .env 写入失败：%s", e)
        return {"code": 1, "data": None, "msg": f"配置文件写入失败：{e}"}

    # 热更新内存中的配置单例
    settings.llm_provider = provider
    setattr(settings, f"{provider}_api_key", cfg["api_key"])
    setattr(settings, f"{provider}_base_url", cfg["base_url"])
    setattr(settings, f"{provider}_model", cfg["model"])
    llm_router.reload()

    return _ok({
        "saved": True,
        "provider": provider,
        "model": cfg["model"],
        "configured": llm_router.is_configured(),
    })


@router.post("/llm/test")
async def test_llm_connection(req: LlmConfigIn):
    """用所填配置（Key 留空则用已保存的）真实调用一次模型验证连通性。"""
    cfg = _resolve_config(req)
    if not cfg["api_key"]:
        return _ok({"ok": False, "error": "未配置 API Key，请先填写"})

    def _invoke() -> tuple[str, float]:
        from langchain_core.messages import HumanMessage
        from langchain_openai import ChatOpenAI

        llm = ChatOpenAI(
            api_key=cfg["api_key"],
            base_url=cfg["base_url"],
            model=cfg["model"],
            temperature=0,
            max_tokens=16,
            timeout=30,
        )
        start = time.perf_counter()
        resp = llm.invoke([HumanMessage(content="ping，只回复 pong")])
        return str(resp.content), (time.perf_counter() - start) * 1000

    try:
        reply, latency_ms = await asyncio.to_thread(_invoke)
    except Exception as e:
        logger.warning("[settings] LLM 连接测试失败：%s", e)
        return _ok({"ok": False, "error": str(e)[:500]})

    return _ok({
        "ok": True,
        "latency_ms": round(latency_ms),
        "reply": reply[:100],
        "model": cfg["model"],
    })
