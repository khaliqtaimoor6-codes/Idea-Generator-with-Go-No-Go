#!/bin/sh
# Return every deployment to the revision recorded by deploy.sh, so a failed release leaves no mixed versions.
set -u
NS=idea-validator
FILE="${1:-.release-before}"
[ -s "$FILE" ] || { echo "no earlier release recorded, nothing to roll back"; exit 0; }
rc=0
while read -r name rev; do
  now=$(kubectl -n "$NS" get deploy "$name" -o jsonpath='{.metadata.annotations.deployment\.kubernetes\.io/revision}')
  [ "$now" = "$rev" ] && continue
  echo "rolling back $name from revision $now to $rev"
  kubectl -n "$NS" rollout undo "deploy/$name" --to-revision="$rev" || rc=1
done < "$FILE"
while read -r name _; do
  kubectl -n "$NS" rollout status "deploy/$name" --timeout=180s || rc=1
done < "$FILE"
exit $rc
