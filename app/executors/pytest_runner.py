"""pytest 执行器。

使用 subprocess 调用 pytest，通过 --junitxml 生成 JUnit XML 报告，
然后解析 XML 获取结构化执行结果。

核心能力：
1. 执行指定的 pytest 脚本
2. 收集通过/失败/错误/跳过统计
3. 捕获失败用例的详细信息（断言、堆栈）
4. 超时控制
5. 返回结构化 ExecutionResult
"""

import os
import subprocess
import sys
import uuid
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

from app.models.schemas import TestCaseResult


@dataclass
class ExecutionResult:
    """执行器返回的原始结果（不含任务ID等业务字段）。"""

    success: bool = True           # pytest 退出码为 0 时为 True
    total: int = 0
    passed: int = 0
    failed: int = 0
    errors: int = 0
    skipped: int = 0
    duration: float = 0.0          # 总耗时（秒），取自 XML time 属性
    test_cases: list[TestCaseResult] = field(default_factory=list)
    failed_cases: list[TestCaseResult] = field(default_factory=list)
    stdout: str = ""
    stderr: str = ""
    report_path: str = ""          # JUnit XML 报告相对路径
    exit_code: int = 0
    error_message: str = ""


class PytestRunner:
    """pytest 执行器。

    使用方式::

        from app.executors.pytest_runner import pytest_runner

        result = pytest_runner.run(
            script_path="data/scripts/test_api.py",
            base_url="http://localhost:8000",
            timeout=300,
        )
    """

    def run(
        self,
        script_path: str,
        base_url: str = "http://localhost:8000",
        timeout: int = 300,
        extra_args: Optional[list[str]] = None,
    ) -> ExecutionResult:
        """执行 pytest 脚本。

        Args:
            script_path: 脚本文件路径（相对项目根目录或绝对路径）
            base_url: 被测服务URL，注入为环境变量 BASE_URL
            timeout: 超时秒数
            extra_args: 额外 pytest 参数，如 ["-k", "login"]

        Returns:
            ExecutionResult 执行结果
        """
        from config import settings

        # 解析脚本路径（支持相对路径）
        abs_path = Path(script_path)
        if not abs_path.is_absolute():
            abs_path = settings.project_root / script_path

        if not abs_path.exists():
            return ExecutionResult(
                success=False,
                exit_code=-1,
                error_message=f"脚本文件不存在: {script_path}",
            )

        # 创建 XML 报告文件
        reports_dir = settings.project_root / settings.data_dir / "reports"
        reports_dir.mkdir(parents=True, exist_ok=True)
        report_name = f"pytest_{uuid.uuid4().hex[:12]}.xml"
        xml_path = reports_dir / report_name

        # 构建 pytest 命令
        cmd = [
            sys.executable, "-m", "pytest",
            str(abs_path),
            f"--junitxml={xml_path}",
            # 限制收集范围不越过脚本所在目录：
            # 脚本在 rootdir 之外时（如系统临时目录），pytest 会向上逐级收集，
            # 在 Windows 上会扫描到 C:\Documents and Settings 等无权限目录，
            # 报 PermissionError 并导致退出码 2、用例状态 error。
            f"--confcutdir={abs_path.parent}",
            "-v",
            "--tb=short",
        ]
        if extra_args:
            cmd.extend(extra_args)

        # 注入环境变量（脚本可通过 os.environ.get("BASE_URL") 读取）
        env = os.environ.copy()
        env["BASE_URL"] = base_url

        # 执行 pytest
        try:
            proc = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=timeout,
                env=env,
                cwd=str(settings.project_root),
            )
            exit_code = proc.returncode
            stdout = proc.stdout or ""
            stderr = proc.stderr or ""
        except subprocess.TimeoutExpired as e:
            # 超时：text=True 时 stdout/stderr 已是 str
            timeout_stdout = e.stdout if isinstance(e.stdout, str) else ""
            timeout_stderr = e.stderr if isinstance(e.stderr, str) else ""
            return ExecutionResult(
                success=False,
                exit_code=-1,
                error_message=f"执行超时（{timeout}秒）",
                stdout=timeout_stdout or "",
                stderr=timeout_stderr or "",
            )

        # 解析 JUnit XML 报告
        result = self._parse_xml(xml_path) if xml_path.exists() else ExecutionResult()
        result.stdout = stdout
        result.stderr = stderr
        result.exit_code = exit_code
        result.report_path = f"data/reports/{report_name}"
        result.success = exit_code == 0

        return result

    def _parse_xml(self, xml_path: Path) -> ExecutionResult:
        """解析 JUnit XML 报告，提取统计和用例详情。"""
        result = ExecutionResult()

        try:
            tree = ET.parse(xml_path)
            root = tree.getroot()

            # 统计信息在 testsuite 节点
            testsuite = root.find(".//testsuite") or root

            result.total = int(testsuite.get("tests", 0))
            result.failed = int(testsuite.get("failures", 0))
            result.errors = int(testsuite.get("errors", 0))
            result.skipped = int(testsuite.get("skipped", 0))
            result.passed = result.total - result.failed - result.errors - result.skipped
            if result.passed < 0:
                result.passed = 0
            result.duration = float(testsuite.get("time", 0))

            # 解析每个 testcase 节点
            for tc in testsuite.findall(".//testcase"):
                name = tc.get("name", "")
                classname = tc.get("classname", "")
                duration = float(tc.get("time", 0))

                # 判断用例状态：failure / error / skipped / passed
                failure = tc.find("failure")
                error = tc.find("error")
                skipped = tc.find("skipped")

                if failure is not None:
                    status = "failed"
                    failure_message = failure.get("message", "") or failure.text or ""
                    failure_type = failure.get("type", "")
                elif error is not None:
                    status = "error"
                    failure_message = error.get("message", "") or error.text or ""
                    failure_type = error.get("type", "")
                elif skipped is not None:
                    status = "skipped"
                    failure_message = skipped.get("message", "") or ""
                    failure_type = ""
                else:
                    status = "passed"
                    failure_message = ""
                    failure_type = ""

                case_result = TestCaseResult(
                    name=name,
                    classname=classname,
                    status=status,
                    duration=duration,
                    failure_message=failure_message[:2000],
                    failure_type=failure_type,
                )
                result.test_cases.append(case_result)

                # 只收集失败和错误的用例（通过的不需要详情）
                if status in ("failed", "error"):
                    result.failed_cases.append(case_result)

        except ET.ParseError as e:
            result.error_message = f"XML 解析失败: {e}"
        except Exception as e:
            result.error_message = f"解析报告出错: {e}"

        return result


# 全局单例
pytest_runner = PytestRunner()
