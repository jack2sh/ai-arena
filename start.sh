#!/bin/bash
# AI 竞技场启动脚本

cd "$(dirname "$0")"

echo "⚔️ AI 竞技场"
echo ""
echo "模式选择："
echo "  1) 模拟模式（无需浏览器，使用模拟数据测试）"
echo "  2) 真实模式（需要 Chromium 浏览器，自动控制 AI 网页）"
echo ""

MODE=${1:-""}

if [ -z "$MODE" ]; then
    read -p "请选择 [1/2，默认1]: " choice
    case $choice in
        2) MODE="real" ;;
        *) MODE="mock" ;;
    esac
fi

if [ "$MODE" = "mock" ] || [ "$MODE" = "--mock" ]; then
    echo "📋 启动模拟模式..."
    python3.11 main.py --mock --host 0.0.0.0 --port 8000
else
    echo "🌐 启动真实模式..."
    echo "⚠️  请确保已登录各 AI 平台（需先在浏览器中手动登录一次）"
    python3.11 main.py --host 0.0.0.0 --port 8000
fi
