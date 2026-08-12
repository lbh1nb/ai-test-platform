"""智能向导 API 路由。

提供 cURL 解析、需求分析、测试数据生成、批量接口提取能力。
所有接口统一返回格式：{"code": 0, "data": ..., "msg": ""}。
"""

from typing import Any

from fastapi import APIRouter

from app.models.schemas import (
    CurlParseRequest,
    CurlParseResponse,
    InterfaceExtractRequest,
    InterfaceExtractResponse,
    RequirementAnalyzeRequest,
    RequirementAnalyzeResponse,
    TestDataGenerateRequest,
    TestDataGenerateResponse,
)
from app.services import guide_service

router = APIRouter()


def _ok(data: Any) -> dict:
    """统一成功返回格式。"""
    return {"code": 0, "data": data, "msg": ""}


@router.post("/parse-curl")
async def parse_curl(req: CurlParseRequest):
    """解析单个 cURL 命令，提取 method/url/headers/body。"""
    parsed = guide_service.parse_curl(req.curl_command)
    return _ok(CurlParseResponse(**parsed).model_dump())


@router.post("/analyze-requirement")
async def analyze_requirement(req: RequirementAnalyzeRequest):
    """分析需求文本，提取功能点列表（AI 失败自动降级 Mock）。"""
    features = guide_service.analyze_requirement(req.requirement_text)
    return _ok(RequirementAnalyzeResponse(features=features).model_dump())


@router.post("/generate-data")
async def generate_data(req: TestDataGenerateRequest):
    """根据接口定义生成测试数据（AI 失败自动降级 Mock）。"""
    test_data = guide_service.generate_test_data(req.interface_def)
    test_data = test_data[: req.count]
    return _ok(TestDataGenerateResponse(test_data=test_data).model_dump())


@router.post("/extract-interfaces")
async def extract_interfaces(req: InterfaceExtractRequest):
    """从 cURL 列表批量提取接口定义。"""
    interfaces = guide_service.extract_interfaces_from_curl(req.curl_list)
    return _ok(
        InterfaceExtractResponse(
            interfaces=interfaces,
            total=len(req.curl_list),
            success_count=len(interfaces),
        ).model_dump()
    )
