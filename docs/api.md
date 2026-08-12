# API 详细文档

本文档详细说明 AI测试效能平台 的所有 API 接口。

## 基础信息

- 基础URL：`http://localhost:8000`
- 交互式文档：`http://localhost:8000/docs`
- 所有接口返回 JSON 格式数据

## 通用响应格式

成功响应：
```json
{
  "status": "completed",
  ...
}
```

失败响应（业务异常被捕获）：
```json
{
  "status": "failed",
  "error_message": "错误详情"
}
```

HTTP 错误码：
- `400`：请求参数错误（如不支持的文件格式）
- `404`：资源不存在
- `422`：请求体校验失败
- `500`：服务器内部错误

---

## v0.1.0 - 测试用例生成

### 1. 上传文档生成用例

```
POST /api/testcases/generate
```

上传需求文档（.docx/.md/.txt），自动生成测试用例。

**请求参数：**
| 参数 | 位置 | 类型 | 必填 | 说明 |
|------|------|------|------|------|
| file | form | file | 是 | 需求文档 |
| target_count | query | int | 否 | 期望用例数量，默认30，范围1-200 |
| extra_context | query | string | 否 | 额外要求 |

**响应示例：**
```json
{
  "task_id": "task_abc123",
  "status": "completed",
  "total_count": 10,
  "by_type": {"功能测试": 2, "异常测试": 1, "边界值测试": 4, "安全测试": 2, "性能测试": 1},
  "by_priority": {"P0": 2, "P1": 5, "P2": 3},
  "testcases": [
    {
      "case_id": "TC-001",
      "title": "用户使用正确账号密码登录",
      "priority": "P0",
      "case_type": "功能测试",
      "module": "用户模块-登录",
      "precondition": "用户已注册",
      "steps": ["打开登录页面", "输入正确用户名和密码", "点击登录"],
      "expected": "登录成功，跳转首页"
    }
  ],
  "excel_url": "/files/data/reports/task_abc123_testcases.xlsx"
}
```

### 2. 文本方式生成用例

```
POST /api/testcases/generate/text
```

直接传需求文本内容，生成测试用例。

**请求体：**
```json
{
  "requirement_text": "需求内容...",
  "target_count": 30,
  "extra_context": ""
}
```

### 3. 查询任务用例

```
GET /api/testcases/{task_id}
```

查询指定任务生成的测试用例。

### 4. 导出 Excel

```
GET /api/testcases/{task_id}/export
```

下载测试用例 Excel 文件。

**响应：** 二进制文件流，content-type 为 `application/vnd.openxmlformats-officedocument.spreadsheetml.sheet`

### 5. 任务列表

```
GET /api/testcases?page=1&page_size=20
```

分页查询生成任务历史。

---

## v0.2.0 - 接口脚本生成

### 1. 上传 Swagger 生成脚本

```
POST /api/scripts/generate
```

上传 Swagger JSON 文件，生成 pytest 接口测试脚本。

**请求参数：**
| 参数 | 位置 | 类型 | 必填 | 说明 |
|------|------|------|------|------|
| file | form | file | 是 | Swagger JSON 文件 |
| base_url | query | string | 否 | 被测服务URL，默认 http://localhost:8000 |
| extra_context | query | string | 否 | 额外要求 |

**响应示例：**
```json
{
  "task_id": "script_abc123",
  "status": "completed",
  "total_endpoints": 12,
  "generated_scripts": 1,
  "by_method": {"GET": 8, "POST": 4},
  "endpoints": [
    {
      "method": "GET",
      "path": "/api/users",
      "summary": "获取用户列表",
      "tags": ["用户"],
      "parameters": [...]
    }
  ],
  "script_files": ["data/scripts/script_abc123_test_api.py"],
  "download_url": "/files/data/reports/script_abc123_scripts.zip",
  "script_preview": "脚本内容预览..."
}
```

### 2. JSON 方式生成脚本

```
POST /api/scripts/generate/json
```

直接传 Swagger JSON 对象。

**请求体：**
```json
{
  "swagger": {...},
  "base_url": "http://localhost:8000",
  "extra_context": ""
}
```

### 3. 查询脚本任务详情

```
GET /api/scripts/{task_id}
```

返回脚本任务详情，包含脚本内容预览（前 3000 字符）。

### 4. 下载脚本 zip 包

