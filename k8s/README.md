# Kubernetes deployment (M14)

Everything runs in namespace `idea-validator`, one container per module.

| Folder | What |
|---|---|
| `base/` | namespace, NetworkPolicy (default deny; only M5 `app=tools` reaches the internet), Postgres (`app` + `kb` databases), Redis, Qdrant, Ingress (`/` → UI, `/api` → gateway) |
| `apps/` | one file per service: Deployment + Service (+ ConfigMap, PVC or HPA where needed) |
| `jobs/` | evaluation Job (nightly, started by Jenkins) |
| `kustomization.yaml` | the whole system; the verdict rules ConfigMap is generated from `config/verdict.json` |

Every workload has liveness and readiness probes, requests and limits, a non-root user, no privilege
escalation, and an image pinned to a commit SHA. Deployments use `RollingUpdate` with
`maxUnavailable: 0`.

## Run it locally (k3d)

```bash
sh scripts/cluster_up.sh                                   # cluster + registry at localhost:5000
sh scripts/create_secrets.sh                               # random DB passwords and JWT secret (not in git)
TAG=$(git rev-parse --short HEAD)
sh scripts/build_images.sh $TAG localhost:5000
sh scripts/push_images.sh  $TAG localhost:5000
sh scripts/deploy.sh       $TAG k3d-registry.localhost:5000
sh scripts/smoke_test.sh
open http://localhost:8088
```

Jenkins runs the same scripts (see `jenkins/README.md`).

## Commands for the report screenshots

```bash
kubectl get pods -n idea-validator                          # all pods running
kubectl top pods -n idea-validator                          # measure, then set requests/limits
sh scripts/networkpolicy_test.sh                            # blocked from gateway, allowed from tools (M5)
kubectl set image deploy/gateway gateway=k3d-registry.localhost:5000/gateway:<sha> -n idea-validator
kubectl rollout status deploy/gateway -n idea-validator     # rollout
kubectl rollout undo deploy/gateway -n idea-validator       # rollback
```

## Requests and limits

Measured with `kubectl top pods` every 6 s while three end-to-end runs went through the ingress (k3d, 1 node,
Bajwa's services as stubs). Peak memory / CPU per pod:

| Pod | Memory | CPU | | Pod | Memory | CPU |
|---|---|---|---|---|---|---|
| ideation (stub) | 97Mi | 208m | | postgres | 45Mi | 29m |
| profile | 90Mi | 317m | | verdict | 42Mi | 7m |
| agentops | 52Mi | 25m | | qdrant (empty) | 19Mi | 1m |
| gateway | 47Mi | 252m | | ui | 14Mi | 2m |
| orchestrator | 46Mi | 54m | | redis | 7Mi | 10m |

profile's CPU peak was close to its 400m limit (password hashing), so its limit is 600m. ideation requests 128Mi.
Measure again with real models and data; stubs say nothing about M6, M9 or M10.

## Notes

- **Orchestrator** keeps live run state in memory, so it runs 1 replica (decision record). The gateway (HPA 2–4), profile, verdict and UI run 2 replicas.
- **Bajwa's services:** add `apps/<name>.yaml` (copy `apps/verdict.yaml`), list it in `kustomization.yaml`, and add the image to `scripts/images.sh`. M5 must have the label `app: tools`; that label is what allows its internet access. Hosted-LLM calls must also go through M5.
- **Rubrics and prompts** are copied into the agentops image, so M13's registry lists every file in `rubrics/` and `prompts/`.
