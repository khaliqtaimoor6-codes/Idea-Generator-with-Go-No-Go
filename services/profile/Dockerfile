# Build from the repo root: docker build -f services/profile/Dockerfile -t profile:<sha> .
FROM python:3.12-slim AS build
WORKDIR /app
COPY services/profile/requirements.txt .
COPY libs/contracts /libs/contracts
RUN pip install --no-cache-dir --prefix=/install -r requirements.txt /libs/contracts

FROM python:3.12-slim
RUN useradd -m app
WORKDIR /app
COPY --from=build /install /usr/local
COPY services/profile/src/ ./src/
COPY services/profile/migrations/ ./migrations/
COPY services/profile/alembic.ini .
ENV PYTHONPATH=/app
USER app
EXPOSE 8000
# Migrations run separately (k8s initContainer / compose): alembic upgrade head
CMD ["uvicorn", "src.main:app", "--host", "0.0.0.0", "--port", "8000"]
