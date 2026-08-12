"""页面感知 API：打开页面、识别元素、填充表单、点击按钮、抓取请求、登录态管理、智能填充。"""

import json
import re
from datetime import datetime
from pathlib import Path
from typing import Dict, List

from fastapi import APIRouter
from pydantic import BaseModel

from app.services.page_analyzer import PageAnalyzer
from app.services.page_sessions import page_session_manager
from app.services.word_generator import WordTestCaseGenerator
from config import settings

router = APIRouter()


def _safe_resolve(base: Path, user_path: str) -> Path:
    """把用户输入的相对路径解析到 base 目录内，越界抛 ValueError。

    防御路径穿越：用户输入 ../../xxx 时 resolve 后会跳出 base，
    is_relative_to 检查不通过即拒绝。
    """
    target = (base / user_path).resolve()
    if not target.is_relative_to(base.resolve()):
        raise ValueError(f"路径越界: {user_path!r}")
    return target


class OpenPageRequest(BaseModel):
    url: str
    session_id: str = "default"


class FillFormRequest(BaseModel):
    session_id: str
    field_values: dict


class ClickButtonRequest(BaseModel):
    session_id: str
    button_selector: str


class SmartFillRequest(BaseModel):
    session_id: str
    requirement: str


class CaptureApiRequest(BaseModel):
    session_id: str
    button_selector: str


class CaptureScreenshotsRequest(BaseModel):
    """截图操作请求：按操作序列执行并截图"""

    session_id: str
    operations: List[Dict] = []  # [{"action": "fill"|"click", "selector": str, "value": str, "name": str}]


class GenerateWordRequest(BaseModel):
    session_id: str
    cases: List[Dict]  # 测试用例列表
    output_name: str = "测试用例报告"


@router.post("/open")
async def open_page(req: OpenPageRequest):
    """打开页面并分析元素。

    会话已存在时复用当前浏览器，只重新分析当前页面元素，
    避免重复启动浏览器（旧实例泄漏）和重新跳转导致已填充内容丢失。
    """
    session = page_session_manager.get(req.session_id)

    if session is None:
        analyzer = PageAnalyzer()
        try:
            # 有头/无头由 PAGE_BROWSER_HEADLESS 控制（登录流程需要有头浏览器）
            await analyzer.start_browser(headless=settings.page_browser_headless)
            result = await analyzer.open_page(req.url)
        except Exception as e:
            # 启动/打开失败时清理资源，避免泄漏半初始化的实例
            await analyzer.close()
            return {"code": 1, "data": None, "msg": f"打开页面失败：{e}"}
        page_session_manager.register(req.session_id, analyzer)
        return {"code": 0, "data": result, "msg": ""}

    # 会话复用：仅重新分析当前页面元素（不重新 goto）；加锁避免并发踩踏
    async with session.lock:
        try:
            result = {
                "title": await session.analyzer.page.title(),
                "url": session.analyzer.page.url,
                "elements": await session.analyzer.analyze_form_elements(),
            }
        except Exception as e:
            return {"code": 1, "data": None, "msg": f"分析页面元素失败：{e}"}
    return {"code": 0, "data": result, "msg": ""}


@router.post("/fill")
async def fill_form(req: FillFormRequest):
    """填充表单。逐字段返回成功/失败明细。"""
    session = page_session_manager.get(req.session_id)
    if not session:
        return {"code": 1, "data": None, "msg": "会话不存在"}
    async with session.lock:
        detail = await session.analyzer.fill_form(req.field_values)
    code = 0 if detail["success"] else 1
    return {"code": code, "data": detail, "msg": "" if code == 0 else "部分字段填充失败"}


@router.post("/click")
async def click_button(req: ClickButtonRequest):
    """点击按钮"""
    session = page_session_manager.get(req.session_id)
    if not session:
        return {"code": 1, "data": None, "msg": "会话不存在"}
    async with session.lock:
        success = await session.analyzer.click_button(req.button_selector)
    return {"code": 0 if success else 1, "msg": "" if success else "点击失败"}


