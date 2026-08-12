"""FastAPI 应用入口。

启动后访问：
- 首页：http://localhost:8000
- API文档：http://localhost:8000/docs
"""

import asyncio
import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from app.core.logging_config import setup_logging
from app.services.page_sessions import page_session_manager
from config import settings

logger = logging.getLogger(__name__)


async def _session_cleanup_loop():
    """后台任务：每 5 分钟扫描一次，关闭 30 分钟无活动的页面会话。

    防止用户关闭页面后浏览器进程永久驻留（内存泄漏）。
    """
    while True:
        await asyncio.sleep(300)
        try:
            removed = await page_session_manager.cleanup_expired()
            if removed:
                logger.info("[会话清理] 关闭 %d 个超时页面会话", removed)
        except Exception as e:
            logger.error("[会话清理] 异常: %s", e)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """应用生命周期：启动时初始化数据库，关闭时清理资源。"""
    from app.db.database import init_db

    setup_logging()

    init_db()
    logger.info("[启动] 数据库已初始化: %s", settings.db_file)

    # 注册静态文件服务（Excel 报告下载用）
    data_dir = Path(settings.project_root) / settings.data_dir
    data_dir.mkdir(parents=True, exist_ok=True)
    app.mount("/files/data", StaticFiles(directory=str(data_dir)), name="static")

    # 注册前端页面静态资源（quickstart.html 等）
    static_dir = Path(settings.project_root) / "app" / "static"
    static_dir.mkdir(parents=True, exist_ok=True)
    app.mount("/static", StaticFiles(directory=str(static_dir)), name="frontend")

    # 启动页面会话定期清理任务
    cleanup_task = asyncio.create_task(_session_cleanup_loop())

    yield

    # 停止清理任务并关闭所有页面会话（防止孤儿浏览器进程）
    cleanup_task.cancel()
    await page_session_manager.close_all()
    logger.info("[关闭] 服务已停止")


app = FastAPI(
    title="AI测试效能平台",
    description="用AI工具赋能测试流程，提升测试效率",
    version="1.1.0",
    lifespan=lifespan,
)

# CORS 配置：allow_origins=["*"] 与 allow_credentials=True 在规范中互斥
# （浏览器会拒绝该组合下带凭证的请求）。本服务 API 不使用 cookie 鉴权，
# 关闭 credentials 即可合法放开任意来源。
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/")
async def root():
    """首页直接跳转到主操作界面 /quickstart。

    整个平台的主界面在 /quickstart（HTML 页面），用户所有操作都在浏览器里完成。
    想要程序化获取平台信息，用 /api/info。
    """
    from fastapi.responses import RedirectResponse
    return RedirectResponse(url="/quickstart")


