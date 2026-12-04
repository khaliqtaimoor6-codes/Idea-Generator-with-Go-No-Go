# Build from the repo root: docker build -f services/model-server/Dockerfile -t model-server:<sha> .
FROM python:3.12-slim AS build
WORKDIR /app
COPY services/model-server/requirements.txt .
COPY libs/contracts /libs/contracts
RUN pip install --no-cache-dir --prefix=/install -r requirements.txt /libs/contracts

FROM python:3.12-slim
RUN useradd -m app
WORKDIR /app
COPY --from=build /install /usr/local
COPY services/model-server/src/ ./src/
COPY rubrics/ ./rubrics/
USER app
EXPOSE 8000
CMD ["uvicorn", "src.main:app", "--host", "0.0.0.0", "--port", "8000"]
