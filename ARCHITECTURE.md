# AI测试效能平台 - 架构文档

## 一、项目定位

**用AI工具赋能测试流程，提升测试效率。**

把 LLM / Agent 嵌入测试流程的各个环节，替代"写用例、写脚本、写报告"等重复人工劳动，让测试人员聚焦在质量策略与风险判断上。

### 核心价值

| 痛点 | AI解决方案 | 预期收益 |
|------|-----------|---------|
| 手写测试用例耗时 | LLM解析需求文档，自动生成等价类/边界值/异常场景用例 | 用例编写效率提升 5-10 倍 |
| 接口测试脚本重复 | LLM读Swagger，自动生成pytest脚本+断言 | 脚本编写从小时级降到分钟级 |
| 失败定位困难 | LLM分析失败日志，定位根因并给出修复建议 | 排查时间缩短 50% |
| 测试报告编写繁琐 | LLM汇总测试结果，生成可读报告+风险评估 | 报告生成自动化 |

## 二、系统架构

```mermaid
flowchart TB
    subgraph 用户层
        U1[Web界面 Vue3]
        U2[REST API]
    end

    subgraph 应用层[FastAPI 应用层]
        A1[用例生成 API]
        A2[脚本生成 API]
        A3[执行调度 API]
        A4[报告生成 API]
    end

    subgraph AI引擎层[LangGraph 多Agent编排]
        E1[用例生成Agent]
        E2[脚本生成Agent]
        E3[智能断言Agent]
        E4[失败分析Agent]
        E5[报告生成Agent]
        E1 -.状态流转.-> E2
        E2 -.-> E3
        E3 -.-> E4
        E4 -.-> E5
    end

    subgraph 核心层
        C1[LLM统一路由<br/>DeepSeek/通义/智谱]
        C2[文档解析器<br/>docx/md/swagger]
        C3[可观测性Callback<br/>token/成本/耗时]
    end

    subgraph 执行层
        R1[pytest执行器]
        R2[JMeter执行器]
    end

    subgraph 数据层
        D1[(SQLite<br/>用例/任务/报告)]
        D2[文件存储<br/>脚本/报告]
    end

    U1 --> A1 & A2 & A3 & A4
    U2 --> A1 & A2 & A3 & A4
    A1 --> E1
    A2 --> E2
    A3 --> R1 & R2
    A4 --> E5
    E1 & E2 & E3 & E4 & E5 --> C1
    E1 --> C2
    R1 & R2 --> E4
    E1 & E2 & E4 & E5 --> D1
    E2 --> D2
    E5 --> D2
    C1 --> C3
```

## 三、目录结构

