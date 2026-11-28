#!/bin/sh
# Guide 9.3: from a non-M5 pod the internet must be unreachable; from M5 (app=tools) it must work.
# Screenshot the output for the report.
set -u
NS=idea-validator
URL="${URL:-https://example.com}"

try() {
  kubectl -n "$NS" exec "deploy/$1" -- python -c "
import urllib.request
try:
    urllib.request.urlopen('$URL', timeout=5); print('REACHED')
except Exception as e:
    print('BLOCKED', type(e).__name__)
"
}

echo "== from gateway (must be BLOCKED)"; out=$(try gateway); echo "$out"
case "$out" in BLOCKED*) ok1=1 ;; *) ok1=0 ;; esac

if kubectl -n "$NS" get deploy/tools >/dev/null 2>&1; then
  echo "== from tools / M5 (must be REACHED)"; out=$(try tools); echo "$out"
  case "$out" in REACHED*) ok2=1 ;; *) ok2=0 ;; esac
else
  echo "== tools (M5) not deployed yet: second half skipped"; ok2=1
fi

[ "$ok1" = 1 ] && [ "$ok2" = 1 ] && echo "NetworkPolicy test PASSED" && exit 0
echo "NetworkPolicy test FAILED (is your CNI enforcing NetworkPolicy?)"; exit 1
