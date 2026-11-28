# Jenkins controller with the Docker CLI and kubectl (Guide 8.2). Run with scripts in jenkins/README.md.
FROM jenkins/jenkins:2.479.2-lts-jdk17
USER root
RUN apt-get update \
 && apt-get install -y --no-install-recommends docker.io curl ca-certificates \
 && curl -fsSLo /usr/local/bin/kubectl https://dl.k8s.io/release/v1.31.3/bin/linux/amd64/kubectl \
 && chmod +x /usr/local/bin/kubectl \
 && rm -rf /var/lib/apt/lists/*
USER jenkins
