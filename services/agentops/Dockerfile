# Build from the repo root: docker build -f services/agentops/Dockerfile -t agentops:<sha> .
FROM python:3.12-slim AS build
WORKDIR /app
COPY services/agentops/requirements.txt .
COPY libs/contracts /libs/contracts
RUN pip install --no-cache-dir --prefix=/install -r requirements.txt /libs/contracts

FROM python:3.12-slim
RUN useradd -m app && mkdir -p /data/traces /data/reports && chown -R app /data
WORKDIR /app
COPY --from=build /install /usr/local
COPY services/agentops/src/ ./src/
COPY prompts/ ./prompts/
COPY rubrics/ ./rubrics/
ENV TRACE_DIR=/data/traces REPORTS_DIR=/data/reports REGISTRY_ROOT=/app
USER app
EXPOSE 8000
CMD ["uvicorn", "src.main:create_app", "--factory", "--host", "0.0.0.0", "--port", "8000"]