```
GET /api/scripts/{task_id}/download
```

下载脚本压缩包，包含：
- `test_api.py` - pytest 接口测试脚本
- `conftest.py` - pytest 配置（含 base_url fixture）
- `requirements.txt` - 依赖列表
- `README.md` - 使用说明

**响应：** 二进制文件流，content-type 为 `application/zip`

### 5. 脚本任务列表

```
GET /api/scripts?page=1&page_size=20
```

---

## v0.3.0 - 测试执行

### 1. 执行 pytest 脚本

```
POST /api/execute/pytest
```

执行指定的 pytest 测试脚本，返回通过/失败/错误/跳过统计 + 失败用例详情。

**请求体：**
```json
{
  "script_path": "data/scripts/script_abc_test_api.py",
  "base_url": "http://localhost:8000",
  "timeout": 300,
  "extra_args": []
}
```

| 参数 | 类型 | 必填 | 说明 |
|------|------|------|------|
| script_path | string | 是 | 脚本文件路径（相对项目根目录或绝对路径） |
| base_url | string | 否 | 被测服务URL，注入为环境变量 BASE_URL，默认 http://localhost:8000 |
| timeout | int | 否 | 执行超时秒数，默认300，范围1-3600 |
| extra_args | string[] | 否 | 额外 pytest 参数，如 `["-k", "login"]` |

**响应示例：**
```json
{
  "task_id": "exec_abc123",
  "status": "completed",
  "total": 12,
  "passed": 10,
  "failed": 2,
  "errors": 0,
  "skipped": 0,
  "pass_rate": 83.3,
  "duration": 5.23,
  "failed_cases": [
    {
      "name": "test_get_users_success",
      "classname": "test_api.TestApiEndpoints",
      "status": "failed",
      "duration": 1.2,
      "failure_message": "AssertionError: assert 500 == 200",
      "failure_type": "AssertionError"
    }
  ],
  "report_url": "/files/data/reports/pytest_abc123.xml",
  "stdout_preview": "============================= test session starts =============================..."
}
```

**说明：**
- `status` 为 `completed` 表示执行完成（可能有失败用例）；`failed` 表示执行本身失败（文件不存在/超时等）
- `base_url` 会通过环境变量 `BASE_URL` 注入，脚本中可用 `os.environ.get("BASE_URL")` 读取
- 执行结果会生成 JUnit XML 报告文件，可通过 `report_url` 下载

### 2. 查询执行结果详情

```
GET /api/execute/{task_id}
```

返回执行任务详情，含统计、通过率、stdout 预览（前3000字符）。

**响应示例：**
```json
{
  "task_id": "exec_abc123",
  "status": "completed",
  "script_path": "data/scripts/script_abc_test_api.py",
  "base_url": "http://localhost:8000",
  "total": 12,
  "passed": 10,
  "failed": 2,
  "errors": 0,
  "skipped": 0,
  "duration": 5.23,
  "pass_rate": 83.3,
  "report_url": "/files/data/reports/pytest_abc123.xml",
  "stdout_preview": "...",
  "error_message": "",
  "created_at": "2026-08-10T15:00:00",
  "finished_at": "2026-08-10T15:00:05"
}
```

### 3. 执行历史列表

```
GET /api/execute?page=1&page_size=20
```

分页查询执行任务历史。

---

## v0.4.0 - 失败分析

### 1. 按执行任务 ID 分析

```
POST /api/analysis/execution
```

自动从 v0.3.0 的执行任务中提取失败用例（从 stdout_log 中解析 FAILED 行），
调用失败分析 Agent 返回每条失败的根因 + 修复建议 + 严重程度 + 置信度。

**请求体：**
```json
{
  "execution_task_id": "exec_abc123"
}
```

**响应示例：**
```json
{
  "task_id": "ana_xyz789",
  "status": "completed",
  "mode": "execution",
  "reference_id": "exec_abc123",
  "total_failures": 2,
  "results": [
    {
      "case_name": "test_get_user_not_found",
      "failure_type": "HTTP_500",
      "root_cause": "被测服务返回 500 内部错误，通常是：1) DB 查询空指针/约束冲突；2) 下游缓存/消息服务挂了；3) 入参走了未覆盖的代码分支。",
      "fix_suggestion": "- 查后端 error 日志定位 stack trace 和异常类型\n- 相同入参在 Postman 重试确认是否稳定复现\n- 检查下游依赖服务健康状况",
      "severity": "Critical",
      "confidence": 85
    }
  ],
  "summary": "本次共分析 2 个失败用例，包含 1 个 Critical 级问题（500 错误），需立刻处理。整体风险：极高。"
}
```

