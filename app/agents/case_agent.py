"""测试用例生成 Agent。

核心能力：
1. 解析需求文档（纯文本）
2. 按测试方法论自动生成测试用例：
   - 等价类划分（正常值/合法边界）
   - 边界值分析（最大/最小/空值/0值）
   - 异常场景（非法输入/错误处理）
   - 业务流程（正常流/替代流/异常流）
3. 输出结构化 TestCase 列表
4. Mock 模式下返回固定示例用例，保证系统可运行
"""

import json
import logging
import re
from typing import Any

from langchain_core.messages import HumanMessage, SystemMessage

from app.core.llm import llm_router
from app.models.schemas import CaseType, Priority, TestCase

logger = logging.getLogger(__name__)


# ---------- Mock 模式示例用例 ----------

MOCK_TESTCASES = [
    TestCase(
        case_id="TC-001",
        title="用户使用正确账号密码登录",
        priority=Priority.P0,
        case_type=CaseType.FUNCTIONAL,
        precondition="用户已注册，账号未被锁定",
        steps=["打开登录页面", "输入正确的用户名", "输入正确的密码", "点击登录按钮"],
        expected="登录成功，跳转至系统首页，右上角展示登录用户昵称",
        module="用户模块-登录",
    ),
    TestCase(
        case_id="TC-002",
        title="用户输入错误密码",
        priority=Priority.P1,
        case_type=CaseType.EXCEPTION,
        precondition="用户已注册",
        steps=["打开登录页面", "输入正确的用户名", "输入错误的密码", "点击登录按钮"],
        expected="登录失败，页面提示\"用户名或密码错误\"，密码框清空并聚焦",
        module="用户模块-登录",
    ),
    TestCase(
        case_id="TC-003",
        title="用户名为空时点击登录",
        priority=Priority.P1,
        case_type=CaseType.BOUNDARY,
        precondition="无",
        steps=["打开登录页面", "用户名不输入任何内容", "输入任意密码", "点击登录按钮"],
        expected="登录按钮置灰不可点击，或点击后提示\"请输入用户名\"",
        module="用户模块-登录",
    ),
    TestCase(
        case_id="TC-004",
        title="密码为空时点击登录",
        priority=Priority.P1,
        case_type=CaseType.BOUNDARY,
        precondition="无",
        steps=["打开登录页面", "输入正确的用户名", "密码不输入任何内容", "点击登录按钮"],
        expected="登录按钮置灰不可点击，或点击后提示\"请输入密码\"",
        module="用户模块-登录",
    ),
    TestCase(
        case_id="TC-005",
        title="用户名输入最小长度边界值（1个字符）",
        priority=Priority.P2,
        case_type=CaseType.BOUNDARY,
        precondition="无",
        steps=["打开登录页面", "用户名输入1个字符", "输入密码", "点击登录"],
        expected="若系统要求用户名长度>=3，应提示\"用户名长度不足\"",
        module="用户模块-登录",
    ),
    TestCase(
        case_id="TC-006",
        title="用户名输入最大长度边界值（如50个字符）",
        priority=Priority.P2,
        case_type=CaseType.BOUNDARY,
        precondition="无",
        steps=["打开登录页面", "用户名输入最大允许长度字符", "输入密码", "点击登录"],
        expected="提交成功，不会因超长被截断或报错",
        module="用户模块-登录",
    ),
    TestCase(
        case_id="TC-007",
        title="密码输入特殊字符（SQL注入尝试）",
        priority=Priority.P0,
        case_type=CaseType.SECURITY,
        precondition="无",
        steps=["打开登录页面", "用户名输入 admin", '密码输入 \' OR 1=1 --', "点击登录"],
        expected="登录失败，系统不返回任何数据库错误，不会被注入绕过",
        module="用户模块-登录",
    ),
    TestCase(
        case_id="TC-008",
        title="连续5次输入错误密码后账号被锁定",
        priority=Priority.P1,
        case_type=CaseType.SECURITY,
        precondition="用户已注册",
        steps=["打开登录页面", "连续5次输入错误密码并提交"],
        expected="第5次失败后账号被锁定，提示\"账号已锁定，请X分钟后重试\"或找回密码",
        module="用户模块-登录",
    ),
    TestCase(
        case_id="TC-009",
        title="忘记密码-输入已注册邮箱",
        priority=Priority.P1,
        case_type=CaseType.FUNCTIONAL,
        precondition="用户已注册并绑定邮箱",
        steps=["打开登录页面", "点击忘记密码", "输入已注册邮箱", "提交"],
        expected="系统发送重置链接到该邮箱，页面提示\"重置邮件已发送，请查收\"",
        module="用户模块-找回密码",
    ),
    TestCase(
        case_id="TC-010",
        title="登录接口响应时间（并发10次）",
        priority=Priority.P2,
        case_type=CaseType.PERFORMANCE,
        precondition="系统正常运行",
        steps=["使用工具并发10次调用登录接口"],
        expected="95%的请求响应时间 <= 1秒，无5xx错误",
        module="用户模块-登录",
    ),
]


