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
# Hosted model key, only if one is exported (never written to git). M5 injects it.
if ! kubectl -n "$NS" get secret llm-credentials >/dev/null 2>&1; then
  set --
  if [ -n "${OPENAI_API_KEY:-}" ]; then
    set -- "$@" --from-literal=openai-api-key="$OPENAI_API_KEY"
  fi
  if [ -n "${ANTHROPIC_API_KEY:-}" ]; then
    set -- "$@" --from-literal=api-key="$ANTHROPIC_API_KEY" \
                 --from-literal=anthropic-api-key="$ANTHROPIC_API_KEY"
  fi
  if [ "$#" -gt 0 ]; then kubectl -n "$NS" create secret generic llm-credentials "$@"; fi
fi
echo "secrets ready"
