"""企业适配配置加载器单元测试（v0.7.0）。

覆盖：
1. 鉴权配置（AuthConfig）：4 种类型 + 豁免路径
2. 环境隔离（EnvironmentsConfig）：多环境 + 只读模式
3. 断言规则（AssertionsConfig）：状态码映射 + 字段断言 + 路径匹配
4. 配置加载器（EnterpriseConfigLoader）：yaml 解析 + 默认值
"""

import os
import tempfile
from pathlib import Path

import pytest

from app.core.enterprise_config import (
    AssertionsConfig,
    AuthConfig,
    EnterpriseConfigLoader,
    EnvironmentConfig,
    EnvironmentsConfig,
    FieldAssertion,
    PathAssertionRule,
    enterprise_config,
)


# ---------- AuthConfig 测试 ----------

class TestAuthConfig:
    """鉴权配置测试。"""

    def test_disabled_returns_empty_headers(self):
        """未启用时返回空 headers。"""
        cfg = AuthConfig(enabled=False)
        assert cfg.build_headers() == {}

    def test_bearer_static(self):
        """Bearer static 模式。"""
        cfg = AuthConfig(
            enabled=True, auth_type="bearer",
            bearer_source="static", bearer_token="abc123",
        )
        headers = cfg.build_headers()
        assert headers == {"Authorization": "Bearer abc123"}

    def test_bearer_env(self, monkeypatch):
        """Bearer env 模式。"""
        monkeypatch.setenv("TEST_AUTH_TOKEN", "env-token-456")
        cfg = AuthConfig(
            enabled=True, auth_type="bearer",
            bearer_source="env", bearer_env_var="TEST_AUTH_TOKEN",
        )
        headers = cfg.build_headers()
        assert headers == {"Authorization": "Bearer env-token-456"}

    def test_bearer_env_missing(self, monkeypatch):
        """Bearer env 模式但环境变量不存在。"""
        monkeypatch.delenv("MISSING_TOKEN", raising=False)
        cfg = AuthConfig(
            enabled=True, auth_type="bearer",
            bearer_source="env", bearer_env_var="MISSING_TOKEN",
        )
        headers = cfg.build_headers()
        assert headers == {}

    def test_api_key(self):
        """API Key 模式。"""
        cfg = AuthConfig(
            enabled=True, auth_type="api_key",
            api_key_header="X-API-Key", api_key_value="key-789",
        )
        headers = cfg.build_headers()
        assert headers == {"X-API-Key": "key-789"}

    def test_cookie(self):
        """Cookie 模式。"""
        cfg = AuthConfig(
            enabled=True, auth_type="cookie",
            cookie_str="session_id=xyz",
        )
        headers = cfg.build_headers()
        assert headers == {"Cookie": "session_id=xyz"}

    def test_basic(self):
        """Basic 模式。"""
        import base64
        expected = base64.b64encode(b"admin:secret").decode("utf-8")
        cfg = AuthConfig(
            enabled=True, auth_type="basic",
            basic_username="admin", basic_password="secret",
        )
        headers = cfg.build_headers()
        assert headers == {"Authorization": f"Basic {expected}"}

    def test_exclude_paths(self):
        """豁免路径不注入鉴权。"""
        cfg = AuthConfig(
            enabled=True, auth_type="bearer",
            bearer_source="static", bearer_token="abc",
            exclude_paths=["/api/auth/login", "/health"],
        )
        # 豁免路径返回空
        assert cfg.get_headers_for_path("/api/auth/login") == {}
        assert cfg.get_headers_for_path("/health") == {}
        # 非豁免路径正常返回
        assert cfg.get_headers_for_path("/api/users") == {"Authorization": "Bearer abc"}

    def test_unknown_type_returns_empty(self):
        """未知鉴权类型返回空。"""
        cfg = AuthConfig(enabled=True, auth_type="unknown")
        assert cfg.build_headers() == {}


# ---------- EnvironmentsConfig 测试 ----------

