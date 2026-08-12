"""AI测试效能平台 - 启动入口。

运行方式：python run.py
开启热重载（开发调试用）：set RELOAD=true && python run.py
"""

import os

import uvicorn

from config import settings


def main() -> None:
    """启动 FastAPI 服务。"""
    # 确保数据目录存在
    (settings.project_root / settings.data_dir).mkdir(parents=True, exist_ok=True)
    (settings.project_root / settings.data_dir / "uploads").mkdir(exist_ok=True)
    (settings.project_root / settings.data_dir / "scripts").mkdir(exist_ok=True)
    (settings.project_root / settings.data_dir / "reports").mkdir(exist_ok=True)

    # 注意：Windows 下 uvicorn 的 reload/workers 模式会把事件循环策略强制改为
    # WindowsSelectorEventLoopPolicy，该循环不支持子进程，会导致 Playwright
    # 启动浏览器时报 NotImplementedError（页面分析接口 500）。
    # 因此热重载默认关闭，需要时通过环境变量 RELOAD=true 显式开启。
    reload = os.getenv("RELOAD", "false").lower() in ("1", "true", "yes")

    uvicorn.run(
        "app.main:app",
        host=settings.app_host,
        port=settings.app_port,
        reload=reload,
    )


if __name__ == "__main__":
    main()