# ---------- System Prompt ----------

SYSTEM_PROMPT = """你是一名资深的测试专家，擅长根据需求文档设计高质量的测试用例。

你的任务是：根据给定的需求文档内容，按照标准的测试方法论生成测试用例。

## 用例设计原则

### 1. 等价类划分（功能测试）
- 正常值等价类：合法、符合规则的输入
- 非法等价类：不符合规则的输入

### 2. 边界值分析（边界测试）
- 最小值、最大值
- 空值、0值、负数
- 刚好等于限制值、超过限制值
- 字符长度边界

### 3. 异常场景（异常测试）
- 非法格式输入
- 缺少必填字段
- 重复提交、并发操作
- 网络异常、超时

### 4. 业务流程
- 正常流：主流程成功场景
- 替代流：分支场景
- 异常流：错误处理流程

### 5. 安全相关（如有涉及）
- SQL注入、XSS、越权访问
- 暴力破解防护、敏感信息加密

## 输出格式

必须输出纯JSON数组，格式如下：
```json
[
  {
    "case_id": "TC-001",
    "title": "用例标题",
    "priority": "P0",
    "case_type": "功能测试",
    "module": "所属模块",
    "precondition": "前置条件",
    "steps": ["步骤1", "步骤2", "步骤3"],
    "expected": "预期结果"
  }
]
```

## 字段要求

- **case_id**: 从 TC-001 开始顺序编号
- **priority**: P0(阻塞)/P1(高)/P2(中)/P3(低)，核心流程=P0，重要功能=P1，一般功能=P2，边缘=P3
- **case_type**: 功能测试/接口测试/边界值测试/异常测试/性能测试/安全测试/兼容性测试
- **steps**: 具体可执行的步骤描述，按操作顺序
- **expected**: 可验证的、明确的预期结果，不要模糊描述
- **module**: 根据需求内容合理划分模块

## 要求

1. 用例数量尽量接近用户要求，但质量优先于数量
2. 确保覆盖核心功能（P0/P1）优先
3. 同一场景不要重复
4. 只输出 JSON，不要任何额外文字、说明或 Markdown 标记
"""