```
ai-test-platform/
├── README.md                      # 项目说明
├── ARCHITECTURE.md                # 架构文档（本文件）
├── requirements.txt               # Python依赖
├── .env.example                   # 环境变量模板
├── run.py                         # 启动入口（Web 服务）
├── cli.py                         # 命令行工具（CI/CD 集成，v0.7.0）
├── start.bat                      # Windows 一键启动脚本（v0.7.0）
├── start.sh                       # Linux/macOS 一键启动脚本（v0.7.0）
├── conftest.py                    # pytest 配置（DB 初始化兜底）
├── config.py                      # 配置管理
│
├── config/                        # 企业适配配置目录（v0.7.0，默认全部关闭）
│   ├── auth.yaml                  # 鉴权配置（Bearer/APIKey/Cookie/Basic）
│   ├── environments.yaml          # 环境隔离（dev/test/staging/prod）
│   └── assertions.yaml            # 自定义断言规则（状态码/字段/响应结构）
│
├── app/                           # 应用主目录
│   ├── __init__.py
│   ├── main.py                    # FastAPI 应用入口
│   │
│   ├── api/                       # API 路由层
│   │   ├── __init__.py
│   │   ├── testcase.py            # 用例生成相关接口
│   │   ├── script.py              # 脚本生成相关接口
│   │   ├── execute.py             # 测试执行相关接口
│   │   ├── analysis.py            # 失败分析相关接口
│   │   ├── report.py              # 报告生成相关接口
│   │   ├── orchestration.py       # 端到端编排相关接口（v0.6.0）
│   │   ├── observability.py       # LLM可观测性相关接口（v0.7.0）
│   │   ├── quickstart.py          # 一站式配置/执行接口（v0.8.0）
│   │   ├── flow.py                # 业务链路接口（v0.9.0）
│   │   ├── guide.py               # 智能向导接口（cURL解析/需求分析/数据生成，v1.0.0）
│   │   ├── page.py                # 页面感知接口（打开/填充/抓取/截图/Word，v1.0.0）
│   │   └── settings.py            # 系统设置接口（LLM 接入配置+热更新，v1.1.0）
│   │
│   ├── agents/                    # AI Agent 层
│   │   ├── __init__.py
│   │   ├── case_agent.py          # 测试用例生成Agent
│   │   ├── script_agent.py        # 脚本生成Agent
│   │   ├── assertion_agent.py     # 智能断言Agent（规划中）
│   │   ├── analysis_agent.py      # 失败分析Agent
│   │   └── report_agent.py        # 报告生成Agent
│   │
│   ├── core/                      # 核心组件层
│   │   ├── __init__.py
│   │   ├── llm.py                 # LLM统一路由（多模型切换 + 热更新 reload）
│   │   ├── graph.py               # LangGraph多Agent编排
│   │   ├── callback.py            # LLM可观测性Callback
│   │   ├── parser.py              # 文档解析（docx/md/swagger多版本兼容）
│   │   ├── enterprise_config.py   # 企业适配配置加载器（鉴权/环境/断言）
│   │   ├── flow_engine.py         # 业务链路运行引擎（变量渲染/并发/Diff，v0.9.0）
│   │   └── logging_config.py      # 统一日志配置（文件轮转+控制台）
│   │
│   ├── services/                  # 业务服务层
│   │   ├── __init__.py
│   │   ├── testcase_service.py    # 用例管理业务
│   │   ├── script_service.py      # 脚本管理业务
│   │   ├── execute_service.py     # 执行管理业务
│   │   ├── analysis_service.py    # 失败分析业务
│   │   ├── report_service.py      # 报告生成业务
│   │   ├── orchestration_service.py # 端到端编排业务（v0.6.0）
│   │   ├── observability_service.py # LLM可观测性业务（v0.7.0）
│   │   ├── flow_service.py        # 业务链路业务（v0.9.0）
│   │   ├── guide_service.py       # 智能向导业务（v1.0.0）
│   │   ├── page_analyzer.py       # 页面元素分析/智能填充（Playwright，v1.0.0）
│   │   ├── page_sessions.py       # 页面会话管理（TTL+并发保护+自动清理，v1.0.0）
│   │   ├── word_generator.py      # Word 用例文档生成（v1.0.0）
│   │   └── file_cleanup.py        # 数据产物清理（保留最新N份，v1.0.0）
│   │
│   ├── executors/                 # 测试执行器层
│   │   ├── __init__.py
│   │   ├── pytest_runner.py       # pytest执行器
│   │   └── jmeter_runner.py       # JMeter执行器
│   │
│   ├── models/                    # 数据模型层
│   │   ├── __init__.py
│   │   └── schemas.py             # Pydantic数据模型
│   │
│   └── db/                        # 数据库层
│       ├── __init__.py
│       └── database.py            # SQLite连接管理
│
├── tests/                         # 单元测试
│   ├── __init__.py
│   ├── conftest.py                # 测试夹具（执行器/分析/报告共用脚手架）
│   ├── test_agents/               # Agent测试
│   ├── test_api/                  # API测试
│   ├── test_core/                 # 核心组件测试
│   └── test_executors/            # 执行器测试
│
├── data/                          # 运行时数据（运行时自动生成，git 忽略）
│   ├── uploads/                   # 上传文件
│   ├── scripts/                   # 生成的脚本
│   ├── reports/                   # 生成的报告（XML/HTML/zip/xlsx）
│   └── testdata.db                # SQLite数据库（运行时自动创建）
│
└── docs/                          # 补充文档
    ├── USAGE.md                   # 详细使用指南（v0.7.0）
    ├── api.md                     # API详细文档
    └── deployment.md              # 部署文档
```

## 四、核心数据流

### 4.1 测试用例生成流程

```mermaid
sequenceDiagram
    participant U as 用户
    participant API as 用例API
    participant P as 文档解析器
    participant A as 用例Agent
    participant L as LLM
    participant DB as 数据库

    U->>API: 上传需求文档(docx/md)
    API->>P: 解析文档
    P-->>API: 提取需求文本
    API->>A: 调用用例生成Agent
    A->>L: 发送Prompt(需求+用例模板)
    L-->>A: 返回结构化用例JSON
    A->>DB: 存储用例
    A-->>API: 返回用例列表
    API-->>U: 返回用例+Excel下载链接
```

### 4.2 接口测试脚本生成与执行流程

```mermaid
sequenceDiagram
    participant U as 用户
    participant API as 脚本API
    participant A as 脚本Agent
    participant L as LLM
    participant R as pytest执行器
    participant AN as 失败分析Agent

    U->>API: 上传Swagger文档
    API->>A: 调用脚本生成Agent
    A->>L: 解析接口+生成pytest脚本
    L-->>A: 返回脚本代码
    A-->>API: 返回脚本文件
    U->>API: 确认执行
    API->>R: 执行pytest
    R-->>API: 返回执行结果
    alt 存在失败
        API->>AN: 调用失败分析Agent
        AN->>L: 分析失败日志
        L-->>AN: 返回根因+修复建议
        AN-->>API: 返回分析结果
    end
    API-->>U: 返回执行结果+分析报告
```

## 五、API 设计