class TestEnvironmentsConfig:
    """环境隔离配置测试。"""

    def test_get_default(self):
        """获取默认环境。"""
        cfg = EnvironmentsConfig(
            default_env="dev",
            environments={
                "dev": EnvironmentConfig(name="dev", base_url="http://localhost:8000"),
                "test": EnvironmentConfig(name="test", base_url="http://test.example.com"),
            },
        )
        env = cfg.get()
        assert env.name == "dev"
        assert env.base_url == "http://localhost:8000"

    def test_get_specific(self):
        """获取指定环境。"""
        cfg = EnvironmentsConfig(
            default_env="dev",
            environments={
                "dev": EnvironmentConfig(name="dev", base_url="http://localhost:8000"),
                "test": EnvironmentConfig(name="test", base_url="http://test.example.com"),
            },
        )
        env = cfg.get("test")
        assert env.name == "test"
        assert env.base_url == "http://test.example.com"

    def test_get_nonexistent_fallback_to_default(self):
        """获取不存在的环境时回退到默认。"""
        cfg = EnvironmentsConfig(
            default_env="dev",
            environments={
                "dev": EnvironmentConfig(name="dev", base_url="http://localhost:8000"),
            },
        )
        env = cfg.get("nonexistent")
        assert env.name == "dev"

    def test_list_names(self):
        """列出所有环境名。"""
        cfg = EnvironmentsConfig(
            environments={
                "dev": EnvironmentConfig(name="dev", base_url=""),
                "test": EnvironmentConfig(name="test", base_url=""),
                "prod": EnvironmentConfig(name="prod", base_url=""),
            },
        )
        names = cfg.list_names()
        assert set(names) == {"dev", "test", "prod"}

    def test_read_only_flag(self):
        """只读模式标记。"""
        cfg = EnvironmentsConfig(
            environments={
                "prod": EnvironmentConfig(
                    name="prod", base_url="https://api.example.com", read_only=True
                ),
            },
        )
        env = cfg.get("prod")
        assert env.read_only is True


# ---------- AssertionsConfig 测试 ----------

class TestAssertionsConfig:
    """断言规则配置测试。"""

    def test_get_success_codes_default(self):
        """默认成功状态码。"""
        cfg = AssertionsConfig(
            success_codes={"default": [200, 201, 204]},
        )
        assert cfg.get_success_codes("GET") == [200, 201, 204]

    def test_get_success_codes_by_method(self):
        """按方法获取成功状态码。"""
        cfg = AssertionsConfig(
            success_codes={
                "default": [200, 201, 204],
                "GET": [200],
                "POST": [200, 201],
            },
        )
        assert cfg.get_success_codes("GET") == [200]
        assert cfg.get_success_codes("POST") == [200, 201]
        # 未定义的方法用默认
        assert cfg.get_success_codes("DELETE") == [200, 201, 204]

    def test_get_path_assertions_match(self):
        """路径匹配的字段断言。"""
        rule = PathAssertionRule(
            path_pattern=r"/api/users$",
            method="GET",
            assertions=[
                FieldAssertion(path="data.list", type="list", description="列表"),
                FieldAssertion(path="data.total", type="int", min=0, description="总数"),
            ],
        )
        cfg = AssertionsConfig(path_rules=[rule])

        # 匹配 GET /api/users
        result = cfg.get_path_assertions("/api/users", "GET")
        assert len(result) == 2
        assert result[0].path == "data.list"

        # 不匹配 POST /api/users
        result = cfg.get_path_assertions("/api/users", "POST")
        assert len(result) == 0

        # 不匹配 GET /api/orders
        result = cfg.get_path_assertions("/api/orders", "GET")
        assert len(result) == 0

    def test_path_assertions_regex_match(self):
        """正则路径匹配。"""
        rule = PathAssertionRule(
            path_pattern=r"/api/orders/.*",
            method="",
            assertions=[FieldAssertion(path="status", type="str")],
        )
        cfg = AssertionsConfig(path_rules=[rule])

        # 匹配 /api/orders/123
        assert len(cfg.get_path_assertions("/api/orders/123", "GET")) == 1
        assert len(cfg.get_path_assertions("/api/orders/123", "POST")) == 1  # method 空表示所有

    def test_path_assertion_rule_method_filter(self):
        """method 过滤。"""
        rule = PathAssertionRule(
            path_pattern=r"/api/.*",
            method="GET",
            assertions=[FieldAssertion(path="x")],
        )
        assert rule.matches("/api/users", "GET") is True
        assert rule.matches("/api/users", "POST") is False


