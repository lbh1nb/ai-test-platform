"""pytest 配置文件。

让测试能找到项目根目录的模块（config、app 等）。
确保数据库表在任何测试运行前被创建（不依赖 FastAPI lifespan）。
"""

import sys
from pathlib import Path

# 把项目根目录加入 sys.path
sys.path.insert(0, str(Path(__file__).parent))


def _ensure_db_initialized() -> None:
    """确保数据库表已创建。

    部分测试（如 test_graph.py）直接调用 service 函数，
    不经过 FastAPI lifespan 的 init_db()，需要这里兜底。
    """
    from app.db.database import init_db

    init_db()


_ensure_db_initialized()

