"""数据模型层。

包含 Pydantic Schema（API 请求/响应）和 SQLModel（数据库表）。

测试用例遵循行业标准字段：
- 用例编号、用例名称、优先级
- 前置条件、测试步骤、预期结果
- 用例类型（功能/接口/性能/安全/兼容性/边界/异常）
"""

from datetime import datetime
from enum import Enum
from typing import Optional

from pydantic import BaseModel, Field
from sqlmodel import Column, Field as SQLField, SQLModel, Text


# ---------- 枚举类型 ----------

class Priority(str, Enum):
    """用例优先级。"""
    P0 = "P0"      # 阻塞级，必须通过
    P1 = "P1"      # 高优先级，核心功能
    P2 = "P2"      # 中优先级，一般功能
    P3 = "P3"      # 低优先级，边缘场景


class CaseType(str, Enum):
    """用例类型。"""
    FUNCTIONAL = "功能测试"        # 等价类/业务流程
    API = "接口测试"               # REST/HTTP 接口
    BOUNDARY = "边界值测试"        # 最大/最小/空值
    EXCEPTION = "异常测试"         # 非法输入/错误处理
    PERFORMANCE = "性能测试"       # 响应时间/并发
    SECURITY = "安全测试"          # 注入/权限/XSS
    COMPATIBILITY = "兼容性测试"   # 多浏览器/多设备


class TaskStatus(str, Enum):
    """任务状态。"""
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"


# ---------- Pydantic Schema（API 层使用）----------

class TestCase(BaseModel):
    """单个测试用例。"""

    # 告诉 pytest 不要把这个 Pydantic 模型当测试类收集
    __test__ = False

    case_id: str = Field(description="用例编号，如 TC-001")
    title: str = Field(description="用例名称/标题")
    priority: Priority = Field(default=Priority.P2, description="优先级 P0-P3")
    case_type: CaseType = Field(default=CaseType.FUNCTIONAL, description="用例类型")
    precondition: str = Field(default="", description="前置条件")
    steps: list[str] = Field(default_factory=list, description="测试步骤，按顺序排列")
    expected: str = Field(description="预期结果")
    module: str = Field(default="", description="所属模块")

    model_config = {
        "json_schema_extra": {
            "example": {
                "case_id": "TC-001",
                "title": "用户正常登录",
                "priority": "P0",
                "case_type": "功能测试",
                "precondition": "用户已注册，账号状态正常",
                "steps": [
                    "打开登录页面",
                    "输入正确的用户名和密码",
                    "点击登录按钮",
                ],
                "expected": "登录成功，自动跳转到系统首页，右上角显示用户昵称",
                "module": "用户模块",
            }
        }
    }


class TestCaseGenerateRequest(BaseModel):
    """用例生成请求（纯文本方式）。"""

    requirement_text: str = Field(description="需求文档纯文本内容")
    extra_context: str = Field(
        default="", description="额外上下文，如：仅生成用户模块用例"
    )
    target_count: int = Field(
        default=30, ge=1, le=200, description="期望生成的用例数量"
    )


class TestCaseGenerateResponse(BaseModel):
    """用例生成响应。"""

    task_id: str = Field(description="任务ID")
    status: TaskStatus = Field(description="任务状态")
    total_count: int = Field(default=0, description="生成的用例总数")
    by_type: dict[str, int] = Field(default_factory=dict, description="按用例类型统计数量")
    by_priority: dict[str, int] = Field(default_factory=dict, description="按优先级统计数量")
    testcases: list[TestCase] = Field(default_factory=list, description="用例列表")
    excel_url: str = Field(default="", description="Excel 导出地址")
    error_message: str = Field(default="", description="失败时的错误信息")


class TestCaseListResponse(BaseModel):
    """用例列表响应。"""

    items: list[TestCase]
    total: int
    page: int
    page_size: int


# ---------- SQLModel 表结构 ----------

class TestCaseDB(SQLModel, table=True):
    """测试用例表。"""

    __tablename__ = "test_cases"

    id: Optional[int] = SQLField(default=None, primary_key=True)
    task_id: str = SQLField(index=True, description="关联的生成任务ID")
    case_id: str = SQLField(description="用例编号，如 TC-001")
    title: str = SQLField(description="用例名称")
    priority: str = SQLField(description="优先级 P0-P3")
    case_type: str = SQLField(description="用例类型")
    module: str = SQLField(default="", description="所属模块")
    precondition: str = SQLField(default="", sa_column=Column(Text))
    steps_json: str = SQLField(default="[]", sa_column=Column(Text), description="步骤JSON数组")
    expected: str = SQLField(sa_column=Column(Text), description="预期结果")
    created_at: datetime = SQLField(default_factory=datetime.now)


