"""数据产物清理：限制 data/ 下产物目录的文件数量，防止无限增长。

策略：保留目录内最新 N 个文件，超出删除最旧（按修改时间）。
调用时机：每次生成新产物后惰性清理，无需后台任务。
"""

import logging
from pathlib import Path

logger = logging.getLogger(__name__)


def cleanup_dir_keep_latest(directory: Path, keep: int) -> int:
    """保留目录内最新 keep 个文件，删除其余。返回删除数量。"""
    if keep < 1 or not directory.exists():
        return 0

    files = [f for f in directory.iterdir() if f.is_file()]
    if len(files) <= keep:
        return 0

    # 按修改时间升序，最旧的在前
    files.sort(key=lambda f: f.stat().st_mtime)
    to_delete = files[: len(files) - keep]

    removed = 0
    for f in to_delete:
        try:
            f.unlink()
            removed += 1
        except OSError as e:
            logger.warning("[file_cleanup] 删除失败 %s: %s", f, e)

    if removed:
        logger.info("[file_cleanup] %s 清理 %d 个旧文件（保留最新 %d 个）", directory, removed, keep)
    return removed
