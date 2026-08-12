"""智能向导 API 集成测试。

覆盖端点：
- POST /api/guide/parse-curl          解析单个 cURL
- POST /api/guide/analyze-requirement 需求分析（Mock 降级）
- POST /api/guide/generate-data       测试数据生成（Mock 降级）
- POST /api/guide/extract-interfaces  批量接口提取

AI 相关测试统一 monkeypatch guide_service._call_llm 抛异常，
强制走 Mock 降级路径，不依赖真实 LLM API Key。
测试数据使用简单电商场景（订单、商品）。
"""

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.services import guide_service


@pytest.fixture(scope="module")
def client():
    """测试客户端，整个模块共享。"""
    with TestClient(app) as c:
        yield c


@pytest.fixture
def no_llm(monkeypatch):
    """屏蔽真实 LLM 调用：让 _call_llm 直接抛异常，触发 Mock 降级。"""

    def _raise(*args, **kwargs):
        raise RuntimeError("测试环境禁用真实 LLM 调用")

    monkeypatch.setattr(guide_service, "_call_llm", _raise)


def _unwrap(resp) -> dict:
    """校验统一返回格式并取出 data 字段。"""
    assert resp.status_code == 200
    payload = resp.json()
    assert payload["code"] == 0
    return payload["data"]


class TestParseCurl:
    """POST /api/guide/parse-curl 解析 cURL。"""

    def test_parse_curl_post(self, client):
        """Case 1: 标准 POST cURL（创建订单），method/url/headers/body 均正确。"""
        curl = (
            "curl -X POST https://api.shop.com/api/orders "
            "-H 'Content-Type: application/json' "
            "-d '{\"product_id\": \"P1001\", \"quantity\": 2}'"
        )
        data = _unwrap(client.post("/api/guide/parse-curl", json={"curl_command": curl}))
        assert data["method"] == "POST"
        assert data["url"] == "https://api.shop.com/api/orders"
        assert data["headers"] == {"Content-Type": "application/json"}
        assert data["body"] == '{"product_id": "P1001", "quantity": 2}'
        assert data["body_json"] == {"product_id": "P1001", "quantity": 2}

    def test_parse_curl_get(self, client):
        """Case 2: 纯 GET cURL（查询商品），未显式指定方法时默认为 GET。"""
        curl = "curl https://api.shop.com/api/products/P1001"
        data = _unwrap(client.post("/api/guide/parse-curl", json={"curl_command": curl}))
        assert data["method"] == "GET"
        assert data["url"] == "https://api.shop.com/api/products/P1001"
        assert data["headers"] == {}
        assert data["body"] == ""
        assert data["body_json"] == {}

    def test_parse_curl_with_headers(self, client):
        """Case 3: 带多个 header 的 cURL，headers 全部解析为 dict。"""
        curl = (
            "curl https://api.shop.com/api/orders "
            "-H 'Authorization: Bearer token123' "
            "-H \"Content-Type: application/json\" "
            "-H 'X-Request-Id: req-001'"
        )
        data = _unwrap(client.post("/api/guide/parse-curl", json={"curl_command": curl}))
        assert data["method"] == "GET"
        assert data["headers"] == {
            "Authorization": "Bearer token123",
            "Content-Type": "application/json",
            "X-Request-Id": "req-001",
        }

    def test_parse_curl_empty(self, client):
        """Case 4: 空字符串，解析不出 URL/body，方法回落为默认 GET。"""
        data = _unwrap(client.post("/api/guide/parse-curl", json={"curl_command": ""}))
        assert data["url"] == ""
        assert data["body"] == ""
        assert data["body_json"] == {}
        assert data["headers"] == {}
        assert data["method"] == "GET"


class TestAnalyzeRequirement:
    """POST /api/guide/analyze-requirement 需求分析。"""

    def test_analyze_requirement_mock(self, client, no_llm):
        """Case 5: 无可用 LLM 时降级 Mock，按行拆出功能点列表。"""
        requirement = "用户下单创建订单\n查询商品详情\n取消订单"
        data = _unwrap(client.post(
            "/api/guide/analyze-requirement",
            json={"requirement_text": requirement},
        ))
        features = data["features"]
        assert len(features) == 3
        for i, feature in enumerate(features, 1):
            assert feature["feature_id"] == f"F-{i:03d}"
            assert feature["name"]
            assert feature["description"]
            assert feature["priority"] == "P2"
        assert features[0]["description"] == "用户下单创建订单"

    def test_analyze_requirement_empty(self, client, no_llm):
        """Case 6: 空文本，返回空功能点列表。"""
        data = _unwrap(client.post(
            "/api/guide/analyze-requirement",
            json={"requirement_text": ""},
        ))
        assert data["features"] == []


class TestGenerateData:
    """POST /api/guide/generate-data 测试数据生成。"""

    def test_generate_data_basic(self, client, no_llm):
        """Case 7: 按订单接口定义生成 3 组数据（1 正常 + 2 字段置空）。"""
        interface_def = {
            "method": "POST",
            "url": "https://api.shop.com/api/orders",
            "headers": {"Content-Type": "application/json"},
            "body": '{"product_id": "P1001", "quantity": 2}',
            "body_json": {"product_id": "P1001", "quantity": 2},
        }
        data = _unwrap(client.post(
            "/api/guide/generate-data",
            json={"interface_def": interface_def, "count": 3},
        ))
        test_data = data["test_data"]
        assert len(test_data) == 3
        # 第 1 条为正常数据
        assert test_data[0]["type"] == "positive"
        assert test_data[0]["data"] == {"product_id": "P1001", "quantity": 2}
        # 后 2 条为每个字段置空的异常数据
        negative = test_data[1:]
        assert all(item["type"] == "negative" for item in negative)
        cleared = {item["data"]["product_id"] == "" for item in negative}
        assert cleared == {True, False}


class TestExtractInterfaces:
    """POST /api/guide/extract-interfaces 批量接口提取。"""

    def test_extract_interfaces_from_curl(self, client):
        """Case 8: 批量解析多个 cURL，无效项（无 URL、空串）被跳过。"""
        curl_list = [
            "curl -X POST https://api.shop.com/api/orders "
            "-H 'Content-Type: application/json' "
            "-d '{\"product_id\": \"P1001\", \"quantity\": 2}'",
            "curl https://api.shop.com/api/products/P1001",
            "这不是一个 cURL 命令",
            "",
        ]
        data = _unwrap(client.post(
            "/api/guide/extract-interfaces",
            json={"curl_list": curl_list},
        ))
        assert data["total"] == 4
        assert data["success_count"] == 2
        interfaces = data["interfaces"]
        assert len(interfaces) == 2
        assert interfaces[0]["interface_id"] == "IF-001"
        assert interfaces[0]["method"] == "POST"
        assert interfaces[0]["url"] == "https://api.shop.com/api/orders"
        assert interfaces[1]["interface_id"] == "IF-002"
        assert interfaces[1]["method"] == "GET"
        assert interfaces[1]["url"] == "https://api.shop.com/api/products/P1001"
