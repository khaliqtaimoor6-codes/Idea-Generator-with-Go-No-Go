# Jenkins controller with the Docker CLI and kubectl (Guide 8.2). Start it with scripts/jenkins_up.sh.
FROM docker:29.10.1-cli AS dockercli

FROM jenkins/jenkins:2.580.3-lts-jdk21
USER root
COPY --from=dockercli /usr/local/bin/docker /usr/local/bin/docker
COPY --from=dockercli /usr/local/libexec/docker/cli-plugins/docker-buildx /usr/local/libexec/docker/cli-plugins/docker-buildx
# same minor version as the k3d cluster, checked against the published checksum
RUN V=v1.35.5 && cd /tmp \
 && curl -fsSLO "https://dl.k8s.io/release/$V/bin/linux/amd64/kubectl" \
 && echo "$(curl -fsSL "https://dl.k8s.io/release/$V/bin/linux/amd64/kubectl.sha256")  kubectl" | sha256sum -c - \
 && install -m 755 kubectl /usr/local/bin/kubectl && rm kubectl
USER jenkins
COPY plugins.txt /usr/share/jenkins/ref/plugins.txt
RUN jenkins-plugin-cli --plugin-file /usr/share/jenkins/ref/plugins.txt
COPY casc.yaml /usr/share/jenkins/casc.yaml
ENV CASC_JENKINS_CONFIG=/usr/share/jenkins/casc.yaml JAVA_OPTS="-Djenkins.install.runSetupWizard=false -Xmx768m"