class GenerateTaskDB(SQLModel, table=True):
    """用例生成任务表。"""

    __tablename__ = "generate_tasks"

    id: Optional[int] = SQLField(default=None, primary_key=True)
    task_id: str = SQLField(index=True, unique=True, description="任务唯一ID")
    status: str = SQLField(default="pending", description="任务状态")
    source_file: str = SQLField(default="", description="源文件名")
    total_count: int = SQLField(default=0, description="生成的用例数量")
    error_message: str = SQLField(default="", sa_column=Column(Text))
    created_at: datetime = SQLField(default_factory=datetime.now)
    finished_at: Optional[datetime] = SQLField(default=None)


# ==========================================
# v0.2.0 - 接口脚本生成相关数据模型
# ==========================================

class ApiEndpoint(BaseModel):
    """单个接口信息（从 Swagger 解析得到）。"""

    method: str = Field(description="HTTP方法：GET/POST/PUT/DELETE/PATCH")
    path: str = Field(description="接口路径，如 /api/users")
    summary: str = Field(default="", description="接口简介")
    description: str = Field(default="", description="接口详细说明")
    tags: list[str] = Field(default_factory=list, description="接口分组标签")
    parameters: list[dict] = Field(default_factory=list, description="参数列表")


class ScriptGenerateRequest(BaseModel):
    """脚本生成请求（直接传 Swagger JSON）。"""

    swagger: dict = Field(description="Swagger/OpenAPI JSON 对象")
    base_url: str = Field(default="http://localhost:8000", description="被测服务基础URL")
    extra_context: str = Field(default="", description="额外要求，如：仅生成GET接口")
    environment: str = Field(default="", description="企业环境名（dev/test/staging/prod），来自 config/environments.yaml")


class ScriptGenerateResponse(BaseModel):
    """脚本生成响应。"""

    task_id: str = Field(description="任务ID")
    status: TaskStatus = Field(description="任务状态")
    total_endpoints: int = Field(default=0, description="接口总数")
    generated_scripts: int = Field(default=0, description="生成的脚本数")
    by_method: dict[str, int] = Field(default_factory=dict, description="按HTTP方法统计")
    endpoints: list[ApiEndpoint] = Field(default_factory=list, description="接口列表")
    script_files: list[str] = Field(default_factory=list, description="脚本文件路径列表")
    download_url: str = Field(default="", description="整包下载地址")
    script_preview: str = Field(default="", description="脚本内容预览")
    error_message: str = Field(default="", description="失败时的错误信息")


class ScriptTaskDB(SQLModel, table=True):
    """脚本生成任务表。"""

    __tablename__ = "script_tasks"

    id: Optional[int] = SQLField(default=None, primary_key=True)
    task_id: str = SQLField(index=True, unique=True, description="任务唯一ID")
    status: str = SQLField(default="pending", description="任务状态")
    source_file: str = SQLField(default="", description="源文件名")
    base_url: str = SQLField(default="", description="被测服务URL")
    total_endpoints: int = SQLField(default=0, description="接口总数")
    generated_scripts: int = SQLField(default=0, description="生成的脚本数")
    script_files_json: str = SQLField(default="[]", sa_column=Column(Text), description="脚本文件JSON数组")
    error_message: str = SQLField(default="", sa_column=Column(Text))
    created_at: datetime = SQLField(default_factory=datetime.now)
    finished_at: Optional[datetime] = SQLField(default=None)


# ==========================================
# v0.3.0 - 测试执行相关数据模型
# ==========================================

class ExecutionRequest(BaseModel):
    """pytest 执行请求。"""

    script_path: str = Field(description="脚本文件路径，如 data/scripts/script_xxx_test_api.py")
    base_url: str = Field(
        default="http://localhost:8000",
        description="被测服务URL，会注入为环境变量 BASE_URL",
    )
    timeout: int = Field(default=300, ge=1, le=3600, description="执行超时秒数")
    extra_args: list[str] = Field(
        default_factory=list, description="额外 pytest 参数，如 -k, -m"
    )


class TestCaseResult(BaseModel):
    """单个测试用例执行结果。"""

    # 告诉 pytest 不要把这个 Pydantic 模型当测试类收集
    __test__ = False

    name: str = Field(description="用例名称")
    classname: str = Field(default="", description="类名/模块路径")
    status: str = Field(description="执行状态：passed/failed/error/skipped")
    duration: float = Field(default=0.0, description="耗时（秒）")
    failure_message: str = Field(default="", description="失败信息")
    failure_type: str = Field(default="", description="失败类型，如 AssertionError")


