FROM ghcr.io/astral-sh/uv:0.13.1@sha256:4a1f3666816dafadd20ceb71eac9a7d56d7ef30279f7d64048519ab901ada336 AS uv-tool
FROM python:3.12-slim-bookworm@sha256:44cf1793efa7c7a476bb0f2cff81443f4a072c90c1cb127e2924933daa3e8c64 AS python-base
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1

FROM python-base AS builder
COPY --from=uv-tool /uv /usr/local/bin/uv
ENV UV_LINK_MODE=copy UV_CACHE_DIR=/root/.cache/uv UV_PYTHON_DOWNLOADS=never \
    UV_PYTHON=/usr/local/bin/python
COPY pyproject.toml uv.lock ./
ARG CACHE_ID=securellm-uv-linux-arm64-py312
ARG UV_OFFLINE=false

FROM builder AS native-builder
RUN --mount=type=cache,id=${CACHE_ID},target=/root/.cache/uv,sharing=locked \
    uv sync --locked --no-dev --no-install-project --no-build && uv pip check --python .venv/bin/python

FROM builder AS hybrid-builder
RUN --mount=type=cache,id=${CACHE_ID},target=/root/.cache/uv,sharing=locked \
    uv sync --locked --no-dev --extra nemo --no-install-project --no-build && uv pip check --python .venv/bin/python

FROM builder AS evaluation-builder
RUN --mount=type=cache,id=${CACHE_ID},target=/root/.cache/uv,sharing=locked \
    uv sync --locked --no-dev --extra nemo --group evaluation --no-install-project --no-build \
    && uv pip check --python .venv/bin/python

FROM python-base AS runtime
ENV PATH="/app/.venv/bin:$PATH" HOME=/tmp
COPY app/ ./app/
COPY config/ ./config/
USER 65532:65532

FROM runtime AS evaluation
COPY --from=evaluation-builder /app/.venv ./.venv
COPY evaluation/ ./evaluation/
COPY datasets/security/v1/ ./datasets/security/v1/
COPY uv.lock ./
COPY build-source.json /opt/securellm/build-source.json
ENTRYPOINT ["python", "-m", "evaluation"]
CMD ["--help"]

FROM runtime AS gateway
EXPOSE 8000
HEALTHCHECK --interval=10s --timeout=3s --start-period=5s --start-interval=1s --retries=3 \
    CMD ["python", "-c", "import http.client,json,sys; c=http.client.HTTPConnection('127.0.0.1',8000,timeout=2); c.request('GET','/health'); r=c.getresponse(); sys.exit(0 if r.status==200 and json.load(r)=={'status':'ok'} else 1)"]
CMD ["python", "-m", "uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--no-access-log", "--workers", "1"]

FROM gateway AS hybrid
COPY --from=hybrid-builder /app/.venv ./.venv
ENV SECURELLM_GUARDRAILS_MODE=hybrid

FROM gateway AS native
COPY --from=native-builder /app/.venv ./.venv
ENV SECURELLM_GUARDRAILS_MODE=native
