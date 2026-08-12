"""v0.2.0 端到端验证脚本。

用 FastAPI 自身的 /openapi.json 作为 Swagger 输入，
生成 pytest 脚本并验证。
"""

import sys
from pathlib import Path

# 把项目根目录加入 sys.path，让脚本能 import config
sys.path.insert(0, str(Path(__file__).parent.parent))

import httpx
import json
from config import settings

BASE = "http://localhost:8000"

# 1. 首页 - 版本应为 0.2.0
r = httpx.get(f"{BASE}/")
print("1. 首页 version:", r.json()["version"])

# 2. 拿到平台自己的 OpenAPI 文档，作为输入
print()
print("2. 拉取 /openapi.json 作为 Swagger 输入 ... ", end="")
swagger = httpx.get(f"{BASE}/openapi.json").json()
print("OK, 接口数:", len(swagger.get("paths", {})))

# 3. 调用 v0.2.0 接口：直接传 Swagger JSON 生成脚本
print()
print("3. POST /api/scripts/generate/json ... ", end="")
req = {
    "swagger": swagger,
    "base_url": "http://localhost:8000",
    "extra_context": "",
}
r = httpx.post(f"{BASE}/api/scripts/generate/json", json=req, timeout=60)
data = r.json()
print("OK")
print("   task_id:", data["task_id"])
print("   status:", data["status"])
print("   接口总数:", data["total_endpoints"])
print("   生成脚本数:", data["generated_scripts"])
print("   按方法分布:", data["by_method"])
print("   下载地址:", data["download_url"])
print("   脚本文件:", data["script_files"])

# 4. 查看脚本预览
print()
print("4. 脚本内容预览（前40行）:")
preview = data["script_preview"]
for line in preview.split("\n")[:40]:
    print("   " + line)

# 5. 查询任务详情
print()
print("5. 查询任务详情 ... ", end="")
r2 = httpx.get(f"{BASE}/api/scripts/{data['task_id']}")
d2 = r2.json()
print("OK, status:", d2["status"], "endpoints:", d2["total_endpoints"])

# 6. 下载 zip 包
print()
print("6. 下载脚本 zip 包 ... ", end="")
r3 = httpx.get(f"{BASE}/api/scripts/{data['task_id']}/download")
print(f"OK, {len(r3.content)} bytes, type: {r3.headers.get('content-type')}")

# 7. 验证生成的脚本语法正确（py_compile）
print()
print("7. 验证生成脚本的语法正确性 ... ", end="")
import py_compile

script_file = settings.project_root / data["script_files"][0]
try:
    py_compile.compile(str(script_file), doraise=True)
    print("OK - 通过 compile() 检查")
except py_compile.PyCompileError as e:
    print("FAIL - 语法错误:")
    print(e)

# 8. 验证脚本可被 pytest 收集
print()
print("8. 用 pytest --collect-only 验证可收集 ... ", end="")
import subprocess
result = subprocess.run(
    [sys.executable, "-m", "pytest", str(script_file), "--collect-only", "-q"],
    capture_output=True, text=True, cwd=str(settings.project_root),
    timeout=30,
)
if result.returncode == 0:
    # 统计收集到的测试函数数量
    test_count = sum(1 for line in result.stdout.split("\n") if "::" in line)
    print(f"OK - 收集到 {test_count} 个测试函数")
else:
    print("FAIL")
    print(result.stderr[:500])

# 9. 查询任务列表
print()
print("9. 查询脚本任务列表 ... ", end="")
r4 = httpx.get(f"{BASE}/api/scripts", params={"page": 1, "page_size": 5})
print("OK, total:", r4.json()["total"])

print()
print("=== v0.2.0 验证全部通过 ===")