### 2. 按原始失败文本分析

```
POST /api/analysis/text
```

独立入口，粘贴任意 pytest 失败日志/堆栈/断言信息进行分析，
不依赖执行任务。适合快速分析贴出来的错误信息。

**请求体：**
```json
{
  "failure_text": "AssertionError: assert 500 == 200\n  full diff:\n  - 500\n  + 200",
  "case_name": "test_xxx_success"
}
```

| 参数 | 类型 | 必填 | 说明 |
|------|------|------|------|
| failure_text | string | 是 | 失败信息原始文本 |
| case_name | string | 否 | 用例名称，默认"自定义分析" |

### 3. 查询分析结果详情

```
GET /api/analysis/{task_id}
```

返回分析任务的完整信息：逐条分析结果 + 总体摘要。

### 4. 分析历史列表

```
GET /api/analysis?page=1&page_size=20
```

分页查询分析任务历史。

---

## v0.5.0 - 测试报告生成

### 1. 按执行任务 ID 生成报告

```
POST /api/reports/execution
```

自动汇总 v0.3.0 执行任务的统计 → 调用 v0.4.0 失败分析 → 生成风险评估和改进建议 →
输出可在浏览器打开的 HTML 报告。

**请求体：**
```json
{
  "execution_task_id": "exec_abc123"
}
```

**响应示例：**
```json
{
  "task_id": "rpt_def456",
  "status": "completed",
  "mode": "execution",
  "reference_id": "exec_abc123",
  "title": "测试报告 - 执行任务 exec_abc123",
  "total": 12,
  "passed": 10,
  "failed": 2,
  "errors": 0,
  "skipped": 0,
  "pass_rate": 83.3,
  "duration": 5.23,
  "risk_level": "极高",
  "risk_assessment": "本次测试共执行 12 个用例...",
  "improvement_suggestions": "- 优先修复 Critical/High 级问题...\n- 检查被测服务稳定性...",
  "failure_analysis": [
    {
      "case_name": "test_create_order",
      "failure_type": "HTTP_500",
      "root_cause": "被测服务返回 500 内部错误...",
      "fix_suggestion": "- 查后端 error 日志...",
      "severity": "Critical"
    }
  ],
  "html_url": "/files/data/reports/rpt_def456_report.html",
  "error_message": ""
}
```

### 2. 按原始结果文本生成报告

```
POST /api/reports/text
```

独立入口，粘贴 pytest 输出/统计行/失败日志，自动解析统计并生成报告。
若提供 total/passed/failed 等字段则直接使用，否则从文本推断。

**请求体：**
```json
{
  "result_text": "=== 10 passed, 2 failed in 5.23s ===\nFAILED test_x.py::test_a - AssertionError",
  "total": 12,
  "passed": 10,
  "failed": 2,
  "errors": 0,
  "skipped": 0,
  "title": "回归测试报告"
}
```

| 参数 | 类型 | 必填 | 说明 |
|------|------|------|------|
| result_text | string | 是 | 测试结果原始文本 |
| total | int | 否 | 用例总数，0表示从文本推断 |
| passed | int | 否 | 通过数 |
| failed | int | 否 | 失败数 |
| errors | int | 否 | 错误数 |
| skipped | int | 否 | 跳过数 |
| title | string | 否 | 报告标题，默认"测试报告" |

### 3. 查询报告详情

```
GET /api/reports/{task_id}
```

返回报告任务的完整信息：统计、风险评估、改进建议、失败分析列表、HTML 下载地址。

### 4. 报告历史列表

```
GET /api/reports?page=1&page_size=20
```

分页查询报告任务历史。

### 5. 下载 HTML 报告

直接访问响应中的 `html_url` 字段（如 `/files/data/reports/rpt_def456_report.html`），
浏览器会打开/下载生成的 HTML 报告，可在本地直接查看。

---

## v0.6.0 - LangGraph 多 Agent 端到端编排

### 1. 一键端到端编排

```
POST /api/orchestration/run
```

