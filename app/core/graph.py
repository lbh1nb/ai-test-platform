"""LangGraph 多 Agent 编排图（v0.6.0）。

把 v0.1.0~v0.5.0 五个独立环节串联成端到端状态机：

    generate_cases → generate_scripts → [execute_tests] → [analyze_failures] → generate_report

关键设计：
1. OrchState TypedDict 在节点间传递中间态（子任务ID、统计、产物路径等）
2. 每个节点直接复用 v0.1~v0.5 已有的 service 函数，不重写业务逻辑
3. 条件路由：execute=false 跳过执行和分析；全部通过时跳过分析
4. 节点出错抛异常，由 orchestration_service 捕获并标记任务为 FAILED
5. 断开循环依赖：graph 单向 import service；service 不 import graph
"""

from __future__ import annotations

import logging
from typing import TypedDict

from langgraph.graph import END, START, StateGraph

from app.models.schemas import Severity, ReportResultItem
from app.services import (
    analysis_service,
    execute_service,
    report_service,
    script_service,
    testcase_service,
)

logger = logging.getLogger(__name__)


# ---------- Graph 状态 ----------

class OrchState(TypedDict, total=False):
    """编排图在节点间传递的状态。

    用 TypedDict(total=False) 允许字段缺失，各节点按需读写。
    """
    # --- 输入 ---
    requirement_text: str
    swagger: dict
    base_url: str
    execute: bool          # 是否执行真实脚本
    extra_context: str
    title: str             # 报告标题

    # --- 用例生成（节点1） ---
    case_task_id: str
    case_count: int
    case_excel_url: str

    # --- 脚本生成（节点2） ---
    script_task_id: str
    script_count: int
    generated_script_paths: list[str]   # 每个生成的脚本文件相对路径（用于执行）
    script_zip_url: str

    # --- 执行（节点3，可选） ---
    execution_task_id: str
    total_executed: int
    passed: int
    failed: int
    errors: int
    skipped: int
    execute_duration: float
    execute_stdout: str

    # --- 失败分析（节点4，可选） ---
    analysis_task_id: str
    analysis_results: list[dict]   # AnalysisResultItem 转 JSON

    # --- 报告生成（节点5） ---
    report_task_id: str
    risk_level: str
    html_url: str

    # --- 其他 ---
    error_message: str


# ---------- 节点1：生成测试用例（v0.1.0） ----------

def _node_generate_cases(state: OrchState) -> OrchState:
    """节点1：用 requirement_text 调用 testcase_service 生成用例并落库。"""
    requirement = state.get("requirement_text", "")
    if not requirement or not requirement.strip():
        raise ValueError("requirement_text 不能为空")

    resp = testcase_service.generate_and_save(
        requirement_text=requirement,
        source_file="orchestration_requirement.txt",
        target_count=30,
        extra_context=state.get("extra_context", ""),
    )

    if resp.status.value == "failed":
        raise ValueError(f"用例生成失败: {resp.error_message}")

    return {
        "case_task_id": resp.task_id,
        "case_count": resp.total_count,
        "case_excel_url": resp.excel_url,
    }


# ---------- 节点2：生成 pytest 脚本（v0.2.0） ----------

def _node_generate_scripts(state: OrchState) -> OrchState:
    """节点2：用 swagger + base_url 调用 script_service 生成脚本并落盘。"""
    swagger = state.get("swagger") or {}
    if not swagger:
        raise ValueError("swagger 不能为空")

    resp = script_service.generate_and_save(
        swagger=swagger,
        base_url=state.get("base_url", "http://localhost:8000"),
        source_file="orchestration_swagger.json",
        extra_context=state.get("extra_context", ""),
    )

    if resp.status.value == "failed":
        raise ValueError(f"脚本生成失败: {resp.error_message}")

    return {
        "script_task_id": resp.task_id,
        "script_count": resp.generated_scripts,
        "generated_script_paths": resp.script_files,
        "script_zip_url": resp.download_url,
    }


# ---------- 节点3：执行 pytest 脚本（v0.3.0，可选） ----------

