FROM python:3.13.18-slim-bookworm AS build
COPY --from=ghcr.io/astral-sh/uv:0.13.15 /uv /usr/local/bin/uv
WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project

FROM python:3.13.18-slim-bookworm
WORKDIR /app
COPY --from=build /app/.venv /app/.venv
COPY bot ./bot
ENV PYTHONUTF8=1 PYTHONDONTWRITEBYTECODE=1 MPLCONFIGDIR=/tmp/matplotlib
ENTRYPOINT ["/app/.venv/bin/python", "-m", "bot"]
CMD ["--help"]
