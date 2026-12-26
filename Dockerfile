FROM oven/bun:1 AS web
WORKDIR /src
COPY package.json bun.lock ./
COPY frontend frontend
COPY packages packages
RUN bun install --frozen-lockfile && cd frontend && VITE_API_URL= bun run build

FROM python:3.14-slim
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg && rm -rf /var/lib/apt/lists/*
COPY --from=ghcr.io/astral-sh/uv:0.9.26 /uv /bin/uv
ENV PYTHONUNBUFFERED=1 UV_LINK_MODE=copy PATH="/app/.venv/bin:$PATH"
WORKDIR /app
COPY pyproject.toml uv.lock ./
COPY backend backend
RUN uv sync --frozen --no-dev --package app
COPY --from=web /src/backend/app/frontend backend/app/frontend
WORKDIR /app/backend
ENTRYPOINT ["python", "scripts/start_api.py"]
CMD ["fastapi", "run", "--workers", "1"]