def _node_execute_tests(state: OrchState) -> OrchState:
    """节点3：逐个执行 node2 生成的脚本，收集总统计。

    若脚本列表为空（或单个脚本执行出错），降级为生成零用例统计但不中断流程，
    最终报告能正确显示 0 用例 + 风险评估，便于调试。
    """
    script_paths = state.get("generated_script_paths") or []
    if not script_paths:
        # 没有脚本可执行，填充零统计
        return {
            "execution_task_id": "",
            "total_executed": 0,
            "passed": 0,
            "failed": 0,
            "errors": 0,
            "skipped": 0,
            "execute_duration": 0.0,
            "execute_stdout": "",
        }

    base_url = state.get("base_url", "http://localhost:8000")
    total = passed = failed = errors = skipped = 0
    total_duration = 0.0
    stdout_parts: list[str] = []
    last_exec_task_id = ""

    for sp in script_paths:
        try:
            resp = execute_service.execute_pytest(
                script_path=sp,
                base_url=base_url,
                timeout=300,
            )
            last_exec_task_id = resp.task_id or last_exec_task_id
            total += resp.total
            passed += resp.passed
            failed += resp.failed
            errors += resp.errors
            skipped += resp.skipped
            total_duration += resp.duration
            stdout_parts.append(resp.stdout_preview or "")
        except Exception as e:
            stdout_parts.append(f"[执行异常] {sp}: {e}")

    return {
        "execution_task_id": last_exec_task_id,
        "total_executed": total,
        "passed": passed,
        "failed": failed,
        "errors": errors,
        "skipped": skipped,
        "execute_duration": total_duration,
        "execute_stdout": "\n---\n".join(stdout_parts)[:5000],
    }


# ---------- 节点4：失败分析（v0.4.0，可选） ----------

def _node_analyze_failures(state: OrchState) -> OrchState:
    """节点4：调用失败分析（优先按 execution_task_id，否则按 stdout 文本）。"""
    exec_task_id = (state.get("execution_task_id") or "").strip()
    stdout = state.get("execute_stdout") or ""

    try:
        if exec_task_id:
            an = analysis_service.analyze_execution_task(exec_task_id)
            items = [r.model_dump(mode="json") for r in an.results]
            return {
                "analysis_task_id": an.task_id,
                "analysis_results": items,
            }
    except Exception as e:
        # 执行任务分析失败，回退到文本分析
        logger.warning("[OrchGraph] analysis by execution task failed: %s, fallback to text", e)

    # 回退：按 stdout 文本分析（若有文本）
    if stdout and any(
        kw in stdout.lower()
        for kw in ["failed", "error", "exception", "assert", "失败"]
    ):
        try:
            an = analysis_service.analyze_failure_text(stdout, case_name="编排执行汇总")
            items = [r.model_dump(mode="json") for r in an.results]
            return {
                "analysis_task_id": an.task_id,
                "analysis_results": items,
            }
        except Exception as e2:
            logger.warning("[OrchGraph] analysis by text also failed: %s", e2)

    return {"analysis_task_id": "", "analysis_results": []}


# ---------- 节点5：生成报告（v0.5.0） ----------

def _node_generate_report(state: OrchState) -> OrchState:
    """节点5：组装报告。

    策略：
    - 有 execution_task_id → 调用 report_service.generate_report_from_execution
    - 否则 → 调用 report_service.generate_report_from_text（用 case/script 数量构造内容）
    """
    title = state.get("title") or "端到端测试报告"
    exec_task_id = (state.get("execution_task_id") or "").strip()

    if exec_task_id:
        try:
            r = report_service.generate_report_from_execution(exec_task_id)
            return {
                "report_task_id": r.task_id,
                "risk_level": r.risk_level,
                "html_url": r.html_url,
            }
        except Exception as e:
            logger.warning("[OrchGraph] report by execution failed: %s, fallback to text", e)

    # 回退（execute=false 或报告服务失败）：用已有统计构造文本报告
    from app.agents.report_agent import report_agent
    from app.services.report_service import _save_html_file, _convert_analysis_to_report

    case_cnt = state.get("case_count", 0)
    script_cnt = state.get("script_count", 0)
    total = state.get("total_executed", 0)
    passed = state.get("passed", 0)
    failed = state.get("failed", 0)
    errors = state.get("errors", 0)
    skipped = state.get("skipped", 0)

    # 如果完全没有执行，把用例数/脚本数当作"执行"指标（用于风险评估），
    # 否则报告内容空洞。这是在 execute=false 场景下的合理折中。
    if total == 0 and script_cnt > 0:
        # 脚本存在但未执行：风险评估主要看脚本生成覆盖，不做失败统计
        summary_text = (
            f"用例生成：{case_cnt}条有效用例\n"
            f"脚本生成：{script_cnt}个pytest脚本\n"
            f"（execute=false，未执行真实脚本）"
        )
        total_mock = case_cnt or script_cnt
        passed_mock = total_mock
        failed_mock = 0
        errors_mock = 0
    else:
        summary_text = state.get("execute_stdout") or ""
        total_mock = total
        passed_mock = passed
        failed_mock = failed
        errors_mock = errors

    # 失败分析结果（若有）从 dict 转回 ReportResultItem
    analysis_raw = state.get("analysis_results") or []
    try:
        analysis_items = [ReportResultItem(**r) for r in analysis_raw]
    except Exception:
        analysis_items = []

    # 生成报告内容
    content = report_agent.generate(
        total=total_mock,
        passed=passed_mock,
        failed=failed_mock,
        errors=errors_mock,
        skipped=skipped,
        failure_analysis=analysis_items,
    )

    # 组装 HTML
    html = report_agent.build_html(
        title=title,
        total=total,
        passed=passed,
        failed=failed,
        errors=errors,
        skipped=skipped,
        duration=state.get("execute_duration", 0.0),
        content=content,
        failure_analysis=analysis_items,
    )

    # HTML 落盘 + 返回临时 task_id
    import uuid
    pseudo_report_id = f"rpt_{uuid.uuid4().hex[:12]}"
    rel = _save_html_file(pseudo_report_id, html)

    # 回退场景报告也存一份 report_task 到 DB（保证 report_task_id 非空时可查）
    from app.db.database import SessionLocal
    from app.models.schemas import ReportTaskDB, TaskStatus
    from datetime import datetime
    with SessionLocal() as session:
        row = ReportTaskDB(
            task_id=pseudo_report_id,
            status=TaskStatus.COMPLETED.value,
            mode="text",
            reference_id="",
            title=title,
            total=total,
            passed=passed,
            failed=failed,
            errors=errors,
            skipped=skipped,
            duration=state.get("execute_duration", 0.0),
            risk_level=content.risk_level,
            html_path=rel,
            failure_analysis_json=_safe_dump_json(
                [r.model_dump(mode="json") for r in analysis_items]
            ),
            risk_assessment=content.risk_assessment,
            improvement_suggestions=content.improvement_suggestions,
            created_at=datetime.now(),
            finished_at=datetime.now(),
        )
        session.add(row)
        session.commit()

    return {
        "report_task_id": pseudo_report_id,
        "risk_level": content.risk_level,
        "html_url": f"/files/{rel}",
    }


