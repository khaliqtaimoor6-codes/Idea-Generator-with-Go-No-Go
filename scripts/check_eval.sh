#!/bin/sh
# Start the evaluation Job, wait for it, print its report, and fail if it failed.
# Usage: scripts/check_eval.sh <tag> <registry>
set -eu
TAG="${1:?tag required}"
REGISTRY="${2:?registry required}"
NS=idea-validator
JOB=$(sed "s#image: idea-validator/evaluation:dev#image: $REGISTRY/evaluation:$TAG#" k8s/jobs/eval-job.yaml \
  | kubectl create -f - -o jsonpath='{.metadata.name}')
echo "started $JOB"
kubectl -n "$NS" wait --for=condition=complete "job/$JOB" --timeout=3600s &
ok=$!
kubectl -n "$NS" wait --for=condition=failed "job/$JOB" --timeout=3600s &
bad=$!
while kill -0 "$ok" 2>/dev/null && kill -0 "$bad" 2>/dev/null; do sleep 5; done
kubectl -n "$NS" logs "job/$JOB" || true
if wait "$ok"; then kill "$bad" 2>/dev/null || true; echo "evaluation job finished without a regression (see its report above; SKIPPED means nothing was evaluated)"; exit 0; fi
echo "evaluation FAILED (regression against baseline or job error)" >&2
exit 1
