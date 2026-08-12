"""测试报告生成 Agent。

核心能力：
1. 接收执行统计（total/passed/failed/errors/skipped）+ 失败分析结果
2. 生成风险评估（低/中/高/极高）+ 改进建议
3. 组装成美观的 HTML 报告（可在浏览器直接打开）
4. Mock 模式：基于规则的风险评估 + 模板化 HTML
5. LLM 模式：LLM 生成更深入的风险评估和改进建议
"""

import json
import logging
import re
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from langchain_core.messages import HumanMessage, SystemMessage

from app.core.llm import llm_router
from app.models.schemas import ReportResultItem, Severity

logger = logging.getLogger(__name__)


# ---------- System Prompt（LLM 模式使用） ----------

SYSTEM_PROMPT = """你是一名资深的测试报告分析师，擅长根据测试执行结果生成专业的风险评估和改进建议。

## 输出格式

请严格输出 JSON，不要 markdown 标记，不要任何说明文字。格式：

```json
{
  "risk_level": "低|中|高|极高",
  "risk_assessment": "风险评估（200-300字，分析失败模式、影响范围、紧急程度）",
  "improvement_suggestions": "改进建议（分点，每条以 - 开头，覆盖测试覆盖、脚本质量、被测服务稳定性等方面）"
}
```

## 风险等级判断标准

- **极高**：通过率 < 50%，或存在 Critical 级失败（500/连接失败），核心业务链路受阻
- **高**：通过率 50%-80%，或存在 High 级失败（脚本异常/网关错误），阻塞回归
- **中**：通过率 80%-95%，存在 Medium 级失败（404/422/401），属于常规修复范围
- **低**：通过率 >= 95%，仅有少量 Low 级问题或全部通过

## 分析原则

1. 先看通过率和失败用例的严重程度分布
2. 风险评估要说明：失败模式归纳 + 影响的业务范围 + 紧急程度
3. 改进建议要可操作：测试覆盖、脚本健壮性、被测服务稳定性、CI集成等维度
4. 语气专业客观，不夸大不缩小
"""


# ---------- 报告内容数据结构 ----------

@dataclass
class ReportContent:
    """报告生成的结构化内容（由 Agent 生成，Service 组装 HTML）。"""

    risk_level: str = "低"
    risk_assessment: str = ""
    improvement_suggestions: str = ""
    mock_mode: bool = True


# ---------- Mock 规则引擎 ----------

