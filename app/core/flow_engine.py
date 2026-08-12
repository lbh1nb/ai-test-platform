"""Flow 运行引擎（v0.9.0 业务链路测试核心）。

纯逻辑模块，不依赖数据库。提供三个核心能力：

1. render_template  - 渲染 {{S1.response.data.xxx}} 这样的模板变量
2. run_flow_sync    - 同步执行一条业务链路（支持串行/并发分组/步骤断言/链路断言）
3. diff_runs        - 对比两次 Flow Run 的结果，产出差异字典

执行流程简图：

    排序步骤 → 按 parallel_group 分组 → 逐组执行（串行单步 / 并发多步）
           → 渲染模板 → 发 HTTP 请求 → 记录结果 → 步骤断言
           → 写入 context → 链路断言 → 汇总 FlowRunResult

短路规则：串行步骤请求异常（连接错误/超时）则后续步骤不再执行；
        并发组内所有步骤都执行完，但组内有异常则后续组不再执行。
"""

import json
import re
import time
import uuid
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from typing import Any

import requests

from app.models.schemas import (
    Flow,
    FlowRunItem,
    FlowRunResult,
    FlowStep,
    TaskStatus,
)


# ==========================================
# 函数 1: render_template
# ==========================================

# 匹配 {{xxx.yyy.zzz}} 形式的变量引用
_VAR_PATTERN = re.compile(r"\{\{([^}]+)\}\}")


def _resolve_var(path_str: str, context: dict, original: str) -> str:
    """按点分路径从 context 取值。

    path_str 形如 "S1.response.data.order_no"，逐层从 context 取值。
    任一层不存在则返回 original（保留原始 {{...}}，方便下游排错）。
    取到的值统一转成字符串（dict/list 转 JSON）。
    """
    keys = path_str.split(".")
    current: Any = context
    for key in keys:
        if isinstance(current, dict) and key in current:
            current = current[key]
        else:
            return original
    # dict/list 转成 JSON 字符串，其他类型直接 str()
    if isinstance(current, (dict, list)):
        return json.dumps(current, ensure_ascii=False)
    return str(current)


def render_template(tpl: Any, context: dict) -> Any:
    """渲染模板变量。

    把模板里的 {{S1.response.data.order_no}} 替换成 context 里对应的值。
    支持嵌套字典路径：S1.response.data.order_no = context["S1"]["response"]["data"]["order_no"]
    也支持 {{env.base_url}} 这样的环境变量引用。
    如果引用的路径不存在，保留原始 {{...}} 不替换（让下游报错时能看到是哪个变量没找到）。

    参数:
        tpl: 可以是 str/dict/list/任意类型
        context: {"S1": {"response": {"data": {"order_no": "ORD001"}}}, "env": {"base_url": "http://..."}}
    返回:
        和 tpl 同类型的渲染后值
    """
    if isinstance(tpl, dict):
        return {key: render_template(val, context) for key, val in tpl.items()}
    if isinstance(tpl, list):
        return [render_template(item, context) for item in tpl]
    if isinstance(tpl, str):
        return _VAR_PATTERN.sub(
            lambda m: _resolve_var(m.group(1).strip(), context, m.group(0)),
            tpl,
        )
    # int/float/bool/None 等原样返回
    return tpl


# ==========================================
# 辅助函数：路径取值 / 断言运算
# ==========================================

def _get_by_path(data: Any, path: str) -> Any:
    """按 a.b.c 路径从嵌套 dict/list 取值，路径不存在返回 None。"""
    if not path:
        return data
    current: Any = data
    for key in path.split("."):
        if isinstance(current, dict) and key in current:
            current = current[key]
        elif isinstance(current, list):
            try:
                current = current[int(key)]
            except (ValueError, IndexError):
                return None
        else:
            return None
    return current


def _check_op(op: str, actual: Any, expected: Any) -> bool:
    """执行单个断言运算。"""
    if op == "eq":
        return actual == expected
    if op == "ne":
        return actual != expected
    if op == "gt":
        try:
            return actual > expected
        except TypeError:
            return False
    if op == "lt":
        try:
            return actual < expected
        except TypeError:
            return False
    if op == "contains":
        try:
            return expected in actual
        except TypeError:
            return False
    if op == "regex":
        try:
            return re.search(str(expected), str(actual)) is not None
        except re.error:
            return False
    if op == "exists":
        return actual is not None
    return False