@app.get("/api/info")
async def api_info():
    """程序化接口：返回平台版本和可用功能列表。"""
    return {
        "name": "AI测试效能平台",
        "version": "1.1.0",
        "docs": "/docs",
        "quickstart": "/quickstart",
        "description": "用AI工具赋能测试流程，提升测试效率",
        "tip": "新手请直接打开 /quickstart 页面，所有配置在浏览器里填，5 分钟跑通完整测试流程",
        "available_features": {
            "v0.1.0": "测试用例自动生成",
            "v0.2.0": "pytest接口脚本自动生成",
            "v0.3.0": "pytest脚本执行+结果收集",
            "v0.4.0": "失败分析Agent（按执行任务+按文本双入口）",
            "v0.5.0": "报告生成Agent（HTML报告+风险评估+改进建议）",
            "v0.6.0": "LangGraph多Agent编排（端到端一站式）",
            "v0.7.0": "LLM可观测性（监控+成本统计+告警）",
            "v0.8.0": "一站式快速开始页面（前端配置+一键执行）",
            "v0.9.0": "业务链路测试（步骤串联+变量传递+链路断言+Diff+向导+AI影响分析）",
            "v1.0.0": "页面分析模式（Playwright浏览器自动化+元素识别+智能填充+接口抓取）",
            "v1.1.0": "Word测试报告生成（含操作截图+测试汇总）",
            "apis": [
                {
                    "version": "v0.1.0",
                    "method": "POST",
                    "path": "/api/testcases/generate",
                    "desc": "上传需求文档(docx/md/txt) → 生成测试用例",
                },
                {
                    "version": "v0.1.0",
                    "method": "POST",
                    "path": "/api/testcases/generate/text",
                    "desc": "直接传需求文本 → 生成测试用例",
                },
                {
                    "version": "v0.2.0",
                    "method": "POST",
                    "path": "/api/scripts/generate",
                    "desc": "上传 Swagger JSON → 生成 pytest 接口脚本",
                },
                {
                    "version": "v0.2.0",
                    "method": "POST",
                    "path": "/api/scripts/generate/json",
                    "desc": "直接传 Swagger JSON → 生成 pytest 脚本",
                },
                {
                    "version": "v0.2.0",
                    "method": "GET",
                    "path": "/api/scripts/{task_id}",
                    "desc": "查询脚本任务详情（含脚本预览）",
                },
                {
                    "version": "v0.2.0",
                    "method": "GET",
                    "path": "/api/scripts/{task_id}/download",
                    "desc": "下载脚本 zip 包（含 conftest + requirements）",
                },
                {
                    "version": "v0.3.0",
                    "method": "POST",
                    "path": "/api/execute/pytest",
                    "desc": "执行 pytest 脚本，返回通过/失败统计",
                },
                {
                    "version": "v0.3.0",
                    "method": "GET",
                    "path": "/api/execute/{task_id}",
                    "desc": "查询执行结果详情（含失败用例+stdout预览）",
                },
                {
                    "version": "v0.3.0",
                    "method": "GET",
                    "path": "/api/execute",
                    "desc": "分页查询执行历史",
                },
                {
                    "version": "v0.4.0",
                    "method": "POST",
                    "path": "/api/analysis/execution",
                    "desc": "按执行任务ID做失败分析（根因+修复建议+严重程度）",
                },
                {
                    "version": "v0.4.0",
                    "method": "POST",
                    "path": "/api/analysis/text",
                    "desc": "按原始失败文本做分析（独立入口）",
                },
                {
                    "version": "v0.4.0",
                    "method": "GET",
                    "path": "/api/analysis/{task_id}",
                    "desc": "查询分析任务详情（含逐条分析结果+摘要）",
                },
                {
                    "version": "v0.4.0",
                    "method": "GET",
                    "path": "/api/analysis",
                    "desc": "分页查询分析历史",
                },
                {
                    "version": "v0.5.0",
                    "method": "POST",
                    "path": "/api/reports/execution",
                    "desc": "按执行任务ID生成HTML测试报告（含风险评估+改进建议）",
                },
                {
                    "version": "v0.5.0",
                    "method": "POST",
                    "path": "/api/reports/text",
                    "desc": "按原始结果文本生成HTML测试报告（独立入口）",
                },
                {
                    "version": "v0.5.0",
                    "method": "GET",
                    "path": "/api/reports/{task_id}",
                    "desc": "查询报告任务详情（含统计+风险评估+失败分析）",
                },
                {
                    "version": "v0.5.0",
                    "method": "GET",
                    "path": "/api/reports",
                    "desc": "分页查询报告历史",
                },
                {
                    "version": "v0.6.0",
                    "method": "POST",
                    "path": "/api/orchestration/run",
                    "desc": "端到端一站式编排（用例→脚本→执行→分析→报告）",
                },
                {
                    "version": "v0.6.0",
                    "method": "GET",
                    "path": "/api/orchestration/{task_id}",
                    "desc": "查询编排任务详情（各子任务ID+统计+HTML报告URL）",
                },
                {
                    "version": "v0.6.0",
                    "method": "GET",
                    "path": "/api/orchestration",
                    "desc": "分页查询端到端编排历史",
                },
                {
                    "version": "v0.7.0",
                    "method": "GET",
                    "path": "/api/observability/stats",
                    "desc": "LLM调用统计（总览+多维+告警）",
                },
                {
                    "version": "v0.7.0",
                    "method": "GET",
                    "path": "/api/observability/records",
                    "desc": "LLM调用记录查询（支持Agent/成功状态过滤）",
                },
                {
                    "version": "v0.7.0",
                    "method": "GET",
                    "path": "/api/observability/memory",
                    "desc": "内存版快速统计（不查DB）",
                },
                {
                    "version": "v0.7.0",
                    "method": "POST",
                    "path": "/api/observability/clear",
                    "desc": "清空内存调用记录",
                },
                {
                    "version": "v0.8.0",
                    "method": "GET",
                    "path": "/quickstart",
                    "desc": "一站式快速开始页面（浏览器里填配置+一键执行）",
                },
                {
                    "version": "v0.8.0",
                    "method": "GET",
                    "path": "/api/quickstart/load",
                    "desc": "读取当前所有企业配置（auth/environments/assertions）",
                },
                {
                    "version": "v0.8.0",
                    "method": "POST",
                    "path": "/api/quickstart/save",
                    "desc": "把前端表单保存到 config/*.yaml",
                },
                {
                    "version": "v0.8.0",
                    "method": "POST",
                    "path": "/api/quickstart/run",
                    "desc": "一站式执行：需求+Swagger+配置一次性提交，跑完整编排",
                },
                {
                    "version": "v0.8.0",
                    "method": "GET",
                    "path": "/api/quickstart/templates",
                    "desc": "返回 3 套企业模板配置",
                },
            ],
        },
        "planned": [
            "v1.0.0: 正式版（完整文档+Docker优化）",
        ],
    }