| 接口 | 方法 | 路径 | 说明 |
|------|------|------|------|
| 生成测试用例 | POST | `/api/testcases/generate` | 上传需求文档，生成测试用例 |
| 获取用例列表 | GET | `/api/testcases` | 分页查询历史用例 |
| 导出用例Excel | GET | `/api/testcases/{id}/export` | 导出为Excel |
| 生成接口脚本 | POST | `/api/scripts/generate` | 上传Swagger，生成pytest脚本 |
| 生成智能断言 | POST | `/api/scripts/assertions` | 根据响应生成断言 |
| 执行pytest | POST | `/api/execute/pytest` | 执行pytest脚本 |
| 执行JMeter | POST | `/api/execute/jmeter` | 执行JMeter脚本 |
| 失败分析(按任务) | POST | `/api/analysis/execution` | 按执行任务做失败分析 |
| 失败分析(按文本) | POST | `/api/analysis/text` | 按原始文本做失败分析 |
| 生成报告(按任务) | POST | `/api/reports/execution` | 按执行任务生成HTML报告 |
| 生成报告(按文本) | POST | `/api/reports/text` | 按原始结果文本生成HTML报告 |
| 获取报告 | GET | `/api/reports/{id}` | 获取报告详情 |
| 端到端编排 | POST | `/api/orchestration/run` | 一键跑完用例→脚本→执行→分析→报告 |
| 编排详情 | GET | `/api/orchestration/{task_id}` | 查询编排任务详情 |
| LLM统计 | GET | `/api/observability/stats` | LLM调用总览+多维统计+告警 |
| LLM记录 | GET | `/api/observability/records` | LLM调用记录查询（支持过滤） |
| LLM内存统计 | GET | `/api/observability/memory` | 内存版快速统计 |
| 清空内存记录 | POST | `/api/observability/clear` | 清空内存调用记录 |
| 查询任务状态 | GET | `/api/tasks/{task_id}` | 查询异步任务状态 |
| 一站式配置读取 | GET | `/api/quickstart/load` | 读取 3 套 yaml 配置（v0.8.0） |
| 一站式配置保存 | POST | `/api/quickstart/save` | 写回 yaml（v0.8.0） |
| 一站式执行 | POST | `/api/quickstart/run` | 浏览器一键跑完整编排（v0.8.0） |
| 企业模板 | GET | `/api/quickstart/templates` | 3 套企业模板（v0.8.0） |
| 业务链路 | * | `/api/flow/*` | Flow/Run/Diff/影响分析共 14 个端点（v0.9.0） |
| 智能向导 | POST | `/api/guide/parse-curl` 等 | cURL解析/需求分析/数据生成/接口提取（v1.0.0） |
| 页面感知 | POST | `/api/page/*` | 打开页面/智能填充/接口抓取/截图/Word 生成（v1.0.0） |
| LLM 配置读取 | GET | `/api/settings/llm` | 读取当前模型配置（Key 脱敏）（v1.1.0） |
| LLM 配置保存 | POST | `/api/settings/llm` | 写 .env + 热更新，免重启（v1.1.0） |
| LLM 连接测试 | POST | `/api/settings/llm/test` | 真实调一次模型验证连通性（v1.1.0） |

## 六、技术选型

| 层级 | 技术 | 选型理由 |
|------|------|---------|
| AI框架 | LangChain 1.0 + LangGraph | 多Agent编排能力强，简历已有经验 |
| LLM | DeepSeek / 通义千问 | 国产模型，OpenAI兼容API，成本低 |
| 后端框架 | FastAPI | 异步高性能，自动生成文档 |
| 数据库 | SQLite + SQLModel | 零配置，单文件，够用 |
| 测试执行 | pytest + JMeter | 行业标准，简历已掌握 |
| 前端 | Vue 3 + TypeScript | 简历已掌握 |
| 部署 | Docker | 一键部署 |

## 七、多Agent编排设计

基于 LangGraph 状态机编排，5个Agent按状态流转：

```mermaid
stateDiagram-v2
    [*] --> 解析需求
    解析需求 --> 生成用例: 需求文档
    生成用例 --> 生成脚本: Swagger文档
    生成脚本 --> 生成断言: 接口响应
    生成断言 --> 执行测试: 用户确认
    执行测试 --> 失败分析: 存在失败
    执行测试 --> 生成报告: 全部通过
    失败分析 --> 生成报告: 分析完成
    生成报告 --> [*]
```

### 各Agent职责

| Agent | 输入 | 输出 | 核心Prompt策略 |
|-------|------|------|---------------|
| 用例生成Agent | 需求文档 | 结构化用例JSON | 等价类划分+边界值+异常场景 |
| 脚本生成Agent | Swagger | pytest脚本 | requests+pytest框架 |
| 智能断言Agent | 接口响应 | 断言代码 | 字段类型+业务规则+状态码 |
| 失败分析Agent | 失败日志 | 根因+建议 | 堆栈分析+常见错误模式 |
| 报告生成Agent | 测试结果 | HTML报告 | 通过率+风险点+改进建议 |

## 八、可观测性设计（v0.7.0）

基于 LangChain Callback 机制自动采集 LLM 调用指标，数据同时写内存和 SQLite，重启不丢失。

### 数据流

```mermaid
flowchart LR
    A[Agent 调用 LLM] -->|set_current_agent| B[observability_callback]
    B -->|on_llm_start| C[创建 LLMCallRecord]
    C -->|on_llm_end/error| D[记录耗时+token+成本+成功状态]
    D --> E[内存 records 列表]
    D --> F[(SQLite llm_calls 表)]
    G[GET /stats] --> F
    H[GET /records] --> F
    I[GET /memory] --> E
    J[POST /clear] --> E
```

### 采集指标

| 指标 | 来源 | 用途 |
|------|------|------|
| 耗时 | time.time 差值 | 性能监控 |
| prompt/completion/total tokens | response.llm_output.token_usage | 用量分析 |
| 成本 | MODEL_PRICING 表 × token 数 | 成本统计 |
| 成功/失败 | on_llm_end vs on_llm_error | 稳定性监控 |
| Agent 来源 | set_current_agent 标记 | 多维统计 |
| provider/model | LLMRouter 配置 | 多维统计 |

### 多维统计与告警

