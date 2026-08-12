"""LLM 可观测性 API 集成测试（v0.7.0）。

使用 FastAPI TestClient，不启动真实服务。
覆盖 4 个接口：stats / records / memory / clear。
测试隔离：每个测试前后清空内存和 DB 中的 LLM 调用记录。
"""

import pytest
from fastapi.testclient import TestClient
from sqlmodel import delete

from app.core.callback import LLMCallRecord, observability_callback
from app.db.database import SessionLocal
from app.main import app
from app.models.schemas import LLMCallDB


@pytest.fixture(scope="module")
def client():
    """测试客户端，整个模块共享。"""
    with TestClient(app) as c:
        yield c


@pytest.fixture
def clean_records():
    """每个测试前后清空内存记录和 DB 表，保证用例隔离。"""
    observability_callback.clear()
    with SessionLocal() as session:
        session.exec(delete(LLMCallDB))
        session.commit()
    yield
    observability_callback.clear()
    with SessionLocal() as session:
        session.exec(delete(LLMCallDB))
        session.commit()


def _insert_db_records(
    count: int,
    agent: str = "case_agent",
    success: bool = True,
    model: str = "deepseek-chat",
    provider: str = "deepseek",
) -> None:
    """向 DB 插入 count 条 LLM 调用记录。"""
    with SessionLocal() as session:
        for i in range(count):
            session.add(
                LLMCallDB(
                    timestamp=f"2026-08-10 10:00:{i:02d}",
                    provider=provider,
                    model=model,
                    agent=agent,
                    elapsed_seconds=round(0.5 + i * 0.01, 3),
                    prompt_tokens=100 + i,
                    completion_tokens=50 + i,
                    total_tokens=150 + i * 2,
                    cost=round(0.001 * (i + 1), 6),
                    success=success,
                    error="" if success else "timeout",
                )
            )
        session.commit()


# ---------- /stats 接口测试 ----------

class TestStatsAPI:
    """stats 接口测试：总览统计 + 多维统计 + 告警判定。"""

    def test_stats_empty_db(self, client, clean_records):
        """空 DB 返回零值默认响应，不告警。"""
        r = client.get("/api/observability/stats")
        assert r.status_code == 200
        d = r.json()
        assert d["total_calls"] == 0
        assert d["success_calls"] == 0
        assert d["failed_calls"] == 0
        assert d["success_rate"] == 0.0
        assert d["total_tokens"] == 0
        assert d["total_cost"] == 0.0
        assert d["alert"] is False
        assert d["alert_message"] == ""
        assert d["alert_threshold_percent"] == 10
        # 测试环境未配置 API Key，mock_mode 应为 True
        assert d["mock_mode"] is True

    def test_stats_with_records(self, client, clean_records):
        """有记录时返回正确总览统计。"""
        _insert_db_records(3, agent="case_agent", success=True)
        _insert_db_records(1, agent="script_agent", success=False)

        r = client.get("/api/observability/stats")
        assert r.status_code == 200
        d = r.json()
        assert d["total_calls"] == 4
        assert d["success_calls"] == 3
        assert d["failed_calls"] == 1
        assert d["success_rate"] == 75.0
        # token 累加：3*(150+0*2, 150+1*2, 150+2*2) + 1*(150+0*2) = 456+150=606
        # 实际：i=0,1,2 → total_tokens=150,152,154；script i=0 → 150 → 总 606
        assert d["total_tokens"] == 606
        assert d["prompt_tokens"] > 0
        assert d["completion_tokens"] > 0
        assert d["total_cost"] > 0
        assert d["avg_elapsed_seconds"] > 0

    def test_stats_multi_dimension(self, client, clean_records):
        """多维统计 by_agent/by_provider/by_model 字段齐全。"""
        _insert_db_records(2, agent="case_agent", model="deepseek-chat", provider="deepseek")
        _insert_db_records(2, agent="script_agent", model="qwen-plus", provider="qwen")

        r = client.get("/api/observability/stats")
        d = r.json()
        assert "case_agent" in d["by_agent"]
        assert "script_agent" in d["by_agent"]
        assert d["by_agent"]["case_agent"]["calls"] == 2
        assert d["by_agent"]["script_agent"]["calls"] == 2
        assert "deepseek" in d["by_provider"]
        assert "qwen" in d["by_provider"]
        assert "deepseek-chat" in d["by_model"]
        assert "qwen-plus" in d["by_model"]

    def test_stats_alert_triggered(self, client, clean_records):
        """失败率超过默认阈值 10% 时触发告警。"""
        _insert_db_records(2, success=False)  # 失败 2
        _insert_db_records(8, success=True)   # 成功 8 → 失败率 20%

        r = client.get("/api/observability/stats")
        d = r.json()
        assert d["alert"] is True
        assert "失败率" in d["alert_message"]
        assert "20.0%" in d["alert_message"]
        assert d["alert_threshold_percent"] == 10

    def test_stats_custom_threshold_no_alert(self, client, clean_records):
        """自定义阈值 30%，失败率 20% 不告警。"""
        _insert_db_records(2, success=False)
        _insert_db_records(8, success=True)

        r = client.get("/api/observability/stats", params={"threshold": 30})
        d = r.json()
        assert d["alert"] is False
        assert d["alert_message"] == ""
        assert d["alert_threshold_percent"] == 30

    def test_stats_threshold_zero_alerts_on_any_failure(self, client, clean_records):
        """阈值 0：只要有失败就告警。"""
        _insert_db_records(1, success=False)
        _insert_db_records(9, success=True)  # 失败率 10%

        r = client.get("/api/observability/stats", params={"threshold": 0})
        d = r.json()
        assert d["alert"] is True

    def test_stats_threshold_boundary_100(self, client, clean_records):
        """阈值 100：即使全失败也不告警（边界值）。"""
        _insert_db_records(5, success=False)

        r = client.get("/api/observability/stats", params={"threshold": 100})
        d = r.json()
        assert d["alert"] is False

    def test_stats_invalid_threshold_too_high(self, client, clean_records):
        """阈值 101 返回 422。"""
        r = client.get("/api/observability/stats", params={"threshold": 101})
        assert r.status_code == 422

    def test_stats_invalid_threshold_negative(self, client, clean_records):
        """阈值 -1 返回 422。"""
        r = client.get("/api/observability/stats", params={"threshold": -1})
        assert r.status_code == 422


