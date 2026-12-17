#!/usr/bin/env bash
# GiftBridge 启动脚本
# 用法：
#   ./Run.sh
#   PORT=9000 ./Run.sh
#   PYTHON=/path/to/python ./Run.sh
set -euo pipefail
cd "$(dirname "$0")"

PythonBin="${PYTHON:-python}"
# 注意：不要复用 HOST 变量，zsh 等 shell 会用它保存机器名（如 5090）
BindHost="${BIND_HOST:-0.0.0.0}"
BindPort="${PORT:-8000}"

if "$PythonBin" -c "import waitress" >/dev/null 2>&1; then
  exec "$PythonBin" -m waitress --listen="${BindHost}:${BindPort}" --threads=4 App:App
fi

echo "提示：未安装 waitress，使用 Flask 开发服务器。生产环境请先执行 pip install -r requirements.txt" >&2
exec "$PythonBin" App.py