@router.get("/cookies/{session_id}")
async def get_cookies(session_id: str):
    """获取登录态 Cookie"""
    session = page_session_manager.get(session_id)
    if not session:
        return {"code": 1, "data": None, "msg": "会话不存在"}
    async with session.lock:
        cookies = await session.analyzer.get_cookies_async()
    return {"code": 0, "data": cookies, "msg": ""}


@router.get("/requests/{session_id}")
async def get_requests(session_id: str):
    """获取网络请求"""
    session = page_session_manager.get(session_id)
    if not session:
        return {"code": 1, "data": None, "msg": "会话不存在"}
    async with session.lock:
        requests = session.analyzer.get_network_requests()
    return {"code": 0, "data": requests, "msg": ""}


@router.post("/screenshot/{session_id}")
async def take_screenshot(session_id: str, path: str = "screenshot.png"):
    """截图。path 为相对路径，必须落在 data/screenshots/ 内。"""
    session = page_session_manager.get(session_id)
    if not session:
        return {"code": 1, "data": None, "msg": "会话不存在"}
    screenshots_dir = Path(settings.project_root) / settings.data_dir / "screenshots"
    try:
        target = _safe_resolve(screenshots_dir, path)
    except ValueError as e:
        return {"code": 1, "data": None, "msg": str(e)}
    target.parent.mkdir(parents=True, exist_ok=True)
    async with session.lock:
        await session.analyzer.screenshot(str(target))
    return {"code": 0, "data": {"path": str(target)}, "msg": ""}


@router.post("/close/{session_id}")
async def close_browser(session_id: str):
    """关闭浏览器并移除会话"""
    await page_session_manager.remove(session_id)
    return {"code": 0, "msg": ""}


# ---------- 登录态记录 ----------

# Cookie 等敏感文件的存放目录：必须在 data/ 之外。
# 因为 /files/data 静态挂载了整个 data 目录，cookie 放 data/ 下
# 会被任何人通过 /files/data/cookies_xxx.json 直接下载。
_PRIVATE_DIR = Path(settings.project_root) / "private"

# session_id 只允许字母数字、横线、下划线，防止路径穿越（如 ../）
_SESSION_ID_PATTERN = re.compile(r"^[A-Za-z0-9_-]+$")


def _cookie_file(session_id: str) -> Path:
    """Cookie 文件路径：private/cookies_{session_id}.json

    session_id 非法时抛 ValueError，由调用方转为错误响应。
    """
    if not _SESSION_ID_PATTERN.fullmatch(session_id):
        raise ValueError(f"非法 session_id: {session_id!r}")
    _PRIVATE_DIR.mkdir(parents=True, exist_ok=True)
    return _PRIVATE_DIR / f"cookies_{session_id}.json"


@router.post("/login/{session_id}")
async def record_login(session_id: str, login_url: str):
    """打开登录页面，等待用户手动登录。

    流程：
    1. 打开 login_url
    2. 前端提示"请在浏览器中完成登录"
    3. 用户登录成功后调用 /confirm-login 保存 Cookie
    """
    session = page_session_manager.get(session_id)
    if not session:
        return {"code": 1, "data": None, "msg": "会话不存在"}

    # 打开登录页面
    async with session.lock:
        await session.analyzer.page.goto(login_url)

    # 返回提示，前端显示"请在浏览器中完成登录"
    return {"code": 0, "msg": "请在浏览器中完成登录，登录成功后调用 /confirm-login"}


@router.post("/confirm-login/{session_id}")
async def confirm_login(session_id: str):
    """确认登录完成，保存 Cookie 到文件，方便下次使用"""
    session = page_session_manager.get(session_id)
    if not session:
        return {"code": 1, "data": None, "msg": "会话不存在"}

    try:
        cookie_path = _cookie_file(session_id)
    except ValueError as e:
        return {"code": 1, "data": None, "msg": str(e)}

    async with session.lock:
        cookies = await session.analyzer.get_cookies_async()
    with open(cookie_path, "w", encoding="utf-8") as f:
        json.dump(cookies, f, ensure_ascii=False)

    return {"code": 0, "data": {"cookie_count": len(cookies)}, "msg": "登录态已保存"}


