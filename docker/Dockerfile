FROM python:3.12-slim AS builder
WORKDIR /app
COPY pyproject.toml .
RUN pip install --no-cache-dir build && pip install --no-cache-dir hatchling
COPY . .
RUN pip wheel --no-cache-dir --no-deps --wheel-dir /app/wheels -e .

FROM python:3.12-slim
WORKDIR /app
ENV IN_DOCKER=1
RUN apt-get update && apt-get install -y --no-install-recommends curl ca-certificates && rm -rf /var/lib/apt/lists/*
COPY --from=builder /app/wheels /app/wheels
COPY --from=builder /app/backend /app/backend
COPY --from=builder /app/scripts /app/scripts
RUN pip install --no-cache-dir /app/wheels/*.whl && rm -rf /app/wheels
EXPOSE 3001
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 CMD curl -f http://localhost:3001/health || exit 1
CMD ["uvicorn", "backend.main:app", "--host", "0.0.0.0", "--port", "3001"]