def _compute_mock_risk(
    total: int,
    passed: int,
    failed: int,
    errors: int,
    failure_analysis: list[ReportResultItem],
) -> tuple[str, str, str]:
    """Mock 模式：基于通过率和严重程度分布计算风险等级和评估。

    返回 (risk_level, risk_assessment, improvement_suggestions)
    """
    pass_rate = (passed / total * 100) if total > 0 else 100.0
    failed_total = failed + errors

    # 严重程度统计
    severity_count = {"Critical": 0, "High": 0, "Medium": 0, "Low": 0}
    type_count: dict[str, int] = {}
    for item in failure_analysis:
        severity_count[item.severity.value] = severity_count.get(item.severity.value, 0) + 1
        type_count[item.failure_type] = type_count.get(item.failure_type, 0) + 1

    # 风险等级判定
    # total=0（没有用例）或全部通过且无失败分析 → 低
    if total == 0:
        risk_level = "低"
    elif pass_rate < 50 or severity_count["Critical"] > 0:
        risk_level = "极高"
    elif pass_rate < 80 or severity_count["High"] > 0:
        risk_level = "高"
    elif pass_rate < 95 or severity_count["Medium"] > 0:
        risk_level = "中"
    else:
        risk_level = "低"

    # 风险评估
    assessment_lines = [
        f"本次测试共执行 {total} 个用例，通过 {passed} 个，失败 {failed} 个，错误 {errors} 个，通过率 {pass_rate:.1f}%。",
    ]

    if failed_total == 0:
        assessment_lines.append("全部用例通过，未发现缺陷，本次测试结果可信度高。")
    else:
        # 失败类型归纳
        if type_count:
            top_types = sorted(type_count.items(), key=lambda x: -x[1])[:3]
            type_desc = "、".join(f"{t}({c}个)" for t, c in top_types)
            assessment_lines.append(f"失败类型主要分布：{type_desc}。")

        # 严重程度影响
        if severity_count["Critical"] > 0:
            assessment_lines.append(
                f"包含 {severity_count['Critical']} 个 Critical 级问题（如500错误/连接失败），"
                f"影响核心业务链路，建议立即修复并阻塞发布。"
            )
        elif severity_count["High"] > 0:
            assessment_lines.append(
                f"包含 {severity_count['High']} 个 High 级问题（如脚本异常/网关错误），"
                f"阻塞回归测试，应优先修复。"
            )
        elif severity_count["Medium"] > 0:
            assessment_lines.append(
                f"包含 {severity_count['Medium']} 个 Medium 级问题（如404/422/401），"
                f"属于常规修复范围，可排期处理。"
            )
        else:
            assessment_lines.append("多为 Low 级问题，风险较低，可择机修复。")

    assessment_lines.append(f"综合评估风险等级：{risk_level}。")
    risk_assessment = "\n".join(assessment_lines)

    # 改进建议
    suggestions_parts = []

    if failed_total == 0:
        suggestions_parts.append("- 保持当前测试覆盖度，持续补充边界场景和异常场景用例")
        suggestions_parts.append("- 考虑将测试脚本接入 CI/CD，每次提交自动触发回归")
        suggestions_parts.append("- 定期审查测试数据，避免因数据过期导致误报")
    else:
        if severity_count["Critical"] > 0 or severity_count["High"] > 0:
            suggestions_parts.append("- 优先修复 Critical/High 级问题，修复后重新执行回归验证")
        if type_count.get("Connection", 0) > 0 or type_count.get("Timeout", 0) > 0:
            suggestions_parts.append("- 检查被测服务的稳定性和部署配置，确认 BASE_URL 和网络连通性")
        if type_count.get("HTTP_500", 0) > 0:
            suggestions_parts.append("- 与后端团队协作排查500错误，补充对应分支的单元测试")
        if type_count.get("HTTP_422", 0) > 0 or type_count.get("HTTP_400", 0) > 0:
            suggestions_parts.append("- 校对测试脚本参数与最新接口契约，必要时重新生成脚本")
        if type_count.get("Syntax", 0) > 0:
            suggestions_parts.append("- 修复脚本本身的运行时异常（AttributeError/KeyError等），增强脚本健壮性")

        suggestions_parts.append("- 补充失败场景的回归用例，确保修复后不再复现")
        suggestions_parts.append("- 将测试脚本接入 CI/CD，每次提交自动触发，及早发现问题")

    if not suggestions_parts:
        suggestions_parts.append("- 持续优化测试覆盖，关注核心业务链路")

    suggestions_parts.append(
        "- Mock 模式基于规则生成建议，配置真实 LLM API Key 可获得更深入的分析"
    )

    improvement_suggestions = "\n".join(suggestions_parts)

    return risk_level, risk_assessment, improvement_suggestions


# ---------- HTML 模板 ----------

def _severity_color(severity: str) -> str:
    """严重程度对应的颜色。"""
    colors = {
        "Critical": "#dc3545",  # 红
        "High": "#fd7e14",      # 橙
        "Medium": "#ffc107",    # 黄
        "Low": "#28a745",       # 绿
    }
    return colors.get(severity, "#6c757d")


def _risk_badge_color(risk_level: str) -> str:
    """风险等级徽章颜色。"""
    colors = {
        "极高": "#dc3545",
        "高": "#fd7e14",
        "中": "#ffc107",
        "低": "#28a745",
    }
    return colors.get(risk_level, "#6c757d")


def _pass_rate_color(pass_rate: float) -> str:
    """通过率颜色。"""
    if pass_rate >= 95:
        return "#28a745"
    if pass_rate >= 80:
        return "#ffc107"
    if pass_rate >= 50:
        return "#fd7e14"
    return "#dc3545"


def _escape_html(text: str) -> str:
    """转义 HTML 特殊字符。"""
    if not text:
        return ""
    return (
        text.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
        .replace("\n", "<br>")
    )


def _build_failure_table(failure_analysis: list[ReportResultItem]) -> str:
    """构建失败用例分析表格 HTML。"""
    if not failure_analysis:
        return '<p style="color:#28a745;font-weight:bold;">本次测试无失败用例。</p>'

    rows = []
    for item in failure_analysis:
        color = _severity_color(item.severity.value)
        rows.append(f"""
        <tr>
            <td>{_escape_html(item.case_name)}</td>
            <td><span class="badge" style="background:{color};">{_escape_html(item.failure_type)}</span></td>
            <td><span class="badge" style="background:{color};">{_escape_html(item.severity.value)}</span></td>
            <td>{_escape_html(item.root_cause)}</td>
            <td>{_escape_html(item.fix_suggestion)}</td>
        </tr>""")

    return f"""
    <table class="failure-table">
        <thead>
            <tr>
                <th>用例名称</th>
                <th>失败类型</th>
                <th>严重程度</th>
                <th>根因分析</th>
                <th>修复建议</th>
            </tr>
        </thead>
        <tbody>
            {"".join(rows)}
        </tbody>
    </table>"""


