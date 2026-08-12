"""pytest 执行器单元测试。

用临时脚本文件测试 PytestRunner 的执行、结果收集、XML解析等能力。
不依赖外部服务，所有用例都是纯 Python 断言。
"""

import textwrap

import pytest

from app.executors.pytest_runner import ExecutionResult, PytestRunner


@pytest.fixture
def runner():
    return PytestRunner()


@pytest.fixture
def pass_script(tmp_path):
    """全通过的脚本。"""
    script = tmp_path / "test_pass.py"
    script.write_text(
        textwrap.dedent("""
            def test_add():
                assert 1 + 1 == 2

            def test_subtract():
                assert 5 - 3 == 2
        """),
        encoding="utf-8",
    )
    return script


@pytest.fixture
def mixed_script(tmp_path):
    """有通过也有失败的脚本。"""
    script = tmp_path / "test_mixed.py"
    script.write_text(
        textwrap.dedent("""
            def test_pass():
                assert True

            def test_fail():
                assert 1 == 2, "1 不等于 2"
        """),
        encoding="utf-8",
    )
    return script


class TestPytestRunner:
    """PytestRunner 执行器测试。"""

    def test_run_all_pass(self, runner, pass_script):
        """全通过的脚本：exit_code=0，全部 passed。"""
        result = runner.run(str(pass_script))
        assert result.exit_code == 0
        assert result.success is True
        assert result.total == 2
        assert result.passed == 2
        assert result.failed == 0
        assert len(result.failed_cases) == 0

    def test_run_with_failure(self, runner, mixed_script):
        """有失败用例：exit_code!=0，failed_cases 有详情。"""
        result = runner.run(str(mixed_script))
        assert result.exit_code != 0
        assert result.success is False
        assert result.total == 2
        assert result.passed == 1
        assert result.failed == 1
        assert len(result.failed_cases) == 1
        assert "1 不等于 2" in result.failed_cases[0].failure_message

    def test_run_nonexistent_file(self, runner):
        """文件不存在：返回失败 + 错误信息。"""
        result = runner.run("nonexistent_script.py")
        assert result.success is False
        assert result.exit_code == -1
        assert "不存在" in result.error_message

    def test_run_generates_xml_report(self, runner, pass_script):
        """执行后生成 XML 报告文件。"""
        result = runner.run(str(pass_script))
        assert result.report_path
        assert result.report_path.startswith("data/reports/pytest_")
        assert result.report_path.endswith(".xml")

    def test_run_captures_stdout(self, runner, pass_script):
        """捕获 pytest 的 stdout 输出。"""
        result = runner.run(str(pass_script))
        assert result.stdout
        assert "passed" in result.stdout.lower() or "PASSED" in result.stdout

    def test_run_with_extra_args_filter(self, runner, pass_script):
        """额外参数 -k 过滤用例。"""
        result = runner.run(str(pass_script), extra_args=["-k", "add"])
        assert result.total == 1
        assert result.passed == 1

    def test_run_injects_base_url_env(self, runner, tmp_path):
        """base_url 通过环境变量 BASE_URL 注入。"""
        script = tmp_path / "test_env.py"
        script.write_text(
            textwrap.dedent("""
                import os
                def test_base_url():
                    assert os.environ.get("BASE_URL") == "http://my-test:9999"
            """),
            encoding="utf-8",
        )
        result = runner.run(str(script), base_url="http://my-test:9999")
        assert result.success is True
        assert result.passed == 1


class TestExecutionResult:
    """ExecutionResult 数据类测试。"""

    def test_default_values(self):
        """默认值正确。"""
        result = ExecutionResult()
        assert result.success is True
        assert result.total == 0
        assert result.passed == 0
        assert result.failed == 0
        assert result.errors == 0
        assert result.skipped == 0
        assert result.test_cases == []
        assert result.failed_cases == []
        assert result.exit_code == 0

    def test_failed_case_has_failure_info(self, runner, mixed_script):
        """失败用例包含 failure_message 和 failure_type。"""
        result = runner.run(str(mixed_script))
        case = result.failed_cases[0]
        assert case.status == "failed"
        assert case.failure_message
        assert case.name  # 用例名不为空
