"""失败分析 Agent。

核心能力：
1. 接收失败用例信息（TestCaseResult 列表）或原始失败文本
2. 通过 Mock 规则引擎（关键词匹配）或 LLM 输出结构化分析结果：
   - 失败分类（Assertion/Connection/Timeout/HTTP_500 等）
   - 根因分析（中文详细描述）
   - 修复建议（分点）
   - 严重程度 + 置信度
3. 生成总体摘要（失败模式归纳 + 风险评估）
"""

import json
import logging
import re
from typing import Any

from langchain_core.messages import HumanMessage, SystemMessage

from app.core.llm import llm_router
from app.models.schemas import (
    AnalysisResultItem,
    Severity,
    TestCaseResult,
)

logger = logging.getLogger(__name__)


# ---------- System Prompt（LLM 模式使用） ----------

SYSTEM_PROMPT = """你是一名资深的测试失败分析工程师，擅长分析 pytest 接口测试的失败原因并给出修复建议。

## 输出格式

请严格输出 JSON，不要 markdown 标记，不要任何说明文字。格式：

```json
{
  "results": [
    {
      "case_name": "用例名",
      "failure_type": "分类枚举值",
      "root_cause": "根因分析（中文详细描述，100-200字）",
      "fix_suggestion": "修复建议（分点，每条以 - 开头）",
      "severity": "Critical/High/Medium/Low",
      "confidence": 85
    }
  ],
  "summary": "总体摘要（分析失败模式、评估风险，200-300字）"
}
```

## 失败分类枚举

- **Assertion**：断言失败，实际值≠预期值（状态码/字段/响应结构不符合预期）
- **Connection**：连接错误，如 requests 抛出 ConnectionError/Timeout/DNS 解析失败
- **Timeout**：接口响应超时（测试中显式超时或响应时间超长）
- **HTTP_400**：业务返回 400 Bad Request
- **HTTP_401**：鉴权失败（未登录/Token过期/权限不足）
- **HTTP_403**：权限被拒绝
- **HTTP_404**：资源不存在（路径错/资源已删除）
- **HTTP_422**：请求参数校验失败（类型错误/缺失必填字段）
- **HTTP_500**：服务器内部错误（代码异常/DB挂了/依赖服务崩了）
- **HTTP_502**：网关错误（上游服务不可用）
- **HTTP_503**：服务不可用
- **Syntax**：pytest 脚本语法错误或运行时异常（AttributeError/KeyError/TypeError）
- **Unknown**：无法识别

## 分析原则

1. 先看 failure_message 和 failure_type，再结合用例名判断业务场景
2. 根因要具体，不要只说"请求失败"，要说"被调服务返回 500，可能是下游 DB 查询异常"
3. 修复建议要可操作：先查什么、再改什么、如何验证
4. 严重程度判断：影响核心业务链路 → Critical；阻塞回归 → High；一般功能 → Medium；边角料 → Low
"""


# ---------- Mock 规则引擎 ----------

