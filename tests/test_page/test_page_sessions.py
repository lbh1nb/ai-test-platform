"""PageSessionManager 会话管理测试（用假 analyzer，不启动浏览器）。"""

import asyncio
import time

from app.services.page_sessions import PageSessionManager


class _FakeAnalyzer:
    """模拟 PageAnalyzer 的最小实现。"""

    def __init__(self):
        self.closed = False

    async def close(self):
        self.closed = True


class TestSessionLifecycle:
    def test_register_and_get(self):
        m = PageSessionManager()
        a = _FakeAnalyzer()
        m.register("s1", a)
        session = m.get("s1")
        assert session is not None
        assert session.analyzer is a
        assert m.count == 1

    def test_get_nonexistent_returns_none(self):
        m = PageSessionManager()
        assert m.get("nope") is None

    def test_remove_closes_browser(self):
        m = PageSessionManager()
        a = _FakeAnalyzer()
        m.register("s1", a)
        asyncio.run(m.remove("s1"))
        assert a.closed is True
        assert m.count == 0

    def test_remove_nonexistent_no_error(self):
        m = PageSessionManager()
        asyncio.run(m.remove("nope"))  # 不抛异常即通过


class TestSessionTTL:
    def test_expired_session_cleaned(self):
        m = PageSessionManager(ttl_seconds=1)
        a = _FakeAnalyzer()
        m.register("s1", a)
        time.sleep(1.1)
        removed = asyncio.run(m.cleanup_expired())
        assert removed == 1
        assert m.count == 0
        assert a.closed is True

    def test_active_session_kept(self):
        m = PageSessionManager(ttl_seconds=60)
        m.register("s1", _FakeAnalyzer())
        assert m.get("s1") is not None  # 刷新活跃时间
        removed = asyncio.run(m.cleanup_expired())
        assert removed == 0
        assert m.count == 1

    def test_get_refreshes_last_active(self):
        m = PageSessionManager(ttl_seconds=60)
        m.register("s1", _FakeAnalyzer())
        s1 = m.get("s1")
        first = s1.last_active
        time.sleep(0.05)
        s2 = m.get("s1")
        assert s2.last_active > first


class TestCloseAll:
    def test_close_all_closes_everything(self):
        m = PageSessionManager()
        analyzers = [_FakeAnalyzer() for _ in range(3)]
        for i, a in enumerate(analyzers):
            m.register(f"s{i}", a)
        asyncio.run(m.close_all())
        assert m.count == 0
        assert all(a.closed for a in analyzers)


class TestSessionLock:
    def test_each_session_has_own_lock(self):
        m = PageSessionManager()
        m.register("s1", _FakeAnalyzer())
        m.register("s2", _FakeAnalyzer())
        assert m.get("s1").lock is not m.get("s2").lock
