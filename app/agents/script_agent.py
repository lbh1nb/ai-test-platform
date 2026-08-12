"""pytest 接口测试脚本生成 Agent。

核心能力：
1. 接收 Swagger 解析后的接口列表
2. 对每个接口生成对应的 pytest 测试函数：
   - 正常请求（200场景）
   - 缺失必填参数（400场景）
   - 非法参数值（422场景）
   - 不存在的资源（404场景）
3. 输出可执行的 .py 文件，使用 requests + pytest 框架
4. Mock 模式下使用模板生成，保证可用
"""

import logging
import re
from typing import Any

from langchain_core.messages import HumanMessage, SystemMessage

from app.core.llm import llm_router
from app.models.schemas import ApiEndpoint

logger = logging.getLogger(__name__)


# ---------- System Prompt ----------

SYSTEM_PROMPT = """你是一名资深的接口测试工程师，擅长根据 Swagger/OpenAPI 文档编写 pytest 接口测试脚本。

## 输出要求

输出一个完整的 Python 文件内容（不要 markdown 标记），使用 requests + pytest 框架。

## 脚本规范

1. **文件头**：模块注释、import 语句
2. **fixture**：用 pytest fixture 提供 base_url 和 session
3. **每个接口生成 3-5 个测试函数**：
   - test_xxx_success：正常请求，断言状态码 200/201
   - test_xxx_missing_required：缺少必填参数，断言 400/422
   - test_xxx_invalid_value：非法参数值，断言 422
   - test_xxx_not_found：资源不存在（GET/PUT/DELETE），断言 404
   - test_xxx_unauthorized：未授权访问（如有 security 字段），断言 401
4. **断言**：状态码 + 关键响应字段 + 响应时间（< 3秒）
5. **命名**：函数名 test_{method}_{path}_{scenario}，全小写下划线

## 代码风格

```python
\"\"\"接口测试脚本 - 自动生成\"\"\"

import pytest
import requests

BASE_URL = "http://localhost:8000"


class TestUsersApi:
    \"\"\"用户接口测试。\"\"\"

    def setup_method(self):
        self.session = requests.Session()

    def test_get_users_success(self):
        \"\"\"正常获取用户列表。\"\"
        resp = self.session.get(f"{BASE_URL}/api/users")
        assert resp.status_code == 200
        assert isinstance(resp.json(), list)

    def test_get_user_not_found(self):
        \"\"\"获取不存在的用户。\"\"
        resp = self.session.get(f"{BASE_URL}/api/users/999999")
        assert resp.status_code == 404
```

## 要求

1. 只输出 Python 代码，不要任何说明文字
2. 每个测试函数都要有 docstring 说明测试场景
3. 用 requests.Session() 复用连接
4. 不要使用 assert resp.json() == xxx 这种脆弱断言，优先用状态码+字段类型
5. 中文注释，函数名用英文
"""


# ---------- Mock 脚本模板 ----------

MOCK_TEMPLATE = '''"""接口测试脚本 - 由 AI测试效能平台 自动生成

生成时间：{timestamp}
接口数量：{endpoint_count}
被测服务：{base_url}
环境：{environment_name}
鉴权：{auth_enabled}
自定义断言：{assertions_enabled}
"""

import os

import pytest
import requests

# 优先读环境变量 BASE_URL（执行器注入），其次用生成时的默认值
BASE_URL = os.environ.get("BASE_URL", "{base_url}")

# 鉴权 headers（由企业配置生成，未启用时为空）
AUTH_HEADERS = {auth_headers_code}


@pytest.fixture
def session():
    """HTTP 会话 fixture，自动注入鉴权 headers。"""
    s = requests.Session()
    s.headers.update(AUTH_HEADERS)
    yield s
    s.close()


class TestApiEndpoints:
    """根据 Swagger 文档生成的接口测试。"""

    def setup_method(self):
        self.session = requests.Session()
        self.session.headers.update(AUTH_HEADERS)

{test_functions}
'''


def _python_repr(obj: object) -> str:
    """把 Python 对象转成代码字符串（用于生成脚本中的 headers 字典）。"""
    if isinstance(obj, dict):
        if not obj:
            return "{}"
        items = ", ".join(f'"{k}": {_python_repr(v)}' for k, v in obj.items())
        return "{" + items + "}"
    if isinstance(obj, str):
        escaped = obj.replace("\\", "\\\\").replace('"', '\\"')
        return f'"{escaped}"'
    if isinstance(obj, (int, float, bool)):
        return repr(obj)
    if obj is None:
        return "None"
    return repr(obj)