# ---------- /records 接口测试 ----------

class TestRecordsAPI:
    """records 接口测试：调用记录查询 + 过滤。"""

    def test_records_empty(self, client, clean_records):
        """空 DB 返回空列表。"""
        r = client.get("/api/observability/records")
        assert r.status_code == 200
        d = r.json()
        assert d["total"] == 0
        assert d["limit"] == 50
        assert d["items"] == []

    def test_records_default_limit(self, client, clean_records):
        """默认 limit=50，返回全部字段。"""
        _insert_db_records(3)
        r = client.get("/api/observability/records")
        d = r.json()
        assert d["total"] == 3
        assert d["limit"] == 50
        assert len(d["items"]) == 3
        item = d["items"][0]
        # 校验所有字段存在
        for field in (
            "timestamp", "provider", "model", "agent", "elapsed_seconds",
            "prompt_tokens", "completion_tokens", "total_tokens",
            "cost", "success", "error",
        ):
            assert field in item

    def test_records_custom_limit(self, client, clean_records):
        """自定义 limit 截断。"""
        _insert_db_records(10)
        r = client.get("/api/observability/records", params={"limit": 3})
        d = r.json()
        assert d["limit"] == 3
        assert len(d["items"]) == 3

    def test_records_filter_by_agent(self, client, clean_records):
        """按 agent 过滤。"""
        _insert_db_records(2, agent="case_agent")
        _insert_db_records(3, agent="script_agent")
        r = client.get("/api/observability/records", params={"agent": "script_agent"})
        d = r.json()
        assert len(d["items"]) == 3
        assert all(item["agent"] == "script_agent" for item in d["items"])

    def test_records_filter_by_success_true(self, client, clean_records):
        """success=true 仅返回成功记录。"""
        _insert_db_records(2, success=True)
        _insert_db_records(3, success=False)
        r = client.get("/api/observability/records", params={"success": True})
        d = r.json()
        assert len(d["items"]) == 2
        assert all(item["success"] is True for item in d["items"])

    def test_records_filter_by_success_false(self, client, clean_records):
        """success=false 仅返回失败记录。"""
        _insert_db_records(2, success=True)
        _insert_db_records(3, success=False)
        r = client.get("/api/observability/records", params={"success": False})
        d = r.json()
        assert len(d["items"]) == 3
        assert all(item["success"] is False for item in d["items"])

    def test_records_invalid_limit_zero(self, client, clean_records):
        """limit=0 返回 422。"""
        r = client.get("/api/observability/records", params={"limit": 0})
        assert r.status_code == 422

    def test_records_invalid_limit_too_large(self, client, clean_records):
        """limit=501 返回 422。"""
        r = client.get("/api/observability/records", params={"limit": 501})
        assert r.status_code == 422


