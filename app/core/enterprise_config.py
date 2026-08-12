"""企业适配配置加载器。

统一管理三套企业适配配置：
1. auth.yaml - 鉴权配置（Bearer/APIKey/Cookie/Basic）
2. environments.yaml - 环境隔离（dev/test/staging/prod）
3. assertions.yaml - 自定义断言规则（字段映射/状态码映射）

配置文件位于项目根目录的 config/ 文件夹下。
所有配置都采用「默认关闭」策略，未配置或文件不存在时使用平台默认行为。
"""

import logging
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

import yaml

logger = logging.getLogger(__name__)


# ---------- 鉴权配置 ----------

@dataclass
class AuthConfig:
    """鉴权配置。"""

    enabled: bool = False
    auth_type: str = "bearer"  # bearer / api_key / cookie / basic
    # bearer
    bearer_source: str = "static"  # static / env / login
    bearer_token: str = ""
    bearer_env_var: str = "TEST_AUTH_TOKEN"
    login_url: str = ""
    login_method: str = "POST"
    login_body: dict = field(default_factory=dict)
    login_token_path: str = "data.token"
    # api_key
    api_key_header: str = "X-API-Key"
    api_key_value: str = ""
    # cookie
    cookie_str: str = ""
    # basic
    basic_username: str = ""
    basic_password: str = ""
    # 豁免路径
    exclude_paths: list[str] = field(default_factory=list)

    def build_headers(self) -> dict[str, str]:
        """根据配置构建鉴权 headers。

        Returns:
            鉴权 headers 字典；未启用时返回空字典。
        """
        if not self.enabled:
            return {}

        if self.auth_type == "bearer":
            token = self._resolve_bearer_token()
            return {"Authorization": f"Bearer {token}"} if token else {}

        if self.auth_type == "api_key":
            if not self.api_key_value:
                return {}
            return {self.api_key_header: self.api_key_value}

        if self.auth_type == "cookie":
            if not self.cookie_str:
                return {}
            return {"Cookie": self.cookie_str}

        if self.auth_type == "basic":
            import base64
            if not self.basic_username:
                return {}
            cred = f"{self.basic_username}:{self.basic_password}"
            encoded = base64.b64encode(cred.encode("utf-8")).decode("utf-8")
            return {"Authorization": f"Basic {encoded}"}

        return {}

    def is_path_excluded(self, path: str) -> bool:
        """判断接口路径是否在豁免列表中。"""
        for excluded in self.exclude_paths:
            if path == excluded or path.startswith(excluded):
                return True
        return False

    def get_headers_for_path(self, path: str) -> dict[str, str]:
        """获取指定接口的鉴权 headers（考虑豁免）。"""
        if not self.enabled or self.is_path_excluded(path):
            return {}
        return self.build_headers()

    def _resolve_bearer_token(self) -> str:
        """根据 source 解析 bearer token。"""
        if self.bearer_source == "static":
            return self.bearer_token
        if self.bearer_source == "env":
            import os
            return os.environ.get(self.bearer_env_var, "")
        # login 模式由生成的脚本运行时调用登录接口获取
        # 这里返回空，由脚本内的 fixture 动态获取
        return ""


# ---------- 环境配置 ----------

@dataclass
class EnvironmentConfig:
    """单个环境配置。"""

    name: str
    base_url: str
    description: str = ""
    read_only: bool = False
    test_data: dict = field(default_factory=dict)
    env_vars: dict = field(default_factory=dict)


@dataclass
class EnvironmentsConfig:
    """环境隔离配置。"""

    default_env: str = "dev"
    environments: dict[str, EnvironmentConfig] = field(default_factory=dict)

    def get(self, name: Optional[str] = None) -> EnvironmentConfig:
        """获取指定环境配置，name 为空时返回默认环境。"""
        target = name or self.default_env
        if target not in self.environments:
            # 找不到时回退到默认环境
            target = self.default_env
        return self.environments.get(target) or EnvironmentConfig(
            name=target, base_url="http://localhost:8000"
        )

    def list_names(self) -> list[str]:
        """返回所有环境名。"""
        return list(self.environments.keys())


# ---------- 断言规则配置 ----------

@dataclass
class FieldAssertion:
    """单个字段断言规则。"""

    path: str  # 字段路径，如 data.total
    type: str = ""  # str/int/float/list/dict/bool
    min: Optional[float] = None
    max: Optional[float] = None
    enum: list = field(default_factory=list)
    description: str = ""


@dataclass
class PathAssertionRule:
    """路径匹配的断言规则。"""

    path_pattern: str  # 正则
    method: str  # GET/POST/...，空字符串表示所有方法
    assertions: list[FieldAssertion] = field(default_factory=list)

    def matches(self, path: str, method: str) -> bool:
        """判断此规则是否匹配指定接口。"""
        if self.method and self.method.upper() != method.upper():
            return False
        return bool(re.search(self.path_pattern, path))


@dataclass
class AssertionsConfig:
    """自定义断言规则配置。"""

    enabled: bool = False
    max_response_time: float = 3.0
    # 状态码映射
    success_codes: dict[str, list[int]] = field(default_factory=dict)
    # 路径级断言规则
    path_rules: list[PathAssertionRule] = field(default_factory=list)
    # 通用响应结构校验
    response_schema_enabled: bool = False
    response_schema_fields: list[FieldAssertion] = field(default_factory=list)

    def get_success_codes(self, method: str) -> list[int]:
        """获取指定方法的成功状态码。"""
        key = method.upper()
        return self.success_codes.get(key) or self.success_codes.get("default") or [200, 201, 204]

    def get_path_assertions(self, path: str, method: str) -> list[FieldAssertion]:
        """获取指定接口的字段断言规则。"""
        result: list[FieldAssertion] = []
        for rule in self.path_rules:
            if rule.matches(path, method):
                result.extend(rule.assertions)
        return result


