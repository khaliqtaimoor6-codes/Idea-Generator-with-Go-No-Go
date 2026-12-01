#!/bin/sh
# Return to the last release that passed its smoke test (stored by mark_good.sh). "Whatever ran before" is not
# good enough: an interrupted build can leave a broken release behind, and the next one would restore that.
set -u
NS=idea-validator
OUT="$(mktemp)"
trap 'rm -f "$OUT"' EXIT
if ! kubectl -n "$NS" get configmap last-good-release -o jsonpath='{.data.release\.yaml}' > "$OUT" || [ ! -s "$OUT" ]; then
  echo "no release has passed its smoke test yet: nothing to roll back to" >&2
  exit 1
fi
echo "rolling back to the last good release:"
grep -o 'image: .*' "$OUT" | sort -u
kubectl apply -f "$OUT" || exit 1
rc=0
for d in $(kubectl -n "$NS" get deploy -o jsonpath='{.items[*].metadata.name}'); do
  kubectl -n "$NS" rollout status "deploy/$d" --timeout=180s || rc=1
done
[ "$rc" = 0 ] && echo "rollback complete"
exit $rc
