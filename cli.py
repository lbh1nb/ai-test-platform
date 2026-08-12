"""AI测试效能平台 - 命令行工具（CI/CD 集成）。

提供命令行模式，无需启动 Web 服务即可完成端到端测试编排。
专为 CI/CD 场景设计，输出 JUnit XML 给 Jenkins/GitLab CI/GitHub Actions 解析。

用法示例::

    # 1. 从需求文本 + Swagger JSON 一键端到端测试
    python cli.py run \\
        --requirement requirement.txt \\
        --swagger swagger.json \\
        --environment test \\
        --output reports/

    # 2. 仅生成脚本（不执行）
    python cli.py generate-script \\
        --swagger swagger.json \\
        --environment dev \\
        --output scripts/test_api.py

    # 3. 执行已有脚本
    python cli.py execute \\
        --script data/scripts/test_api.py \\
        --base-url http://test-api.example.com \\
        --junit-xml reports/result.xml

    # 4. 查看企业配置环境列表
    python cli.py envs
"""
import json
import sys
from pathlib import Path
from typing import Optional

import click


@click.group()
@click.version_option(version="0.7.0", prog_name="AI测试效能平台 CLI")
def cli() -> None:
    """AI测试效能平台命令行工具，支持 CI/CD 集成。"""


# ---------- run 命令：端到端编排 ----------

@cli.command("run")
@click.option("--requirement", "requirement_path", type=click.Path(exists=True),
              help="需求文档路径（.txt/.md/.docx）")
@click.option("--requirement-text", type=str,
              help="需求文本内容（直接传入，与 --requirement 二选一）")
@click.option("--swagger", "swagger_path", type=click.Path(exists=True),
              required=True, help="Swagger/OpenAPI JSON 文件路径")
@click.option("--environment", "-e", type=str, default="",
              help="企业环境名（dev/test/staging/prod），来自 config/environments.yaml")
@click.option("--base-url", type=str, default="http://localhost:8000",
              help="被测服务 BASE_URL（指定 --environment 时会被覆盖）")
@click.option("--execute/--no-execute", default=True,
              help="是否执行真实脚本（默认执行）")
@click.option("--output", "-o", type=click.Path(), default="reports/",
              help="输出目录（JUnit XML 和 HTML 报告保存位置）")
@click.option("--title", type=str, default="CI/CD 测试报告",
              help="报告标题")
def run(
    requirement_path: Optional[str],
    requirement_text: Optional[str],
    swagger_path: str,
    environment: str,
    base_url: str,
    execute: bool,
    output: str,
    title: str,
) -> None:
    """端到端一站式编排：需求 + Swagger → 用例 → 脚本 → 执行 → 分析 → 报告。

    适用于 CI/CD 流水线，执行完毕后输出 JUnit XML 和 HTML 报告。
    退出码：0=全部通过，1=有失败用例，2=执行异常
    """
    # 读取需求文本
    if requirement_path:
        req_text = Path(requirement_path).read_text(encoding="utf-8")
    elif requirement_text:
        req_text = requirement_text
    else:
        click.echo("[错误] 必须指定 --requirement 或 --requirement-text", err=True)
        sys.exit(2)

    # 读取 Swagger
    swagger = json.loads(Path(swagger_path).read_text(encoding="utf-8"))

    # 环境隔离：指定 environment 时覆盖 base_url
    effective_base_url = base_url
    if environment:
        from app.core.enterprise_config import enterprise_config
        enterprise_config.ensure_loaded()
        env_cfg = enterprise_config.environments.get(environment)
        effective_base_url = env_cfg.base_url
        # 生产环境强制只读
        if env_cfg.read_only and execute:
            execute = False
            click.echo(f"[警告] 环境 {environment} 为只读模式，跳过执行", err=True)

    # 创建输出目录
    output_dir = Path(output)
    output_dir.mkdir(parents=True, exist_ok=True)

    click.echo(f"[1/5] 需求文本: {len(req_text)} 字符")
    click.echo(f"[2/5] Swagger 接口数: {len(swagger.get('paths', {}))}")
    click.echo(f"[3/5] 环境: {environment or 'default'}, BASE_URL: {effective_base_url}")
    click.echo(f"[4/5] 是否执行: {execute}")

    # 调用编排服务
    from app.services import orchestration_service
    from app.models.schemas import OrchestrationRequest

    try:
        resp = orchestration_service.run_end_to_end(OrchestrationRequest(
            requirement_text=req_text,
            swagger=swagger,
            base_url=effective_base_url,
            execute=execute,
            title=title,
        ))
    except Exception as e:
        click.echo(f"[错误] 编排失败: {e}", err=True)
        sys.exit(2)

    click.echo(f"[5/5] 编排完成，任务ID: {resp.task_id}, 状态: {resp.status}")

    # 输出结果
    if resp.status.value == "completed":
        click.echo(f"  用例数: {resp.case_count}")
        click.echo(f"  脚本数: {resp.script_count}")
        if execute:
            click.echo(f"  执行统计: total={resp.total}, passed={resp.passed}, "
                       f"failed={resp.failed}, errors={resp.errors}")
            if resp.failed > 0 or resp.errors > 0:
                click.echo(f"  分析任务: {resp.analysis_task_id}")
            click.echo(f"  HTML报告: {resp.report_html_url}")

            # 复制 JUnit XML 到输出目录（如果有）
            if resp.execution_task_id:
                _copy_junit_xml(resp.execution_task_id, output_dir)
        else:
            click.echo(f"  HTML报告: {resp.report_html_url}")

        # 退出码：有失败用例则返回 1
        if execute and (resp.failed > 0 or resp.errors > 0):
            sys.exit(1)
    else:
        click.echo(f"[错误] 编排失败: {resp.error_message}", err=True)
        sys.exit(2)


