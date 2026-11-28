# Evaluation harness image (M13), run as a Kubernetes Job. Build from the repo root:
#   docker build -f jobs/evaluation/Dockerfile -t evaluation:<sha> .
FROM python:3.12-slim AS build
RUN pip install --no-cache-dir --prefix=/install httpx==0.27.2

FROM python:3.12-slim
RUN useradd -m app
WORKDIR /app
COPY --from=build /install /usr/local
COPY jobs/evaluation/run_eval.py ./run_eval.py
COPY eval/ ./eval/
USER app
ENTRYPOINT ["python", "run_eval.py"]
