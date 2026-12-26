#!/usr/bin/env bash
# 一键在本机跑起来：不用数据库、不用 Redis、不用任何 key。需要 uv；页面还没编过时另外需要 bun（没有会告诉你去哪装）。
#   ./run.sh            打开 http://localhost:8000
#   PEOPLE=1 ./run.sh   房间里另放三个标着「示例」的账号，一个人也能把流程点完
#   RESET=1 ./run.sh    清空重来
set -euo pipefail
cd "$(dirname "$0")"
command -v uv >/dev/null || { echo "先装 uv：https://docs.astral.sh/uv/"; exit 1; }
if [ ! -f .env ]; then  # 第一次：每处 changethis 换成各自的随机串
  while IFS= read -r line; do echo "${line/changethis/$(head -c 18 /dev/urandom | base64 | tr '+/' 'xy')}"; done <.env.example >.env
  chmod 600 .env
fi
[ -z "${RESET:-}" ] || rm -rf .local
mkdir -p .local
uv sync --frozen --package app
if [ ! -f backend/app/frontend/index.html ] || [ -n "${REBUILD:-}" ]; then
  command -v bun >/dev/null || { echo "先装 bun：https://bun.sh/"; exit 1; }
  bun install --frozen-lockfile
  (cd frontend && VITE_API_URL= bun run build)
fi
cd backend
export DATABASE_URL="sqlite:///$PWD/../.local/app.db" TASK_QUEUE_MODE=inline
exec uv run --no-sync python scripts/local.py