# ---------- EnterpriseConfigLoader 测试 ----------

class TestEnterpriseConfigLoader:
    """配置加载器测试。"""

    def test_load_default_configs(self):
        """加载项目默认配置文件。"""
        loader = EnterpriseConfigLoader()
        loader.load()

        # 默认 auth 未启用
        assert loader.auth.enabled is False
        # 默认环境包含 dev
        assert "dev" in loader.environments.list_names()
        # 默认断言未启用
        assert loader.assertions.enabled is False

    def test_ensure_loaded_idempotent(self):
        """ensure_loaded 多次调用幂等。"""
        enterprise_config.ensure_loaded()
        loaded1 = enterprise_config._loaded
        enterprise_config.ensure_loaded()
        loaded2 = enterprise_config._loaded
        assert loaded1 is True
        assert loaded2 is True

    def test_load_from_temp_yaml(self, tmp_path):
        """从临时 yaml 文件加载。"""
        # 创建临时 auth.yaml
        auth_yaml = """
enabled: true
type: bearer
bearer:
  source: static
  token: "test-token"
exclude_paths:
  - "/login"
"""
        (tmp_path / "auth.yaml").write_text(auth_yaml, encoding="utf-8")

        loader = EnterpriseConfigLoader()
        loader.auth = loader._load_auth(tmp_path / "auth.yaml")

        assert loader.auth.enabled is True
        assert loader.auth.auth_type == "bearer"
        assert loader.auth.bearer_token == "test-token"
        assert loader.auth.exclude_paths == ["/login"]
        assert loader.auth.build_headers() == {"Authorization": "Bearer test-token"}

    def test_load_environments_yaml(self, tmp_path):
        """加载环境配置 yaml。"""
        env_yaml = """
default: test
environments:
  dev:
    base_url: "http://dev.example.com"
    description: "开发"
  test:
    base_url: "http://test.example.com"
    description: "测试"
    read_only: false
  prod:
    base_url: "https://api.example.com"
    read_only: true
"""
        (tmp_path / "environments.yaml").write_text(env_yaml, encoding="utf-8")

        loader = EnterpriseConfigLoader()
        loader.environments = loader._load_environments(tmp_path / "environments.yaml")

        assert loader.environments.default_env == "test"
        assert set(loader.environments.list_names()) == {"dev", "test", "prod"}
        assert loader.environments.get("prod").read_only is True
        assert loader.environments.get("dev").base_url == "http://dev.example.com"

    def test_load_assertions_yaml(self, tmp_path):
        """加载断言规则 yaml。"""
        assertions_yaml = """
enabled: true
max_response_time: 5
status_codes:
  default:
    success: [200, 201]
  by_method:
    GET:
      success: [200]
field_assertions:
  - path_pattern: "/api/users$"
    method: "GET"
    assertions:
      - path: "data.total"
        type: "int"
        min: 0
        description: "总数 >= 0"
"""
        (tmp_path / "assertions.yaml").write_text(assertions_yaml, encoding="utf-8")

        loader = EnterpriseConfigLoader()
        loader.assertions = loader._load_assertions(tmp_path / "assertions.yaml")

        assert loader.assertions.enabled is True
        assert loader.assertions.max_response_time == 5
        assert loader.assertions.get_success_codes("GET") == [200]
        assert loader.assertions.get_success_codes("POST") == [200, 201]  # 回退到默认

        rules = loader.assertions.get_path_assertions("/api/users", "GET")
        assert len(rules) == 1
        assert rules[0].path == "data.total"
        assert rules[0].min == 0

    def test_load_missing_file_uses_defaults(self, tmp_path):
        """文件不存在时使用默认值。"""
        loader = EnterpriseConfigLoader()
        auth = loader._load_auth(tmp_path / "nonexistent.yaml")
        assert auth.enabled is False

        envs = loader._load_environments(tmp_path / "nonexistent.yaml")
        assert "dev" in envs.list_names()

        assertions = loader._load_assertions(tmp_path / "nonexistent.yaml")
        assert assertions.enabled is False