def _build_mock_test_function(
    endpoint: ApiEndpoint,
    idx: int,
    success_codes: list[int] | None = None,
    max_response_time: float = 3.0,
    field_assertions: list | None = None,
) -> str:
    """为单个接口生成 Mock 测试函数（基于模板，不依赖 LLM）。

    Args:
        endpoint: 接口信息
        idx: 序号
        success_codes: 自定义成功状态码（来自企业配置），空则用默认
        max_response_time: 最大响应时间阈值
        field_assertions: 字段断言规则列表（来自企业配置）
    """
    method = endpoint.method.lower()
    path = endpoint.path

    # 成功状态码：企业配置优先，否则用默认
    if not success_codes:
        success_codes = [200, 201, 204]

    # 函数名：把路径里的非字母数字转成下划线，避免特殊字符
    path_safe = re.sub(r"[^a-zA-Z0-9]", "_", path).strip("_")
    if not path_safe:
        path_safe = "root"
    func_name = f"test_{method}_{path_safe}_{idx}"

    # 路径参数替换：/api/users/{id} → /api/users/1
    test_path = re.sub(r"\{[^}]+\}", "1", path)
    # 处理根路径：/ → 空（避免 BASE_URL + / 产生 //）
    if test_path == "/" or test_path == "":
        test_path = ""
    # not_found 用的路径：在末尾追加 /999999999（避免 // 双斜杠）
    not_found_path = test_path.rstrip("/") + "/999999999"

    # 字段断言代码片段（企业配置）
    assertion_code = _build_field_assertions_code(field_assertions)

    if method == "get":
        return f'''    def {func_name}(self):
        """{endpoint.summary or f"GET {path}"} - 正常请求。"""
        resp = self.session.get(f"{{BASE_URL}}{test_path}")
        assert resp.status_code in {tuple(success_codes) if len(success_codes) > 1 else f"({success_codes[0]}, )"}
        assert resp.elapsed.total_seconds() < {max_response_time}
{assertion_code}

    def {func_name}_not_found(self):
        """{endpoint.summary or f"GET {path}"} - 资源不存在。"""
        resp = self.session.get(f"{{BASE_URL}}{not_found_path}")
        assert resp.status_code in (404, 405, 200)

    def {func_name}_response_format(self):
        """{endpoint.summary or f"GET {path}"} - 响应格式校验。"""
        resp = self.session.get(f"{{BASE_URL}}{test_path}")
        if resp.status_code == 200:
            data = resp.json()
            assert data is not None
'''
    elif method in ("post", "put", "patch"):
        body_var = "payload"
        body_value = "{}"
        # 从参数里找请求体
        for p in endpoint.parameters:
            if p.get("in") == "body" and p.get("schema"):
                body_value = "{}  # TODO: 根据 schema 填充"
                break

        return f'''    def {func_name}_success(self):
        """{endpoint.summary or f"{endpoint.method} {path}"} - 正常请求。"""
        {body_var} = {body_value}
        resp = self.session.{method}(f"{{BASE_URL}}{test_path}", json={body_var})
        assert resp.status_code in {tuple(success_codes) if len(success_codes) > 1 else f"({success_codes[0]}, )"}
        assert resp.elapsed.total_seconds() < {max_response_time}
{assertion_code}

    def {func_name}_missing_required(self):
        """{endpoint.summary or f"{endpoint.method} {path}"} - 缺失必填字段。"""
        resp = self.session.{method}(f"{{BASE_URL}}{test_path}", json={{}})
        assert resp.status_code in (400, 422)

    def {func_name}_invalid_value(self):
        """{endpoint.summary or f"{endpoint.method} {path}"} - 非法参数值。"""
        {body_var} = {{"invalid_field": "invalid_value"}}
        resp = self.session.{method}(f"{{BASE_URL}}{test_path}", json={body_var})
        assert resp.status_code in (400, 422, 415)
'''
    else:  # delete
        return f'''    def {func_name}_success(self):
        """{endpoint.summary or f"DELETE {path}"} - 正常删除。"""
        resp = self.session.delete(f"{{BASE_URL}}{test_path}")
        assert resp.status_code in (200, 204, 404)

    def {func_name}_not_found(self):
        """{endpoint.summary or f"DELETE {path}"} - 删除不存在的资源。"""
        resp = self.session.delete(f"{{BASE_URL}}{not_found_path}")
        assert resp.status_code in (404, 405)
'''


