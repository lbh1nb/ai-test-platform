"""页面会话管理：浏览器实例的登记、并发保护与过期清理。

解决问题：
- 裸全局字典无清理机制，浏览器进程永久驻留（内存泄漏）
- 同一会话并发请求操作同一个 page 对象会互相踩踏
- 服务关闭时孤儿浏览器进程残留

设计：
- 每个会话携带 asyncio.Lock，同一会话内的操作串行执行
- 记录最后活跃时间，超过 TTL（默认 30 分钟）无活动的会话被清理
- 由 main.py 的 lifespan 驱动定期清理和服务关闭时的全量清理
"""

import asyncio
import time
from dataclasses import dataclass, field
from typing import Dict, Optional

from app.services.page_analyzer import PageAnalyzer


@dataclass
class PageSession:
    """单个页面会话：分析器实例 + 操作锁 + 活跃时间。"""

    analyzer: PageAnalyzer
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    last_active: float = field(default_factory=time.time)


class PageSessionManager:
    """管理 PageAnalyzer 会话的生命周期与并发。"""

    def __init__(self, ttl_seconds: int = 1800):
        self._sessions: Dict[str, PageSession] = {}
        self._ttl = ttl_seconds

    def get(self, session_id: str) -> Optional[PageSession]:
        """获取会话并刷新活跃时间；不存在返回 None。"""
        session = self._sessions.get(session_id)
        if session:
            session.last_active = time.time()
        return session

    def register(self, session_id: str, analyzer: PageAnalyzer) -> PageSession:
        """登记新会话。同 id 旧会话应先 remove，由调用方保证。"""
        session = PageSession(analyzer=analyzer)
        self._sessions[session_id] = session
        return session

    async def remove(self, session_id: str) -> None:
        """移除会话并关闭其浏览器。"""
        session = self._sessions.pop(session_id, None)
        if session:
            await session.analyzer.close()

    async def cleanup_expired(self) -> int:
        """关闭并移除所有超时会话，返回清理数量。"""
        now = time.time()
        expired = [
            sid for sid, s in self._sessions.items()
            if now - s.last_active > self._ttl
        ]
        for sid in expired:
            await self.remove(sid)
        return len(expired)

    async def close_all(self) -> None:
        """关闭所有会话（服务关闭时调用）。"""
        for sid in list(self._sessions):
            await self.remove(sid)

    @property
    def count(self) -> int:
        return len(self._sessions)


# 全局单例：整个应用共享一个会话管理器
page_session_manager = PageSessionManager()
