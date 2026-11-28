#!/bin/sh
# Creates the cluster Secrets with random values. Nothing here is ever written to git.
# Re-running keeps existing Secrets (delete them first to rotate).
set -eu
NS=idea-validator
rand() { head -c 32 /dev/urandom | od -An -tx1 | tr -d ' \n'; }

if ! kubectl -n "$NS" get secret db-credentials >/dev/null 2>&1; then
  APP_PW=$(rand); KB_PW=$(rand)
  kubectl -n "$NS" create secret generic db-credentials \
    --from-literal=postgres-password="$(rand)" \
    --from-literal=app-password="$APP_PW" \
    --from-literal=kb-password="$KB_PW" \
    --from-literal=app-database-url="postgresql+psycopg://app:$APP_PW@postgres:5432/app" \
    --from-literal=kb-database-url="postgresql+psycopg://kb:$KB_PW@postgres:5432/kb"
fi
if ! kubectl -n "$NS" get secret gateway-secret >/dev/null 2>&1; then
  kubectl -n "$NS" create secret generic gateway-secret --from-literal=jwt-secret="$(rand)"
fi
echo "secrets ready"
