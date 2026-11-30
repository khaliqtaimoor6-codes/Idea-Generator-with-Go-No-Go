#!/bin/sh
# Local k3d cluster with its own image registry. k3s ships a NetworkPolicy controller,
# so default-deny really is enforced (check with scripts/networkpolicy_test.sh).
set -eu
k3d registry get k3d-registry.localhost >/dev/null 2>&1 || k3d registry create registry.localhost --port 5000
k3d cluster get idea-validator >/dev/null 2>&1 || k3d cluster create idea-validator \
  --registry-use k3d-registry.localhost:5000 \
  --port "8088:80@loadbalancer" \
  --agents 0
kubectl config use-context k3d-idea-validator
kubectl apply -f k8s/base/namespace.yaml
echo "push images to localhost:5000, pods pull them as k3d-registry.localhost:5000"
echo "app will be at http://localhost:8088 once deployed"