class ExecutionResponse(BaseModel):
    """执行结果响应。"""

    task_id: str = Field(description="任务ID")
    status: TaskStatus = Field(description="任务状态")
    total: int = Field(default=0, description="用例总数")
    passed: int = Field(default=0, description="通过数")
    failed: int = Field(default=0, description="失败数")
    errors: int = Field(default=0, description="错误数")
    skipped: int = Field(default=0, description="跳过数")
    pass_rate: float = Field(default=0.0, description="通过率百分比")
    duration: float = Field(default=0.0, description="总耗时（秒）")
    failed_cases: list[TestCaseResult] = Field(
        default_factory=list, description="失败和错误的用例详情"
    )
    report_url: str = Field(default="", description="JUnit XML 报告地址")
    stdout_preview: str = Field(default="", description="标准输出预览（前2000字符）")
    error_message: str = Field(default="", description="失败时的错误信息")


class ExecutionTaskDB(SQLModel, table=True):
    """测试执行任务表。"""

    __tablename__ = "execution_tasks"

    id: Optional[int] = SQLField(default=None, primary_key=True)
    task_id: str = SQLField(index=True, unique=True, description="任务唯一ID")
    status: str = SQLField(default="pending", description="任务状态")
    script_path: str = SQLField(default="", description="执行的脚本路径")
    base_url: str = SQLField(default="", description="被测服务URL")
    total: int = SQLField(default=0, description="用例总数")
    passed: int = SQLField(default=0, description="通过数")
    failed: int = SQLField(default=0, description="失败数")
    errors: int = SQLField(default=0, description="错误数")
    skipped: int = SQLField(default=0, description="跳过数")
    duration: float = SQLField(default=0.0, description="总耗时（秒）")
    report_path: str = SQLField(default="", description="JUnit XML 报告路径")
    stdout_log: str = SQLField(default="", sa_column=Column(Text), description="标准输出日志")
    error_message: str = SQLField(default="", sa_column=Column(Text))
    created_at: datetime = SQLField(default_factory=datetime.now)
    finished_at: Optional[datetime] = SQLField(default=None)


# ==========================================
# v0.4.0 - 失败分析相关数据模型
# ==========================================

class Severity(str, Enum):
    """分析严重程度。"""
    CRITICAL = "Critical"
    HIGH = "High"
    MEDIUM = "Medium"
    LOW = "Low"


class AnalysisMode(str, Enum):
    """分析触发方式。"""
    EXECUTION = "execution"   # 按执行任务分析
    TEXT = "text"             # 按原始文本分析


class AnalysisResultItem(BaseModel):
    """单个失败用例的分析结果。"""

    # 告诉 pytest 不要把这个 Pydantic 模型当测试类收集
    __test__ = False

    case_name: str = Field(description="用例名称")
    failure_type: str = Field(description="失败分类：Assertion/Connection/Timeout/HTTP_500/HTTP_404/HTTP_422/Syntax/Unknown")
    root_cause: str = Field(description="根因分析（中文详细描述）")
    fix_suggestion: str = Field(description="修复建议，分点描述")
    severity: Severity = Field(default=Severity.MEDIUM, description="严重程度")
    confidence: int = Field(default=80, ge=0, le=100, description="AI 置信度 0-100")


class AnalyzeExecutionRequest(BaseModel):
    """按执行任务分析请求。"""

    execution_task_id: str = Field(description="v0.3.0 执行任务的 task_id")


class AnalyzeTextRequest(BaseModel):
    """按原始失败文本分析请求。"""

    failure_text: str = Field(description="失败日志/堆栈/断言信息的原始文本")
    case_name: str = Field(default="自定义分析", description="用例名称（可选）")


class AnalysisResponse(BaseModel):
    """失败分析响应。"""

    task_id: str = Field(description="分析任务ID")
    status: TaskStatus = Field(description="任务状态")
    mode: AnalysisMode = Field(description="分析方式")
    reference_id: str = Field(default="", description="关联的执行任务ID（execution 模式）或空（text 模式）")
    total_failures: int = Field(default=0, description="分析的失败用例数量")
    results: list[AnalysisResultItem] = Field(default_factory=list, description="各用例分析结果列表")
    summary: str = Field(default="", description="总体摘要（失败模式、风险评估）")
    error_message: str = Field(default="", description="失败时的错误信息")


class AnalysisTaskDB(SQLModel, table=True):
    """失败分析任务表。"""

    __tablename__ = "analysis_tasks"

    id: Optional[int] = SQLField(default=None, primary_key=True)
    task_id: str = SQLField(index=True, unique=True, description="分析任务唯一ID")
    status: str = SQLField(default="pending", description="任务状态")
    mode: str = SQLField(default="text", description="分析方式：execution/text")
    reference_id: str = SQLField(default="", description="关联的执行任务ID")
    total_failures: int = SQLField(default=0, description="分析的失败用例数")
    results_json: str = SQLField(default="[]", sa_column=Column(Text), description="分析结果JSON数组")
    summary: str = SQLField(default="", sa_column=Column(Text), description="总体摘要")
    error_message: str = SQLField(default="", sa_column=Column(Text))
    created_at: datetime = SQLField(default_factory=datetime.now)
    finished_at: Optional[datetime] = SQLField(default=None)


