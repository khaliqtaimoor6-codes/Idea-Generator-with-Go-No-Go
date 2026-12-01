# Jenkins (delivery pipeline)

GitHub Actions protects `main`. Jenkins delivers what was merged: build images tagged with the commit SHA, push,
deploy to k3d, smoke test, and every night the evaluation Job. Everything is code: `Jenkinsfile`, `casc.yaml`
(login, kubeconfig credential, job) and `plugins.txt`.

```bash
sh scripts/cluster_up.sh     # the k3d cluster and registry
sh scripts/jenkins_up.sh     # Jenkins on http://localhost:8081
```

User `admin`, password in `jenkins/.secrets/admin-password` (random, git-ignored, like the kubeconfig next to it).
Run the job once by hand so it picks up its triggers: polling every 2 minutes, nightly at about 02:00. Re-run
`jenkins_up.sh` after recreating the cluster. Stop it with `docker rm -f idea-jenkins`.

**Security:** Jenkins holds the Docker socket, which is root on the Docker host, and builds whatever is merged. It
listens on 127.0.0.1 only and requires login. Do not expose it.