def _run_step_asserts(asserts: list, resp_json: Any, context: dict) -> list[dict]:
    """执行步骤内的断言列表，返回断言结果。"""
    results: list[dict] = []
    for asrt in asserts:
        # expected 可能含 {{变量}}，先渲染
        expected = render_template(asrt.expected, context)

        # field_path 形如 "response.data.order_no"，去掉 "response." 前缀后从 resp_json 取
        path = asrt.field_path
        if path == "response":
            path = ""
        elif path.startswith("response."):
            path = path[len("response."):]

        actual = _get_by_path(resp_json, path) if path else resp_json
        passed = _check_op(asrt.op, actual, expected)

        results.append({
            "desc": asrt.desc,
            "passed": passed,
            "actual": actual,
            "expected": expected,
        })
    return results


def _run_link_asserts(link_asserts: list, context: dict) -> list[dict]:
    """执行跨步骤链路断言：from_step 的字段 == to_step 的字段。"""
    results: list[dict] = []
    for la in link_asserts:
        from_resp = context.get(la.from_step, {}).get("response", {})
        to_resp = context.get(la.to_step, {}).get("response", {})
        from_value = _get_by_path(from_resp, la.from_field)
        to_value = _get_by_path(to_resp, la.to_field)
        results.append({
            "name": la.name,
            "passed": from_value == to_value,
            "from_value": from_value,
            "to_value": to_value,
            "desc": la.desc,
        })
    return results


# ==========================================
# 函数 2: run_flow_sync
# ==========================================

def _execute_step(
    step: FlowStep,
    base_url: str,
    auth_headers: dict,
    context: dict,
) -> tuple[FlowRunItem, dict]:
    """执行单个步骤。

    返回 (执行记录, 需要写入 context 的数据)。
    context 只读：并发时各步骤用执行前的 context 快照，主线程统一写入结果。
    """
    # 1. 渲染模板
    body = render_template(step.body_template, context)
    query = render_template(step.query_template, context)
    headers = render_template(step.headers_template, context)

    # 合并鉴权头（步骤自定义头覆盖鉴权头）
    final_headers = {**auth_headers, **headers}

    # 2. 构造请求预览
    request_preview = json.dumps(
        {
            "method": step.method,
            "path": step.path,
            "body": body,
            "query": query,
        },
        ensure_ascii=False,
    )[:2000]

    # 拼接完整 URL
    url = base_url.rstrip("/") + "/" + step.path.lstrip("/")

    start = time.time()
    try:
        resp = requests.request(
            method=step.method.upper(),
            url=url,
            json=body if body else None,
            params=query if query else None,
            headers=final_headers,
            timeout=30,
        )
        duration_ms = int((time.time() - start) * 1000)

        # 3. 记录响应
        response_snippet = resp.text[:4000]
        try:
            resp_json = resp.json()
        except (ValueError, json.JSONDecodeError):
            resp_json = {}

        # 4. 执行步骤断言
        assert_results = _run_step_asserts(step.step_asserts, resp_json, context)
        # 请求成功发出：passed 由断言决定（无断言则默认通过）
        passed = all(r["passed"] for r in assert_results) if assert_results else True

        item = FlowRunItem(
            step_id=step.step_id,
            name=step.name,
            request_preview=request_preview,
            response_snippet=response_snippet,
            http_status=resp.status_code,
            duration_ms=duration_ms,
            passed=passed,
            step_assert_results=assert_results,
            error="",
        )
        # 5. 准备写入 context 的数据
        ctx_data = {
            step.step_id: {
                "response": resp_json,
                "request": {
                    "method": step.method,
                    "path": step.path,
                    "body": body,
                    "query": query,
                },
            }
        }
        return item, ctx_data

    except requests.exceptions.RequestException as exc:
        # 连接错误/超时等：不抛异常，记入 item.error
        duration_ms = int((time.time() - start) * 1000)
        item = FlowRunItem(
            step_id=step.step_id,
            name=step.name,
            request_preview=request_preview,
            response_snippet="",
            http_status=0,
            duration_ms=duration_ms,
            passed=False,
            step_assert_results=[],
            error=str(exc),
        )
        return item, {}


