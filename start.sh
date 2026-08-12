#!/usr/bin/env bash
# ==========================================
# AI测试效能平台 - Linux/Mac 一键启动脚本
# 功能：自动创建venv、安装依赖、引导配置.env、启动服务
# 用法：chmod +x start.sh && ./start.sh
# ==========================================
set -e

PROJECT_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$PROJECT_ROOT"

echo "=========================================="
echo "  AI测试效能平台 - 一键启动"
echo "=========================================="
echo ""

# 1. 检查 Python 环境
echo "[1/5] 检查 Python 环境..."
if ! command -v python3 >/dev/null 2>&1; then
    echo "[错误] 未检测到 python3，请先安装 Python 3.11+。"
    exit 1
fi
PY_VER=$(python3 --version 2>&1)
echo "  $PY_VER"
echo ""

# 2. 创建虚拟环境
echo "[2/5] 检查虚拟环境..."
if [ ! -f ".venv/bin/python" ]; then
    echo "  首次运行，正在创建虚拟环境 .venv ..."
    python3 -m venv .venv
    echo "  虚拟环境创建成功。"
else
    echo "  虚拟环境已存在，跳过创建。"
fi
echo ""

# 3. 激活虚拟环境并安装依赖
echo "[3/5] 检查依赖..."
# shellcheck disable=SC1091
source .venv/bin/activate

if ! python -c "import fastapi" >/dev/null 2>&1; then
    echo "  首次运行，正在安装依赖（可能需要几分钟）..."
    echo "  如果下载缓慢，可使用国内镜像："
    echo "    pip install -r requirements.txt -i https://pypi.tuna.tsinghua.edu.cn/simple"
    echo ""
    pip install -r requirements.txt
    echo "  依赖安装完成。"
else
    echo "  依赖已安装，跳过。"
fi
echo ""

# 4. 配置环境变量
echo "[4/5] 检查 .env 配置..."
if [ ! -f ".env" ]; then
    if [ -f ".env.example" ]; then
        echo "  首次运行，从 .env.example 创建 .env ..."
        cp .env.example .env
        echo "  .env 已创建。"
        echo ""
        echo "=========================================="
        echo "重要：请编辑 .env 文件配置 LLM API Key"
        echo "=========================================="
        echo "不配置 API Key 也可启动（Mock 模式），"
        echo "但生成的用例/脚本/分析质量会受限。"
        echo ""
        read -p "是否现在编辑 .env 配置 API Key？(y/N) " EDIT_ENV
        if [[ "$EDIT_ENV" =~ ^[Yy]$ ]]; then
            "${EDITOR:-vi}" .env
        else
            echo "  使用 Mock 模式启动。"
        fi
    else
        echo "[警告] 未找到 .env.example，将使用默认配置。"
    fi
else
    echo "  .env 已存在。"
fi
echo ""

# 5. 启动服务
echo "[5/5] 启动服务..."
echo ""
echo "=========================================="
echo "  服务启动中..."
echo "  - API 文档：http://localhost:8000/docs"
echo "  - 首页：    http://localhost:8000"
echo "  - 健康检查：http://localhost:8000/health"
echo "=========================================="
echo ""
echo "按 Ctrl+C 停止服务。"
echo ""

python run.py