- **总览**：总调用数、成功率、token 总量、总成本、平均耗时
- **多维**：by_agent / by_provider / by_model 三个维度细分统计
- **告警**：被动告警，失败率 > 阈值时 alert=true；阈值默认 10%，可通过 `GET /stats?threshold=N` 覆盖（0-100）

## 九、企业适配设计（v0.7.0）

为适配真实企业业务，平台提供四套可选配置，位于 `config/` 目录，**默认全部关闭**，按需启用。

### 9.1 Swagger 多版本兼容

`DocumentParser.extract_swagger_endpoints` 自动识别版本并适配：

| 版本 | 识别方式 | 参数差异 | 请求体差异 |
|------|---------|---------|-----------|
| Swagger 2.0 | `swagger: "2.0"` | param 直接含 `type` | `parameters[].in=body` |
| OpenAPI 3.0 | `openapi: "3.0.x"` | type 在 `schema` 里 | `requestBody.content.application/json` |
| OpenAPI 3.1 | `openapi: "3.1.x"` | 同 3.0 | 同 3.0 |

### 9.2 鉴权配置（config/auth.yaml）

支持 4 种鉴权方式，生成的脚本自动注入 headers：

| 类型 | Header 格式 | Token 来源 |
|------|------------|-----------|
| bearer | `Authorization: Bearer <token>` | static / env / login |
| api_key | `<header_name>: <key>` | static |
| cookie | `Cookie: <cookie_str>` | static |
| basic | `Authorization: Basic <base64>` | static |

支持豁免路径（如登录接口本身不需要鉴权）。

### 9.3 环境隔离（config/environments.yaml）

支持 dev/test/staging/prod 多环境，每个环境独立配置：
- `base_url`：被测服务地址
- `test_data`：测试数据（账号密码等）
- `env_vars`：环境变量
- `read_only`：只读模式（CLI 自动跳过执行，保护生产环境）

```mermaid
flowchart LR
    A[CLI/API 指定 environment] --> B{enterprise_config 读取}
    B --> C[覆盖 base_url]
    B --> D[注入 test_data]
    B --> E{read_only?}
    E -->|是| F[CLI 跳过执行]
    E -->|否| G[正常执行]
```

### 9.4 自定义断言规则（config/assertions.yaml）

三层断言规则，优先级：接口级 > 方法级 > 全局默认。

| 规则类型 | 配置字段 | 作用 |
|---------|---------|------|
| 状态码映射 | `status_codes.by_method` | 按 HTTP 方法定义成功状态码 |
| 字段断言 | `field_assertions` | 按路径正则匹配，断言 JSON 字段类型/枚举/范围 |
| 通用响应结构 | `response_schema` | 所有接口统一校验 code/message/data 结构 |

生成的脚本会自动插入企业断言代码。

### 9.5 CI/CD 集成（cli.py）

基于 Click 构建的命令行工具，4 个子命令：

| 命令 | 用途 | 退出码 |
|------|------|-------|
| `run` | 端到端编排 | 0=通过 / 1=失败 / 2=异常 |
| `generate-script` | 仅生成脚本 | 0=成功 / 2=失败 |
| `execute` | 执行已有脚本 | 0=通过 / 1=失败 / 2=异常 |
| `envs` | 查看环境列表 | 0 |

退出码设计适配 Jenkins/GitLab CI/GitHub Actions 的流水线中断逻辑。

## 十、一站式快速开始页面设计（v0.8.0）

### 设计目标

让用户在浏览器里填完所有配置并一键执行完整测试流程，无需手动改 yaml 文件。解决 v0.7.0 企业适配配置分散在 3 个 yaml 文件、新手难以上手的痛点。

### 架构图

```mermaid
flowchart LR
    subgraph 浏览器前端
        A[quickstart.html<br/>5步表单] -->|collectConfig| P[QuickstartRunRequest<br/>JSON payload]
    end
    subgraph 后端 API
        P --> R[POST /api/quickstart/run]
        R --> A1[_apply_runtime_config<br/>临时应用到 enterprise_config 单例]
        A1 --> S{save_config?}
        S -->|是| Y[save_all_config<br/>写回 config/*.yaml]
        S -->|否| N[跳过]
        Y --> O[orchestration_service<br/>run_end_to_end]
        N --> O
        O --> RES[OrchestrationResponse<br/>+3个附加字段]
    end
    subgraph 配置源
        Y -.写.-> C1[config/auth.yaml]
        Y -.写.-> C2[config/environments.yaml]
        Y -.写.-> C3[config/assertions.yaml]
        LOAD[GET /api/quickstart/load] -.读.-> C1
        LOAD -.读.-> C2
        LOAD -.读.-> C3
    end
    RES --> A
```

### 关键组件

#### 1. 前端页面 `app/static/quickstart.html`

单文件 HTML（无外部依赖），分 5 步引导用户：

| 步骤 | 内容 | 关键交互 |
|------|------|---------|
| 1 基本信息 | 报告标题 + 需求文本 | 文本框粘贴需求 |
| 2 接口定义 | Swagger JSON | 「加载演示数据」一键填充 demo |
| 3 环境配置 | 多套环境 + base_url + 只读保护 | 动态增删环境，只读强制不执行 |
| 4 登录鉴权 | Bearer/APIKey/Cookie/Basic 4 种 | 4 个 tab 切换，登录接口自动取 token |
| 5 检查执行 | 3 套模板 + 执行选项 + 一键执行 | 模板加载、execute/save_config 开关 |