# 关键词 -> (failure_type, severity, 根因模板, 修复建议模板)
# 按优先级匹配，命中即返回
_MOCK_RULES = [
    (
        ["ConnectionError", "connection error", "Failed to establish a new connection",
         "Name or service not known", "DNS_PROBE_FINISHED_NXDOMAIN", "Refused"],
        "Connection", Severity.HIGH,
        "被测服务无法连接，可能的原因：1) 服务未启动或端口错误；2) BASE_URL 配置不正确；3) 网络不通或存在防火墙拦截；4) DNS 解析失败（容器间域名配置错误）。",
        "- 检查被测服务是否正在运行，端口是否监听\n- 验证 BASE_URL 是否可达（浏览器或 curl 访问 /health）\n- 若使用容器化部署，检查容器网络互通\n- 确认 DNS 或 hosts 配置正确"
    ),
    (
        ["Read timed out", "Connection timed out", "TIMEOUT", "timeout", "超过"],
        "Timeout", Severity.MEDIUM,
        "接口响应超时，可能：1) 后端处理慢（SQL慢查询/长事务/依赖慢）；2) 网络延迟大；3) 测试的 timeout 阈值设置过紧。",
        "- 在 Swagger 或 Postman 中手动调用该接口，观察实际响应时间\n- 查看后端日志，定位慢的环节（SQL/外部调用/计算）\n- 若时间正常，适当放宽测试的 timeout 阈值\n- 若确定是慢接口，加入性能测试用例跟踪"
    ),
    (
        ["500", "Internal Server Error", "status_code 500"],
        "HTTP_500", Severity.CRITICAL,
        "被测服务返回 500，是后端代码未捕获的异常。通常：1) DB 约束冲突/空指针/NPE；2) 入参导致代码分支异常；3) 下游依赖（缓存/消息/第三方）挂了。",
        "- 立刻去后端服务查 error 日志（定位 stack trace 和异常类型）\n- 用相同的入参在 Postman 重试，确认是否稳定复现\n- 检查该接口依赖的下游服务是否正常\n- 修复后补充对应场景的单元测试"
    ),
    (
        ["502", "Bad Gateway"],
        "HTTP_502", Severity.HIGH,
        "网关/反向代理返回 502，表示上游真实服务不可用或未响应。",
        "- 检查 Nginx/网关日志\n- 跳过网关直接测真实服务地址（如容器的 8000 端口）\n- 若真实服务正常，重启网关或调整 upstream"
    ),
    (
        ["503", "Service Unavailable"],
        "HTTP_503", Severity.HIGH,
        "服务返回 503，表示健康检查失败或流量限流。",
        "- 检查服务实例是否存活（ps / docker ps）\n- 查看监控是否超过负载阈值\n- 若是 K8s 部署，查看 pod 状态和事件"
    ),
    (
        ["401", "Unauthorized", "unauthorized"],
        "HTTP_401", Severity.MEDIUM,
        "鉴权失败：1) 测试脚本未携带 token；2) token 过期或伪造；3) 登录接口先执行才能拿到 token（测试顺序/依赖问题）。",
        "- 检查测试的 setup_method 中是否正确登录并保存 token 到 session headers\n- 若 token 有过期时间，考虑每次执行前重新获取\n- 该接口如果是匿名访问，确认后端是否错误加了鉴权注解"
    ),
    (
        ["403", "Forbidden", "forbidden"],
        "HTTP_403", Severity.MEDIUM,
        "权限被拒绝：当前登录用户的角色没有访问该接口的权限。",
        "- 检查测试用账号的角色权限配置\n- 若是权限矩阵变更导致，更新测试数据或改用有权限的账号\n- 排除后端 RBAC 配置 bug"
    ),
    (
        ["404", "Not Found", "not found"],
        "HTTP_404", Severity.MEDIUM,
        "接口返回 404：1) 路径写错（如 /user vs /users）；2) path 参数值不存在（如查 id=99999）；3) 该版本已下线对应接口。",
        "- 比对 Swagger 文档，确认 path 和 HTTP 方法\n- 若是资源类接口（GET /users/{id}），先 POST 创建一条再查\n- 与后端确认该接口是否已废弃或版本变更"
    ),
    (
        ["422", "Unprocessable Entity", "ValidationError", "validation error"],
        "HTTP_422", Severity.MEDIUM,
        "请求参数校验失败：测试脚本传递的参数类型/格式/必填字段与后端契约不符。",
        "- 打开 Swagger 仔细对比字段名、类型（int vs str）、必填项\n- 看脚本中 payload 构造，检查拼写错误和字段缺失\n- 若后端契约近期变更，需同步重新生成脚本"
    ),
    (
        ["400", "Bad Request"],
        "HTTP_400", Severity.MEDIUM,
        "请求体格式错误（如 JSON 结构不合法）或业务前置条件不满足。",
        "- 检查请求体 JSON 格式，特别是嵌套结构和数组\n- 查看后端返回的 message 字段，通常有具体提示\n- 确保前置数据已创建（如先创建订单再查订单）"
    ),
    (
        ["SyntaxError", "Syntax error", "IndentationError", "ModuleNotFoundError",
         "ImportError", "NameError", "TypeError", "KeyError", "AttributeError"],
        "Syntax", Severity.HIGH,
        "脚本本身的运行时异常，不是被测服务的问题。通常：1) 脚本里引用了未定义的变量/方法；2) 字典 key 不存在却直接访问；3) 对象属性名拼写错误。",
        "- 定位堆栈指向的脚本文件和行号\n- AttributeError/KeyError：加 if 判断或用 .get() 访问\n- ImportError/ModuleNotFoundError：检查依赖是否 pip install"
    ),
]