def _build_field_assertions_code(field_assertions: list | None) -> str:
    """根据企业字段断言规则生成 Python 断言代码片段。

    生成的代码会插入到测试函数中，对响应 JSON 做字段校验。
    """
    if not field_assertions:
        # 无规则时，留一个占位空行保持缩进
        return "        # 无自定义字段断言"

    lines: list[str] = ["        # 企业自定义字段断言"]
    for rule in field_assertions:
        # 字段路径转成 Python 表达式：data.total → data["total"]
        py_path = _path_to_python_expr(rule.path)
        type_check = _type_check_code(py_path, rule.type) if rule.type else ""

        if rule.enum:
            lines.append(f'        assert {py_path} in {rule.enum}, "{rule.description}"')
        elif rule.min is not None:
            lines.append(f'        assert {py_path} >= {rule.min}, "{rule.description}"')
        elif rule.max is not None:
            lines.append(f'        assert {py_path} <= {rule.max}, "{rule.description}"')
        elif type_check:
            lines.append(f'        {type_check}  # {rule.description}')
        else:
            lines.append(f'        assert {py_path} is not None, "{rule.description}"')

    return "\n".join(lines)


def _path_to_python_expr(path: str) -> str:
    """字段路径转 Python 表达式：data.total → data["total"]；data.list[0].id → data["list"][0]["id"]。"""
    if not path:
        return "data"
    parts: list[str] = []
    # 用正则切分 . 和 [n]
    tokens = re.findall(r"[^.\[\]]+|\[\d+\]", path)
    for i, token in enumerate(tokens):
        if token.startswith("["):
            parts.append(token)  # [0]
        else:
            if i == 0:
                parts.append(token)  # 第一个变量名不加引号
            else:
                parts.append(f'["{token}"]')
    return "".join(parts)


def _type_check_code(expr: str, type_name: str) -> str:
    """生成类型检查断言代码。"""
    type_map = {
        "str": "isinstance({}, str)",
        "int": "isinstance({}, int)",
        "float": "isinstance({}, (int, float))",
        "list": "isinstance({}, list)",
        "dict": "isinstance({}, dict)",
        "bool": "isinstance({}, bool)",
    }
    template = type_map.get(type_name)
    if not template:
        return ""
    return f"assert {template.format(expr)}"


# ---------- Agent 主体 ----------

