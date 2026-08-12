"""配置管理模块。

用 pydantic-settings 从环境变量加载配置，统一管理 LLM 和应用配置。
"""

from pathlib import Path
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """应用配置，从 .env 文件读取。"""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # ---------- LLM 配置 ----------
    llm_provider: Literal["deepseek", "qwen", "zhipu", "kimi"] = "deepseek"

    # DeepSeek
    deepseek_api_key: str = ""
    deepseek_base_url: str = "https://api.deepseek.com/v1"
    deepseek_model: str = "deepseek-chat"

    # 通义千问
    qwen_api_key: str = ""
    qwen_base_url: str = "https://dashscope.aliyuncs.com/compatible-mode/v1"
    qwen_model: str = "qwen-plus"

    # 智谱GLM
    zhipu_api_key: str = ""
    zhipu_base_url: str = "https://open.bigmodel.cn/api/paas/v4"
    zhipu_model: str = "glm-4-plus"

    # Kimi
    kimi_api_key: str = ""
    kimi_base_url: str = "https://api.moonshot.cn/v1"
    kimi_model: str = "moonshot-v1-8k"

    # ---------- 应用配置 ----------
    app_host: str = "0.0.0.0"
    app_port: int = 8000
    db_path: str = "data/testdata.db"
    data_dir: str = "data"
    enable_mock: bool = True

    # ---------- 可观测性 ----------
    llm_failure_alert_threshold: int = 10

    # ---------- 页面分析 ----------
    # 浏览器是否有头。页面分析的登录流程需要用户在浏览器中手动操作，
    # 默认 False（有头）；CI/无人值守场景设为 true
    page_browser_headless: bool = False
    # 点击按钮后等待网络请求的毫秒数（页面响应慢时调大）
    page_capture_wait_ms: int = 2000
    # 判定 API 请求的 URL 标记（被测系统 API 不带此前缀时改成实际前缀）
    page_api_url_marker: str = "/api/"

    # ---------- 数据产物 ----------
    # reports/screenshots 等产物目录各自保留的最新文件份数，超出自动删最旧
    data_keep_latest: int = 50

    @property
    def project_root(self) -> Path:
        """项目根目录。"""
        return Path(__file__).parent

    @property
    def db_file(self) -> Path:
        """数据库文件绝对路径。"""
        return self.project_root / self.db_path

    def get_llm_config(self) -> dict:
        """根据 provider 返回当前 LLM 的配置。"""
        configs = {
            "deepseek": {
                "api_key": self.deepseek_api_key,
                "base_url": self.deepseek_base_url,
                "model": self.deepseek_model,
            },
            "qwen": {
                "api_key": self.qwen_api_key,
                "base_url": self.qwen_base_url,
                "model": self.qwen_model,
            },
            "zhipu": {
                "api_key": self.zhipu_api_key,
                "base_url": self.zhipu_base_url,
                "model": self.zhipu_model,
            },
            "kimi": {
                "api_key": self.kimi_api_key,
                "base_url": self.kimi_base_url,
                "model": self.kimi_model,
            },
        }
        return configs[self.llm_provider]


# 全局配置单例
settings = Settings()