一次性传入需求文本 + Swagger JSON，LangGraph 状态机自动依次跑完整条链路：
**生成测试用例 → 生成pytest脚本 → [可选]执行脚本 → [可选]失败分析 → 生成HTML报告**。

**请求体：**
```json
{
  "requirement_text": "用户可以登录、登出、修改密码。登录接口返回 token。",
  "swagger": {
    "openapi": "3.0.0",
    "info": {"title": "用户服务", "version": "1.0"},
    "paths": {
      "/api/login": {
        "post": {
          "summary": "用户登录",
          "requestBody": {"required": true, "content": {"application/json": {"schema": {"type": "object", "properties": {"username": {"type": "string"}, "password": {"type": "string"}}}}},
          "responses": {"200": {"description": "登录成功"}}
        }
      }
    }
  },
  "base_url": "http://localhost:8000",
  "execute": true,
  "extra_context": "",
  "title": "端到端用户登录测试报告"
}
```

| 参数 | 类型 | 必填 | 说明 |
|------|------|------|------|
| requirement_text | string | 是 | 需求文档纯文本（用例生成用） |
| swagger | object | 是 | Swagger/OpenAPI JSON（脚本生成用） |
| base_url | string | 否 | 被测服务 BASE_URL，默认 http://localhost:8000 |
| execute | bool | 否 | 是否执行真实脚本，默认 true；false 时跳过执行/分析，只产出用例+脚本+基础报告 |
| extra_context | string | 否 | 额外上下文，如：仅生成 GET 接口用例 |
| title | string | 否 | 最终报告标题，默认"端到端测试报告" |

**响应示例：**
```json
{
  "task_id": "orch_abc123def456",
  "status": "completed",
  "current_stage": "completed",
  "case_task_id": "gen_xxx",
  "script_task_id": "script_xxx",
  "execution_task_id": "exec_xxx",
  "analysis_task_id": "anal_xxx",
  "report_task_id": "rpt_xxx",
  "case_count": 15,
  "script_count": 2,
  "total_executed": 6,
  "pass_rate": 66.7,
  "risk_level": "极高",
  "html_url": "/files/data/reports/rpt_xxx_report.html",
  "zip_download_url": "/files/data/reports/script_xxx_scripts.zip",
  "excel_url": "/api/testcases/export?task_id=gen_xxx",
  "passed": 4,
  "failed": 2,
  "errors": 0,
  "skipped": 0,
  "duration": 3.2,
  "error_message": ""
}
```

### 2. 查询编排详情

```
GET /api/orchestration/{task_id}
```

返回编排任务的完整状态：当前 stage、各子任务 ID、统计、HTML 报告 URL。

### 3. 编排历史列表

```
GET /api/orchestration?page=1&page_size=20
```

分页查询历史。

### 典型使用场景

- **场景 A：有真实被测服务** → `execute=true` + 正确 `base_url`，走完完整 5 节点链路
- **场景 B：无真实服务（纯演示）** → `execute=false`，跳过执行环节，仍然产出用例+脚本+（基于规模评估的）基础报告和HTML

---

## v0.7.0 - LLM 可观测性

通过 LangChain Callback 自动采集所有真实 LLM 调用（Mock 模式不触发），数据持久化到 SQLite，支持多维统计和失败率告警。

### 1. LLM 调用统计

```
GET /api/observability/stats
```

返回总览统计 + 多维统计（by_agent/by_provider/by_model）+ 失败率告警判定。

**查询参数：**
| 参数 | 类型 | 必填 | 说明 |
|------|------|------|------|
| threshold | int | 否 | 失败率告警阈值百分比，默认10，范围0-100 |

**响应示例：**
```json
{
  "total_calls": 120,
  "success_calls": 115,
  "failed_calls": 5,
  "success_rate": 95.83,
  "total_tokens": 156800,
  "prompt_tokens": 120000,
  "completion_tokens": 36800,
  "total_cost": 0.2356,
  "avg_elapsed_seconds": 1.823,
  "by_agent": {
    "case_agent": {
      "calls": 30,
      "success": 30,
      "failed": 0,
      "success_rate": 100.0,
      "total_tokens": 45000,
      "prompt_tokens": 35000,
      "completion_tokens": 10000,
      "total_cost": 0.055,
      "avg_elapsed_seconds": 1.5
    },
    "script_agent": {
      "calls": 50,
      "success": 48,
      "failed": 2,
      "success_rate": 96.0,
      "total_tokens": 70000,
      "total_cost": 0.12,
      "avg_elapsed_seconds": 2.1
    }
  },
  "by_provider": {
    "deepseek": {"calls": 120, "success": 115, "failed": 5, "...": "..."}
  },
  "by_model": {
    "deepseek-chat": {"calls": 120, "success": 115, "failed": 5, "...": "..."}
  },
  "alert": false,
  "alert_message": "",
  "alert_threshold_percent": 10,
  "mock_mode": false
}
```

