"""统一日志配置。

控制台 + 文件双输出：
- 控制台：实时查看
- 文件：data/logs/platform.log，按天轮转，保留 7 天

使用方式（各模块）：
    import logging
    logger = logging.getLogger(__name__)

在应用启动时调用一次 setup_logging()（main.py lifespan 中已调用）。
"""

import logging
from logging.handlers import TimedRotatingFileHandler

from config import settings

_initialized = False


def setup_logging(level: int = logging.INFO) -> None:
    """初始化全局日志配置。幂等：重复调用不会重复添加 handler。"""
    global _initialized
    if _initialized:
        return

    log_dir = settings.project_root / settings.data_dir / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)

    formatter = logging.Formatter(
        "%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    # 控制台输出
    console = logging.StreamHandler()
    console.setFormatter(formatter)

    # 文件输出：每天午夜轮转，保留 7 份
    file_handler = TimedRotatingFileHandler(
        log_dir / "platform.log",
        when="midnight",
        backupCount=7,
        encoding="utf-8",
    )
    file_handler.setFormatter(formatter)

    root = logging.getLogger()
    root.setLevel(level)
    root.addHandler(console)
    root.addHandler(file_handler)

    _initialized = True
