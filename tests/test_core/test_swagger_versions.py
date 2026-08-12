"""Swagger 多版本兼容测试（v0.7.0 企业适配）。

覆盖 Swagger 2.0 / OpenAPI 3.0 / OpenAPI 3.1 三种格式的解析。
"""

import pytest

from app.core.parser import DocumentParser


# ---------- 测试数据 ----------

SWAGGER_2_0 = {
    "swagger": "2.0",
    "paths": {
        "/api/users": {
            "get": {
                "summary": "获取用户列表",
                "parameters": [
                    {
                        "name": "page",
                        "in": "query",
                        "required": False,
                        "type": "integer",
                        "description": "页码",
                    },
                ],
            },
            "post": {
                "summary": "创建用户",
                "parameters": [
                    {
                        "name": "body",
                        "in": "body",
                        "required": True,
                        "description": "用户数据",
                        "schema": {
                            "type": "object",
                            "properties": {
                                "name": {"type": "string"},
                            },
                        },
                    },
                ],
            },
        },
        "/api/users/{id}": {
            "get": {
                "summary": "获取单个用户",
                "parameters": [
                    {
                        "name": "id",
                        "in": "path",
                        "required": True,
                        "type": "integer",
                        "description": "用户ID",
                    },
                ],
            },
        },
    },
}

OPENAPI_3_0 = {
    "openapi": "3.0.3",
    "paths": {
        "/api/users": {
            "get": {
                "summary": "获取用户列表",
                "parameters": [
                    {
                        "name": "page",
                        "in": "query",
                        "required": False,
                        "schema": {"type": "integer"},
                        "description": "页码",
                    },
                ],
            },
            "post": {
                "summary": "创建用户",
                "requestBody": {
                    "required": True,
                    "content": {
                        "application/json": {
                            "schema": {
                                "type": "object",
                                "properties": {
                                    "name": {"type": "string"},
                                },
                            },
                        },
                    },
                },
            },
        },
        "/api/users/{id}": {
            "get": {
                "summary": "获取单个用户",
                "parameters": [
                    {
                        "name": "id",
                        "in": "path",
                        "required": True,
                        "schema": {"type": "integer"},
                        "description": "用户ID",
                    },
                ],
            },
        },
    },
}

OPENAPI_3_1 = {
    "openapi": "3.1.0",
    "paths": {
        "/api/orders": {
            "get": {
                "summary": "获取订单列表",
                "parameters": [
                    {
                        "name": "status",
                        "in": "query",
                        "schema": {"type": "string"},
                    },
                ],
            },
        },
    },
}


# ---------- 版本识别测试 ----------

class TestVersionDetection:
    """版本识别测试。"""

    def test_detect_swagger_2_0(self):
        assert DocumentParser._detect_openapi_version(SWAGGER_2_0) == "2.0"

    def test_detect_openapi_3_0(self):
        assert DocumentParser._detect_openapi_version(OPENAPI_3_0) == "3.0"

    def test_detect_openapi_3_1(self):
        assert DocumentParser._detect_openapi_version(OPENAPI_3_1) == "3.1"

    def test_detect_no_version_field(self):
        assert DocumentParser._detect_openapi_version({"paths": {}}) == "2.0"


# ---------- Swagger 2.0 解析测试 ----------