**告警判定：** 失败率 > 阈值时 `alert=true`，例如失败率 20%、阈值 10% 时返回：
```json
{
  "alert": true,
  "alert_message": "失败率 20.0% 超过阈值 10%，共 24 次失败，请检查 LLM 服务状态和 API Key 配置。",
  "alert_threshold_percent": 10
}
```

### 2. LLM 调用记录查询

```
GET /api/observability/records
```

按时间倒序返回 LLM 调用记录，支持按 Agent 和成功状态过滤。

**查询参数：**
| 参数 | 类型 | 必填 | 说明 |
|------|------|------|------|
| limit | int | 否 | 最多返回条数，默认50，范围1-500 |
| agent | string | 否 | 按来源Agent过滤：case_agent/script_agent/analysis_agent/report_agent |
| success | bool | 否 | true=仅成功，false=仅失败，不传=全部 |

**响应示例：**
```json
{
  "total": 2,
  "limit": 50,
  "items": [
    {
      "timestamp": "2026-08-10 15:30:25",
      "provider": "deepseek",
      "model": "deepseek-chat",
      "agent": "case_agent",
      "elapsed_seconds": 1.523,
      "prompt_tokens": 1200,
      "completion_tokens": 350,
      "total_tokens": 1550,
      "cost": 0.0019,
      "success": true,
      "error": ""
    },
    {
      "timestamp": "2026-08-10 15:29:10",
      "provider": "deepseek",
      "model": "deepseek-chat",
      "agent": "script_agent",
      "elapsed_seconds": 0.8,
      "prompt_tokens": 800,
      "completion_tokens": 0,
      "total_tokens": 800,
      "cost": 0.0008,
      "success": false,
      "error": "ConnectionError: Failed to establish connection"
    }
  ]
}
```

**示例请求：**
```bash
# 查询最近10条 case_agent 的调用记录
curl "http://localhost:8000/api/observability/records?agent=case_agent&limit=10"

# 仅查询失败的调用
curl "http://localhost:8000/api/observability/records?success=false"
```

### 3. 内存版快速统计

```
GET /api/observability/memory
```

不查 DB，直接从内存中的 Callback 单例返回快速统计，适用于高频场景的即时概览。服务重启后内存记录清空。

**响应示例：**
```json
{
  "total_calls": 15,
  "success_calls": 14,
  "failed_calls": 1,
  "success_rate": 93.33,
  "total_tokens": 18500,
  "total_cost": 0.0256,
  "avg_elapsed_seconds": 1.6
}
```

### 4. 清空内存记录

```
POST /api/observability/clear
```

清空内存中的调用记录，**不影响 DB 持久化数据**。用于测试场景或释放内存。

**响应示例：**
```json
{
  "cleared_memory_records": 15,
  "db_records_preserved": true,
  "message": "已清空 15 条内存记录，DB 数据不受影响。"
}
```

### 说明

- **Mock 模式**：未配置真实 LLM API Key 时，`mock_mode` 为 `true`，不会产生真实调用记录
- **成本估算**：基于 `MODEL_PRICING` 内置定价表（DeepSeek/Qwen/GLM/Kimi 9 个模型），元/千token
- **Agent 维度**：由各 Agent 在调用 LLM 前通过 `set_current_agent` 标记，确保每条记录归属到具体 Agent
- **全局注入**：`LLMRouter.get_llm` 自动注入 observability_callback，用户无需手动配置

---

## v0.8.0 - 一站式快速开始（前端配置 + 一键执行）

> 让用户在浏览器里填完所有配置并一键执行完整测试流程，无需手动改 yaml 文件。

### 1. 一站式快速开始页面

```
GET /quickstart
```