# ==========================================
# v0.5.0 - 测试报告生成相关数据模型
# ==========================================

class ReportMode(str, Enum):
    """报告生成方式。"""
    EXECUTION = "execution"   # 按执行任务生成报告
    TEXT = "text"             # 按原始结果文本生成报告


class ReportRequest(BaseModel):
    """按执行任务生成报告请求。"""

    execution_task_id: str = Field(description="v0.3.0 执行任务的 task_id")


class ReportTextRequest(BaseModel):
    """按原始结果文本生成报告请求。"""

    result_text: str = Field(description="测试结果原始文本，含通过/失败统计或失败日志")
    total: int = Field(default=0, ge=0, description="用例总数（可选，0表示从文本推断）")
    passed: int = Field(default=0, ge=0, description="通过数（可选）")
    failed: int = Field(default=0, ge=0, description="失败数（可选）")
    errors: int = Field(default=0, ge=0, description="错误数（可选）")
    skipped: int = Field(default=0, ge=0, description="跳过数（可选）")
    title: str = Field(default="测试报告", description="报告标题（可选）")


class ReportResultItem(BaseModel):
    """报告中单个失败用例的分析条目（整合自v0.4.0失败分析）。"""

    # 告诉 pytest 不要把这个 Pydantic 模型当测试类收集
    __test__ = False

    case_name: str = Field(description="用例名称")
    failure_type: str = Field(default="", description="失败分类")
    root_cause: str = Field(default="", description="根因分析")
    fix_suggestion: str = Field(default="", description="修复建议")
    severity: Severity = Field(default=Severity.MEDIUM, description="严重程度")


class ReportResponse(BaseModel):
    """报告生成响应。"""

    task_id: str = Field(description="报告任务ID")
    status: TaskStatus = Field(description="任务状态")
    mode: ReportMode = Field(description="报告方式")
    reference_id: str = Field(default="", description="关联的执行任务ID（execution模式）或空")
    title: str = Field(default="测试报告", description="报告标题")
    # 执行统计
    total: int = Field(default=0, description="用例总数")
    passed: int = Field(default=0, description="通过数")
    failed: int = Field(default=0, description="失败数")
    errors: int = Field(default=0, description="错误数")
    skipped: int = Field(default=0, description="跳过数")
    pass_rate: float = Field(default=0.0, description="通过率百分比")
    duration: float = Field(default=0.0, description="总耗时（秒）")
    # 报告内容
    risk_level: str = Field(default="低", description="风险等级：低/中/高/极高")
    risk_assessment: str = Field(default="", description="风险评估（中文描述）")
    improvement_suggestions: str = Field(default="", description="改进建议（分点）")
    failure_analysis: list[ReportResultItem] = Field(
        default_factory=list, description="失败用例分析列表（整合自v0.4.0）"
    )
    # 文件
    html_url: str = Field(default="", description="HTML报告下载地址")
    error_message: str = Field(default="", description="失败时的错误信息")


class ReportTaskDB(SQLModel, table=True):
    """测试报告任务表。"""

    __tablename__ = "report_tasks"

    id: Optional[int] = SQLField(default=None, primary_key=True)
    task_id: str = SQLField(index=True, unique=True, description="报告任务唯一ID")
    status: str = SQLField(default="pending", description="任务状态")
    mode: str = SQLField(default="text", description="报告方式：execution/text")
    reference_id: str = SQLField(default="", description="关联的执行任务ID")
    title: str = SQLField(default="测试报告", description="报告标题")
    total: int = SQLField(default=0, description="用例总数")
    passed: int = SQLField(default=0, description="通过数")
    failed: int = SQLField(default=0, description="失败数")
    errors: int = SQLField(default=0, description="错误数")
    skipped: int = SQLField(default=0, description="跳过数")
    duration: float = SQLField(default=0.0, description="总耗时（秒）")
    risk_level: str = SQLField(default="低", description="风险等级")
    html_path: str = SQLField(default="", description="HTML文件相对路径")
    failure_analysis_json: str = SQLField(default="[]", sa_column=Column(Text), description="失败分析JSON")
    risk_assessment: str = SQLField(default="", sa_column=Column(Text), description="风险评估")
    improvement_suggestions: str = SQLField(default="", sa_column=Column(Text), description="改进建议")
    error_message: str = SQLField(default="", sa_column=Column(Text))
    created_at: datetime = SQLField(default_factory=datetime.now)
    finished_at: Optional[datetime] = SQLField(default=None)


