# AI测试效能平台 (AI Test Platform)

> 用AI工具赋能测试流程，让测试人员聚焦在质量策略与风险判断上。

## 项目简介

AI测试效能平台是一套**用AI工具提升测试效率**的工具集。把 LLM / Agent 嵌入测试流程的各个环节，替代"写用例、写脚本、写报告"等重复人工劳动。

### 核心能力

| 模块 | 版本 | 做什么 | 解决什么痛点 |
|------|------|--------|------------|
| 用例生成Agent | v0.1.0 | 上传需求文档，自动生成测试用例 | 手写用例耗时 |
| 脚本生成Agent | v0.2.0 | 上传Swagger，自动生成pytest接口测试脚本 | 脚本编写重复 |
| pytest执行器 | v0.3.0 | 执行pytest脚本，收集通过/失败/错误统计 | 手动执行+统计繁琐 |
| 失败分析Agent | v0.4.0 | 分析失败日志，定位根因并给修复建议 | 失败定位困难 |
| 报告生成Agent | v0.5.0 | 汇总测试结果，生成HTML报告+风险评估+改进建议 | 报告编写繁琐 |
| LangGraph多Agent编排 | v0.6.0 | 端到端一站式：需求+Swagger→用例→脚本→执行→分析→报告 | 多环节拼接繁琐 |
| LLM可观测性 | v0.7.0 | LangChain Callback 自动记录 token/成本/耗时，多维统计+失败率告警 | LLM 调用黑盒、成本不可控 |
| 企业适配 | v0.7.0 | Swagger多版本+鉴权配置+环境隔离+自定义断言+CI/CD CLI | 企业真实业务适配 |
| 一站式快速开始页面 | v0.8.0 | 浏览器里填完所有配置并一键执行，无需改 yaml 文件 | 配置分散在多个文件难以上手 |
| 业务链路测试 | v0.9.0 | 多接口前后依赖串联测试：变量传递+并发分支+断言+Diff对比+AI影响分析 | 真实业务多接口联动测不了 |
| 页面分析+智能向导 | v1.0.0 | 输入页面URL，Playwright识别表单元素，结合需求智能填充/抓取接口/生成Word用例文档 | 不会写接口文档也能测 |
| 模型接入设置 | v1.1.0 | 页面可视化配置 4 家 LLM（DeepSeek/通义/智谱/Kimi），测试连接+保存热生效，Mock 降级有警示 | 改 .env 重启才能换模型 |

### 技术栈

- **AI层**：LangChain 1.0 + LangGraph（多Agent编排）
- **LLM**：DeepSeek / 通义千问 / 智谱GLM / Kimi（OpenAI兼容API，页面前端可视化接入）
- **后端**：FastAPI + SQLite + SQLModel
- **执行**：pytest + Playwright（页面分析）+ JMeter
- **前端**：单文件 HTML（quickstart.html，无构建依赖）
- **部署**：Docker

## 🚀 快速开始（3 步搞定）

> 看不懂术语没关系，**一步步跟着做**。第一次可以不填任何 Key，先跑演示模式。

### 第 1 步：启动服务

**Windows 用户**：双击 `start.bat`，等它自动跑完（第一次慢，几分钟）。

**Mac / Linux 用户**：
```bash
chmod +x start.sh
./start.sh
```

看到提示 `服务启动中...` 就好了，浏览器打开：
- **🚀 一站式快速开始页（推荐新手）**：http://localhost:8000/quickstart
- **在线调试页**：http://localhost:8000/docs
- **首页**：http://localhost:8000

> 💡 没有 LLM Key？第一次按提示输 **N**，先用演示模式，完全能用。
> 有 Key 后直接点页面右上角 **「模型接入」** 按钮在线配置，保存即时生效，无需改文件、无需重启。

### 第 2 步：在浏览器里跑通完整测试（推荐方式，无需改任何配置文件）

1. 打开 **http://localhost:8000/quickstart**
2. 按页面 5 步填表（每一步都有说明和示例）：
   - **第 1 步**：填报告标题 + 粘贴需求文字
   - **第 2 步**：粘贴 Swagger JSON（不会写？点「加载演示数据」按钮一键填好）
   - **第 3 步**：选环境 + 填 base_url（如 http://192.168.1.100:8080）
   - **第 4 步**：需要登录就配鉴权，不需要就关掉开关
   - **第 5 步**：点「🚀 一键执行完整测试」
3. 等几秒，页面会展示用例数/通过率/风险等级，并提供 HTML 报告、脚本 zip 包、Excel 用例的下载链接