返回 `app/static/quickstart.html` 前端页面。页面分为 5 步：
1. 基本信息（报告标题 + 需求文本）
2. 接口定义（Swagger JSON，可一键加载演示数据）
3. 环境配置（多套环境 + base_url + 只读保护）
4. 登录鉴权（Bearer/APIKey/Cookie/Basic 4 种方式）
5. 检查并执行（3 套企业模板一键加载 + 执行选项 + 一键执行）

### 2. 读取所有企业配置

```
GET /api/quickstart/load
```

读取 `config/auth.yaml`、`config/environments.yaml`、`config/assertions.yaml` 三个文件，返回合并后的配置 JSON 给前端表单回填。

**响应：** `AllConfigModel`

```json
{
  "auth": { "enabled": false, "type": "bearer", ... },
  "environments": { "default_env": "dev", "environments": [ ... ] },
  "assertions": { "enabled": false, "max_response_time": 3, ... }
}
```

### 3. 保存配置到 yaml 文件

```
POST /api/quickstart/save
```

把前端表单内容写回 `config/*.yaml` 三个文件。

**请求体：** `AllConfigModel`

**响应：**
```json
{ "status": "ok", "message": "配置已保存到 config/*.yaml" }
```

### 4. 一站式执行完整测试

```
POST /api/quickstart/run
```

接收前端一次性提交的全部内容（需求 + Swagger + 三套配置），执行端到端编排。

**请求体：** `QuickstartRunRequest`

| 字段 | 类型 | 必填 | 说明 |
|------|------|------|------|
| title | string | 否 | 报告标题，默认「快速测试」 |
| requirement_text | string | 是 | 需求文本 |
| swagger | object | 是 | Swagger/OpenAPI JSON 对象 |
| execute | bool | 否 | 是否真的执行脚本，默认 true |
| environment | string | 否 | 使用哪套环境，默认 dev |
| base_url | string | 否 | 被测服务地址，为空时用环境的 base_url |
| auth | AuthConfigModel | 否 | 鉴权配置（不传则不启用鉴权） |
| environments | EnvironmentsConfigModel | 否 | 环境列表 |
| assertions | AssertionsConfigModel | 否 | 断言规则 |
| save_config | bool | 否 | 是否同时保存配置到 yaml 文件，默认 false |

**处理流程：**
1. 把前端传来的三套配置临时应用到 `enterprise_config` 全局单例（本次执行生效，不写文件）
2. 如果 `save_config=true`，同时保存到 `config/*.yaml`
3. 解析 `base_url`：优先用请求里的，为空时用环境配置里的，再为空时回退到 `http://localhost:8000`
4. 只读环境保护：如果选中的环境 `read_only=true`，强制 `execute=false`
5. 调用 `orchestration_service.run_end_to_end` 执行完整流程

**响应：** `OrchestrationResponse` + 3 个附加字段

```json
{
  "task_id": "orch_xxx",
  "status": "completed",
  "current_stage": "completed",
  "case_count": 13,
  "script_count": 1,
  "passed": 0,
  "failed": 0,
  "pass_rate": 0,
  "risk_level": "",
  "html_url": "/files/data/reports/rpt_xxx.html",
  "zip_download_url": "/files/data/reports/script_xxx.zip",
  "excel_url": "/files/data/reports/task_xxx.xlsx",
  "effective_base_url": "http://localhost:8000",
  "actual_executed": false,
  "environment": "dev"
}
```

### 5. 获取 3 套企业模板

```
GET /api/quickstart/templates
```

返回 `config/templates/` 下的 3 套企业模板配置，供前端「一键加载模板」功能使用。

**响应：**
```json
{
  "templates": {
    "ecommerce": { "auth": {...}, "environments": {...}, "assertions": {...} },
    "internal-oa": { "auth": {...}, "environments": {...}, "assertions": {...} },
    "open-platform": { "auth": {...}, "environments": {...}, "assertions": {...} }
  }
}
```

---

## 通用接口

### 首页

```
GET /
```

返回平台版本和可用功能列表。

### 一站式快速开始页面

```
GET /quickstart
```

返回前端 HTML 页面，浏览器里填完所有配置并一键执行，无需改 yaml 文件。

### 健康检查

```
GET /health
```

返回 `{"status": "ok"}`。

### OpenAPI 文档

```
GET /docs          # 交互式文档（Swagger UI）
GET /openapi.json  # OpenAPI 规范文档
```