def _group_steps(steps: list[FlowStep]) -> list[list[FlowStep]]:
    """按 parallel_group 把排序后的步骤分块。

    规则：
    - 空 parallel_group 的步骤各自单独成组（串行执行）
    - 连续的相同非空 parallel_group 的步骤归为一组（并发执行）
    """
    groups: list[list[FlowStep]] = []
    current_group: list[FlowStep] = []
    current_group_name: str | None = None

    for step in steps:
        if step.parallel_group:
            if step.parallel_group == current_group_name:
                current_group.append(step)
            else:
                # 结束上一组
                if current_group:
                    groups.append(current_group)
                current_group = [step]
                current_group_name = step.parallel_group
        else:
            # 串行步骤：先结束当前并发组
            if current_group:
                groups.append(current_group)
                current_group = []
                current_group_name = None
            # 该步骤单独成组
            groups.append([step])

    # 别忘了最后一组
    if current_group:
        groups.append(current_group)

    return groups


def run_flow_sync(
    flow: Flow,
    base_url: str,
    auth_headers: dict,
    extra_vars: dict,
) -> FlowRunResult:
    """同步执行一条业务链路。

    按 order_index 排序步骤，串行执行。
    同一 parallel_group（非空）的步骤用线程池并发执行。
    每步：
      1. 渲染 body/query/headers 模板（context = 已完成步骤的响应 + extra_vars）
      2. 发 HTTP 请求（用 requests 库）
      3. 记录请求预览、响应摘要、HTTP状态码、耗时
      4. 执行 step_asserts（断言结果存入 step_assert_results）
      5. 把本步响应存入 context[step_id] = {"response": resp_json, "request": ...}
    串行模式下任一步骤请求失败（连接错误/超时）则短路，后续步骤不再执行。
    并发组内所有步骤都执行（不受组内其他步骤失败影响），但组失败后后续串行步骤不再执行。
    最后执行 link_asserts：从 context 取 from_step 的 from_field 和 to_step 的 to_field 做比较。
    """
    run_id = f"flowrun_{uuid.uuid4().hex[:12]}"
    started_at = datetime.now().isoformat()
    start_ms = time.time()

    # 初始化 context（保留 extra_vars，确保 env.base_url 可用）
    context: dict = dict(extra_vars)
    if "env" not in context:
        context["env"] = {}
    context["env"]["base_url"] = base_url

    # 空链路直接返回
    if not flow.steps:
        finished_at = datetime.now().isoformat()
        return FlowRunResult(
            run_id=run_id,
            flow_id=flow.flow_id or "",
            status=TaskStatus.COMPLETED,
            started_at=started_at,
            finished_at=finished_at,
            total_steps=0,
            passed_steps=0,
            failed_steps=0,
            pass_rate=0.0,
            duration_ms=int((time.time() - start_ms) * 1000),
            items=[],
            link_assert_results=[],
            error="",
        )

    # 按 order_index 排序
    sorted_steps = sorted(flow.steps, key=lambda s: s.order_index)
    # 分组
    groups = _group_steps(sorted_steps)
    # step_id -> order_index 映射（并发组结果排序用）
    step_order = {s.step_id: s.order_index for s in sorted_steps}

    items: list[FlowRunItem] = []
    short_circuit = False

    for group in groups:
        if short_circuit:
            break

        if len(group) == 1:
            # 单步骤串行执行
            item, ctx_data = _execute_step(group[0], base_url, auth_headers, context)
            items.append(item)
            if ctx_data:
                context.update(ctx_data)
            # 请求异常则短路
            if item.error:
                short_circuit = True
        else:
            # 并发执行整组
            group_results: list[tuple[FlowRunItem, dict]] = []
            with ThreadPoolExecutor(max_workers=len(group)) as executor:
                future_to_step = {
                    executor.submit(_execute_step, step, base_url, auth_headers, context): step
                    for step in group
                }
                for future in as_completed(future_to_step):
                    group_results.append(future.result())

            # 按 order_index 排序，保持结果顺序稳定
            group_results.sort(key=lambda r: step_order.get(r[0].step_id, 0))
            for item, ctx_data in group_results:
                items.append(item)
                if ctx_data:
                    context.update(ctx_data)

            # 组内任一步骤请求异常则短路
            if any(it.error for it, _ in group_results):
                short_circuit = True

    # 执行链路断言
    link_assert_results = _run_link_asserts(flow.link_asserts, context)

    # 统计
    total_steps = len(items)
    passed_steps = sum(1 for it in items if it.passed)
    failed_steps = total_steps - passed_steps
    pass_rate = round(passed_steps / total_steps * 100, 1) if total_steps > 0 else 0.0

    finished_at = datetime.now().isoformat()
    duration_ms = int((time.time() - start_ms) * 1000)

    # 状态：短路（请求异常中断）= FAILED，正常完成 = COMPLETED
    status = TaskStatus.FAILED if short_circuit else TaskStatus.COMPLETED

    error_msg = ""
    if short_circuit:
        failed_items = [it for it in items if it.error]
        if failed_items:
            error_msg = f"步骤 {failed_items[-1].step_id} 请求失败: {failed_items[-1].error}"

    return FlowRunResult(
        run_id=run_id,
        flow_id=flow.flow_id or "",
        status=status,
        started_at=started_at,
        finished_at=finished_at,
        total_steps=total_steps,
        passed_steps=passed_steps,
        failed_steps=failed_steps,
        pass_rate=pass_rate,
        duration_ms=duration_ms,
        items=items,
        link_assert_results=link_assert_results,
        error=error_msg,
    )