@app.get("/health")
async def health():
    """健康检查。"""
    return {"status": "ok"}


@app.get("/quickstart")
async def quickstart_page():
    """一站式快速开始页面入口。

    直接返回 app/static/quickstart.html，让用户在浏览器里就能完成所有配置并执行测试。
    """
    from fastapi.responses import FileResponse

    html_path = Path(settings.project_root) / "app" / "static" / "quickstart.html"
    return FileResponse(str(html_path), media_type="text/html")


# ---------- 已启用路由 ----------
from app.api import analysis, execute, flow, guide, observability, orchestration, page, quickstart, report, script, testcase
from app.api import settings as settings_api

app.include_router(testcase.router, prefix="/api/testcases", tags=["测试用例-v0.1.0"])
app.include_router(script.router, prefix="/api/scripts", tags=["接口脚本-v0.2.0"])
app.include_router(execute.router, prefix="/api/execute", tags=["测试执行-v0.3.0"])
app.include_router(analysis.router, prefix="/api/analysis", tags=["失败分析-v0.4.0"])
app.include_router(report.router, prefix="/api/reports", tags=["测试报告-v0.5.0"])
app.include_router(orchestration.router, prefix="/api/orchestration", tags=["多Agent编排-v0.6.0"])
app.include_router(observability.router, prefix="/api/observability", tags=["LLM可观测性-v0.7.0"])
app.include_router(quickstart.router, prefix="/api/quickstart", tags=["一站式快速开始-v0.8.0"])
app.include_router(flow.router, prefix="/api/flow", tags=["业务链路-v0.9.0"])
app.include_router(guide.router, prefix="/api/guide", tags=["智能向导"])
app.include_router(page.router, prefix="/api/page", tags=["页面感知"])
app.include_router(settings_api.router, prefix="/api/settings", tags=["系统设置"])

# ---------- 规划中（后续版本） ----------
# v1.0.0: 正式版（完整文档+Docker优化）
