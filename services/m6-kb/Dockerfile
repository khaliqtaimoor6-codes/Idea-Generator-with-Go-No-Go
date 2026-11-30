# Build from the repo root: docker build -f services/m6-kb/Dockerfile -t m6-kb:<sha> .
FROM python:3.12-slim AS build
WORKDIR /app
COPY services/m6-kb/requirements.txt .
COPY libs/contracts /libs/contracts
RUN pip install --no-cache-dir --prefix=/install -r requirements.txt /libs/contracts

FROM python:3.12-slim
RUN useradd -m app
WORKDIR /app
COPY --from=build /install /usr/local
COPY services/m6-kb/src/ ./src/
USER app
EXPOSE 8000
CMD ["uvicorn", "src.main:app", "--host", "0.0.0.0", "--port", "8000"]