def _classify_by_rules(failure_text: str) -> tuple[str, Severity, str, str, int]:
    """用关键词规则引擎匹配。返回 (failure_type, severity, root_cause, fix_suggestion, confidence)。

    confidence 策略：越靠前的规则越通用可信，匹配多个关键词越高。
    """
    text_lower = failure_text.lower()
    for keywords, ftype, severity, root, fix in _MOCK_RULES:
        hit_count = sum(1 for kw in keywords if kw.lower() in text_lower or kw in failure_text)
        if hit_count > 0:
            # 命中关键词越多，置信度越高（最多 95）
            confidence = min(60 + hit_count * 10, 95)
            return ftype, severity, root, fix, confidence
    return "Unknown", Severity.LOW, "", "", 30


class AnalysisAgent:
    """失败分析 Agent。

    使用方式::

        from app.agents.analysis_agent import analysis_agent

        # 方式1：按失败用例列表分析
        results, summary = analysis_agent.analyze_failures(
            failures=[TestCaseResult(...)],
            stdout_log="...",
        )

        # 方式2：按原始失败文本分析
        results, summary = analysis_agent.analyze_text(
            failure_text="AssertionError: assert 500 == 200",
            case_name="test_xxx",
        )
    """

    def analyze_failures(
        self,
        failures: list[TestCaseResult],
        stdout_log: str = "",
    ) -> tuple[list[AnalysisResultItem], str]:
        """分析多个失败用例，返回（分析结果列表，总体摘要）。"""
        if not failures:
            return [], "没有失败用例，无需分析。"

        # v0.7.0: 标记当前 Agent，供可观测性 Callback 记录
        from app.core.callback import observability_callback
        observability_callback.set_current_agent("analysis_agent")

        llm = llm_router.get_llm()
        provider_info = llm_router.get_provider_info()

        if provider_info["mock_mode"]:
            return self._analyze_mock(failures, stdout_log)
        return self._analyze_with_llm(failures, stdout_log)

    def analyze_text(
        self,
        failure_text: str,
        case_name: str = "自定义分析",
    ) -> tuple[list[AnalysisResultItem], str]:
        """分析一段原始失败文本，返回（分析结果列表，总体摘要）。"""
        if not failure_text or not failure_text.strip():
            return [], "没有提供失败文本，无需分析。"

        # 包装成一个虚拟的 TestCaseResult 复用 analyze_failures
        pseudo = TestCaseResult(
            name=case_name,
            status="failed",
            failure_message=failure_text,
            failure_type="",
        )
        return self.analyze_failures([pseudo], failure_text)

    # ----- Mock 模式 -----

    def _analyze_mock(
        self,
        failures: list[TestCaseResult],
        stdout_log: str,
    ) -> tuple[list[AnalysisResultItem], str]:
        """Mock 模式：用关键词规则引擎分析。"""
        results: list[AnalysisResultItem] = []

        # 统计严重程度分布，用于 summary
        severity_counter: dict[str, int] = {
            "Critical": 0, "High": 0, "Medium": 0, "Low": 0,
        }
        type_counter: dict[str, int] = {}

        for case in failures:
            # 用 failure_message + case_name + failure_type 合并匹配
            combined = f"{case.name}\n{case.failure_type}\n{case.failure_message}"
            ftype, severity, root, fix, confidence = _classify_by_rules(combined)

            # Unknown 兜底：给出通用分析
            if ftype == "Unknown":
                root = (
                    "从现有信息无法直接判断失败根因。可能是：1) 业务断言预期值不符合最新契约；"
                    "2) 测试数据过期；3) 接口返回结构有细微变化。建议结合 stdout 日志进一步排查。"
                )
                fix = (
                    "- 在本地单独运行该用例（pytest -k 用例名 -v），观察详细输出\n"
                    "- 若使用 Mock 模式，配置真实 LLM API Key 获得更准确的分析\n"
                    "- 用 Postman 调用相同参数的接口做对比，判断是数据问题还是脚本问题"
                )
                confidence = 40

            results.append(AnalysisResultItem(
                case_name=case.name,
                failure_type=ftype,
                root_cause=root,
                fix_suggestion=fix,
                severity=severity,
                confidence=confidence,
            ))

            severity_counter[severity.value] += 1
            type_counter[ftype] = type_counter.get(ftype, 0) + 1

        # 生成 summary
        summary = self._build_mock_summary(len(failures), type_counter, severity_counter)
        return results, summary

    @staticmethod
    def _build_mock_summary(
        total: int,
        type_counter: dict[str, int],
        severity_counter: dict[str, int],
    ) -> str:
        """构建 Mock 模式的总体摘要。"""
        lines = [
            f"本次共分析 {total} 个失败用例（Mock 规则引擎模式）。",
        ]

        if type_counter:
            top_types = sorted(type_counter.items(), key=lambda x: -x[1])[:3]
            type_desc = "、".join(f"{t}({c})" for t, c in top_types)
            lines.append(f"失败类型主要分布：{type_desc}。")

        risk = "整体风险"
        if severity_counter["Critical"] > 0:
            lines.append(f"包含 {severity_counter['Critical']} 个 Critical 级问题（如 500/连接失败），需要立刻处理。")
            risk += "：极高"
        elif severity_counter["High"] > 0:
            lines.append(f"包含 {severity_counter['High']} 个 High 级问题（如脚本异常/网关错误），应优先修复。")
            risk += "：高"
        elif severity_counter["Medium"] > 0:
            lines.append(f"包含 {severity_counter['Medium']} 个 Medium 级问题（404/422/401 等），属于常规修复范围。")
            risk += "：中"
        else:
            lines.append("多为 Low 级问题，可排期处理。")
            risk += "：低"

        lines.append(risk + "。")
        lines.append("Mock 模式基于关键词规则，分析精度有限。配置真实 LLM API Key 可获得更精准的根因定位。")
        return "\n".join(lines)

    # ----- LLM 模式 -----

    def _analyze_with_llm(
        self,
        failures: list[TestCaseResult],
        stdout_log: str,
    ) -> tuple[list[AnalysisResultItem], str]:
        """调用 LLM 分析，解析 JSON 输出。失败时降级 Mock。"""
        user_prompt = self._build_prompt(failures, stdout_log)
        messages = [
            SystemMessage(content=SYSTEM_PROMPT),
            HumanMessage(content=user_prompt),
        ]

        try:
            response = llm_router.get_llm().invoke(messages)
            parsed = self._parse_json_output(response.content)
            results = [AnalysisResultItem(**r) for r in parsed.get("results", [])]
            summary = parsed.get("summary", "")
            return results, summary
        except Exception as e:
            logger.warning("[AnalysisAgent] LLM 分析失败，降级到 Mock：%s", e)
            return self._analyze_mock(failures, stdout_log)

    @staticmethod
    def _build_prompt(failures: list[TestCaseResult], stdout_log: str) -> str:
        """构建 LLM 用户提示词。"""
        case_lines = []
        for i, f in enumerate(failures, 1):
            case_lines.append(
                f"【失败用例 {i}】\n"
                f"  用例名: {f.name}\n"
                f"  类名: {f.classname}\n"
                f"  失败类型(pytest): {f.failure_type}\n"
                f"  失败信息:\n{f.failure_message}\n"
            )

        prompt = f"""请分析以下 pytest 接口测试的失败用例。

【失败用例列表】（共 {len(failures)} 个）
{chr(10).join(case_lines)}
"""
        if stdout_log:
            prompt += f"""
【stdout 日志片段】（供参考，前 3000 字符）
{stdout_log[:3000]}
"""
        prompt += """
请输出 JSON（不要 ``` 包裹），字段格式见系统提示。
"""
        return prompt

    @staticmethod
    def _parse_json_output(content: str) -> dict:
        """解析 LLM 输出的 JSON。兼容 markdown 代码块包裹和 JSON 数组/对象。"""
        if not content:
            return {}
        stripped = content.strip()

        # 去掉 ```json ... ``` 包裹
        if stripped.startswith("```"):
            first_nl = stripped.find("\n")
            if first_nl != -1:
                stripped = stripped[first_nl + 1:]
            if stripped.rstrip().endswith("```"):
                stripped = stripped.rstrip()[:-3]
            stripped = stripped.strip()

        # 尝试直接 json.loads
        try:
            return json.loads(stripped)
        except json.JSONDecodeError:
            pass

        # 尝试提取第一个 {...} 块
        m = re.search(r"\{[\s\S]*\}", stripped)
        if m:
            try:
                return json.loads(m.group(0))
            except json.JSONDecodeError:
                pass

        raise ValueError(f"无法解析 LLM 输出为 JSON：{stripped[:200]}")


# 全局单例
analysis_agent = AnalysisAgent()
