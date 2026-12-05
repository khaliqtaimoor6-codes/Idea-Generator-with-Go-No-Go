#!/bin/sh
# After a deploy: every service must answer /ready from inside the cluster, and the public
# gateway must refuse an unauthenticated call. Exit 1 on the first failure.
set -eu
NS=idea-validator
SERVICES="${SERVICES:-verdict profile orchestrator agentops gateway ideation tools scouts m6i kb niche validators model-server critic}"

probe() {  # runs inside the gateway pod (python is there; NetworkPolicy allows in-namespace traffic)
  kubectl -n "$NS" exec deploy/gateway -- python -c "
import sys, urllib.request, urllib.error
try:
    r = urllib.request.urlopen('$1', timeout=5); print(r.status); sys.exit(0 if r.status == ${2:-200} else 1)
except urllib.error.HTTPError as e:
    print(e.code); sys.exit(0 if e.code == ${2:-200} else 1)
"
}

for s in $SERVICES; do
  printf '%s /ready: ' "$s"; probe "http://$s:8000/ready"
done
printf 'ui /: '; probe "http://ui:8080/"
printf 'gateway rejects anonymous /api/profile: '; probe "http://gateway:8000/api/profile" 401
echo "smoke test passed"