# ---------- /memory 接口测试 ----------

class TestMemoryAPI:
    """memory 接口测试：内存版快速统计。"""

    def test_memory_empty(self, client, clean_records):
        r = client.get("/api/observability/memory")
        assert r.status_code == 200
        d = r.json()
        assert d["total_calls"] == 0
        assert d["success_calls"] == 0
        assert d["failed_calls"] == 0
        assert d["success_rate"] == 0.0

    def test_memory_with_records(self, client, clean_records):
        """内存中存在记录时返回正确统计。"""
        r1 = LMRecord_success()
        r2 = LLMCallRecord()
        r2.success = False
        r2.total_tokens = 50
        observability_callback.records = [r1, r2]

        r = client.get("/api/observability/memory")
        d = r.json()
        assert d["total_calls"] == 2
        assert d["success_calls"] == 1
        assert d["failed_calls"] == 1
        assert d["success_rate"] == 50.0


def LMRecord_success() -> LLMCallRecord:
    """构造一条成功的内存记录。"""
    rec = LLMCallRecord(model="deepseek-chat", provider="deepseek", agent="case_agent")
    rec.success = True
    rec.total_tokens = 100
    rec.prompt_tokens = 80
    rec.completion_tokens = 20
    rec.cost = 0.001
    rec.start_time = 100.0
    rec.end_time = 100.5
    return rec


# ---------- /clear 接口测试 ----------

class TestClearAPI:
    """clear 接口测试：清空内存记录。"""

    def test_clear_empty(self, client, clean_records):
        r = client.post("/api/observability/clear")
        assert r.status_code == 200
        d = r.json()
        assert d["cleared_memory_records"] == 0
        assert d["db_records_preserved"] is True

    def test_clear_with_records(self, client, clean_records):
        """清空内存记录后内存为空，DB 保留。"""
        # 同时写内存和 DB
        observability_callback.records.append(LLMCallRecord())
        observability_callback.records.append(LLMCallRecord())
        _insert_db_records(2)

        r = client.post("/api/observability/clear")
        d = r.json()
        assert d["cleared_memory_records"] == 2
        assert d["db_records_preserved"] is True
        # 内存已清空
        assert len(observability_callback.records) == 0
        # DB 仍然可查
        r2 = client.get("/api/observability/records")
        assert r2.json()["total"] == 2


# ---------- 端到端：Agent 调用产生记录 ----------

class TestAgentCallIntegration:
    """端到端：通过真实 Agent 调用（Mock 模式）验证可观测性记录链路。

    Mock 模式下 LLM 不真实调用，Agent 不会触发 callback。
    此测试仅验证：Mock 模式下 stats 接口 mock_mode 标记正确，
    以及 DB 写入后 stats/records 能正确读取。
    """

    def test_mock_mode_flag(self, client, clean_records):
        """Mock 模式下 stats.mock_mode 应为 True。"""
        r = client.get("/api/observability/stats")
        d = r.json()
        assert d["mock_mode"] is True

    def test_db_persistence_roundtrip(self, client, clean_records):
        """写入 DB 的记录能被 stats 和 records 读取。"""
        _insert_db_records(5, agent="analysis_agent", success=True)
        _insert_db_records(1, agent="report_agent", success=False)

        # stats 能读到
        r1 = client.get("/api/observability/stats")
        d1 = r1.json()
        assert d1["total_calls"] == 6
        assert "analysis_agent" in d1["by_agent"]
        assert "report_agent" in d1["by_agent"]

        # records 能读到
        r2 = client.get("/api/observability/records", params={"limit": 10})
        d2 = r2.json()
        assert d2["total"] == 6