# ==========================================
# v0.6.0 - LangGraph 多 Agent 编排相关数据模型
# ==========================================

class OrchestrationStage(str, Enum):
    """编排节点（Graph 中的每个 stage）。"""
    GENERATE_CASES = "generate_cases"
    GENERATE_SCRIPTS = "generate_scripts"
    EXECUTE_TESTS = "execute_tests"
    ANALYZE_FAILURES = "analyze_failures"
    GENERATE_REPORT = "generate_report"
    COMPLETED = "completed"


class OrchestrationRequest(BaseModel):
    """端到端编排请求（v0.6.0 一站式）。"""

    requirement_text: str = Field(description="需求文档纯文本（用例生成用）")
    swagger: dict = Field(description="Swagger/OpenAPI JSON（脚本生成用）")
    base_url: str = Field(
        default="http://localhost:8000",
        description="被测服务 BASE_URL（脚本执行注入的环境变量）",
    )
    execute: bool = Field(
        default=True,
        description="是否执行真实脚本（false时跳过执行和分析，仅产出用例+脚本）",
    )
    extra_context: str = Field(default="", description="额外上下文，如：仅生成GET接口用例")
    title: str = Field(default="端到端测试报告", description="最终报告标题")


class OrchestrationResponse(BaseModel):
    """编排响应（同步返回任务状态+各节点的任务ID和产物链接）。"""

    task_id: str = Field(description="编排任务ID")
    status: TaskStatus = Field(description="任务状态")
    current_stage: OrchestrationStage = Field(description="当前所在节点")
    # 各子任务ID，便于用户单独查详情
    case_task_id: str = Field(default="", description="用例生成子任务ID")
    script_task_id: str = Field(default="", description="脚本生成子任务ID")
    execution_task_id: str = Field(default="", description="执行子任务ID（若execute=true）")
    analysis_task_id: str = Field(default="", description="分析子任务ID（若有失败）")
    report_task_id: str = Field(default="", description="报告生成子任务ID")
    # 产物
    case_count: int = Field(default=0, description="生成的测试用例数")
    script_count: int = Field(default=0, description="生成的pytest脚本数")
    total_executed: int = Field(default=0, description="执行用例总数")
    pass_rate: float = Field(default=0.0, description="执行通过率")
    risk_level: str = Field(default="", description="风险等级")
    html_url: str = Field(default="", description="最终HTML报告下载地址")
    zip_download_url: str = Field(default="", description="脚本zip包下载地址（若有脚本）")
    excel_url: str = Field(default="", description="用例Excel下载地址")
    # 执行统计（若执行）
    passed: int = Field(default=0)
    failed: int = Field(default=0)
    errors: int = Field(default=0)
    skipped: int = Field(default=0)
    duration: float = Field(default=0.0, description="总耗时（秒）")
    error_message: str = Field(default="", description="失败时的错误信息")


class OrchestrationTaskDB(SQLModel, table=True):
    """编排任务表（端到端流程主表，记录各子任务ID和状态）。"""

    __tablename__ = "orchestration_tasks"

    id: Optional[int] = SQLField(default=None, primary_key=True)
    task_id: str = SQLField(index=True, unique=True, description="编排任务唯一ID")
    status: str = SQLField(default="pending", description="任务状态")
    current_stage: str = SQLField(default="generate_cases", description="当前节点")
    # 子任务ID
    case_task_id: str = SQLField(default="")
    script_task_id: str = SQLField(default="")
    execution_task_id: str = SQLField(default="")
    analysis_task_id: str = SQLField(default="")
    report_task_id: str = SQLField(default="")
    # 产物统计
    case_count: int = SQLField(default=0)
    script_count: int = SQLField(default=0)
    total_executed: int = SQLField(default=0)
    pass_rate: float = SQLField(default=0.0)
    risk_level: str = SQLField(default="")
    # 执行统计
    passed: int = SQLField(default=0)
    failed: int = SQLField(default=0)
    errors: int = SQLField(default=0)
    skipped: int = SQLField(default=0)
    duration: float = SQLField(default=0.0)
    # 配置
    base_url: str = SQLField(default="")
    execute: bool = SQLField(default=True)
    title: str = SQLField(default="端到端测试报告")
    error_message: str = SQLField(default="", sa_column=Column(Text))
    created_at: datetime = SQLField(default_factory=datetime.now)
    finished_at: Optional[datetime] = SQLField(default=None)


# ==========================================
# v0.7.0 - LLM 可观测性相关数据模型
# ==========================================

