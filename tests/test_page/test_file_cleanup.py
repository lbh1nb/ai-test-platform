"""file_cleanup 数据产物清理测试。"""

import os
import time

from app.services.file_cleanup import cleanup_dir_keep_latest


def _make_files(directory, count):
    """按时间顺序创建 count 个文件，f0 最旧，fN 最新。"""
    paths = []
    for i in range(count):
        f = directory / f"f{i}.txt"
        f.write_text(str(i), encoding="utf-8")
        old = time.time() - (count - i) * 100
        os.utime(f, (old, old))
        paths.append(f)
    return paths


class TestCleanupDirKeepLatest:
    def test_deletes_oldest_beyond_keep(self, tmp_path):
        _make_files(tmp_path, 10)
        removed = cleanup_dir_keep_latest(tmp_path, 3)
        left = sorted(p.name for p in tmp_path.iterdir())
        assert removed == 7
        assert left == ["f7.txt", "f8.txt", "f9.txt"]

    def test_no_delete_when_under_keep(self, tmp_path):
        _make_files(tmp_path, 3)
        assert cleanup_dir_keep_latest(tmp_path, 50) == 0
        assert len(list(tmp_path.iterdir())) == 3

    def test_no_delete_when_exactly_keep(self, tmp_path):
        _make_files(tmp_path, 5)
        assert cleanup_dir_keep_latest(tmp_path, 5) == 0

    def test_nonexistent_dir_returns_zero(self, tmp_path):
        assert cleanup_dir_keep_latest(tmp_path / "nope", 3) == 0

    def test_keep_zero_deletes_nothing(self, tmp_path):
        _make_files(tmp_path, 3)
        assert cleanup_dir_keep_latest(tmp_path, 0) == 0
        assert len(list(tmp_path.iterdir())) == 3

    def test_ignores_subdirectories(self, tmp_path):
        _make_files(tmp_path, 3)
        (tmp_path / "subdir").mkdir()
        removed = cleanup_dir_keep_latest(tmp_path, 2)
        assert removed == 1
        assert (tmp_path / "subdir").exists()
