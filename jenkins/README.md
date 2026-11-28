# Jenkins (delivery pipeline)

GitHub Actions protects `main` (checks on every PR). Jenkins delivers merged code: it builds images
tagged with the commit SHA, pushes them, deploys to the k3d cluster, smoke-tests, and runs the full
evaluation every night. The pipeline is defined in the repo-root `Jenkinsfile`.

## Start it

```bash
docker build -t idea-jenkins jenkins/
docker run -d --name jenkins -p 8081:8080 \
  -v jenkins_home:/var/jenkins_home \
  -v /var/run/docker.sock:/var/run/docker.sock \
  --network host idea-jenkins
docker exec jenkins cat /var/jenkins_home/secrets/initialAdminPassword
```
`--network host` lets Jenkins push to `localhost:5000` (the k3d registry) and reach the cluster API.

## Configure once

1. Install the suggested plugins (Pipeline, Git, Credentials Binding, Timestamper).
2. **Credentials → Secret file**, ID `kubeconfig`: upload the output of
   `k3d kubeconfig get idea-validator`. It is never committed to git.
3. **New item → Pipeline → Pipeline script from SCM**: Git, this repo's URL, branch `main`, script path `Jenkinsfile`.
4. Run it once by hand. After that it polls every 2 minutes and runs nightly at about 02:00.

## Screenshots for the report

- A green run: all stages passed.
- A failing run: for example, push a commit that breaks `/ready`; the Smoke stage fails and the rollout is undone.
