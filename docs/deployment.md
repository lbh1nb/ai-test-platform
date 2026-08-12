# 部署文档

## 一、开发环境部署

### 1. 环境准备

**系统要求：**
- Python 3.10+
- 至少一个 LLM API Key（推荐 DeepSeek，成本低）

**检查 Python 版本：**
```bash
python --version
# 输出: Python 3.10.x 或更高
```

**创建虚拟环境（推荐）：**
```bash
# Windows
python -m venv venv
venv\Scripts\activate

# Linux/Mac
python -m venv venv
source venv/bin/activate
```

### 2. 安装依赖

```bash
pip install -r requirements.txt
```

**主要依赖：**
| 包 | 用途 |
|------|------|
| fastapi + uvicorn | Web 框架 |
| langchain + langgraph | AI Agent 框架 |
| langchain-openai | OpenAI 兼容 API 接入 |
| sqlmodel | ORM（SQLite） |
| python-docx | Word 文档解析 |
| openpyxl | Excel 导出 |
| pytest | 单元测试 |

### 3. 配置环境变量

```bash
cp .env.example .env
```

编辑 `.env`，**至少配置一个 LLM 提供方**：

```ini
# 选一个配置即可，推荐 DeepSeek
LLM_PROVIDER=deepseek
DEEPSEEK_API_KEY=sk-your-real-key
```

**不配置会怎样？**
- `ENABLE_MOCK=true`（默认）：自动切换 Mock 模式，返回示例数据，可完整跑通流程
- `ENABLE_MOCK=false`：未配置 Key 时启动会报错

**支持的 LLM 提供方：**
| 提供方 | 配置项 | 获取地址 |
|--------|--------|---------|
| DeepSeek | `DEEPSEEK_API_KEY` | https://platform.deepseek.com |
| 通义千问 | `QWEN_API_KEY` | https://dashscope.console.aliyun.com |
| 智谱GLM | `ZHIPU_API_KEY` | https://open.bigmodel.cn |
| Kimi | `KIMI_API_KEY` | https://platform.moonshot.cn |

### 4. 启动服务

```bash
python run.py
```

启动后访问：
- **首页**：http://localhost:8000
- **API 文档**（Swagger UI）：http://localhost:8000/docs
- **健康检查**：http://localhost:8000/health

### 5. 运行单元测试

```bash
# 运行所有测试
python -m pytest tests/ -v

# 只运行核心组件测试
python -m pytest tests/test_core/ -v

# 只运行 API 集成测试
python -m pytest tests/test_api/ -v

# 生成测试报告
python -m pytest tests/ --tb=short --html=report.html
```

### 6. 端到端验证

```bash
# v0.1.0 验证（需先启动服务）
python tests/verify_v010.py

# v0.2.0 验证
python tests/verify_v020.py

# v0.3.0~v0.5.0 验证：通过 API 直接调用
# 1. 生成脚本 → 2. 执行 → 3. 失败分析 → 4. 生成报告
curl -X POST http://localhost:8000/api/scripts/generate/json \
  -H "Content-Type: application/json" \
  -d '{"swagger": {...}}'

curl -X POST http://localhost:8000/api/execute/pytest \
  -H "Content-Type: application/json" \
  -d '{"script_path": "data/scripts/script_xxx_test_api.py"}'

curl -X POST http://localhost:8000/api/reports/execution \
  -H "Content-Type: application/json" \
  -d '{"execution_task_id": "exec_xxx"}'
# 返回的 html_url 在浏览器打开即可查看 HTML 报告
```

---

## 二、Docker 部署

### 1. 构建 + 运行（docker-compose）

```bash
# 一键启动（推荐）
docker-compose up -d

# 查看日志
docker-compose logs -f

# 停止
docker-compose down
```

### 2. 手动构建镜像

```bash
# 构建镜像
docker build -t ai-test-platform .

# 运行容器
docker run -d \
  --name ai-test-platform \
  -p 8000:8000 \
  --env-file .env \
  -v $(pwd)/data:/app/data \
  ai-test-platform
```

### 3. 验证容器运行

```bash
# 检查容器状态
docker ps

# 健康检查
curl http://localhost:8000/health

# 查看日志
docker logs -f ai-test-platform
```

### 4. 数据持久化

通过 volume 挂载，以下数据会持久化到宿主机：
- `./data/testdata.db` - SQLite 数据库
- `./data/uploads/` - 上传的文档
- `./data/scripts/` - 生成的 pytest 脚本
- `./data/reports/` - Excel 报告、zip 包、JUnit XML、HTML 测试报告

---

## 三、生产环境注意事项

### 1. 关闭开发模式

编辑 `run.py`，把 `reload=True` 改为 `False`：

```python
uvicorn.run(
    "app.main:app",
    host=settings.app_host,
    port=settings.app_port,
    reload=False,  # 生产环境关闭
    workers=4,     # 多进程
)
```

### 2. 使用 Gunicorn（Linux）

```bash
pip install gunicorn
gunicorn app.main:app -w 4 -k uvicorn.workers.UvicornWorker -b 0.0.0.0:8000
```

### 3. 配置 HTTPS（Nginx 反向代理）

```nginx
server {
    listen 443 ssl;
    server_name your-domain.com;

    ssl_certificate /path/to/cert.pem;
    ssl_certificate_key /path/to/key.pem;

    location / {
        proxy_pass http://127.0.0.1:8000;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
    }
}
```

### 4. 数据库备份

```bash
# 备份 SQLite
cp data/testdata.db data/testdata.db.backup.$(date +%Y%m%d)

# 定时备份（crontab）
0 2 * * * cp /app/data/testdata.db /backup/testdata.db.$(date +\%Y\%m\%d)
```

### 5. API Key 安全

- **永远不要**把 `.env` 提交到 Git（已在 `.gitignore` 中排除）
- 生产环境用环境变量或密钥管理服务注入
- 定期轮换 API Key

### 6. 监控

- 健康检查端点：`GET /health`
- LLM 调用统计：通过 `observability_callback.get_stats()` 查询（v0.7.0 会暴露 API）
- 容器日志：`docker logs -f ai-test-platform`

---

## 四、常见问题

### Q1: 启动报错 `ModuleNotFoundError: No module named 'langchain'`

**A:** 依赖未安装，运行 `pip install -r requirements.txt`

### Q2: 启动报错 `cannot import name 'sessionmaker' from 'sqlmodel'`

**A:** sqlmodel 新版本移除了 sessionmaker，改用 `sqlalchemy.orm.sessionmaker`。项目代码已修复，确保使用最新代码。

### Q3: 生成的用例/脚本都是 Mock 数据

**A:** 检查 `.env` 中是否配置了真实的 API Key。看到日志 `[LLM路由] 未配置...已切换到 Mock 模式` 即为未配置。

### Q4: 上传 docx 报错 `文档解析失败`

**A:** 检查文件是否是真正的 .docx 格式（不能是 .doc 旧格式或重命名的文件）。如果是 .doc，先用 Word 另存为 .docx。

### Q5: Docker 构建很慢

**A:** 配置国内镜像源，在 Dockerfile 中添加：
```dockerfile
RUN pip config set global.index-url https://pypi.tuna.tsinghua.edu.cn/simple
```

### Q6: 容器健康检查失败

**A:** 检查容器日志 `docker logs ai-test-platform`，常见原因：
- 端口被占用：修改 `docker-compose.yml` 中的端口映射
- 配置文件错误：检查 `.env` 文件格式
