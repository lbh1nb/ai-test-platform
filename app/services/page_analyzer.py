"""页面感知核心服务：基于 Playwright + Edge 的页面元素识别与操作。

功能：
- 启动 Edge 浏览器，打开目标页面
- 自动识别表单元素（输入框/下拉框/文本域/按钮），生成唯一选择器
- 自动填充表单、点击按钮
- 捕获网络请求/响应、获取/设置 Cookie、截图

说明：使用 Playwright 异步 API（FastAPI 运行在 asyncio 事件循环中，
同步 API 会因线程池复用残留的事件循环而报错）。
"""

import json
import logging
import os
import re
from datetime import datetime
from typing import Dict, List, Optional

from playwright.async_api import Browser, Page, async_playwright

from config import settings

logger = logging.getLogger(__name__)

# 生成元素唯一 CSS 选择器的 JS 脚本（独立常量，避免字符串转义问题）
_SELECTOR_JS = """
el => {
    let path = [];
    while (el && el.nodeType === Node.ELEMENT_NODE) {
        let selector = el.nodeName.toLowerCase();
        if (el.id) {
            selector += '#' + el.id;
            path.unshift(selector);
            break;
        } else {
            let sibling = el;
            let nth = 1;
            while ((sibling = sibling.previousElementSibling)) {
                if (sibling.nodeName.toLowerCase() === selector) nth++;
            }
            if (nth !== 1) selector += `:nth-of-type(${nth})`;
        }
        path.unshift(selector);
        el = el.parentNode;
    }
    return path.join(' > ');
}
"""

# ---------- 业务规则常量 ----------
# 这些是被测系统的通用默认规则，修改频率低，收编为常量而非配置文件；
# 用户需要调的参数（等待时间、URL 前缀、有头/无头）在 config.Settings 中。

# 接口抓取时判定为 API 的 HTTP 方法（GET 是否算 API 由 URL 前缀判定）
API_CAPTURE_METHODS = ("POST", "PUT", "DELETE")

# 抓请求时排除的静态资源后缀
STATIC_RESOURCE_EXTENSIONS = (".css", ".js", ".png", ".jpg", ".gif", ".ico", ".woff")

# 智能填充兜底规则表（AI 失败时按此匹配）。
# 语义：按顺序匹配字段 label/name/placeholder，命中第一条即停；
# 字段类型不在 types 内则不填（与原 if/elif 链行为一致）。
# value 为 None 表示 select 取第一个选项。
DEFAULT_FILL_RULES = [
    {"keywords": ("商品", "product"), "types": ("select",), "value": None},
    {"keywords": ("数量", "quantity", "count"), "types": ("input", "textarea"), "value": "1"},
    {"keywords": ("地址", "address"), "types": ("input", "textarea"), "value": "北京市朝阳区测试地址1号"},
    {"keywords": ("电话", "phone", "tel"), "types": ("input", "textarea"), "value": "13800138000"},
    {"keywords": ("姓名", "name"), "types": ("input", "textarea"), "value": "测试用户"},
    {"keywords": ("备注", "remark", "comment"), "types": ("input", "textarea"), "value": "测试备注"},
    {"keywords": ("邮箱", "email"), "types": ("input", "textarea"), "value": "test@example.com"},
    {"keywords": ("日期", "date"), "types": ("input", "textarea"), "value": "2024-01-01"},
]


