// Delivery pipeline (Guide 8.2): runs after merge to main (SCM polling) and nightly.
// A failed rollout or smoke test returns the cluster to the last release that passed its smoke test.
pipeline {
  agent any
  options {
    disableConcurrentBuilds()
    timestamps()
    buildDiscarder(logRotator(numToKeepStr: '30'))
  }
  triggers {
    pollSCM('H/2 * * * *')   // a GitHub webhook cannot reach a laptop
    cron('H 2 * * *')        // nightly: rebuild, deploy, full evaluation
  }
  environment {
    PUSH_REGISTRY = 'localhost:5000'                // pushed by the host's Docker daemon
    PULL_REGISTRY = 'k3d-registry.localhost:5000'   // as seen from the cluster
    KUBECONFIG = credentials('kubeconfig')          // Jenkins secret file, never in the repo
  }
  stages {
    stage('Checkout') {
      steps {
        checkout scm
        script { env.TAG = sh(script: 'git rev-parse --short=7 HEAD', returnStdout: true).trim() }
        sh 'rm -f .release.yaml'
      }
    }
    stage('Build') {
      steps { sh 'sh scripts/build_images.sh $TAG $PUSH_REGISTRY' }
    }
    stage('Push') {
      steps { sh 'sh scripts/push_images.sh $TAG $PUSH_REGISTRY' }
    }
    stage('Deploy') {
      steps {
        sh 'sh scripts/create_secrets.sh'
        sh 'sh scripts/deploy.sh $TAG $PULL_REGISTRY'
      }
      post { unsuccessful { sh 'sh scripts/rollback.sh' } }
    }
    stage('Smoke') {
      steps { sh 'sh scripts/smoke_test.sh' }
      post {
        success { sh 'sh scripts/mark_good.sh' }
        unsuccessful { sh 'sh scripts/rollback.sh' }
      }
    }
    stage('Eval') {
      when { triggeredBy 'TimerTrigger' }
      steps { sh 'sh scripts/check_eval.sh $TAG $PULL_REGISTRY' }
    }
  }
  post {
    success { echo "Deployed ${env.TAG}" }
    failure { echo 'Pipeline failed. Failures before Deploy changed nothing; a failed Deploy or Smoke was rolled back.' }
  }
}