class AgentName(str, Enum):
    """Agent 维度（用于统计 LLM 调用来源）。"""
    CASE_AGENT = "case_agent"
    SCRIPT_AGENT = "script_agent"
    ANALYSIS_AGENT = "analysis_agent"
    REPORT_AGENT = "report_agent"
    UNKNOWN = "unknown"


class LLMCallDB(SQLModel, table=True):
    """LLM 调用记录表（持久化每次真实 LLM 调用）。"""

    __tablename__ = "llm_calls"

    id: Optional[int] = SQLField(default=None, primary_key=True)
    timestamp: str = SQLField(default="", description="调用时间字符串 YYYY-MM-DD HH:MM:SS")
    provider: str = SQLField(default="", index=True, description="LLM 提供方：deepseek/qwen/zhipu/kimi")
    model: str = SQLField(default="", index=True, description="模型名")
    agent: str = SQLField(default="unknown", index=True, description="来源Agent：case_agent/script_agent等")
    elapsed_seconds: float = SQLField(default=0.0, description="耗时（秒）")
    prompt_tokens: int = SQLField(default=0, description="输入token")
    completion_tokens: int = SQLField(default=0, description="输出token")
    total_tokens: int = SQLField(default=0, description="总token")
    cost: float = SQLField(default=0.0, description="成本（元）")
    success: bool = SQLField(default=True, description="是否成功")
    error: str = SQLField(default="", sa_column=Column(Text), description="错误信息")
    created_at: datetime = SQLField(default_factory=datetime.now, index=True)


class ObservabilityStatsResponse(BaseModel):
    """可观测性统计响应（总览+多维）。"""

    # 总览
    total_calls: int = Field(default=0, description="总调用次数")
    success_calls: int = Field(default=0, description="成功次数")
    failed_calls: int = Field(default=0, description="失败次数")
    success_rate: float = Field(default=0.0, description="成功率百分比")
    total_tokens: int = Field(default=0, description="总token数")
    prompt_tokens: int = Field(default=0, description="总输入token")
    completion_tokens: int = Field(default=0, description="总输出token")
    total_cost: float = Field(default=0.0, description="总成本（元）")
    avg_elapsed_seconds: float = Field(default=0.0, description="平均耗时（秒）")
    # 多维统计
    by_agent: dict[str, dict] = Field(default_factory=dict, description="按Agent维度统计")
    by_provider: dict[str, dict] = Field(default_factory=dict, description="按提供方维度统计")
    by_model: dict[str, dict] = Field(default_factory=dict, description="按模型维度统计")
    # 告警
    alert: bool = Field(default=False, description="是否触发告警（失败率>阈值）")
    alert_message: str = Field(default="", description="告警信息")
    alert_threshold_percent: int = Field(default=10, description="当前告警阈值")
    # Mock模式标记
    mock_mode: bool = Field(default=True, description="是否Mock模式（无真实调用）")


class ObservabilityRecordItem(BaseModel):
    """单条 LLM 调用记录。"""

    __test__ = False

    timestamp: str
    provider: str
    model: str
    agent: str
    elapsed_seconds: float
    prompt_tokens: int
    completion_tokens: int
    total_tokens: int
    cost: float
    success: bool
    error: str


class ObservabilityRecordsResponse(BaseModel):
    """调用记录列表响应。"""

    total: int = Field(default=0)
    limit: int = Field(default=50)
    items: list[ObservabilityRecordItem] = Field(default_factory=list)


# ==========================================
# v0.9.0 - 业务链路（Flow）相关数据模型
# ==========================================

from typing import Any as _Any


class FlowStepAssert(BaseModel):
    """单个步骤内的断言：字段路径 + 运算符 + 期望值。"""
    __test__ = False
    field_path: str = Field(description="JSONPath 或点路径，如 response.data.order_no")
    op: str = Field(default="eq", description="eq/ne/gt/lt/contains/regex/exists")
    expected: _Any = Field(default=None, description="期望值（可用 {{变量}} 引用）")
    desc: str = Field(default="", description="中文断言描述")


class FlowLinkAssert(BaseModel):
    """跨步骤链路断言：stepA 字段 == stepZ 字段。"""
    __test__ = False
    name: str = Field(description="断言名称")
    from_step: str = Field(description="步骤ID，如 S1")
    from_field: str = Field(description="response 字段路径，如 data.dest_region")
    to_step: str = Field(description="步骤ID，如 S10")
    to_field: str = Field(description="如 delivery.region")
    desc: str = Field(default="", description="中文描述")