**前端关键函数**：
- `collectConfig()` - 收集所有表单字段为 `QuickstartRunRequest` payload
- `loadTemplate(name)` - 调 `/api/quickstart/templates` 加载企业模板
- `runTest()` - POST `/api/quickstart/run`，展示进度+结果
- `initLoadConfig()` - 页面加载时调 `/api/quickstart/load` 回填 yaml 已有配置

#### 2. 后端 API `app/api/quickstart.py`

| 接口 | 方法 | 作用 |
|------|------|------|
| `/quickstart` | GET | 返回 HTML 页面（FileResponse） |
| `/api/quickstart/load` | GET | 读 3 个 yaml 文件返回给前端 |
| `/api/quickstart/save` | POST | 把前端表单写回 yaml |
| `/api/quickstart/run` | POST | 一站式执行：临时配置→编排→返回结果 |
| `/api/quickstart/templates` | GET | 返回 3 套企业模板配置 |

#### 3. 临时配置应用机制 `_apply_runtime_config`

**核心问题**：v0.7.0 的 `script_agent` 通过 `enterprise_config` 全局单例读 yaml 配置。前端传来的配置如何让 `script_agent` 看到？

**解决方案**：在 `/api/quickstart/run` 入口先把请求体里的 `auth/environments/assertions` 临时覆盖到 `enterprise_config.enterprise_config` 全局单例上，标记 `_loaded=True`，本次执行生效。无需改 yaml 文件。

```python
def _apply_runtime_config(req: QuickstartRunRequest) -> None:
    from app.core import enterprise_config
    if req.auth:
        enterprise_config.enterprise_config.auth = AuthConfig(...)
    if req.environments:
        enterprise_config.enterprise_config.environments = EnvironmentsConfig(...)
    if req.assertions:
        enterprise_config.enterprise_config.assertions = AssertionsConfig(...)
    enterprise_config.enterprise_config._loaded = True
```

#### 4. 只读环境保护

如果用户选中的环境 `read_only=true`（如生产环境），强制 `execute=false`，只生成用例和脚本，不真的调接口。响应里的 `actual_executed` 字段告诉前端实际是否执行。

### 与 v0.7.0 企业适配的关系

| 维度 | v0.7.0（yaml 配置） | v0.8.0（前端配置） |
|------|---------------------|---------------------|
| 配置入口 | 编辑 `config/*.yaml` | 浏览器表单 |
| 适用场景 | CI/CD 命令行 | 新手试跑 / 临时测试 |
| 配置持久化 | 永久保存 | 默认临时，可勾选保存 |
| 共享机制 | 同一套 `enterprise_config` 单例 | 同一套 `enterprise_config` 单例 |

**两种方式共享同一个全局单例**：前端配置通过 `_apply_runtime_config` 临时覆盖单例；CLI 直接读 yaml 文件。两者不冲突。

## 十一、业务链路层（Flow Engine v0.9.0）

### 11.1 概述

业务链路层是 v0.9.0 的核心新增，解决「多接口有前后依赖」的真实业务测试场景。
它引入了 Flow（业务链路）→ FlowStep（步骤）→ FlowRun（运行实例）→ FlowDiff（对比）四层数据模型，
以及一个纯逻辑的运行引擎 flow_engine.py。

### 11.2 架构图

```mermaid
flowchart TB
    subgraph 前端
        UI[quickstart.html<br/>业务链路 Tab]
    end
    subgraph API层
        API[app/api/flow.py<br/>14 个 REST 端点]
    end
    subgraph 业务服务
        SVC[flow_service.py<br/>CRUD/运行/Diff/AI分析/模板]
    end
    subgraph 运行引擎
        ENG[flow_engine.py<br/>纯逻辑，不依赖 DB]
        ENG --> R1[render_template<br/>变量渲染]
        ENG --> R2[run_flow_sync<br/>串行+并发执行]
        ENG --> R3[diff_runs<br/>结果对比]
    end
    subgraph 数据模型
        M1[FlowDB<br/>业务链路]
        M2[FlowStepDB<br/>步骤]
        M3[FlowRunDB<br/>运行实例]
        M4[FlowRunStepDB<br/>运行步骤明细]
        M5[FlowDiffDB<br/>对比记录]
    end
    subgraph 模板
        TPL[cross-border-logistics/<br/>flow_template.json<br/>10 步链路模板]
    end
    UI --> API
    API --> SVC
    SVC --> ENG
    SVC --> M1 & M2 & M3 & M4 & M5
    SVC -.加载.-> TPL
```

### 11.3 核心组件

| 组件 | 文件 | 职责 |
|---|---|---|
| 数据模型 | app/models/schemas.py | FlowDB/FlowStepDB/FlowRunDB/FlowRunStepDB/FlowDiffDB 五张表 + Pydantic Schema |
| 运行引擎 | app/core/flow_engine.py | render_template 变量渲染 / run_flow_sync 串行+并发执行 / diff_runs 结果对比 |
| 业务服务 | app/services/flow_service.py | CRUD / 运行触发 / Diff 生成 / AI 影响分析 / 内置模板加载 |
| API 路由 | app/api/flow.py | 14 个 REST 端点 |
| 前端 | app/static/quickstart.html | Tab5 业务链路面板 + Tab1 工作模式分流 + 向导 |
| 模板 | config/templates/cross-border-logistics/flow_template.json | 跨境物流 10 步链路预置模板 |

