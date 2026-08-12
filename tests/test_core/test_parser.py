"""文档解析器测试。"""

import json
from pathlib import Path

import pytest

from app.core.parser import DocumentParser, doc_parser


SAMPLE_SWAGGER = {
    "openapi": "3.0.0",
    "paths": {
        "/api/users": {
            "get": {
                "summary": "获取用户列表",
                "tags": ["用户"],
                "parameters": [
                    {
                        "name": "page",
                        "in": "query",
                        "required": False,
                        "schema": {"type": "integer"},
                    }
                ],
            },
            "post": {
                "summary": "创建用户",
                "tags": ["用户"],
                "requestBody": {
                    "required": True,
                    "content": {
                        "application/json": {
                            "schema": {
                                "type": "object",
                                "properties": {"name": {"type": "string"}},
                            }
                        }
                    },
                },
            },
        },
        "/api/users/{id}": {
            "get": {"summary": "获取单个用户", "tags": ["用户"]},
            "delete": {"summary": "删除用户", "tags": ["用户"]},
        },
    },
}


class TestDocumentParser:
    """DocumentParser 测试。"""

    def test_parse_markdown(self, tmp_path):
        """解析 Markdown 文件。"""
        f = tmp_path / "req.md"
        f.write_text("# 需求\n用户登录功能", encoding="utf-8")
        text = doc_parser.parse_markdown(f)
        assert "需求" in text
        assert "登录" in text

    def test_parse_text(self, tmp_path):
        """解析纯文本文件。"""
        f = tmp_path / "req.txt"
        f.write_text("hello world", encoding="utf-8")
        assert doc_parser.parse_text(f) == "hello world"

    def test_parse_swagger(self, tmp_path):
        """解析 Swagger JSON 文件。"""
        f = tmp_path / "swagger.json"
        f.write_text(json.dumps(SAMPLE_SWAGGER), encoding="utf-8")
        result = doc_parser.parse_swagger(f)
        assert result["openapi"] == "3.0.0"
        assert "/api/users" in result["paths"]

    def test_parse_auto_dispatch_md(self, tmp_path):
        """parse() 自动识别 .md 后缀。"""
        f = tmp_path / "x.md"
        f.write_text("# Title", encoding="utf-8")
        assert doc_parser.parse(f) == "# Title"

    def test_parse_auto_dispatch_json(self, tmp_path):
        """parse() 自动识别 .json 后缀，返回字典。"""
        f = tmp_path / "x.json"
        f.write_text('{"a": 1}', encoding="utf-8")
        result = doc_parser.parse(f)
        assert isinstance(result, dict)
        assert result["a"] == 1

    def test_parse_unsupported_format(self, tmp_path):
        """不支持的格式应抛 ValueError。"""
        f = tmp_path / "x.pdf"
        f.write_text("xxx", encoding="utf-8")
        with pytest.raises(ValueError, match="不支持"):
            doc_parser.parse(f)

    def test_parse_file_not_found(self):
        """文件不存在应抛 FileNotFoundError。"""
        with pytest.raises(FileNotFoundError):
            doc_parser.parse("/nonexistent/file.docx")


class TestExtractSwaggerEndpoints:
    """extract_swagger_endpoints 测试。"""

    def test_extract_all_methods(self):
        """能提取所有 HTTP 方法。"""
        endpoints = doc_parser.extract_swagger_endpoints(SAMPLE_SWAGGER)
        methods = {(e["method"], e["path"]) for e in endpoints}
        assert ("GET", "/api/users") in methods
        assert ("POST", "/api/users") in methods
        assert ("GET", "/api/users/{id}") in methods
        assert ("DELETE", "/api/users/{id}") in methods

    def test_extract_summary(self):
        """提取 summary 字段。"""
        endpoints = doc_parser.extract_swagger_endpoints(SAMPLE_SWAGGER)
        get_users = next(
            e for e in endpoints if e["method"] == "GET" and e["path"] == "/api/users"
        )
        assert get_users["summary"] == "获取用户列表"

    def test_extract_tags(self):
        """提取 tags 字段。"""
        endpoints = doc_parser.extract_swagger_endpoints(SAMPLE_SWAGGER)
        assert all("用户" in e["tags"] for e in endpoints)

    def test_extract_query_parameters(self):
        """提取 query 参数。"""
        endpoints = doc_parser.extract_swagger_endpoints(SAMPLE_SWAGGER)
        get_users = next(
            e for e in endpoints if e["method"] == "GET" and e["path"] == "/api/users"
        )
        assert len(get_users["parameters"]) == 1
        assert get_users["parameters"][0]["name"] == "page"
        assert get_users["parameters"][0]["in"] == "query"

    def test_extract_request_body(self):
        """POST 接口的 requestBody 应被解析为 body 参数。"""
        endpoints = doc_parser.extract_swagger_endpoints(SAMPLE_SWAGGER)
        post_users = next(
            e for e in endpoints if e["method"] == "POST" and e["path"] == "/api/users"
        )
        body_params = [p for p in post_users["parameters"] if p["in"] == "body"]
        assert len(body_params) == 1
        assert body_params[0]["required"] is True

    def test_extract_empty_paths(self):
        """空 paths 应返回空列表。"""
        empty = {"openapi": "3.0.0", "paths": {}}
        assert doc_parser.extract_swagger_endpoints(empty) == []