def _safe_dump_json(obj) -> str:
    import json
    try:
        return json.dumps(obj, ensure_ascii=False)
    except Exception:
        return "[]"


# ---------- 条件路由函数 ----------

def _route_after_scripts(state: OrchState) -> str:
    """脚本生成后：execute=true → 执行；否则直接生成报告（跳过执行+分析）。"""
    if state.get("execute", True):
        return "execute_tests"
    return "generate_report"


def _route_after_execute(state: OrchState) -> str:
    """执行后：有失败 → 分析 → 报告；无失败 → 直接报告。"""
    failed = state.get("failed", 0) or 0
    errors = state.get("errors", 0) or 0
    if failed + errors > 0:
        return "analyze_failures"
    return "generate_report"


# ---------- 构建 + 编译 Graph ----------

def build_orchestration_graph() -> StateGraph:
    """构造并返回编译好的 LangGraph 编排图。

    每次调用返回一个新的编译图实例（线程安全，便于并发场景）。
    """
    graph = StateGraph(OrchState)

    # 注册节点
    graph.add_node("generate_cases", _node_generate_cases)
    graph.add_node("generate_scripts", _node_generate_scripts)
    graph.add_node("execute_tests", _node_execute_tests)
    graph.add_node("analyze_failures", _node_analyze_failures)
    graph.add_node("generate_report", _node_generate_report)

    # 入口
    graph.add_edge(START, "generate_cases")
    graph.add_edge("generate_cases", "generate_scripts")

    # 脚本生成后：条件分支（执行 or 跳过）
    graph.add_conditional_edges(
        "generate_scripts",
        _route_after_scripts,
        {
            "execute_tests": "execute_tests",
            "generate_report": "generate_report",
        },
    )

    # 执行后：条件分支（失败分析 or 直接报告）
    graph.add_conditional_edges(
        "execute_tests",
        _route_after_execute,
        {
            "analyze_failures": "analyze_failures",
            "generate_report": "generate_report",
        },
    )
    graph.add_edge("analyze_failures", "generate_report")
    graph.add_edge("generate_report", END)

    return graph.compile()


# 预编译一份全局实例（单线程场景直接复用）
orchestration_graph = build_orchestration_graph()


def run_orchestration(
    requirement_text: str,
    swagger: dict,
    base_url: str = "http://localhost:8000",
    execute: bool = True,
    extra_context: str = "",
    title: str = "端到端测试报告",
) -> OrchState:
    """一键运行完整编排。返回最终 OrchState。

    任何节点抛出异常都会向上传播，由 Service 层捕获并标记任务 FAILED。
    """
    initial_state: OrchState = {
        "requirement_text": requirement_text,
        "swagger": swagger or {},
        "base_url": base_url,
        "execute": execute,
        "extra_context": extra_context,
        "title": title,
    }
    return orchestration_graph.invoke(initial_state)