### 11.4 数据流

```mermaid
sequenceDiagram
    participant U as 用户
    participant API as flow API
    participant SVC as flow_service
    participant ENG as flow_engine
    participant HTTP as 被测系统
    participant DB as SQLite

    U->>API: POST /flows/{id}/runs
    API->>SVC: run_flow(flow_id, env)
    SVC->>DB: 读取 Flow + FlowStep
    SVC->>ENG: run_flow_sync(flow, base_url, auth)
    loop 每个步骤（按 order_index）
        ENG->>ENG: render_template 渲染变量
        ENG->>HTTP: 发送 HTTP 请求
        HTTP-->>ENG: 响应
        ENG->>ENG: 执行 step_asserts
        ENG->>ENG: 写入 context[step_id]
    end
    ENG->>ENG: 执行 link_asserts（跨步骤断言）
    ENG-->>SVC: FlowRunResult
    SVC->>DB: 写入 FlowRunDB + FlowRunStepDB
    SVC-->>API: 返回运行结果
    API-->>U: 返回 Run 详情
```

### 11.5 变量传递机制

步骤的 body/query/headers 模板支持 `{{S1.response.data.order_no}}` 格式的变量引用。
引擎在执行每一步前，会从 context（已完成步骤的响应集合）中按路径取值并替换。
如果路径不存在，保留原始 `{{...}}` 字符串，方便排错。

### 11.6 并发分支

同一 parallel_group 的连续步骤会用 ThreadPoolExecutor 并发执行。
并发步骤只读 context 快照（执行前的状态），主线程统一写入结果，避免竞态。
组内任一步骤请求异常（连接错误/超时）会短路后续组。

### 11.7 Diff 对比

按 step_id 对齐两次 Run 的 items，输出：
- same：HTTP 状态码和通过状态都没变
- diff：有变化
- new_steps：对比 Run 新增的步骤
- removed_steps：基准 Run 有但对比 Run 没有的步骤
同时对比链路断言结果的变化。

## 十二、页面感知与智能向导（v1.0.0）

### 12.1 页面感知（Playwright）

面向「没有接口文档」的真实场景：输入页面 URL，平台用 Playwright 打开页面并识别表单元素，
结合需求文本智能填充测试数据、抓取页面发出的 API 请求、截图留证，最终生成 Word 用例文档。

| 组件 | 职责 |
|---|---|
| page_analyzer.py | 元素识别（input/select/textarea/button）、智能填充、请求捕获 |
| page_sessions.py | 浏览器会话管理：TTL 30 分钟、并发锁、后台定时清理防内存泄漏 |
| word_generator.py | 用例 Word 文档生成（python-docx） |
| file_cleanup.py | data/reports、data/screenshots 等产物目录保留最新 N 份自动清理 |

会话安全约束：session_id 等入参做路径安全校验防目录穿越；cookie 等敏感文件不对外开放 HTTP 访问。

### 12.2 智能向导（guide）

cURL 正则解析（不依赖外部库）、需求分析、测试数据生成、批量接口提取。
LLM 调用失败时自动降级为 Mock 数据并在日志/前端给出提示，保证流程不阻塞。

## 十三、系统设置：模型接入热更新（v1.1.0）

### 13.1 背景

v1.1.0 之前 LLM 只能通过 `.env` 配置并重启进程生效，且未配置 Key 时静默降级 Mock，
用户无法感知「AI 没启用」。v1.1.0 把模型接入搬到浏览器。

### 13.2 数据流

```mermaid
flowchart LR
    A[前端「模型接入」弹窗] --> B[POST /api/settings/llm]
    B --> C[_update_env_file<br/>.env 逐行更新保留注释]
    C --> D[settings 单例属性更新]
    D --> E[llm_router.reload<br/>provider/config 热切换]
    E --> F[全平台 AI 能力即时生效<br/>case/script/analysis/report/guide]
    G[POST /api/settings/llm/test] --> H[ChatOpenAI 真实调用<br/>返回延迟与回复]
```

### 13.3 关键设计

- **Key 安全**：GET 接口只返回脱敏 Key（前 3 后 4）；提交含 `****` 的值视为「不修改」
- **占位符识别**：`.env.example` 的占位 Key（`sk-your-deepseek-key` 等）统一由 `PLACEHOLDER_KEYS` 判定为未配置
- **.env 写入**：逐行替换 + 缺失追加，注释与其他配置项原样保留；写入锁防并发交错
- **热更新**：ChatOpenAI 实例在每次 `get_llm()` 时新建，无实例缓存，`reload()` 更新路由属性即生效
- **Mock 透明化**：未配置时前端顶栏显示红色「未接入（Mock）」标签，页面分析面板显示警示条

## 十四、部署方案

### 开发环境（一键启动）

```bat
# Windows
start.bat
```

```bash
# Linux/macOS
./start.sh
```

或手动：

```bash
# 1. 安装依赖
pip install -r requirements.txt

# 2. 配置环境变量
cp .env.example .env
# 编辑 .env 填入LLM API Key

# 3. 启动服务
python run.py
```

### Docker部署

```bash
docker build -t ai-test-platform .
docker run -p 8000:8000 --env-file .env ai-test-platform
```

## 十五、版本规划