# ---------- generate-script 命令：仅生成脚本 ----------

@cli.command("generate-script")
@click.option("--swagger", "swagger_path", type=click.Path(exists=True),
              required=True, help="Swagger/OpenAPI JSON 文件路径")
@click.option("--environment", "-e", type=str, default="",
              help="企业环境名")
@click.option("--base-url", type=str, default="http://localhost:8000",
              help="被测服务 BASE_URL")
@click.option("--output", "-o", type=click.Path(), default="test_api.py",
              help="输出脚本文件路径")
def generate_script(
    swagger_path: str,
    environment: str,
    base_url: str,
    output: str,
) -> None:
    """仅生成 pytest 脚本，不执行。"""
    swagger = json.loads(Path(swagger_path).read_text(encoding="utf-8"))

    from app.services import script_service
    resp = script_service.generate_and_save(
        swagger=swagger,
        base_url=base_url,
        source_file=Path(swagger_path).name,
        environment=environment or None,
    )

    if resp.status.value != "completed":
        click.echo(f"[错误] 脚本生成失败: {resp.error_message}", err=True)
        sys.exit(2)

    # 复制生成的脚本到指定输出位置
    if resp.script_files:
        from config import settings
        src = settings.project_root / resp.script_files[0]
        dst = Path(output)
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_text(src.read_text(encoding="utf-8"), encoding="utf-8")
        click.echo(f"[完成] 脚本已生成: {dst}")
        click.echo(f"  接口数: {resp.total_endpoints}")
        click.echo(f"  下载包: {resp.download_url}")
    else:
        click.echo("[错误] 未生成任何脚本文件", err=True)
        sys.exit(2)


# ---------- execute 命令：执行已有脚本 ----------

@cli.command("execute")
@click.option("--script", "script_path", type=click.Path(exists=True),
              required=True, help="pytest 脚本文件路径")
@click.option("--base-url", type=str, default="http://localhost:8000",
              help="被测服务 BASE_URL")
@click.option("--environment", "-e", type=str, default="",
              help="企业环境名（指定后覆盖 --base-url）")
@click.option("--junit-xml", "junit_xml", type=click.Path(), default="",
              help="JUnit XML 输出路径（供 CI 解析）")
@click.option("--timeout", type=int, default=300, help="执行超时秒数")
@click.option("--extra-args", type=str, default="", help="额外 pytest 参数，如 -k login")
def execute(
    script_path: str,
    base_url: str,
    environment: str,
    junit_xml: str,
    timeout: int,
    extra_args: str,
) -> None:
    """执行已有 pytest 脚本，输出 JUnit XML。

    退出码：0=全部通过，1=有失败，2=执行异常
    """
    # 环境隔离
    effective_base_url = base_url
    if environment:
        from app.core.enterprise_config import enterprise_config
        enterprise_config.ensure_loaded()
        env_cfg = enterprise_config.environments.get(environment)
        effective_base_url = env_cfg.base_url

    click.echo(f"[执行] 脚本: {script_path}")
    click.echo(f"       BASE_URL: {effective_base_url}")
    click.echo(f"       超时: {timeout}s")

    extra_args_list = extra_args.split() if extra_args else None

    from app.executors.pytest_runner import pytest_runner
    result = pytest_runner.run(
        script_path=script_path,
        base_url=effective_base_url,
        timeout=timeout,
        extra_args=extra_args_list,
    )

    click.echo(f"\n[结果] total={result.total}, passed={result.passed}, "
               f"failed={result.failed}, errors={result.errors}, "
               f"skipped={result.skipped}, duration={result.duration:.2f}s")

    # 输出 JUnit XML
    if junit_xml and result.report_path:
        from config import settings
        src = settings.project_root / result.report_path
        if src.exists():
            dst = Path(junit_xml)
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.write_text(src.read_text(encoding="utf-8"), encoding="utf-8")
            click.echo(f"[JUnit XML] {dst}")

    # 退出码
    if result.exit_code == 0:
        sys.exit(0)
    elif result.exit_code > 0:
        sys.exit(1)
    else:
        sys.exit(2)


# ---------- envs 命令：查看企业环境列表 ----------

@cli.command("envs")
def list_envs() -> None:
    """查看 config/environments.yaml 中配置的所有环境。"""
    from app.core.enterprise_config import enterprise_config
    enterprise_config.ensure_loaded()

    envs = enterprise_config.environments
    click.echo(f"默认环境: {envs.default_env}")
    click.echo(f"所有环境:")
    for name in envs.list_names():
        env = envs.get(name)
        ro_tag = " (只读)" if env.read_only else ""
        click.echo(f"  - {name}: {env.base_url}{ro_tag}  # {env.description}")


# ---------- 辅助函数 ----------

def _copy_junit_xml(execution_task_id: str, output_dir: Path) -> None:
    """把执行任务产生的 JUnit XML 复制到输出目录。"""
    from app.services import execute_service
    from config import settings

    task = execute_service.get_task(execution_task_id)
    if not task or not task.report_path:
        return

    src = settings.project_root / task.report_path
    if src.exists():
        dst = output_dir / f"junit_{execution_task_id}.xml"
        dst.write_text(src.read_text(encoding="utf-8"), encoding="utf-8")
        click.echo(f"[JUnit XML] {dst}")


if __name__ == "__main__":
    cli()