@router.post("/load-cookies/{session_id}")
async def load_cookies(session_id: str):
    """加载已保存的 Cookie"""
    session = page_session_manager.get(session_id)
    if not session:
        return {"code": 1, "data": None, "msg": "会话不存在"}

    try:
        cookie_path = _cookie_file(session_id)
    except ValueError as e:
        return {"code": 1, "data": None, "msg": str(e)}

    if cookie_path.exists():
        with open(cookie_path, "r", encoding="utf-8") as f:
            cookies = json.load(f)
        async with session.lock:
            await session.analyzer.set_cookies(cookies)
        return {"code": 0, "data": {"cookie_count": len(cookies)}, "msg": "Cookie 已加载"}
    else:
        return {"code": 1, "data": None, "msg": "没有已保存的 Cookie"}


# ---------- 智能填充 / 接口抓取 ----------


@router.post("/smart-fill")
async def smart_fill(req: SmartFillRequest):
    """智能填充表单：根据需求文本自动生成填充值并执行填充"""
    session = page_session_manager.get(req.session_id)
    if not session:
        return {"code": 1, "data": None, "msg": "会话不存在"}

    async with session.lock:
        # 获取页面元素
        elements = await session.analyzer.analyze_form_elements()

        # 生成填充值（AI 失败时自动降级到规则匹配）
        field_values = session.analyzer.ai_smart_fill(req.requirement, elements)

        # 执行填充，保留明细
        fill_detail = await session.analyzer.fill_form(field_values)

    return {
        "code": 0 if fill_detail["success"] else 1,
        "data": {
            "field_values": field_values,
            "filled": fill_detail["filled"],
            "failed": fill_detail["failed"],
        },
        "msg": "" if fill_detail["success"] else f"填充结果: {len(fill_detail['filled'])} 成功 / {len(fill_detail['failed'])} 失败",
    }


@router.post("/capture-api")
async def capture_api(req: CaptureApiRequest):
    """点击按钮并抓取 API 调用"""
    session = page_session_manager.get(req.session_id)
    if not session:
        return {"code": 1, "data": None, "msg": "会话不存在"}

    async with session.lock:
        api_calls = await session.analyzer.capture_api_calls(req.button_selector)

    return {"code": 0, "data": {"api_calls": api_calls}, "msg": ""}


# ---------- Word 报告生成 / 操作截图 ----------


@router.post("/generate-word")
async def generate_word(req: GenerateWordRequest):
    """生成 Word 测试用例文档。output_name 必须落在 data/reports/ 内。"""
    try:
        generator = WordTestCaseGenerator()

        for case in req.cases:
            generator.add_test_case(case)

        # 添加汇总
        total = len(req.cases)
        passed = sum(1 for c in req.cases if c.get('status') == 'passed')
        failed = total - passed
        generator.add_summary(total, passed, failed)

        # 保存（路径校验：防止 output_name 路径穿越）
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        reports_dir = Path(settings.project_root) / settings.data_dir / "reports"
        target = _safe_resolve(reports_dir, f"{req.output_name}_{timestamp}.docx")
        filepath = generator.save(str(target))

        # 惰性清理：报告目录保留最新 N 份，防止无限增长
        from app.services.file_cleanup import cleanup_dir_keep_latest
        cleanup_dir_keep_latest(reports_dir, settings.data_keep_latest)

        # 下载链接：由项目根相对路径生成，与 /files/data 挂载点对应
        rel = target.relative_to(Path(settings.project_root))

        return {
            "code": 0,
            "data": {
                "filepath": filepath,
                "filename": target.name,
                "download_url": f"/files/{rel.as_posix()}"
            },
            "msg": ""
        }
    except ValueError as e:
        return {"code": 1, "data": None, "msg": str(e)}
    except Exception as e:
        return {"code": 1, "data": None, "msg": str(e)}


@router.post("/capture-screenshots")
async def capture_screenshots(req: CaptureScreenshotsRequest):
    """执行操作并截图"""
    session = page_session_manager.get(req.session_id)
    if not session:
        return {"code": 1, "data": None, "msg": "会话不存在"}

    async with session.lock:
        screenshots = await session.analyzer.capture_operation_screenshots(req.operations)

    return {"code": 0, "data": {"screenshots": screenshots}, "msg": ""}
