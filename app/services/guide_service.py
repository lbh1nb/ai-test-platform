"""智能向导服务层。

负责：
1. 解析 cURL 命令（正则实现，不依赖外部库）
2. AI 分析需求文本，提取功能点列表
3. 根据接口定义生成测试数据
4. 批量从 cURL 列表提取接口

LLM 调用失败时降级为 Mock 数据，保证流程不阻塞。
LLM 调用方式与 flow_service 一致：llm_router.get_llm().invoke()。
"""

import json
import logging
import re

logger = logging.getLogger(__name__)

# LLM 消息类型延迟导入（避免未配置 langchain 时模块加载失败）
try:
    from langchain_core.messages import HumanMessage, SystemMessage
    from app.core.llm import llm_router
    _LLM_AVAILABLE = True
except Exception:  # pragma: no cover
    _LLM_AVAILABLE = False


# ==========================================
# cURL 解析（正则实现）
# ==========================================

# 参数值支持三种形态：双引号、单引号、无引号单 token
_QUOTED_VALUE = r"""(?:"((?:[^"\\]|\\.)*)"|'((?:[^'\\]|\\.)*)'|([^\s"']+))"""
_CURL_HEADER_RE = re.compile(r"(?:-H|--header)\s+" + _QUOTED_VALUE)
_CURL_DATA_RE = re.compile(
    r"(?:-d|--data(?:-raw|-binary|-ascii)?)\s+" + _QUOTED_VALUE,
    re.DOTALL,
)
_CURL_METHOD_RE = re.compile(r"(?:^|\s)(?:-X|--request)[\s=]*([A-Za-z]+)")
_CURL_URL_RE = re.compile(r"https?://[^\s'\"]+")


def parse_curl(curl_command: str) -> dict:
    """解析单个 cURL 命令，提取 method/url/headers/body。

    Returns:
        {"method": str, "url": str, "headers": dict, "body": str, "body_json": dict}
        body_json 在 body 不是合法 JSON 时为 {}。
    """
    text = _normalize_curl(curl_command)
    headers = _extract_headers(text)
    body = _extract_body(text)
    method = _extract_method(text, has_body=bool(body))
    url = _extract_url(text)
    return {
        "method": method,
        "url": url,
        "headers": headers,
        "body": body,
        "body_json": _parse_body_json(body),
    }


def extract_interfaces_from_curl(curl_list: list) -> list:
    """批量解析多个 cURL，返回解析成功（提取到 URL）的接口列表。"""
    interfaces = []
    for curl in curl_list:
        if not curl or not str(curl).strip():
            continue
        parsed = parse_curl(str(curl))
        if not parsed["url"]:
            continue
        parsed["interface_id"] = f"IF-{len(interfaces) + 1:03d}"
        interfaces.append(parsed)
    return interfaces


def _normalize_curl(curl_command: str) -> str:
    """合并续行符（bash 的 \\ 和 cmd 的 ^），返回单行文本。"""
    text = curl_command.replace("\\\r\n", " ").replace("\\\n", " ")
    text = text.replace("^\r\n", " ").replace("^\n", " ")
    return text.strip()


def _match_value(match: re.Match) -> str:
    """取参数值：双引号值做 shell 反转义（\\" → "），单引号/裸值原样返回。"""
    double_q, single_q, bare = match.groups()
    if double_q is not None:
        return double_q.replace('\\"', '"').replace('\\\\', '\\')
    if single_q is not None:
        return single_q
    return bare or ""


def _extract_headers(text: str) -> dict:
    """提取所有 -H/--header 参数为 dict。"""
    headers = {}
    for match in _CURL_HEADER_RE.finditer(text):
        content = _match_value(match)
        if ":" in content:
            key, value = content.split(":", 1)
            headers[key.strip()] = value.strip()
    return headers


def _extract_body(text: str) -> str:
    """提取第一个 -d/--data 系列参数的值作为请求体原文。"""
    match = _CURL_DATA_RE.search(text)
    return _match_value(match) if match else ""


def _extract_method(text: str, has_body: bool) -> str:
    """提取 HTTP 方法；未显式指定时有 body 默认 POST，否则 GET。"""
    match = _CURL_METHOD_RE.search(text)
    if match:
        return match.group(1).upper()
    return "POST" if has_body else "GET"


def _extract_url(text: str) -> str:
    """去掉 header/data 参数后，取第一个 http(s):// 链接。"""
    cleaned = _CURL_HEADER_RE.sub(" ", text)
    cleaned = _CURL_DATA_RE.sub(" ", cleaned)
    match = _CURL_URL_RE.search(cleaned)
    return match.group(0) if match else ""