class PageAnalyzer:
    """页面分析器：封装 Playwright 浏览器操作。"""

    def __init__(self):
        self.playwright = None
        self.browser: Optional[Browser] = None
        self.page: Optional[Page] = None
        self.cookies: List[Dict] = []
        self.network_requests: List[Dict] = []

    async def start_browser(self, headless: bool = False):
        """启动浏览器（优先 Edge，未安装时降级到内置 Chromium）"""
        self.playwright = await async_playwright().start()
        try:
            self.browser = await self.playwright.chromium.launch(
                channel="msedge",  # 使用 Edge
                headless=headless,
            )
        except Exception as e:
            logger.warning("Edge 启动失败，降级到内置 Chromium: %s", e)
            self.browser = await self.playwright.chromium.launch(headless=headless)
        self.page = await self.browser.new_page()

        # 监听网络请求
        self.page.on("request", self._capture_request)
        self.page.on("response", self._capture_response)

    async def open_page(self, url: str) -> Dict:
        """打开页面，返回页面基本信息"""
        await self.page.goto(url)
        # 页面存在持续轮询时 networkidle 会一直等到超时，超时忽略即可（页面已加载）
        try:
            await self.page.wait_for_load_state("networkidle", timeout=10000)
        except Exception:
            pass

        return {
            "title": await self.page.title(),
            "url": self.page.url,
            "elements": await self.analyze_form_elements(),
        }

    async def analyze_form_elements(self) -> List[Dict]:
        """识别页面上的表单元素（公开方法，供 API 层调用）"""
        elements = []

        # 识别输入框
        inputs = await self.page.query_selector_all("input")
        for inp in inputs:
            input_type = await inp.get_attribute("type") or "text"
            if input_type in ["hidden", "submit", "button"]:
                continue

            elements.append({
                "type": "input",
                "input_type": input_type,
                "id": await inp.get_attribute("id"),
                "name": await inp.get_attribute("name"),
                "placeholder": await inp.get_attribute("placeholder"),
                "label": await self._find_label(inp),
                "selector": await self._generate_selector(inp),
            })

        # 识别下拉框
        selects = await self.page.query_selector_all("select")
        for sel in selects:
            options = await sel.query_selector_all("option")
            elements.append({
                "type": "select",
                "id": await sel.get_attribute("id"),
                "name": await sel.get_attribute("name"),
                "label": await self._find_label(sel),
                "options": [await opt.inner_text() for opt in options],
                "selector": await self._generate_selector(sel),
            })

        # 识别文本域
        textareas = await self.page.query_selector_all("textarea")
        for ta in textareas:
            elements.append({
                "type": "textarea",
                "id": await ta.get_attribute("id"),
                "name": await ta.get_attribute("name"),
                "placeholder": await ta.get_attribute("placeholder"),
                "label": await self._find_label(ta),
                "selector": await self._generate_selector(ta),
            })

        # 识别按钮
        buttons = await self.page.query_selector_all(
            "button, input[type='submit'], input[type='button']"
        )
        for btn in buttons:
            elements.append({
                "type": "button",
                "id": await btn.get_attribute("id"),
                "name": await btn.get_attribute("name"),
                "text": await btn.inner_text() or await btn.get_attribute("value"),
                "selector": await self._generate_selector(btn),
            })

        return elements

    async def _find_label(self, element) -> str:
        """查找元素对应的 label"""
        element_id = await element.get_attribute("id")
        if element_id:
            label = await self.page.query_selector(f"label[for='{element_id}']")
            if label:
                return await label.inner_text()

        # 查找父级 label
        parent = await element.query_selector("xpath=..")
        if parent and await parent.evaluate("el => el.tagName.toLowerCase()") == "label":
            return await parent.inner_text()

        return ""

    async def _generate_selector(self, element) -> str:
        """生成元素的唯一选择器"""
        element_id = await element.get_attribute("id")
        if element_id:
            return f"#{element_id}"

        element_name = await element.get_attribute("name")
        if element_name:
            return f"[name='{element_name}']"

        # 使用 JS 生成完整 CSS 路径
        return await element.evaluate(_SELECTOR_JS)

    async def fill_form(self, field_values: Dict[str, str]) -> Dict:
        """自动填充表单，返回逐字段明细。

        返回 {
            "success": 是否全部成功,
            "filled": [{"selector", "value"}...],
            "failed": [{"selector", "value", "error"}...],
        }
        """
        filled: List[Dict] = []
        failed: List[Dict] = []

        for selector, value in field_values.items():
            try:
                element = await self.page.query_selector(selector)
                if not element:
                    failed.append({"selector": selector, "value": value, "error": "元素不存在"})
                    continue

                tag_name = await element.evaluate("el => el.tagName.toLowerCase()")

                if tag_name == "select":
                    await element.select_option(label=value)
                elif tag_name in ("input", "textarea"):
                    await element.fill(value)
                else:
                    failed.append({"selector": selector, "value": value, "error": f"不支持的元素类型: {tag_name}"})
                    continue

                filled.append({"selector": selector, "value": value})

            except Exception as e:
                failed.append({"selector": selector, "value": value, "error": str(e)})

        return {"success": not failed, "filled": filled, "failed": failed}

    async def click_button(self, button_selector: str) -> bool:
        """点击按钮"""
        try:
            await self.page.click(button_selector)
            await self.page.wait_for_load_state("networkidle")
            return True
        except Exception as e:
            logger.warning("点击失败: %s", e)
            return False

    def smart_fill(self, requirement: str, elements: List[Dict]) -> Dict[str, str]:
        """根据需求文本和页面元素，按规则表生成填充值。

        返回：{selector: value}
        规则见 DEFAULT_FILL_RULES：按顺序匹配，命中第一条即停；
        字段类型不匹配该规则则不填（与原 if/elif 链行为一致）。
        """
        field_values = {}

        for elem in elements:
            selector = elem.get("selector")
            if not selector:
                continue
            elem_type = elem.get("type")
            label = (elem.get("label") or "").lower()
            name = (elem.get("name") or "").lower()
            placeholder = (elem.get("placeholder") or "").lower()
            field_key = label + name + placeholder

            for rule in DEFAULT_FILL_RULES:
                if any(kw in field_key for kw in rule["keywords"]):
                    if elem_type in rule["types"]:
                        if rule["value"] is None:
                            # select 取第一个选项
                            options = elem.get("options", [])
                            if options:
                                field_values[selector] = options[0]
                        else:
                            field_values[selector] = rule["value"]
                    break  # 命中即停，保持原 elif 链语义

        return field_values

    def ai_smart_fill(self, requirement: str, elements: List[Dict]) -> Dict[str, str]:
        """使用 AI 分析需求，生成更智能的填充值（失败时降级到规则匹配）。"""
        # 只把表单类元素交给 LLM，按钮无需填充
        fillable = [e for e in elements if e.get("type") in ("input", "select", "textarea")]

        prompt = f"""
        需求：{requirement}

        页面元素：
        {json.dumps(fillable, ensure_ascii=False, indent=2)}

        请为每个表单元素生成合适的测试数据，返回 JSON 格式：
        {{"selector": "value"}}
        """

        try:
            from app.core.llm import llm_router

            response = llm_router.get_llm().invoke(prompt)
            content = response.content if hasattr(response, "content") else str(response)

            json_match = re.search(r"\{.*\}", content, re.DOTALL)
            if json_match:
                field_values = json.loads(json_match.group())
                if isinstance(field_values, dict) and field_values:
                    return {str(k): str(v) for k, v in field_values.items()}
        except Exception as e:
            logger.warning("AI 智能填充失败，降级到规则匹配: %s", e)

        # AI 失败时降级到规则匹配
        return self.smart_fill(requirement, elements)

    async def capture_api_calls(self, button_selector: str) -> List[Dict]:
        """点击按钮并抓取 API 调用。

        返回：捕获到的 API 请求列表（排除静态资源）。
        """
        # 清空之前的请求记录
        self.network_requests = []

        # 点击按钮
        await self.click_button(button_selector)

        # 等待网络请求完成（时长可配，页面响应慢时在 .env 调大）
        await self.page.wait_for_timeout(settings.page_capture_wait_ms)

        # 过滤出 API 请求（排除静态资源）
        api_calls = []
        for req in self.network_requests:
            url = req.get("url", "")
            # 排除静态资源
            if any(ext in url for ext in STATIC_RESOURCE_EXTENSIONS):
                continue
            # 只保留 API 请求
            if settings.page_api_url_marker in url or req.get("method") in API_CAPTURE_METHODS:
                api_calls.append(req)

        # 剔除内部字段（_request_ref 不可 JSON 序列化）
        return [self._public_request(r) for r in api_calls]

    def get_cookies(self) -> List[Dict]:
        """获取当前页面的 Cookie（需在事件循环中通过 get_cookies_async 调用）"""
        return self.cookies

    async def get_cookies_async(self) -> List[Dict]:
        """获取当前页面的 Cookie"""
        self.cookies = await self.page.context.cookies()
        return self.cookies

    async def set_cookies(self, cookies: List[Dict]):
        """设置 Cookie（用于登录态）"""
        await self.page.context.add_cookies(cookies)

    def get_network_requests(self) -> List[Dict]:
        """获取捕获的网络请求（剔除内部字段，可直接 JSON 序列化）"""
        return [self._public_request(r) for r in self.network_requests]

    @staticmethod
    def _public_request(req: Dict) -> Dict:
        """剔除内部字段（如 _request_ref），返回可 JSON 序列化的请求信息"""
        return {k: v for k, v in req.items() if not k.startswith("_")}

    def _capture_request(self, request):
        """捕获请求（保留 request 对象引用，供响应精确匹配用）"""
        self.network_requests.append({
            "url": request.url,
            "method": request.method,
            "headers": dict(request.headers),
            "post_data": request.post_data,
            "_request_ref": request,
        })

    def _capture_response(self, response):
        """捕获响应：用 Playwright 原生 request 对象做身份匹配。

        同一 URL 可能发起多次请求（轮询/重试），按 URL 反查会错配，
        response.request 与该请求的对象引用是唯一精确的关联方式。
        """
        for req in reversed(self.network_requests):
            if req.get("_request_ref") is response.request:
                req["status"] = response.status
                req["response_headers"] = dict(response.headers)
                break

    async def screenshot(self, path: str):
        """截图"""
        await self.page.screenshot(path=path)

    async def screenshot_step(self, step_name: str, output_dir: str = "") -> str:
        """
        截取当前页面截图
        返回截图文件路径。output_dir 为空时用 settings.data_dir/screenshots
        """
        if not output_dir:
            output_dir = str(settings.project_root / settings.data_dir / "screenshots")
        os.makedirs(output_dir, exist_ok=True)
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        filename = f"{output_dir}/{step_name}_{timestamp}.png"

        await self.page.screenshot(path=filename, full_page=True)

        # 惰性清理：截图目录保留最新 N 份，防止无限增长
        from app.services.file_cleanup import cleanup_dir_keep_latest
        cleanup_dir_keep_latest(Path(output_dir), settings.data_keep_latest)

        return filename

    async def capture_operation_screenshots(self, operations: List[Dict]) -> List[str]:
        """
        执行一系列操作并截图

        operations: [
            {"action": "fill", "selector": "#input", "value": "test", "name": "填写用户名"},
            {"action": "click", "selector": "#submit", "name": "点击提交"}
        ]
        """
        screenshots = []

        for i, op in enumerate(operations, 1):
            # 执行操作
            if op["action"] == "fill":
                await self.page.fill(op["selector"], op["value"])
            elif op["action"] == "click":
                await self.page.click(op["selector"])

            # 等待页面稳定
            await self.page.wait_for_timeout(500)

            # 截图
            screenshot = await self.screenshot_step(f"step{i}_{op['name']}")
            screenshots.append(screenshot)

        return screenshots

    async def close(self):
        """关闭浏览器"""
        if self.browser:
            await self.browser.close()
        if self.playwright:
            await self.playwright.stop()
