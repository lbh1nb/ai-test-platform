"""文档解析器模块。

支持解析多种格式的文档：
- .docx：需求文档（用 python-docx）
- .md：Markdown 文档
- .txt：纯文本
- .json：Swagger / OpenAPI 接口文档
"""

import json
from pathlib import Path
from typing import Union

from docx import Document


class DocumentParser:
    """文档解析器，根据文件扩展名自动选择解析方式。"""

    @staticmethod
    def parse_docx(file_path: Union[str, Path]) -> str:
        """解析 .docx 文件，提取所有段落和表格文本。

        Args:
            file_path: docx 文件路径

        Returns:
            文档纯文本内容
        """
        doc = Document(str(file_path))
        parts: list[str] = []

        # 提取段落
        for paragraph in doc.paragraphs:
            text = paragraph.text.strip()
            if text:
                parts.append(text)

        # 提取表格内容
        for table in doc.tables:
            for row in table.rows:
                row_text = " | ".join(
                    cell.text.strip() for cell in row.cells if cell.text.strip()
                )
                if row_text:
                    parts.append(row_text)

        return "\n".join(parts)

    @staticmethod
    def parse_markdown(file_path: Union[str, Path]) -> str:
        """解析 Markdown 文件，直接读取文本。"""
        return Path(file_path).read_text(encoding="utf-8")

    @staticmethod
    def parse_text(file_path: Union[str, Path]) -> str:
        """解析纯文本文件。"""
        return Path(file_path).read_text(encoding="utf-8")

    @staticmethod
    def parse_swagger(file_path: Union[str, Path]) -> dict:
        """解析 Swagger / OpenAPI JSON 文件。

        Args:
            file_path: Swagger JSON 文件路径

        Returns:
            解析后的字典，包含接口定义

        Raises:
            json.JSONDecodeError: JSON 格式错误时
        """
        content = Path(file_path).read_text(encoding="utf-8")
        return json.loads(content)

    @staticmethod
    def parse_swagger_text(content: str) -> dict:
        """解析 Swagger JSON 字符串。"""
        return json.loads(content)

    @classmethod
    def parse(cls, file_path: Union[str, Path]) -> Union[str, dict]:
        """根据文件扩展名自动选择解析器。

        Args:
            file_path: 文件路径

        Returns:
            docx/md/txt 返回字符串，json 返回字典

        Raises:
            ValueError: 不支持的文件格式
            FileNotFoundError: 文件不存在
        """
        path = Path(file_path)
        if not path.exists():
            raise FileNotFoundError(f"文件不存在：{file_path}")

        ext = path.suffix.lower()
        parsers = {
            ".docx": cls.parse_docx,
            ".md": cls.parse_markdown,
            ".txt": cls.parse_text,
            ".json": cls.parse_swagger,
        }

        if ext not in parsers:
            raise ValueError(
                f"不支持的文件格式：{ext}，"
                f"仅支持 {', '.join(parsers.keys())}"
            )

        return parsers[ext](path)

    @classmethod
    def extract_swagger_endpoints(cls, swagger: dict) -> list[dict]:
        """从 Swagger 文档中提取接口列表。

        兼容多版本：
        - Swagger 2.0：swagger: "2.0"，参数直接含 type，请求体在 parameters[].in=body
        - OpenAPI 3.0：openapi: "3.0.x"，参数含 schema.type，请求体在 requestBody
        - OpenAPI 3.1：openapi: "3.1.x"，与 3.0 类似

        Args:
            swagger: 解析后的 Swagger 字典

        Returns:
            接口列表，每个元素包含 method/path/summary/parameters
        """
        # 识别版本
        version = cls._detect_openapi_version(swagger)

        endpoints: list[dict] = []
        paths = swagger.get("paths", {})

        for path, methods in paths.items():
            for method, detail in methods.items():
                if method.lower() not in ("get", "post", "put", "delete", "patch"):
                    continue

                parameters = cls._extract_parameters(detail, version)
                endpoints.append(
                    {
                        "method": method.upper(),
                        "path": path,
                        "summary": detail.get("summary", ""),
                        "description": detail.get("description", ""),
                        "parameters": parameters,
                        "tags": detail.get("tags", []),
                    }
                )

        return endpoints

    @staticmethod
    def _detect_openapi_version(swagger: dict) -> str:
        """识别 OpenAPI/Swagger 版本。

        Returns:
            "2.0" / "3.0" / "3.1"
        """
        if "openapi" in swagger:
            ver = swagger["openapi"]
            if ver.startswith("3.1"):
                return "3.1"
            return "3.0"
        return "2.0"

    @staticmethod
    def _extract_parameters(detail: dict, version: str) -> list[dict]:
        """从接口定义中提取参数，兼容 Swagger 2.0 和 OpenAPI 3.x。"""
        parameters: list[dict] = []

        # 1. 普通 parameters（path/query/header/formData）
        for param in detail.get("parameters", []) or []:
            # Swagger 2.0: param 直接有 type；OpenAPI 3.x: type 在 schema 里
            if version == "2.0":
                ptype = param.get("type") or param.get("schema", {}).get("type", "string")
                schema = param.get("schema", {})
            else:
                schema = param.get("schema", {}) or {}
                ptype = schema.get("type", "string")

            # Swagger 2.0 的 body 参数 → 转成统一格式
            if param.get("in") == "body":
                parameters.append(
                    {
                        "name": "request_body",
                        "in": "body",
                        "required": param.get("required", False),
                        "type": "json",
                        "description": param.get("description", "请求体JSON"),
                        "schema": param.get("schema", {}),
                    }
                )
            else:
                parameters.append(
                    {
                        "name": param.get("name", ""),
                        "in": param.get("in", ""),
                        "required": param.get("required", False),
                        "type": ptype,
                        "description": param.get("description", ""),
                    }
                )

        # 2. OpenAPI 3.x 的 requestBody
        if version in ("3.0", "3.1"):
            request_body = detail.get("requestBody", {})
            if request_body:
                content = request_body.get("content", {})
                json_schema = content.get("application/json", {}).get("schema", {})
                if json_schema:
                    # 避免重复添加（2.0 兼容模式可能已添加 body）
                    if not any(p.get("in") == "body" for p in parameters):
                        parameters.append(
                            {
                                "name": "request_body",
                                "in": "body",
                                "required": request_body.get("required", False),
                                "type": "json",
                                "description": "请求体JSON",
                                "schema": json_schema,
                            }
                        )

        return parameters


# 全局解析器单例
doc_parser = DocumentParser()
