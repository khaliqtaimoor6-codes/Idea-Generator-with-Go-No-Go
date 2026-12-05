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
sh scripts/load_model.sh                                   # once: put the fine-tuned scorer GGUF on the node at /models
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

Measured with `kubectl top pods` about every 15 s for 21 minutes (80 samples) while real validate
runs went through the system: real modules, the fine-tuned scorer on llama.cpp, and the 2,472-card KB.
Requests sit just above the measured peak memory; limits leave room for bursts. Raw data:
`eval/results/resources-under-load.json`.

| Pod / container | Peak memory | Peak CPU | Requests (CPU / memory) | Limits |
|---|---|---|---|---|
| model-server/llama | 1121Mi | 7742m | 2 / 2304Mi (was 1 / 1792Mi) | 8 / 3584Mi |
| kb | 582Mi | 82m | 100m / 640Mi (was 512Mi) | 1 / 1536Mi |
| niche | 108Mi | 5m | 50m / 192Mi | 500m / 512Mi |
| ideation | 98Mi | 9m | 50m / 128Mi | 300m / 256Mi |
| profile | 73Mi | 18m | 50m / 128Mi | 600m / 256Mi |
| agentops | 53Mi | 18m | 50m / 128Mi | 300m / 256Mi |
| validators | 53Mi | 8m | 50m / 96Mi | 300m / 256Mi |
| orchestrator | 50Mi | 25m | 100m / 128Mi | 500m / 256Mi |
| gateway | 49Mi | 9m | 50m / 96Mi | 400m / 192Mi |
| model-server | 49Mi | 8m | 50m / 96Mi | 300m / 256Mi |
| m6i | 48Mi | 5m | 50m / 128Mi | 500m / 512Mi |
| tools | 45Mi | 5m | 50m / 96Mi | 300m / 256Mi |
| critic | 43Mi | 6m | 50m / 96Mi | 300m / 256Mi |
| postgres | 42Mi | 17m | 100m / 256Mi | 500m / 512Mi |
| scouts | 42Mi | 5m | 50m / 96Mi | 300m / 256Mi |
| verdict | 40Mi | 8m | 50m / 96Mi | 300m / 192Mi |
| qdrant | 39Mi | 6m | 100m / 256Mi | 500m / 768Mi |
| ui | 14Mi | 4m | 20m / 32Mi | 200m / 64Mi |
| redis | 6Mi | 11m | 50m / 64Mi | 200m / 128Mi |

The llama container is the only real CPU user: it uses all 8 threads while scoring, so its request is
2 CPUs with a limit of 8. `kubectl top` under-reports its memory because the 1.6 GB model is memory-mapped: with a 2560Mi
limit the kernel kept evicting model pages and generation fell from about 6 to 0.3 tokens/s, so
its request is 2304Mi and its limit 3584Mi. The KB's request was raised from 512Mi to 640Mi.

## Real mode and deep search

- All modules run for real (`k8s/stubs/` is gone). M10 serves `scorer-q8_0.gguf` from the node's
  `/models` through a llama.cpp sidecar (`-t 8 -np 2 -c 8192`); `scripts/load_model.sh` puts it there.
- The orchestrator runs with `DEEP_SEARCH=always`: for every idea the KB picks 5 specific words from
  the idea text, asks M4 Scouts (through M5) to search GitHub, Hacker News and StackExchange for them,
  ingests the results through M6i, indexes only the new chunks and then searches. Results found this
  way come first in the evidence list. M10 sees the top 5 evidence items, as in training.
- **Optional GPU.** k3d nodes cannot see the laptop's GPU. Run llama.cpp's CUDA build on the host
  (`llama-server -m scorer-q8_0.gguf --host 0.0.0.0 --port 8090 -c 8192 -np 2 -ngl 99`), then
  `sh scripts/use_host_gpu.sh`: it drops the CPU sidecar, points M10 at the host and allows only that
  one egress (M10 → host IP, port 8090). `deploy.sh` switches back. The final eval ran this way
  (about 30 s per idea instead of 3–4 minutes).

## Notes

- **Orchestrator** keeps live run state in memory, so it runs 1 replica (decision record). The gateway (HPA 2–4), profile, verdict and UI run 2 replicas.
- **Bajwa's services:** add `apps/<name>.yaml` (copy `apps/verdict.yaml`), list it in `kustomization.yaml`, and add the image to `scripts/images.sh`. M5 must have the label `app: tools`; that label is what allows its internet access. Hosted-LLM calls must also go through M5.
- **Rubrics and prompts** are copied into the agentops image, so M13's registry lists every file in `rubrics/` and `prompts/`.