def _parse_body_json(body: str) -> dict:
    """body 是合法 JSON 对象时返回 dict，否则返回 {}。"""
    if not body:
        return {}
    try:
        parsed = json.loads(body)
    except (json.JSONDecodeError, ValueError):
        return {}
    return parsed if isinstance(parsed, dict) else {}


# ==========================================
# AI 能力（需求分析 + 测试数据生成）
# ==========================================

def analyze_requirement(requirement_text: str) -> list:
    """调用 AI 分析需求文本，提取功能点列表。失败时降级为 Mock 数据。"""
    if not requirement_text or not requirement_text.strip():
        return []

    features: list = []
    try:
        prompt = (
            "请从以下需求文本中提取功能点列表。\n\n"
            f"【需求文本】\n{requirement_text}\n\n"
            "返回 JSON 数组，每个元素格式："
            '{"feature_id": "F-001", "name": "功能名", '
            '"description": "功能描述", "priority": "P1"}，只返回 JSON。'
        )
        content = _call_llm(prompt, "你是资深测试工程师，擅长需求分析。")
        features = _parse_llm_json_array(content)
    except Exception as e:
        logger.warning("[guide_service] 需求分析 LLM 调用失败：%s", e)

    if features:
        return features
    logger.warning("[guide_service] 需求分析降级为 Mock 数据")
    return _mock_features(requirement_text)


def generate_test_data(interface_def: dict) -> list:
    """根据接口定义生成测试数据。失败时降级为 Mock 数据。"""
    test_data: list = []
    try:
        prompt = (
            "请根据以下接口定义生成接口测试数据，覆盖正常、异常、边界场景。\n\n"
            f"【接口定义】\n{json.dumps(interface_def, ensure_ascii=False, indent=2)}\n\n"
            "返回 JSON 数组，每个元素格式："
            '{"name": "数据名称", "type": "positive/negative/boundary", "data": {...}}，'
            "只返回 JSON。"
        )
        content = _call_llm(prompt, "你是资深测试工程师，擅长接口测试数据设计。")
        test_data = _parse_llm_json_array(content)
    except Exception as e:
        logger.warning("[guide_service] 测试数据生成 LLM 调用失败：%s", e)

    if test_data:
        return test_data
    logger.warning("[guide_service] 测试数据生成降级为 Mock 数据")
    return _mock_test_data(interface_def)


def _mock_features(requirement_text: str) -> list:
    """Mock 功能点：按需求文本行拆分，每行作为一个功能点。"""
    lines = [ln.strip(" -・\t") for ln in requirement_text.splitlines() if ln.strip()]
    if not lines:
        lines = ["默认功能点"]
    return [
        {
            "feature_id": f"F-{i:03d}",
            "name": line[:30],
            "description": line,
            "priority": "P2",
        }
        for i, line in enumerate(lines[:10], 1)
    ]


def _mock_test_data(interface_def: dict) -> list:
    """Mock 测试数据：正常数据 + 每个 body 字段置空的异常数据。"""
    body = interface_def.get("body_json") or {}
    result = [{"name": "正常请求数据", "type": "positive", "data": dict(body)}]
    for key in body:
        result.append({
            "name": f"字段 {key} 置空",
            "type": "negative",
            "data": {**body, key: ""},
        })
    return result


# ==========================================
# 内部工具函数
# ==========================================

def _call_llm(prompt: str, system_prompt: str = "") -> str:
    """调用 LLM 返回文本内容。失败时抛异常，由调用方捕获降级。"""
    if not _LLM_AVAILABLE:
        raise RuntimeError("langchain 未安装或 llm_router 不可用")
    messages = []
    if system_prompt:
        messages.append(SystemMessage(content=system_prompt))
    messages.append(HumanMessage(content=prompt))
    # 标记当前来源（供可观测性 Callback 记录）
    try:
        from app.core.callback import observability_callback
        observability_callback.set_current_agent("guide_service")
    except Exception:
        pass
    response = llm_router.get_llm().invoke(messages)
    return response.content


def _parse_llm_json_array(content: str) -> list:
    """解析 LLM 输出的 JSON 数组，兼容 markdown 代码块包裹和前后杂质。"""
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

    result = _try_loads(stripped)
    if result is None:
        # 截取第一个 [ 到最后一个 ] 之间的内容再试一次
        start, end = stripped.find("["), stripped.rfind("]")
        if start != -1 and end > start:
            result = _try_loads(stripped[start:end + 1])
    if result is None:
        return []

    if isinstance(result, list):
        return result
    if isinstance(result, dict):
        # 兼容 {"items": [...]} 或单个对象
        for value in result.values():
            if isinstance(value, list):
                return value
        return [result]
    return []


def _try_loads(text: str):
    """json.loads 失败时返回 None。"""
    try:
        return json.loads(text)
    except (json.JSONDecodeError, ValueError):
        return None