> 💡 不知道怎么配？在第 5 步页面顶部点 **🛒 电商后端 / 🏢 内部 OA / 🔌 开放平台** 任一模板，自动填好对应配置，再改几个真实字段就能跑。

### 第 3 步（可选）：用命令行接入 CI/CD

CI/CD 流水线里没法点浏览器，那就走命令行：

```bash
# 端到端一键测试：生成用例 → 生成脚本 → 执行 → 出报告
python cli.py run --requirement requirement.txt --swagger swagger.json -e test --output reports/

# 只生成脚本，不执行
python cli.py generate-script --swagger swagger.json -e dev -o test_api.py

# 执行已有脚本，输出 JUnit XML（给 Jenkins/GitLab 解析）
python cli.py execute --script test_api.py -e test --junit-xml reports/result.xml

# 看看配置了哪些环境
python cli.py envs
```

完整命令行教程 + 踩坑问答 + 企业模板全部在 [docs/USAGE.md](./docs/USAGE.md)。

> 📌 **CLI 模式需要先在 quickstart 页面把配置填好并勾选「同时保存配置到 yaml 文件」，或手动编辑 [config/](./config/) 下的 yaml 文件**。Web 页面和 CLI 共享同一套配置。

---

## 命令行速查（CI/CD 集成）

```bash
# 端到端一键测试：生成用例 → 生成脚本 → 执行 → 出报告
python cli.py run --requirement requirement.txt --swagger swagger.json -e test --output reports/

# 只生成脚本，不执行
python cli.py generate-script --swagger swagger.json -e dev -o test_api.py

# 执行已有脚本，输出 JUnit XML（给 Jenkins/GitLab 解析）
python cli.py execute --script test_api.py -e test --junit-xml reports/result.xml

# 看看配置了哪些环境
python cli.py envs
```

详细教程 + 踩坑问答 + 企业模板全部在 [docs/USAGE.md](./docs/USAGE.md)。

## 项目结构

```
ai-test-platform/
├── app/                # 应用主目录
│   ├── api/            # API路由
│   ├── agents/         # AI Agent（5个）
│   ├── core/           # 核心组件（LLM/解析/编排/企业配置）
│   ├── services/       # 业务逻辑
│   ├── executors/      # 测试执行器
│   ├── models/         # 数据模型
│   ├── static/         # 前端静态页面（quickstart.html 一站式配置页）
│   └── db/             # 数据库
├── config/             # 企业适配配置
│   ├── auth.yaml       # 鉴权配置
│   ├── environments.yaml # 环境隔离配置
│   ├── assertions.yaml # 自定义断言规则
│   └── templates/      # 3 套企业模板（电商/OA/开放平台）
├── tests/              # 单元测试
├── data/               # 运行时数据
├── docs/               # 补充文档
├── cli.py              # 命令行工具（CI/CD 集成）
├── start.bat           # Windows 一键启动
├── start.sh            # Linux/Mac 一键启动
└── run.py              # Web 服务启动入口
```

详细架构说明见 [ARCHITECTURE.md](./ARCHITECTURE.md)。

## 版本规划

- [x] v0.1.0 - MVP（用例生成Agent + API）
- [x] v0.2.0 - 脚本生成Agent（Swagger → pytest 脚本 + zip 打包下载）
- [x] v0.3.0 - pytest执行器（subprocess + JUnit XML + 结果收集）
- [x] v0.4.0 - 失败分析Agent（执行任务/文本双入口，Mock规则引擎+LLM）
- [x] v0.5.0 - 报告生成Agent（HTML报告 + 风险评估 + 改进建议，自动整合失败分析）
- [x] v0.6.0 - LangGraph多Agent编排（5节点状态机，端到端一站式，可选跳过执行）
- [x] v0.7.0 - LLM可观测性（Callback+SQLite持久化+多维统计+失败率告警）
- [x] v0.8.0 - 一站式快速开始页面（前端 quickstart.html 5步配置 + 一键执行 + 模板加载）
- [x] v0.9.0 - 业务链路测试（Flow/Step/Run/Diff 四层模型 + 并发分支 + 变量传递 + AI 影响分析）
- [x] v1.0.0 - 页面分析 + 智能向导（Playwright 页面感知 + 需求分析/数据生成 + Word 用例文档）
- [x] v1.1.0 - 模型接入设置（页面可视化配置 LLM + 测试连接 + 热更新免重启）

## License

MIT
