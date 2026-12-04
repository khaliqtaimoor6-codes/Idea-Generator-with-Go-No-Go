#!/bin/sh
# Start an image the way Kubernetes does (numeric non-root user, no capabilities) and wait for /health.
# Building an image does not prove that it starts. Usage: scripts/container_check.sh <name> <image>
set -eu
NAME="${1:?service name required}"
IMAGE="${2:?image required}"
PORT=8000; ROUTE=/health; RUN_AS=1000; STUB=true
case "$NAME" in
  ui) PORT=8080; ROUTE=/config.js; RUN_AS=101 ;;
  ideation) STUB=false ;; # also build the real model client (dummy key, no call is made)
  kb) STUB=false ;; # loads the baked-in embedding model, proving the image is self-contained
esac
ID=$(docker run -d --user "$RUN_AS" --cap-drop ALL --security-opt no-new-privileges -p "127.0.0.1::$PORT" \
  -e STUB_MODE="$STUB" -e ANTHROPIC_API_KEY=dummy-not-a-key \
  -e JWT_SECRET=container-check-only-not-a-real-secret \
  -e PROFILE_URL=http://profile:8000 -e ORCHESTRATOR_URL=http://orchestrator:8000 "$IMAGE")
trap 'docker rm -f "$ID" >/dev/null 2>&1' EXIT
i=0
while [ "$i" -lt 30 ]; do
  ADDR=$(docker port "$ID" "$PORT" 2>/dev/null | head -n 1) || true
  if [ -n "$ADDR" ] && curl -fsS -m 3 "http://$ADDR$ROUTE" >/dev/null 2>&1; then
    echo "$NAME: started, $ROUTE answered"; exit 0
  fi
  i=$((i + 1)); sleep 1
done
echo "$NAME: did NOT start; container log:" >&2
docker logs --tail 15 "$ID" >&2
exit 1
