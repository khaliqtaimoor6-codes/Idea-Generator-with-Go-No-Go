#!/bin/sh
# Single list of images and how to build each. Sourced by build_images.sh and push_images.sh.
# Bajwa: add your services here (name and build context) when they have a Dockerfile.
IMAGES="verdict profile orchestrator agentops gateway ui evaluation"

build_args() {  # prints "dockerfile context" for an image
  case "$1" in
    ui) echo "services/ui/Dockerfile services/ui" ;;
    evaluation) echo "jobs/evaluation/Dockerfile ." ;;
    *) echo "services/$1/Dockerfile ." ;;
  esac
}