def build_html_report(
    title: str,
    total: int,
    passed: int,
    failed: int,
    errors: int,
    skipped: int,
    duration: float,
    risk_level: str,
    risk_assessment: str,
    improvement_suggestions: str,
    failure_analysis: list[ReportResultItem],
    mock_mode: bool = True,
) -> str:
    """组装完整的 HTML 报告。

    Args:
        title: 报告标题
        total/passed/failed/errors/skipped: 执行统计
        duration: 总耗时（秒）
        risk_level: 风险等级
        risk_assessment: 风险评估
        improvement_suggestions: 改进建议
        failure_analysis: 失败用例分析列表
        mock_mode: 是否Mock模式生成

    Returns:
        完整的 HTML 字符串
    """
    pass_rate = (passed / total * 100) if total > 0 else 0.0
    pass_color = _pass_rate_color(pass_rate)
    risk_color = _risk_badge_color(risk_level)
    failure_table = _build_failure_table(failure_analysis)
    gen_time = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    mode_tag = "Mock 模式（规则引擎）" if mock_mode else "LLM 智能分析"

    # 改进建议转列表
    suggestions_html = ""
    for line in improvement_suggestions.split("\n"):
        line = line.strip()
        if line.startswith("-"):
            suggestions_html += f"<li>{_escape_html(line[1:].strip())}</li>"
        elif line:
            suggestions_html += f"<li>{_escape_html(line)}</li>"
    if not suggestions_html:
        suggestions_html = "<li>暂无建议</li>"

    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>{_escape_html(title)}</title>
    <style>
        * {{ margin: 0; padding: 0; box-sizing: border-box; }}
        body {{
            font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", "PingFang SC", "Microsoft YaHei", sans-serif;
            background: #f5f7fa;
            color: #333;
            line-height: 1.6;
            padding: 20px;
        }}
        .container {{ max-width: 1100px; margin: 0 auto; background: #fff; border-radius: 12px; box-shadow: 0 2px 12px rgba(0,0,0,0.08); overflow: hidden; }}
        .header {{
            background: linear-gradient(135deg, #4472C4 0%, #5b9bd5 100%);
            color: #fff;
            padding: 30px 40px;
        }}
        .header h1 {{ font-size: 26px; margin-bottom: 8px; }}
        .header .meta {{ font-size: 14px; opacity: 0.9; }}
        .header .mode-tag {{
            display: inline-block; background: rgba(255,255,255,0.2);
            padding: 2px 10px; border-radius: 10px; font-size: 12px; margin-left: 10px;
        }}
        .section {{ padding: 25px 40px; border-bottom: 1px solid #eee; }}
        .section:last-child {{ border-bottom: none; }}
        .section h2 {{
            font-size: 18px; color: #4472C4; margin-bottom: 16px;
            padding-left: 12px; border-left: 4px solid #4472C4;
        }}
        .stats-grid {{ display: grid; grid-template-columns: repeat(5, 1fr); gap: 15px; margin-bottom: 20px; }}
        .stat-card {{
            background: #f8f9fa; border-radius: 8px; padding: 18px; text-align: center;
        }}
        .stat-card .num {{ font-size: 28px; font-weight: bold; }}
        .stat-card .label {{ font-size: 13px; color: #666; margin-top: 4px; }}
        .stat-card.pass .num {{ color: #28a745; }}
        .stat-card.fail .num {{ color: #dc3545; }}
        .stat-card.error .num {{ color: #fd7e14; }}
        .stat-card.skip .num {{ color: #6c757d; }}
        .stat-card.total .num {{ color: #4472C4; }}
        .pass-rate-bar {{
            background: #e9ecef; border-radius: 20px; height: 24px; overflow: hidden;
            margin-top: 10px; position: relative;
        }}
        .pass-rate-fill {{
            background: {pass_color}; height: 100%; border-radius: 20px;
            transition: width 0.6s ease;
        }}
        .pass-rate-text {{
            position: absolute; top: 0; left: 0; right: 0; bottom: 0;
            display: flex; align-items: center; justify-content: center;
            color: #fff; font-size: 12px; font-weight: bold; text-shadow: 0 1px 2px rgba(0,0,0,0.3);
        }}
        .risk-box {{
            background: #f8f9fa; border-left: 4px solid {risk_color};
            padding: 15px 20px; border-radius: 4px; margin-bottom: 12px;
        }}
        .risk-box .level {{
            display: inline-block; background: {risk_color}; color: #fff;
            padding: 4px 14px; border-radius: 12px; font-weight: bold; font-size: 14px;
            margin-bottom: 8px;
        }}
        .risk-box .assessment {{ color: #555; font-size: 14px; }}
        .failure-table {{
            width: 100%; border-collapse: collapse; font-size: 13px;
        }}
        .failure-table th {{
            background: #4472C4; color: #fff; padding: 10px; text-align: left;
            font-weight: 600;
        }}
        .failure-table td {{
            padding: 10px; border-bottom: 1px solid #eee; vertical-align: top;
        }}
        .failure-table tbody tr:hover {{ background: #f8f9fa; }}
        .badge {{
            display: inline-block; color: #fff; padding: 2px 8px;
            border-radius: 10px; font-size: 11px; font-weight: 600;
        }}
        .suggestions ul {{ padding-left: 20px; }}
        .suggestions li {{ margin-bottom: 8px; color: #555; }}
        .footer {{
            text-align: center; padding: 20px; color: #999; font-size: 12px;
            background: #f8f9fa;
        }}
        .footer a {{ color: #4472C4; text-decoration: none; }}
    </style>
</head>
<body>
    <div class="container">
        <div class="header">
            <h1>{_escape_html(title)}
                <span class="mode-tag">{mode_tag}</span>
            </h1>
            <div class="meta">生成时间：{gen_time} ｜ 耗时：{duration:.2f} 秒</div>
        </div>

        <div class="section">
            <h2>执行统计</h2>
            <div class="stats-grid">
                <div class="stat-card total">
                    <div class="num">{total}</div>
                    <div class="label">用例总数</div>
                </div>
                <div class="stat-card pass">
                    <div class="num">{passed}</div>
                    <div class="label">通过</div>
                </div>
                <div class="stat-card fail">
                    <div class="num">{failed}</div>
                    <div class="label">失败</div>
                </div>
                <div class="stat-card error">
                    <div class="num">{errors}</div>
                    <div class="label">错误</div>
                </div>
                <div class="stat-card skip">
                    <div class="num">{skipped}</div>
                    <div class="label">跳过</div>
                </div>
            </div>
            <div class="pass-rate-bar">
                <div class="pass-rate-fill" style="width:{pass_rate:.1f}%;"></div>
                <div class="pass-rate-text">通过率 {pass_rate:.1f}%</div>
            </div>
        </div>

        <div class="section">
            <h2>风险评估</h2>
            <div class="risk-box">
                <div class="level">风险等级：{risk_level}</div>
                <div class="assessment">{_escape_html(risk_assessment)}</div>
            </div>
        </div>

        <div class="section">
            <h2>失败用例分析（共 {len(failure_analysis)} 条）</h2>
            {failure_table}
        </div>

        <div class="section suggestions">
            <h2>改进建议</h2>
            <ul>
                {suggestions_html}
            </ul>
        </div>

        <div class="footer">
            由 AI测试效能平台 v0.5.0 自动生成 ｜ <a href="/docs">API 文档</a>
        </div>
    </div>
</body>
</html>"""


# ---------- Agent 主体 ----------

class ReportAgent:
    """测试报告生成 Agent。

    使用方式::

        from app.agents.report_agent import report_agent

        content = report_agent.generate(
            total=12, passed=10, failed=2, errors=0, skipped=0,
            failure_analysis=[...],
        )

        # 生成 HTML
        html = report_agent.build_html("测试报告", stats, content, analysis)
    """

    def generate(
        self,
        total: int,
        passed: int,
        failed: int,
        errors: int,
        skipped: int,
        failure_analysis: list[ReportResultItem],
    ) -> ReportContent:
        """生成报告的结构化内容（风险等级+评估+建议）。

        Args:
            total/passed/failed/errors/skipped: 执行统计
            failure_analysis: 失败用例分析列表（来自 v0.4.0）

        Returns:
            ReportContent 结构化内容
        """
        # v0.7.0: 标记当前 Agent，供可观测性 Callback 记录
        from app.core.callback import observability_callback
        observability_callback.set_current_agent("report_agent")

        llm = llm_router.get_llm()
        provider_info = llm_router.get_provider_info()

        if provider_info["mock_mode"]:
            return self._generate_mock(
                total, passed, failed, errors, skipped, failure_analysis
            )
        return self._generate_with_llm(
            total, passed, failed, errors, skipped, failure_analysis
        )

    def build_html(
        self,
        title: str,
        total: int,
        passed: int,
        failed: int,
        errors: int,
        skipped: int,
        duration: float,
        content: ReportContent,
        failure_analysis: list[ReportResultItem],
    ) -> str:
        """组装 HTML 报告。"""
        return build_html_report(
            title=title,
            total=total,
            passed=passed,
            failed=failed,
            errors=errors,
            skipped=skipped,
            duration=duration,
            risk_level=content.risk_level,
            risk_assessment=content.risk_assessment,
            improvement_suggestions=content.improvement_suggestions,
            failure_analysis=failure_analysis,
            mock_mode=content.mock_mode,
        )

    # ----- Mock 模式 -----

    def _generate_mock(
        self,
        total: int,
        passed: int,
        failed: int,
        errors: int,
        skipped: int,
        failure_analysis: list[ReportResultItem],
    ) -> ReportContent:
        """Mock 模式：基于规则计算风险等级和评估。"""
        risk_level, assessment, suggestions = _compute_mock_risk(
            total, passed, failed, errors, failure_analysis
        )
        return ReportContent(
            risk_level=risk_level,
            risk_assessment=assessment,
            improvement_suggestions=suggestions,
            mock_mode=True,
        )

    # ----- LLM 模式 -----

    def _generate_with_llm(
        self,
        total: int,
        passed: int,
        failed: int,
        errors: int,
        skipped: int,
        failure_analysis: list[ReportResultItem],
    ) -> ReportContent:
        """调用 LLM 生成风险评估和改进建议。失败时降级 Mock。"""
        user_prompt = self._build_prompt(
            total, passed, failed, errors, skipped, failure_analysis
        )
        messages = [
            SystemMessage(content=SYSTEM_PROMPT),
            HumanMessage(content=user_prompt),
        ]

        try:
            response = llm_router.get_llm().invoke(messages)
            parsed = self._parse_json_output(response.content)
            return ReportContent(
                risk_level=parsed.get("risk_level", "低"),
                risk_assessment=parsed.get("risk_assessment", ""),
                improvement_suggestions=parsed.get("improvement_suggestions", ""),
                mock_mode=False,
            )
        except Exception as e:
            logger.warning("[ReportAgent] LLM 生成失败，降级到 Mock：%s", e)
            return self._generate_mock(
                total, passed, failed, errors, skipped, failure_analysis
            )

    @staticmethod
    def _build_prompt(
        total: int,
        passed: int,
        failed: int,
        errors: int,
        skipped: int,
        failure_analysis: list[ReportResultItem],
    ) -> str:
        """构建 LLM 用户提示词。"""
        pass_rate = (passed / total * 100) if total > 0 else 0.0

        prompt = f"""请根据以下测试执行结果生成风险评估和改进建议。

【执行统计】
- 用例总数：{total}
- 通过：{passed}
- 失败：{failed}
- 错误：{errors}
- 跳过：{skipped}
- 通过率：{pass_rate:.1f}%

【失败用例分析】（共 {len(failure_analysis)} 条）
"""
        if not failure_analysis:
            prompt += "（无失败用例）\n"
        else:
            for i, item in enumerate(failure_analysis, 1):
                prompt += (
                    f"{i}. 用例名: {item.case_name}\n"
                    f"   失败类型: {item.failure_type}\n"
                    f"   严重程度: {item.severity.value}\n"
                    f"   根因: {item.root_cause}\n"
                )

        prompt += """
请输出 JSON（不要 ``` 包裹），字段格式见系统提示。
"""
        return prompt

    @staticmethod
    def _parse_json_output(content: str) -> dict:
        """解析 LLM 输出的 JSON。兼容 markdown 代码块包裹。"""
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

        # 直接 json.loads
        try:
            return json.loads(stripped)
        except json.JSONDecodeError:
            pass

        # 提取第一个 {...} 块
        m = re.search(r"\{[\s\S]*\}", stripped)
        if m:
            try:
                return json.loads(m.group(0))
            except json.JSONDecodeError:
                pass

        raise ValueError(f"无法解析 LLM 输出为 JSON：{stripped[:200]}")


# 全局单例
report_agent = ReportAgent()
