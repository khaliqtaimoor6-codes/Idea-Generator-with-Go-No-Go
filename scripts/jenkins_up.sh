#!/bin/sh
# Build and start Jenkins next to the k3d cluster. Login: admin, password in jenkins/.secrets/admin-password.
# It listens on 127.0.0.1 only. It holds the Docker socket, which is root on the Docker host: never expose it.
# EXTRA_BRANCH adds a second job that delivers another branch (to try a pipeline change).
set -eu
cd "$(dirname "$0")/.."
S=jenkins/.secrets
mkdir -p "$S"
[ -s "$S/admin-password" ] || head -c 18 /dev/urandom | od -An -tx1 | tr -d ' \n' > "$S/admin-password"
# inside the k3d network the API server has another address than on the host
k3d kubeconfig get idea-validator \
  | sed 's#server: .*#server: https://k3d-idea-validator-server-0:6443#' > "$S/kubeconfig"

docker build -t idea-jenkins jenkins
docker rm -f idea-jenkins >/dev/null 2>&1 || true
SOCK_GID=$(MSYS_NO_PATHCONV=1 docker run --rm -v /var/run/docker.sock:/var/run/docker.sock \
  --entrypoint stat idea-jenkins -c %g /var/run/docker.sock)
HERE=$(pwd -W 2>/dev/null || pwd)
MSYS_NO_PATHCONV=1 docker run -d --name idea-jenkins --network k3d-idea-validator \
  -p 127.0.0.1:8081:8080 --group-add "$SOCK_GID" -e EXTRA_BRANCH="${EXTRA_BRANCH:-}" \
  -v idea_jenkins_home:/var/jenkins_home \
  -v /var/run/docker.sock:/var/run/docker.sock \
  -v "$HERE/$S:/run/jenkins-secrets:ro" idea-jenkins >/dev/null
# Jenkins may load its job list just before a newly added job is written; a restart makes it visible
if [ -n "${EXTRA_BRANCH:-}" ]; then
  i=0; until curl -fs -o /dev/null http://localhost:8081/login || [ $i -ge 40 ]; do i=$((i + 1)); sleep 3; done
  docker restart idea-jenkins >/dev/null
fi
echo "Jenkins: http://localhost:8081 (user admin, password in $S/admin-password)"