| 版本 | 目标 | 主要功能 | 状态 |
|------|------|---------|------|
| v0.1.0 | MVP | 用例生成Agent + API + Excel导出 | ✅ 已完成 |
| v0.2.0 | 脚本生成 | Swagger解析 + pytest脚本生成 + zip打包 | ✅ 已完成 |
| v0.3.0 | 执行集成 | pytest执行器 + JUnit XML + 结果收集 | ✅ 已完成 |
| v0.4.0 | 失败分析 | Mock规则引擎 + LLM + 执行任务/文本双入口API | ✅ 已完成 |
| v0.5.0 | 报告生成 | 报告Agent + HTML报告 + 风险评估 + 自动整合失败分析 | ✅ 已完成 |
| v0.6.0 | LangGraph编排 | 5节点状态机（用例→脚本→执行→分析→报告）+ 双条件路由 + 端到端一站式API | ✅ 已完成 |
| v0.7.0 | 可观测性 | LangChain Callback + SQLite 持久化 + 多维统计 + 失败率告警 | ✅ 已完成 |
| v0.8.0 | 前端配置页 | quickstart.html 5步配置 + 一键执行 + 3套模板 + 临时配置不写文件 | ✅ 已完成 |
| v0.9.0 | 业务链路测试 | Flow/Step/Run/Diff 四层模型 + 运行引擎 + 并发分支 + 变量传递 + Diff 对比 + AI 影响分析 + 跨境物流模板 | ✅ 已完成 |
| v1.0.0 | 页面感知 | Playwright 页面分析 + 智能填充 + 接口抓取 + Word 用例文档 + 智能向导（cURL/需求/数据） | ✅ 已完成 |
| v1.1.0 | 模型接入 | 页面可视化配置 4 家 LLM + 连接测试 + .env 热更新免重启 + Mock 透明化 | ✅ 已完成 |

### v0.1.0 已交付

- **数据模型**：TestCase/Priority/CaseType 枚举 + DB表
- **用例生成Agent**：等价类/边界值/异常/安全方法论 + Mock + JSON容错解析
- **业务服务**：生成→落库→统计→Excel导出
- **5个REST API**：上传文档/文本生成/查询详情/导出Excel/历史列表
- **验证结果**：10条用例（P0×2/P1×5/P2×3），类型分布合理

### v0.2.0 已交付

- **数据模型**：ApiEndpoint/ScriptGenerateRequest/Response + ScriptTaskDB表
- **脚本生成Agent**：Mock模板 + LLM生成 + 语法校验 + 失败降级
- **业务服务**：Swagger解析→脚本生成→落盘→zip打包（含conftest+requirements+README）
- **4个REST API**：上传Swagger/JSON生成/查询详情/下载zip/历史列表
- **验证结果**：12个接口生成36个测试函数，通过compile()和pytest --collect-only检查

### v0.3.0 已交付

- **数据模型**：ExecutionRequest/Response/TestCaseResult + ExecutionTaskDB表
- **pytest执行器**：subprocess调用 + JUnit XML解析 + 超时控制 + 环境变量注入(BASE_URL)
- **业务服务**：创建任务→执行→结果收集→统计→存储
- **3个REST API**：执行pytest / 查询结果详情 / 执行历史列表
- **脚本增强**：BASE_URL支持环境变量注入（执行器注入→脚本读取），向后兼容
- **验证结果**：96个单元/集成测试全部通过（含执行器9个+API 5个新增）

### v0.4.0 已交付

- **数据模型**：Severity/AnalysisMode枚举 + AnalysisResultItem + AnalyzeExecution/TextRequest/Response + AnalysisTaskDB表
- **失败分析Agent**：Mock规则引擎（13类关键词规则+严重程度分级）+ LLM 双模式；JSON 容错解析；失败分类：Assertion/Connection/Timeout/HTTP_400~503/Syntax/Unknown
- **业务服务**：两入口编排（按执行任务+按文本）→ stdout FAILED 行解析 → 调 Agent → 存 DB → 返回；历史/详情查询
- **4个REST API**：POST /execution（按执行任务）/ POST /text（按原始文本）/ GET /{task_id}（详情）/ GET /（历史列表）
- **验证结果**：>110个单元/集成测试全部通过（含 Agent + API 新增）

### v0.5.0 已交付

- **数据模型**：ReportMode枚举 + ReportRequest/ReportTextRequest + ReportResultItem + ReportResponse + ReportTaskDB表
- **报告生成Agent**：Mock规则引擎（通过率+严重程度→风险等级 低/中/高/极高）+ LLM 双模式（JSON容错解析）；HTML 模板（统计卡片+通过率进度条+风险徽章+失败分析表格+改进建议列表，HTML特殊字符转义）
- **业务服务**：双入口编排（按执行任务+按文本）→ 自动调用 v0.4.0 analysis_agent 做失败分析 → 调 report_agent 生成风险评估和改进建议 → 组装 HTML → 落盘 → 存 DB；pytest 摘要行解析；历史/详情查询
- **4个REST API**：POST /execution（按执行任务）/ POST /text（按原始文本）/ GET /{task_id}（详情）/ GET /（历史列表）
- **验证结果**：145个单元/集成测试全部通过（含 Agent 17个 + API 11个新增）

### v0.6.0 已交付

