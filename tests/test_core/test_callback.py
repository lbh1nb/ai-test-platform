"""可观测性 Callback 测试。"""

import pytest

from app.core.callback import (
    LLMObservabilityCallback,
    LLMCallRecord,
    estimate_cost,
    observability_callback,
)


class TestEstimateCost:
    """estimate_cost 测试。"""

    def test_deepseek_cost(self):
        """DeepSeek 成本估算。"""
        # deepseek-chat: input=0.001, output=0.002 (元/千token)
        cost = estimate_cost("deepseek-chat", 1000, 500)
        expected = 1000 / 1000 * 0.001 + 500 / 1000 * 0.002
        assert cost == round(expected, 6)

    def test_unknown_model_zero_cost(self):
        """未知模型成本为 0。"""
        assert estimate_cost("unknown-model", 1000, 1000) == 0.0

    def test_zero_tokens_zero_cost(self):
        """0 token 成本为 0。"""
        assert estimate_cost("deepseek-chat", 0, 0) == 0.0


class TestLLMCallRecord:
    """LLMCallRecord 测试。"""

    def test_elapsed_seconds(self):
        """耗时计算正确。"""
        record = LLMCallRecord()
        record.start_time = 100.0
        record.end_time = 100.5
        assert record.elapsed_seconds == 0.5

    def test_elapsed_seconds_no_times(self):
        """未设置时间时耗时为 0。"""
        record = LLMCallRecord()
        assert record.elapsed_seconds == 0.0

    def test_to_dict_has_required_fields(self):
        """to_dict 包含所有必要字段。"""
        record = LLMCallRecord(model="test", provider="test")
        d = record.to_dict()
        for key in ("timestamp", "provider", "model", "elapsed_seconds",
                     "prompt_tokens", "completion_tokens", "total_tokens",
                     "cost", "success", "error"):
            assert key in d


class TestLLMObservabilityCallback:
    """LLMObservabilityCallback 测试。"""

    def test_get_stats_empty(self):
        """空状态下统计应为 0。"""
        cb = LLMObservabilityCallback()
        stats = cb.get_stats()
        assert stats["total_calls"] == 0
        assert stats["success_rate"] == 0.0

    def test_is_alert_empty(self):
        """空状态下不触发告警。"""
        cb = LLMObservabilityCallback()
        assert cb.is_alert(threshold_percent=10) is False

    def test_clear(self):
        """clear 清空所有记录。"""
        cb = LLMObservabilityCallback()
        cb.records.append(LLMCallRecord())
        cb.clear()
        assert len(cb.records) == 0
        assert len(cb._current) == 0

    def test_get_records_limit(self):
        """get_records 支持 limit 参数。"""
        cb = LLMObservabilityCallback()
        for _ in range(10):
            cb.records.append(LLMCallRecord())
        records = cb.get_records(limit=3)
        assert len(records) == 3

    def test_get_stats_with_records(self):
        """有记录时统计正确。"""
        cb = LLMObservabilityCallback()
        r1 = LLMCallRecord()
        r1.success = True
        r1.total_tokens = 100
        r1.cost = 0.01
        r2 = LLMCallRecord()
        r2.success = False
        r2.total_tokens = 50
        cb.records = [r1, r2]

        stats = cb.get_stats()
        assert stats["total_calls"] == 2
        assert stats["success_calls"] == 1
        assert stats["failed_calls"] == 1
        assert stats["success_rate"] == 50.0
        assert stats["total_tokens"] == 150

    def test_is_alert_triggered(self):
        """失败率超过阈值时触发告警。"""
        cb = LLMObservabilityCallback()
        r1 = LLMCallRecord()
        r1.success = True
        r2 = LLMCallRecord()
        r2.success = False
        r3 = LLMCallRecord()
        r3.success = False
        cb.records = [r1, r2, r3]
        # 失败率 66.7%，阈值 10%
        assert cb.is_alert(threshold_percent=10) is True
        # 阈值 70% 时不触发
        assert cb.is_alert(threshold_percent=70) is False
