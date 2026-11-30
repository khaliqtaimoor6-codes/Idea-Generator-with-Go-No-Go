#!/bin/sh
# Guide 9.3: the same request from the same image must be BLOCKED as an ordinary pod and REACHED as M5
# (label app=tools). The second half is the control: without it, "blocked" could just mean no internet.
# Uses an IP, so a DNS failure cannot look like a policy block. Screenshot the output for the report.
set -u
NS=idea-validator
URL="${URL:-https://1.1.1.1}"
IMAGE=$(kubectl -n "$NS" get deploy/gateway -o jsonpath='{.spec.template.spec.containers[0].image}')

try() { # try <app label>
  kubectl -n "$NS" delete pod "netcheck-$1" --ignore-not-found >/dev/null 2>&1
  kubectl -n "$NS" run "netcheck-$1" --image="$IMAGE" --labels="app=$1" --restart=Never --command -- python -c "
import time, urllib.error, urllib.request
time.sleep(5)  # let the policy controller see this pod
try:
    urllib.request.urlopen('$URL', timeout=8); print('REACHED')
except urllib.error.HTTPError:
    print('REACHED')
except Exception as e:
    print('BLOCKED', e)
" >/dev/null
  kubectl -n "$NS" wait --for=jsonpath='{.status.phase}'=Succeeded "pod/netcheck-$1" --timeout=60s >/dev/null
  kubectl -n "$NS" logs "netcheck-$1"
  kubectl -n "$NS" delete pod "netcheck-$1" --wait=false >/dev/null
}

echo "== ordinary pod (must be BLOCKED)"; a=$(try netcheck); echo "$a"
echo "== pod labelled app=tools, as M5 (must be REACHED)"; b=$(try tools); echo "$b"
case "$a/$b" in
  BLOCKED*/REACHED*) echo "NetworkPolicy test PASSED"; exit 0 ;;
  *) echo "NetworkPolicy test FAILED"; exit 1 ;;
esac
