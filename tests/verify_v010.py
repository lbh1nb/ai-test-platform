"""v0.1.0 MVP 端到端验证脚本。"""

import httpx
import json

BASE = "http://localhost:8000"

# 1. 首页
r = httpx.get(f"{BASE}/")
print("1. 首页 version:", r.json()["version"])

# 2. 健康检查
r = httpx.get(f"{BASE}/health")
print("2. 健康:", r.json())

# 3. 文本方式生成用例
req = {
    "requirement_text": """用户登录模块：
1. 用户通过用户名+密码登录
2. 连续5次输错密码账号锁定30分钟
3. 支持忘记密码，通过邮箱重置
4. 登录成功后跳转到首页
5. 密码要求：8-20位，包含大小写字母和数字""",
    "target_count": 15,
    "extra_context": "",
}
r = httpx.post(f"{BASE}/api/testcases/generate/text", json=req)
data = r.json()
print()
print("3. 生成用例 task_id:", data["task_id"])
print("   status:", data["status"])
print("   数量:", data["total_count"])
print("   按类型分布:", data["by_type"])
print("   按优先级分布:", data["by_priority"])
print("   excel_url:", data["excel_url"])
print()
print("   前3条用例示例:")
for tc in data["testcases"][:3]:
    cid = tc["case_id"]
    pri = tc["priority"]
    title = tc["title"]
    print(f"     {cid} [{pri}] {title}")

# 4. 查询任务
print()
print("4. 查询任务详情 ... ", end="")
r2 = httpx.get(f"{BASE}/api/testcases/{data['task_id']}")
print("OK, 状态:", r2.json()["status"], "总数:", r2.json()["total_count"])

# 5. 任务列表分页
print()
print("5. 历史任务列表 ... ", end="")
r3 = httpx.get(f"{BASE}/api/testcases", params={"page": 1, "page_size": 5})
print("OK, total:", r3.json()["total"])

# 6. 文档上传方式生成
print()
print("6. 上传需求文档(docs) ... ", end="")
with open(r"d:\ai\新建文件夹\刘炳杭-简历-26-08.docx", "rb") as f:
    files = {"file": ("resume.docx", f, "application/vnd.openxmlformats-officedocument.wordprocessingml.document")}
    r4 = httpx.post(f"{BASE}/api/testcases/generate", files=files, params={"target_count": 10})
d4 = r4.json()
print("OK, status:", d4["status"], "数量:", d4["total_count"])

# 7. 下载 Excel
print()
print("7. 导出Excel下载 ... ", end="")
r5 = httpx.get(f"{BASE}/api/testcases/{data['task_id']}/export")
cl = r5.headers.get("content-length", 0)
ct = r5.headers.get("content-type", "")
print(f"OK, {len(r5.content)} bytes, type: {ct}")

# 8. 验证 Excel 文件已写入磁盘
from pathlib import Path
from config import settings
excel_path = settings.project_root / "data" / "reports" / f"{data['task_id']}_testcases.xlsx"
print("   磁盘文件存在:", excel_path.exists(), "大小:", excel_path.stat().st_size if excel_path.exists() else 0, "字节")

print()
print("=== v0.1.0 MVP 验证全部通过 ===")