class FlowStep(BaseModel):
    """步骤定义。"""
    __test__ = False
    step_id: str = Field(description="步骤唯一ID，如 S1/S10")
    name: str = Field(description="中文名，如 创建订单")
    order_index: int = Field(description="步骤顺序序号（从 1 开始）")
    method: str = Field(default="POST", description="HTTP 方法")
    path: str = Field(description="接口相对路径，如 /api/orders")
    body_template: dict[str, _Any] = Field(default_factory=dict, description="JSON 请求体模板，支持 {{变量}}")
    query_template: dict[str, _Any] = Field(default_factory=dict)
    headers_template: dict[str, _Any] = Field(default_factory=dict)
    parallel_group: str = Field(default="", description="并发组名，空=串行")
    step_asserts: list[FlowStepAssert] = Field(default_factory=list)
    description: str = Field(default="")


class Flow(BaseModel):
    """业务链路定义（可复用）。"""
    __test__ = False
    flow_id: Optional[str] = None
    name: str = Field(description="链路名称")
    description: str = Field(default="")
    industry: str = Field(default="通用", description="行业模板：跨境物流/电商/OA/自定义")
    base_url_override: str = Field(default="", description="留空则用环境配置的 base_url")
    auth_profile: str = Field(default="", description="使用哪个鉴权配置 profile")
    steps: list[FlowStep] = Field(default_factory=list)
    link_asserts: list[FlowLinkAssert] = Field(default_factory=list)
    tags: list[str] = Field(default_factory=list)


class FlowRunItem(BaseModel):
    """一次 Run 中某 step 的执行记录。"""
    __test__ = False
    step_id: str = Field(description="步骤ID")
    name: str = Field(description="步骤名称")
    request_preview: str = Field(default="", description="渲染后的请求体/query/headers 预览")
    response_snippet: str = Field(default="", description="响应体前 4000 字符")
    http_status: int = Field(default=0, description="HTTP 状态码")
    duration_ms: int = Field(default=0, description="耗时毫秒")
    passed: bool = Field(default=False, description="是否通过")
    step_assert_results: list[dict] = Field(default_factory=list, description="断言结果列表")
    error: str = Field(default="", description="错误信息")


class FlowRunResult(BaseModel):
    """一次 Flow Run 的完整结果。"""
    __test__ = False
    run_id: str = Field(description="Run 唯一ID")
    flow_id: str = Field(description="关联的 Flow ID")
    status: TaskStatus = Field(default=TaskStatus.PENDING, description="运行状态")
    started_at: str = Field(default="", description="开始时间")
    finished_at: str = Field(default="", description="结束时间")
    total_steps: int = Field(default=0)
    passed_steps: int = Field(default=0)
    failed_steps: int = Field(default=0)
    pass_rate: float = Field(default=0.0, description="通过率百分比")
    duration_ms: int = Field(default=0, description="总耗时毫秒")
    items: list[FlowRunItem] = Field(default_factory=list, description="各步骤执行记录")
    link_assert_results: list[dict] = Field(default_factory=list, description="链路断言结果")
    error: str = Field(default="")


# ---------- SQLModel 表结构 ----------

class FlowDB(SQLModel, table=True):
    """业务链路表。"""
    __tablename__ = "flows"

    id: Optional[int] = SQLField(default=None, primary_key=True)
    flow_id: str = SQLField(index=True, unique=True, description="链路唯一ID")
    name: str = SQLField(index=True, description="链路名称")
    description: str = SQLField(default="", sa_column=Column(Text))
    industry: str = SQLField(default="通用", description="行业")
    base_url_override: str = SQLField(default="", description="覆盖 base_url")
    auth_profile: str = SQLField(default="", description="鉴权 profile")
    steps_json: str = SQLField(default="[]", sa_column=Column(Text), description="FlowStep[] JSON")
    link_asserts_json: str = SQLField(default="[]", sa_column=Column(Text), description="FlowLinkAssert[] JSON")
    tags_json: str = SQLField(default="[]", sa_column=Column(Text), description="标签 JSON")
    is_builtin_template: bool = SQLField(default=False, description="True=内置模板不可删可克隆")
    created_at: datetime = SQLField(default_factory=datetime.now)
    updated_at: datetime = SQLField(default_factory=datetime.now)


class FlowStepDB(SQLModel, table=True):
    """步骤冗余表（按接口 tag/path 检索用）。"""
    __tablename__ = "flow_steps"

    id: Optional[int] = SQLField(default=None, primary_key=True)
    flow_id: str = SQLField(index=True, description="关联链路ID")
    step_id: str = SQLField(index=True, description="步骤ID")
    name: str = SQLField(description="步骤名称")
    order_index: int = SQLField(description="顺序")
    method: str = SQLField(description="HTTP方法")
    path: str = SQLField(description="接口路径")
    tags_json: str = SQLField(default="[]", sa_column=Column(Text), description="Swagger tag JSON")
    created_at: datetime = SQLField(default_factory=datetime.now)