# ---------- 配置加载器 ----------

class EnterpriseConfigLoader:
    """企业适配配置加载器。

    使用方式::

        from app.core.enterprise_config import enterprise_config

        # 鉴权 headers
        headers = enterprise_config.auth.get_headers_for_path("/api/users")

        # 环境配置
        env = enterprise_config.environments.get("test")
        base_url = env.base_url

        # 断言规则
        rules = enterprise_config.assertions.get_path_assertions("/api/users", "GET")
    """

    def __init__(self) -> None:
        self.auth: AuthConfig = AuthConfig()
        self.environments: EnvironmentsConfig = EnvironmentsConfig()
        self.assertions: AssertionsConfig = AssertionsConfig()
        self._loaded: bool = False

    def load(self) -> None:
        """加载所有企业配置文件。文件不存在时使用默认值。"""
        from config import settings

        config_dir = settings.project_root / "config"
        self.auth = self._load_auth(config_dir / "auth.yaml")
        self.environments = self._load_environments(config_dir / "environments.yaml")
        self.assertions = self._load_assertions(config_dir / "assertions.yaml")
        self._loaded = True

    def ensure_loaded(self) -> None:
        """懒加载：首次访问时加载。"""
        if not self._loaded:
            self.load()

    @staticmethod
    def _read_yaml(path: Path) -> dict:
        """读取 yaml 文件，不存在返回空字典。"""
        if not path.exists():
            return {}
        try:
            with path.open("r", encoding="utf-8") as f:
                data = yaml.safe_load(f)
            return data or {}
        except Exception as e:
            logger.warning("[EnterpriseConfig] 读取 %s 失败，使用默认值：%s", path.name, e)
            return {}

    def _load_auth(self, path: Path) -> AuthConfig:
        """加载鉴权配置。"""
        data = self._read_yaml(path)
        if not data:
            return AuthConfig()

        bearer = data.get("bearer", {}) or {}
        login = bearer.get("login", {}) or {}
        api_key = data.get("api_key", {}) or {}
        cookie = data.get("cookie", {}) or {}
        basic = data.get("basic", {}) or {}

        return AuthConfig(
            enabled=bool(data.get("enabled", False)),
            auth_type=data.get("type", "bearer"),
            bearer_source=bearer.get("source", "static"),
            bearer_token=bearer.get("token", ""),
            bearer_env_var=bearer.get("env_var", "TEST_AUTH_TOKEN"),
            login_url=login.get("url", ""),
            login_method=login.get("method", "POST"),
            login_body=login.get("body", {}),
            login_token_path=login.get("token_path", "data.token"),
            api_key_header=api_key.get("header_name", "X-API-Key"),
            api_key_value=api_key.get("key", ""),
            cookie_str=cookie.get("cookie_str", ""),
            basic_username=basic.get("username", ""),
            basic_password=basic.get("password", ""),
            exclude_paths=data.get("exclude_paths", []),
        )

    def _load_environments(self, path: Path) -> EnvironmentsConfig:
        """加载环境配置。"""
        data = self._read_yaml(path)
        if not data:
            # 默认提供一个 dev 环境
            return EnvironmentsConfig(
                default_env="dev",
                environments={
                    "dev": EnvironmentConfig(name="dev", base_url="http://localhost:8000"),
                },
            )

        envs: dict[str, EnvironmentConfig] = {}
        for name, cfg in (data.get("environments") or {}).items():
            cfg = cfg or {}
            envs[name] = EnvironmentConfig(
                name=name,
                base_url=cfg.get("base_url", "http://localhost:8000"),
                description=cfg.get("description", ""),
                read_only=bool(cfg.get("read_only", False)),
                test_data=cfg.get("test_data", {}),
                env_vars=cfg.get("env_vars", {}),
            )

        return EnvironmentsConfig(
            default_env=data.get("default", "dev"),
            environments=envs,
        )

    def _load_assertions(self, path: Path) -> AssertionsConfig:
        """加载断言规则配置。"""
        data = self._read_yaml(path)
        if not data:
            return AssertionsConfig()

        # 状态码映射
        sc = data.get("status_codes", {}) or {}
        by_method = sc.get("by_method", {}) or {}
        success_codes: dict[str, list[int]] = {
            "default": sc.get("default", {}).get("success", [200, 201, 204]),
        }
        for method, cfg in by_method.items():
            success_codes[method.upper()] = cfg.get("success", [])

        # 路径级断言规则
        path_rules: list[PathAssertionRule] = []
        for item in data.get("field_assertions", []) or []:
            assertions = [
                FieldAssertion(
                    path=a.get("path", ""),
                    type=a.get("type", ""),
                    min=a.get("min"),
                    max=a.get("max"),
                    enum=a.get("enum", []),
                    description=a.get("description", ""),
                )
                for a in item.get("assertions", []) or []
            ]
            path_rules.append(PathAssertionRule(
                path_pattern=item.get("path_pattern", ""),
                method=item.get("method", ""),
                assertions=assertions,
            ))

        # 通用响应结构
        rs = data.get("response_schema", {}) or {}
        rs_fields = [
            FieldAssertion(
                path=f.get("path", ""),
                type=f.get("type", ""),
                description=f.get("description", ""),
            )
            for f in rs.get("fields", []) or []
        ]

        return AssertionsConfig(
            enabled=bool(data.get("enabled", False)),
            max_response_time=float(data.get("max_response_time", 3)),
            success_codes=success_codes,
            path_rules=path_rules,
            response_schema_enabled=bool(rs.get("enabled", False)),
            response_schema_fields=rs_fields,
        )


# 全局单例
enterprise_config = EnterpriseConfigLoader()