class CaseAgent:
    """测试用例生成 Agent。

    使用方式::

        from app.agents.case_agent import case_agent

        testcases = case_agent.generate(
            requirement_text="需求内容...",
            target_count=20,
        )
    """

    def __init__(self) -> None:
        self._llm_provider = "default"  # 由 llm_router 内部决定

    # ----- 主入口 -----

    def generate(
        self,
        requirement_text: str,
        target_count: int = 30,
        extra_context: str = "",
    ) -> list[TestCase]:
        """根据需求文档生成测试用例。

        Args:
            requirement_text: 需求文档纯文本
            target_count: 期望生成的用例数量
            extra_context: 额外上下文提示

        Returns:
            TestCase 列表

        Raises:
            ValueError: 需求文本为空时
        """
        if not requirement_text or not requirement_text.strip():
            raise ValueError("需求文档内容不能为空")

        # v0.7.0: 标记当前 Agent，供可观测性 Callback 记录
        from app.core.callback import observability_callback
        observability_callback.set_current_agent("case_agent")

        llm = llm_router.get_llm()
        provider_info = llm_router.get_provider_info()

        # Mock 模式直接返回示例用例
        if provider_info["mock_mode"]:
            return self._generate_mock(requirement_text, target_count)

        # 真实 LLM 调用
        return self._generate_with_llm(
            llm, requirement_text, target_count, extra_context
        )

    # ----- Mock 生成 -----

    def _generate_mock(
        self, requirement_text: str, target_count: int
    ) -> list[TestCase]:
        """Mock 模式：基于关键词返回示例用例，数量随 target_count 调整。"""
        # 从需求中提取简单关键词，动态调整示例
        text = requirement_text.lower()
        cases = list(MOCK_TESTCASES)

        # 针对需求关键词添加更多示例（模拟"智能生成"）
        if any(k in text for k in ["注册", "signup", "register"]):
            cases.extend(self._registration_cases())
        if any(k in text for k in ["订单", "order"]):
            cases.extend(self._order_cases())
        if any(k in text for k in ["商品", "产品", "product"]):
            cases.extend(self._product_cases())

        # 按 target_count 截断或填充
        if len(cases) > target_count:
            cases = cases[:target_count]

        # 重新编号
        for idx, tc in enumerate(cases, start=1):
            tc.case_id = f"TC-{idx:03d}"

        return cases

    @staticmethod
    def _registration_cases() -> list[TestCase]:
        return [
            TestCase(
                case_id="TC-REG-001",
                title="正常注册新账号",
                priority=Priority.P0,
                case_type=CaseType.FUNCTIONAL,
                precondition="用户名未被占用",
                steps=["打开注册页面", "输入合法用户名", "输入满足要求的密码", "确认密码", "输入正确验证码", "提交"],
                expected="注册成功，跳转登录页或自动登录",
                module="用户模块-注册",
            ),
            TestCase(
                case_id="TC-REG-002",
                title="用户名已存在时注册",
                priority=Priority.P1,
                case_type=CaseType.EXCEPTION,
                precondition="用户名\"test\"已被注册",
                steps=["打开注册页面", "用户名输入\"test\"", "填写其他合法字段", "提交"],
                expected="提示\"用户名已存在\"，阻止提交",
                module="用户模块-注册",
            ),
        ]

    @staticmethod
    def _order_cases() -> list[TestCase]:
        return [
            TestCase(
                case_id="TC-ORD-001",
                title="正常创建订单",
                priority=Priority.P0,
                case_type=CaseType.FUNCTIONAL,
                precondition="商品有库存，用户已登录",
                steps=["选择商品", "加入购物车", "去结算", "选择收货地址", "提交订单", "完成支付"],
                expected="订单创建成功，状态为待发货，库存相应扣减",
                module="订单模块",
            ),
            TestCase(
                case_id="TC-ORD-002",
                title="库存不足时提交订单",
                priority=Priority.P1,
                case_type=CaseType.EXCEPTION,
                precondition="商品库存为0",
                steps=["将商品加入购物车", "去结算提交订单"],
                expected="提示\"库存不足\"，订单创建失败",
                module="订单模块",
            ),
        ]

    @staticmethod
    def _product_cases() -> list[TestCase]:
        return [
            TestCase(
                case_id="TC-PROD-001",
                title="按关键词搜索商品",
                priority=Priority.P1,
                case_type=CaseType.FUNCTIONAL,
                precondition="无",
                steps=["在搜索框输入关键词\"手机\"", "点击搜索"],
                expected="展示所有名称/描述包含\"手机\"的商品列表",
                module="商品模块-搜索",
            ),
        ]

    # ----- LLM 生成 -----

    def _generate_with_llm(
        self,
        llm: Any,
        requirement_text: str,
        target_count: int,
        extra_context: str,
    ) -> list[TestCase]:
        """调用真实 LLM 生成测试用例。"""
        user_prompt = self._build_user_prompt(
            requirement_text, target_count, extra_context
        )

        messages = [
            SystemMessage(content=SYSTEM_PROMPT),
            HumanMessage(content=user_prompt),
        ]

        try:
            response = llm.invoke(messages)
            json_text = self._extract_json_from_response(response.content)
            data = json.loads(json_text)
            return self._parse_cases(data)
        except (json.JSONDecodeError, ValueError) as e:
            # JSON 解析失败，尝试一次修复
            return self._retry_parse_with_llm(llm, str(e), user_prompt)

    @staticmethod
    def _build_user_prompt(
        requirement_text: str,
        target_count: int,
        extra_context: str,
    ) -> str:
        """构建用户提示词。"""
        # 截断过长的需求，避免超出 Token 限制
        max_length = 12000
        truncated = requirement_text
        if len(truncated) > max_length:
            truncated = truncated[:max_length] + f"...（已截断，原文 {len(requirement_text)} 字符）"

        prompt = f"""
请根据以下需求文档，生成约 {target_count} 条测试用例。

【需求文档】
{truncated}
"""
        if extra_context:
            prompt += f"""
【额外要求】
{extra_context}
"""
        prompt += """
请严格按照 System Prompt 中的 JSON 格式输出，只输出 JSON 数组。
"""
        return prompt

    @staticmethod
    def _extract_json_from_response(content: str) -> str:
        """从 LLM 响应中提取 JSON 部分。

        LLM 有时候会在 JSON 前后加 Markdown 标记或说明文字，
        这里用正则提取出 JSON 数组。
        """
        if not content:
            raise ValueError("LLM 返回内容为空")

        # 方案1：直接尝试解析（最快）
        stripped = content.strip()
        if stripped.startswith("["):
            end = stripped.rfind("]")
            if end != -1:
                return stripped[: end + 1]

        # 方案2：正则找 ```json ... ``` 块
        m = re.search(r"```(?:json)?\s*([\s\S]*?)\s*```", content)
        if m:
            return m.group(1).strip()

        # 方案3：正则找 [ ... ]
        m = re.search(r"\[([\s\S]*)\]", content)
        if m:
            return "[" + m.group(1) + "]"

        raise ValueError("无法从 LLM 响应中提取 JSON")

    def _parse_cases(self, data: list[dict]) -> list[TestCase]:
        """把 JSON 数组解析为 TestCase 列表，容错处理。"""
        cases: list[TestCase] = []
        for idx, item in enumerate(data, start=1):
            try:
                case = TestCase(
                    case_id=item.get("case_id") or f"TC-{idx:03d}",
                    title=str(item.get("title", "")).strip() or "未命名用例",
                    priority=self._safe_enum(
                        Priority, item.get("priority", "P2"), Priority.P2
                    ),
                    case_type=self._safe_enum(
                        CaseType, item.get("case_type", "功能测试"), CaseType.FUNCTIONAL
                    ),
                    module=str(item.get("module", "")).strip(),
                    precondition=str(item.get("precondition", "")).strip(),
                    steps=self._safe_steps(item.get("steps", [])),
                    expected=str(item.get("expected", "")).strip() or "无",
                )
                cases.append(case)
            except Exception as e:
                # 跳过解析失败的单条用例，不影响整体
                logger.warning("[CaseAgent] 跳过解析失败的用例 #%s: %s", idx, e)
                continue

        if not cases:
            raise ValueError("解析后无有效测试用例")

        # 保证编号连续
        for idx, tc in enumerate(cases, start=1):
            tc.case_id = f"TC-{idx:03d}"

        return cases

    @staticmethod
    def _safe_enum(enum_cls, value: str, default) -> Any:
        """安全地转换为枚举值，不认识的值回退到默认。"""
        if value is None:
            return default
        # CaseType 和 Priority 用不同的匹配方式：Priority看value，CaseType看枚举的value
        candidates = list(enum_cls)
        for c in candidates:
            if str(c.value).lower() == str(value).lower():
                return c
            if str(c.name).lower() == str(value).lower():
                return c
        return default

    @staticmethod
    def _safe_steps(raw) -> list[str]:
        """安全地把 steps 转换为字符串列表。"""
        if isinstance(raw, list):
            return [str(s).strip() for s in raw if str(s).strip()]
        if isinstance(raw, str):
            parts = re.split(r"[\n;；]", raw)
            return [s.strip() for s in parts if s.strip()]
        return []

    def _retry_parse_with_llm(
        self, llm: Any, error: str, original_prompt: str
    ) -> list[TestCase]:
        """第一次 JSON 解析失败时，让 LLM 自己修复格式。"""
        repair_prompt = f"""
上一次的输出无法解析为合法的 JSON，错误信息：
{error}

原始需求提示：
{original_prompt}

请重新输出严格的 JSON 数组格式，不要任何额外内容。
"""
        try:
            response = llm.invoke([HumanMessage(content=repair_prompt)])
            json_text = self._extract_json_from_response(response.content)
            data = json.loads(json_text)
            return self._parse_cases(data)
        except Exception as e:
            # 修复失败，降级到 Mock 模式
            logger.warning("[CaseAgent] LLM 修复失败，降级到 Mock：%s", e)
            return MOCK_TESTCASES


# 全局单例
case_agent = CaseAgent()
