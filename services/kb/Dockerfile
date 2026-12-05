# Build from the repo root: docker build -f services/kb/Dockerfile -t kb:<sha> .
FROM python:3.12-slim AS build
WORKDIR /app
COPY services/kb/requirements.txt .
COPY libs/contracts /libs/contracts
# CPU-only torch: the default wheel pulls several GB of CUDA libraries the cluster never uses.
RUN pip install --no-cache-dir --prefix=/install --extra-index-url https://download.pytorch.org/whl/cpu \
    -r requirements.txt /libs/contracts \
 && PYTHONPATH=/install/lib/python3.12/site-packages python -c \
    "from huggingface_hub import snapshot_download; \
     snapshot_download('sentence-transformers/all-MiniLM-L6-v2', local_dir='/install/model')"

FROM python:3.12-slim
RUN useradd -m app
WORKDIR /app
COPY --from=build /install /usr/local
COPY services/kb/src/ ./src/
USER app
EXPOSE 8000
CMD ["uvicorn", "src.main:app", "--host", "0.0.0.0", "--port", "8000"]