# ==========================================
# 函数 3: diff_runs
# ==========================================

def diff_runs(base: FlowRunResult, target: FlowRunResult) -> dict:
    """对比两次 Flow Run 的结果，返回差异字典。

    按 step_id 对齐两次 Run 的 items。
    输出: {
        "summary": {"total": 10, "same": 7, "diff": 2, "new_steps": 1, "removed_steps": 0},
        "step_diffs": [
            {"step_id": "S1", "name": "创建订单", "base_status": 200, "target_status": 200,
             "base_passed": True, "target_passed": True, "status_changed": False, "passed_changed": False},
            ...
        ],
        "link_assert_diffs": [
            {"name": "目的地一致", "base_passed": True, "target_passed": False, "changed": True},
            ...
        ]
    }
    """
    base_steps = {item.step_id: item for item in base.items}
    target_steps = {item.step_id: item for item in target.items}

    base_ids = set(base_steps.keys())
    target_ids = set(target_steps.keys())

    common_ids = base_ids & target_ids
    new_ids = target_ids - base_ids
    removed_ids = base_ids - target_ids

    step_diffs: list[dict] = []
    same_count = 0
    diff_count = 0

    for step_id in common_ids:
        b = base_steps[step_id]
        t = target_steps[step_id]
        status_changed = b.http_status != t.http_status
        passed_changed = b.passed != t.passed
        changed = status_changed or passed_changed
        if changed:
            diff_count += 1
        else:
            same_count += 1
        step_diffs.append({
            "step_id": step_id,
            "name": t.name,
            "base_status": b.http_status,
            "target_status": t.http_status,
            "base_passed": b.passed,
            "target_passed": t.passed,
            "status_changed": status_changed,
            "passed_changed": passed_changed,
        })

    # 链路断言对比（按 name 对齐）
    base_links = {la["name"]: la for la in base.link_assert_results}
    target_links = {la["name"]: la for la in target.link_assert_results}
    all_link_names = list(base_links.keys()) + [
        n for n in target_links.keys() if n not in base_links
    ]

    link_assert_diffs: list[dict] = []
    for name in all_link_names:
        b = base_links.get(name, {})
        t = target_links.get(name, {})
        b_passed = b.get("passed")
        t_passed = t.get("passed")
        link_assert_diffs.append({
            "name": name,
            "base_passed": b_passed,
            "target_passed": t_passed,
            "changed": b_passed != t_passed,
        })

    return {
        "summary": {
            "total": len(base_steps),
            "same": same_count,
            "diff": diff_count,
            "new_steps": len(new_ids),
            "removed_steps": len(removed_ids),
        },
        "step_diffs": step_diffs,
        "link_assert_diffs": link_assert_diffs,
    }