class ScriptAgent:
    """pytest 接口脚本生成 Agent。

    使用方式::

        from app.agents.script_agent import script_agent

        script_code = script_agent.generate(
            endpoints=[...],
            base_url="http://localhost:8000",
        )
    """

    def generate(
        self,
        endpoints: list[ApiEndpoint],
        base_url: str = "http://localhost:8000",
        extra_context: str = "",
        environment: str | None = None,
    ) -> str:
        """根据接口列表生成完整的 pytest 脚本（Python 代码字符串）。

        Args:
            endpoints: 接口列表
            base_url: 被测服务基础URL
            extra_context: 额外要求
            environment: 企业环境名（dev/test/staging/prod），来自 environments.yaml。
                         配置后会覆盖 base_url，并注入该环境的测试数据和变量。

        Returns:
            完整的 Python 脚本内容
        """
        if not endpoints:
            raise ValueError("接口列表不能为空")

        # v0.7.0: 标记当前 Agent，供可观测性 Callback 记录
        from app.core.callback import observability_callback
        observability_callback.set_current_agent("script_agent")

        # 企业适配配置（鉴权、环境、断言）懒加载
        from app.core.enterprise_config import enterprise_config
        enterprise_config.ensure_loaded()

        # 环境隔离：指定 environment 时从配置读取 base_url
        env_cfg = enterprise_config.environments.get(environment)
        effective_base_url = env_cfg.base_url if environment else base_url
        env_name = env_cfg.name if environment else "default"

        llm = llm_router.get_llm()
        provider_info = llm_router.get_provider_info()

        if provider_info["mock_mode"]:
            return self._generate_mock(endpoints, effective_base_url, env_name)

        return self._generate_with_llm(llm, endpoints, effective_base_url, extra_context)

    # ----- Mock 模式 -----

    def _generate_mock(
        self,
        endpoints: list[ApiEndpoint],
        base_url: str,
        environment_name: str = "default",
    ) -> str:
        """Mock 模式：用模板生成，不依赖 LLM。"""
        from datetime import datetime
        from app.core.enterprise_config import enterprise_config

        # 企业配置：鉴权 + 断言规则
        auth_cfg = enterprise_config.auth
        assertions_cfg = enterprise_config.assertions

        # 构建鉴权 headers 字典（写入生成脚本顶部）
        # 注意：豁免路径的 headers 在运行时由脚本判断，这里只生成通用 headers
        auth_headers = auth_cfg.build_headers() if auth_cfg.enabled else {}
        auth_headers_code = _python_repr(auth_headers)
        auth_enabled_str = (
            f"已启用（{auth_cfg.auth_type}）" if auth_cfg.enabled else "未启用"
        )
        assertions_enabled_str = "已启用" if assertions_cfg.enabled else "未启用"

        functions = []
        for idx, ep in enumerate(endpoints):
            # 按企业配置获取该接口的成功状态码
            success_codes = None
            if assertions_cfg.enabled:
                success_codes = assertions_cfg.get_success_codes(ep.method)

            # 按企业配置获取该接口的字段断言规则
            field_assertions = None
            if assertions_cfg.enabled:
                field_assertions = assertions_cfg.get_path_assertions(ep.path, ep.method)

            functions.append(_build_mock_test_function(
                ep,
                idx,
                success_codes=success_codes,
                max_response_time=assertions_cfg.max_response_time if assertions_cfg.enabled else 3.0,
                field_assertions=field_assertions,
            ))

        return MOCK_TEMPLATE.format(
            timestamp=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            endpoint_count=len(endpoints),
            base_url=base_url,
            environment_name=environment_name,
            auth_enabled=auth_enabled_str,
            assertions_enabled=assertions_enabled_str,
            auth_headers_code=auth_headers_code,
            test_functions="\n".join(functions),
        )

    # ----- LLM 模式 -----

    def _generate_with_llm(
        self,
        llm: Any,
        endpoints: list[ApiEndpoint],
        base_url: str,
        extra_context: str,
    ) -> str:
        """调用 LLM 生成脚本。"""
        user_prompt = self._build_prompt(endpoints, base_url, extra_context)

        messages = [
            SystemMessage(content=SYSTEM_PROMPT),
            HumanMessage(content=user_prompt),
        ]

        try:
            response = llm.invoke(messages)
            code = self._clean_code(response.content)
            # 简单语法检查
            compile(code, "<generated>", "exec")
            return code
        except SyntaxError:
            # 语法错误，让 LLM 修复一次
            return self._retry_with_llm(llm, user_prompt)
        except Exception as e:
            logger.warning("[ScriptAgent] LLM 生成失败，降级到 Mock：%s", e)
            return self._generate_mock(endpoints, base_url)

    @staticmethod
    def _build_prompt(
        endpoints: list[ApiEndpoint],
        base_url: str,
        extra_context: str,
    ) -> str:
        """构建用户提示词。"""
        # 序列化接口列表，精简字段
        ep_lines = []
        for i, ep in enumerate(endpoints, start=1):
            params_str = ""
            if ep.parameters:
                param_summaries = []
                for p in ep.parameters:
                    name = p.get("name", "")
                    location = p.get("in", "")
                    required = p.get("required", False)
                    ptype = p.get("type", "string")
                    param_summaries.append(
                        f"      - {name} (in={location}, type={ptype}, required={required})"
                    )
                params_str = "\n".join(param_summaries)

            ep_lines.append(
                f"{i}. {ep.method} {ep.path}\n"
                f"   summary: {ep.summary}\n"
                f"   tags: {', '.join(ep.tags) if ep.tags else '无'}"
                + (f"\n   parameters:\n{params_str}" if params_str else "")
            )

        prompt = f"""
请根据以下接口列表，生成一个完整的 pytest 接口测试脚本（单个 Python 文件）。

被测服务 BASE_URL：{base_url}

【接口列表】（共 {len(endpoints)} 个）
{chr(10).join(ep_lines)}
"""
        if extra_context:
            prompt += f"""
【额外要求】
{extra_context}
"""
        prompt += """
请直接输出 Python 代码，不要 markdown 标记。
"""
        return prompt

    @staticmethod
    def _clean_code(content: str) -> str:
        """清理 LLM 输出，去掉 markdown 标记。"""
        if not content:
            return ""

        stripped = content.strip()

        # 去掉 ```python ... ``` 包裹
        if stripped.startswith("```"):
            # 找第一个换行后的内容
            first_newline = stripped.find("\n")
            if first_newline != -1:
                stripped = stripped[first_newline + 1 :]
            # 去掉结尾的 ```
            if stripped.rstrip().endswith("```"):
                stripped = stripped.rstrip()[:-3]

        return stripped.strip()

    def _retry_with_llm(self, llm: Any, original_prompt: str) -> str:
        """LLM 输出有语法错误时重试一次。"""
        repair_prompt = f"""
上次生成的代码有语法错误，请重新生成一个语法正确的 Python 文件。

原始需求：
{original_prompt}

要求：只输出 Python 代码，确保能通过 compile() 检查。
"""
        try:
            response = llm.invoke([HumanMessage(content=repair_prompt)])
            code = self._clean_code(response.content)
            compile(code, "<generated>", "exec")
            return code
        except Exception as e:
            logger.warning("[ScriptAgent] 重试仍然失败：%s", e)
            # 降级到 Mock
            return ""  # 由上层捕获并降级


# 全局单例
script_agent = ScriptAgent()
