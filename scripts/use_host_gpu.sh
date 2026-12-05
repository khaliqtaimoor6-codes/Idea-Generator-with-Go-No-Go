#!/bin/sh
# Optional: serve M10's fine-tuned scorer from the laptop's NVIDIA GPU instead of the CPU sidecar.
# k3d nodes cannot see the GPU, so llama.cpp's CUDA build runs on the host and M10 calls it.
#
#   llama-server -m scorer-q8_0.gguf --host 0.0.0.0 --port 8090 -c 8192 -np 2 -ngl 99   # on the host
#   sh scripts/use_host_gpu.sh            # point M10 at it (drops the CPU sidecar)
#   sh scripts/deploy.sh <tag> <registry> # back to the default CPU sidecar
#
# Only model-server may reach the host, and only on port 8090 (everything else stays default-deny).
set -eu
NS=idea-validator
HOST_IP="${HOST_IP:-192.168.65.254}"   # host.docker.internal on Docker Desktop
PORT="${PORT:-8090}"
kubectl apply -n "$NS" -f - <<EOF
apiVersion: networking.k8s.io/v1
kind: NetworkPolicy
metadata: { name: model-server-to-host-gpu }
spec:
  podSelector: { matchLabels: { app: model-server } }
  policyTypes: [Egress]
  egress:
    - to: [{ ipBlock: { cidr: $HOST_IP/32 } }]
      ports: [{ protocol: TCP, port: $PORT }]
EOF
# Remove the CPU sidecar and point M10 at the host.
if kubectl get deploy/model-server -n "$NS" -o jsonpath='{.spec.template.spec.containers[1].name}' | grep -q llama; then
  kubectl patch deploy/model-server -n "$NS" --type=json -p='[{"op":"remove","path":"/spec/template/spec/containers/1"}]'
fi
kubectl set env deploy/model-server -n "$NS" -c model-server LLAMA_URL="http://$HOST_IP:$PORT" MODEL_NAME=scorer-qwen1.5b-qlora-q8_0-gpu
kubectl rollout status deploy/model-server -n "$NS" --timeout=180s