class FlowRunDB(SQLModel, table=True):
    """链路运行记录表。"""
    __tablename__ = "flow_runs"

    id: Optional[int] = SQLField(default=None, primary_key=True)
    run_id: str = SQLField(index=True, unique=True, description="Run 唯一ID")
    flow_id: str = SQLField(index=True, description="关联链路ID")
    version_label: str = SQLField(default="", description="版本标签，如 v2.1.0")
    status: str = SQLField(default="pending", description="运行状态")
    started_at: datetime = SQLField(default_factory=datetime.now)
    finished_at: Optional[datetime] = SQLField(default=None)
    total_steps: int = SQLField(default=0)
    passed_steps: int = SQLField(default=0)
    failed_steps: int = SQLField(default=0)
    pass_rate: float = SQLField(default=0.0)
    duration_ms: int = SQLField(default=0)
    items_json: str = SQLField(default="[]", sa_column=Column(Text), description="FlowRunItem[] JSON")
    link_asserts_json: str = SQLField(default="[]", sa_column=Column(Text))
    environment: str = SQLField(default="dev", description="执行环境")
    error: str = SQLField(default="", sa_column=Column(Text))


class FlowRunStepDB(SQLModel, table=True):
    """单步骤运行记录表（对比 Diff 用）。"""
    __tablename__ = "flow_run_steps"

    id: Optional[int] = SQLField(default=None, primary_key=True)
    run_id: str = SQLField(index=True, description="关联 Run ID")
    step_id: str = SQLField(index=True, description="步骤ID")
    name: str = SQLField(description="步骤名称")
    http_status: int = SQLField(default=0)
    duration_ms: int = SQLField(default=0)
    passed: bool = SQLField(default=False)
    response_hash: str = SQLField(default="", description="响应体摘要（Diff 对比用）")
    created_at: datetime = SQLField(default_factory=datetime.now)


class FlowDiffDB(SQLModel, table=True):
    """两次 Run 的 Diff 对比记录。"""
    __tablename__ = "flow_diffs"

    id: Optional[int] = SQLField(default=None, primary_key=True)
    diff_id: str = SQLField(index=True, unique=True, description="Diff 唯一ID")
    base_run_id: str = SQLField(description="基准 Run ID")
    target_run_id: str = SQLField(description="对比 Run ID")
    status: str = SQLField(default="completed")
    step_diffs_json: str = SQLField(default="[]", sa_column=Column(Text), description="步骤差异 JSON")
    link_assert_diffs_json: str = SQLField(default="[]", sa_column=Column(Text))
    summary_json: str = SQLField(default="{}", sa_column=Column(Text), description="汇总 JSON")
    html_url: str = SQLField(default="", description="Diff HTML 报告地址")
    created_at: datetime = SQLField(default_factory=datetime.now)


# ==========================================
# 智能向导（Guide）相关数据模型
# ==========================================

class CurlParseRequest(BaseModel):
    """单个 cURL 解析请求。"""

    curl_command: str = Field(description="完整 cURL 命令文本")


class CurlParseResponse(BaseModel):
    """cURL 解析结果。"""

    __test__ = False

    method: str = Field(default="GET", description="HTTP 方法")
    url: str = Field(default="", description="请求 URL")
    headers: dict[str, str] = Field(default_factory=dict, description="请求头")
    body: str = Field(default="", description="请求体原文")
    body_json: dict = Field(default_factory=dict, description="请求体 JSON（可解析时）")


class RequirementAnalyzeRequest(BaseModel):
    """需求分析请求（提取功能点）。"""

    requirement_text: str = Field(description="需求文档纯文本")


class RequirementAnalyzeResponse(BaseModel):
    """需求分析响应。"""

    __test__ = False

    features: list[dict] = Field(default_factory=list, description="功能点列表")


class TestDataGenerateRequest(BaseModel):
    """测试数据生成请求。"""

    # 告诉 pytest 不要把这个 Pydantic 模型当测试类收集
    __test__ = False

    interface_def: dict = Field(description="接口定义（method/url/headers/body）")
    count: int = Field(default=5, ge=1, le=50, description="期望生成的数据条数")


class TestDataGenerateResponse(BaseModel):
    """测试数据生成响应。"""

    __test__ = False

    test_data: list[dict] = Field(default_factory=list, description="测试数据列表")


class InterfaceExtractRequest(BaseModel):
    """批量接口提取请求（cURL 列表）。"""

    curl_list: list[str] = Field(description="cURL 命令列表")


class InterfaceExtractResponse(BaseModel):
    """批量接口提取响应。"""

    __test__ = False

    interfaces: list[dict] = Field(default_factory=list, description="解析成功的接口列表")
    total: int = Field(default=0, description="输入的 cURL 总数")
    success_count: int = Field(default=0, description="解析成功数量")