- **数据模型**：OrchestrationStage枚举（5节点+COMPLETED）+ OrchestrationRequest/Response + OrchestrationTaskDB表（含5个子任务ID字段、执行统计、配置字段）
- **LangGraph 状态机**：用 `langgraph.graph.StateGraph` 构建 5 节点编排图（generate_cases → generate_scripts → execute_tests → analyze_failures → generate_report），OrchState TypedDict 在节点间传递中间态；两个条件路由：①脚本生成后 execute=true/false ②执行后失败>0/=0；节点失败抛异常，Service层统一标记FAILED
- **节点设计**：每个节点单向 import v0.1~v0.5 已有 service 函数（generate_and_save / execute_pytest），不重写业务逻辑；脚本为空或BASE_URL不可达时降级处理（返回零统计），不中断图流程
- **业务服务**：创建任务→调用 graph.invoke→成功时把 OrchState 批量写回 OrchestrationTaskDB（current_stage=completed）→失败时记录 error_message；详情查询时联动 report_task 获取 html_url
- **3个REST API**：POST /run（端到端一站式编排）/ GET /{task_id}（详情）/ GET /（历史列表）
- **向后兼容**：v0.1~v0.5 各独立API保留不变，用户可按需选择走单节点API或端到端编排
- **验证结果**：166个单元/集成测试全部通过（含 Graph 13个 + API 8个新增）

### v0.7.0 已交付

- **数据模型**：AgentName枚举（case/script/analysis/report/unknown）+ LLMCallDB表（timestamp/provider/model/agent/elapsed/tokens/cost/success/error/created_at，索引 provider/model/agent/created_at）+ ObservabilityStatsResponse/ObservabilityRecordItem/ObservabilityRecordsResponse 三个 Pydantic Schema
- **LLM 可观测性 Callback**：继承 LangChain `BaseCallbackHandler`，实现 on_llm_start/on_llm_end/on_llm_error 三阶段钩子；自动记录耗时（time.time 差值）、token 用量（从 response.llm_output.token_usage 提取）、成本估算（MODEL_PRICING 内置 DeepSeek/Qwen/GLM/Kimi 9 个模型定价表，元/千token）、成功/失败状态；内存记录 + SQLite 双写（DB 写入失败不影响主流程）；Agent 维度跟踪（set_current_agent 由各 Agent 在调用前设置）
- **全局 Callback 注入**：在 `LLMRouter.get_llm` 中自动把 `observability_callback` 单例加入 callbacks 列表，用户无需手动添加即可监控所有真实 LLM 调用；Mock 模式不触发 Callback
- **4 个 Agent 标记**：case_agent/script_agent/analysis_agent/report_agent 在 generate 入口处调用 `set_current_agent`，确保每次 LLM 调用都能归属到具体 Agent
- **业务服务**：get_stats（DB 全量查询→总览统计+多维统计 by_agent/by_provider/by_model+失败率告警判定）+ get_records（按 created_at 倒序+agent/success 过滤+limit 截断）+ get_memory_stats（内存版快速统计）+ clear_memory_records（清内存不影响 DB）
- **4个REST API**：GET /stats（threshold 参数 0-100）/ GET /records（limit/agent/success 参数）/ GET /memory / POST /clear
- **告警机制**：被动告警，失败率 > 阈值时 alert=true 并返回告警消息；阈值默认 10%，可通过 threshold 查询参数覆盖
- **验证结果**：189个单元/集成测试全部通过（含 Callback 12个 + API 23个新增）

### v0.8.0 已交付

- **前端页面**：`app/static/quickstart.html` 单文件 HTML（1068 行，无外部依赖），5 步引导式表单：基本信息 → Swagger → 环境 → 鉴权 → 执行
- **后端 API**：`app/api/quickstart.py` 新增 5 个接口：GET `/quickstart`（HTML 页面）+ GET `/api/quickstart/load`（读 yaml）+ POST `/api/quickstart/save`（写 yaml）+ POST `/api/quickstart/run`（一站式执行）+ GET `/api/quickstart/templates`（3 套模板）
- **临时配置机制**：`_apply_runtime_config` 函数把前端请求体里的 auth/environments/assertions 临时覆盖到 `enterprise_config` 全局单例，本次执行生效，不写文件
- **数据模型**：`AuthConfigModel` / `EnvironmentModel` / `EnvironmentsConfigModel` / `AssertionFieldModel` / `AssertionPathRuleModel` / `ResponseSchemaFieldModel` / `AssertionsConfigModel` / `AllConfigModel` / `QuickstartRunRequest` 9 个 Pydantic Schema
- **静态资源挂载**：`main.py` 在 lifespan 里挂载 `app/static` 到 `/static` 路径，并新增 `/quickstart` 路由直接返回 HTML（FileResponse）
- **只读环境保护**：选中的环境 `read_only=true` 时强制 `execute=false`，响应里 `actual_executed` 字段告诉前端实际是否执行
- **模板加载**：复用 v0.7.0 的 `config/templates/` 3 套企业模板，前端点击卡片即可一键加载并填入表单
- **演示数据**：第 2 步「加载演示数据」按钮一键填入 demo Swagger（登录+用户+订单 3 个接口），方便新手跑通流程
- **验证结果**：服务启动正常，4 个接口全部 200 响应，端到端跑通演示测试（生成 13 条用例 + 1 个脚本，编排状态 completed）；浏览器实测 5 步切换、演示数据加载、模板加载全部正常，控制台无 JS 错误