class TestSwagger2Parsing:
    """Swagger 2.0 解析测试。"""

    def test_extract_endpoints_count(self):
        endpoints = DocumentParser.extract_swagger_endpoints(SWAGGER_2_0)
        assert len(endpoints) == 3  # GET /api/users, POST /api/users, GET /api/users/{id}

    def test_query_param_type(self):
        """Swagger 2.0 参数直接含 type。"""
        endpoints = DocumentParser.extract_swagger_endpoints(SWAGGER_2_0)
        get_users = next(e for e in endpoints if e["method"] == "GET" and e["path"] == "/api/users")
        param = get_users["parameters"][0]
        assert param["name"] == "page"
        assert param["in"] == "query"
        assert param["type"] == "integer"

    def test_body_param_swagger2(self):
        """Swagger 2.0 body 参数。"""
        endpoints = DocumentParser.extract_swagger_endpoints(SWAGGER_2_0)
        post_users = next(e for e in endpoints if e["method"] == "POST" and e["path"] == "/api/users")
        body_params = [p for p in post_users["parameters"] if p["in"] == "body"]
        assert len(body_params) == 1
        assert body_params[0]["type"] == "json"
        assert "schema" in body_params[0]

    def test_path_param(self):
        """path 参数。"""
        endpoints = DocumentParser.extract_swagger_endpoints(SWAGGER_2_0)
        get_user = next(e for e in endpoints if e["path"] == "/api/users/{id}")
        param = get_user["parameters"][0]
        assert param["in"] == "path"
        assert param["required"] is True


# ---------- OpenAPI 3.0 解析测试 ----------

class TestOpenAPI3Parsing:
    """OpenAPI 3.0 解析测试。"""

    def test_extract_endpoints_count(self):
        endpoints = DocumentParser.extract_swagger_endpoints(OPENAPI_3_0)
        assert len(endpoints) == 3

    def test_query_param_type_in_schema(self):
        """OpenAPI 3.0 type 在 schema 里。"""
        endpoints = DocumentParser.extract_swagger_endpoints(OPENAPI_3_0)
        get_users = next(e for e in endpoints if e["method"] == "GET" and e["path"] == "/api/users")
        param = get_users["parameters"][0]
        assert param["name"] == "page"
        assert param["type"] == "integer"

    def test_request_body_openapi3(self):
        """OpenAPI 3.0 requestBody。"""
        endpoints = DocumentParser.extract_swagger_endpoints(OPENAPI_3_0)
        post_users = next(e for e in endpoints if e["method"] == "POST" and e["path"] == "/api/users")
        body_params = [p for p in post_users["parameters"] if p["in"] == "body"]
        assert len(body_params) == 1
        assert body_params[0]["type"] == "json"
        assert "schema" in body_params[0]


# ---------- OpenAPI 3.1 解析测试 ----------

class TestOpenAPI31Parsing:
    """OpenAPI 3.1 解析测试。"""

    def test_extract_endpoints(self):
        endpoints = DocumentParser.extract_swagger_endpoints(OPENAPI_3_1)
        assert len(endpoints) == 1
        assert endpoints[0]["method"] == "GET"
        assert endpoints[0]["path"] == "/api/orders"


# ---------- 跨版本一致性测试 ----------

class TestCrossVersionConsistency:
    """跨版本输出一致性测试。"""

    def test_same_structure(self):
        """Swagger 2.0 和 OpenAPI 3.0 解析结果结构一致。"""
        ep_2 = DocumentParser.extract_swagger_endpoints(SWAGGER_2_0)
        ep_3 = DocumentParser.extract_swagger_endpoints(OPENAPI_3_0)

        # 接口数一致
        assert len(ep_2) == len(ep_3)

        # 每个接口的字段一致
        for e in ep_2:
            assert "method" in e
            assert "path" in e
            assert "summary" in e
            assert "parameters" in e
            assert "tags" in e

        for e in ep_3:
            assert "method" in e
            assert "path" in e
            assert "summary" in e
            assert "parameters" in e
            assert "tags" in e

    def test_body_param_unified_format(self):
        """两种版本的 body 参数都统一成 {in: body, type: json}。"""
        for swagger in [SWAGGER_2_0, OPENAPI_3_0]:
            endpoints = DocumentParser.extract_swagger_endpoints(swagger)
            post_ep = next(e for e in endpoints if e["method"] == "POST")
            body = [p for p in post_ep["parameters"] if p["in"] == "body"][0]
            assert body["name"] == "request_body"
            assert body["type"] == "json"
