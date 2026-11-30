#!/bin/sh
# Single list of images and how to build each. Sourced by build_images.sh and push_images.sh.
# Bajwa: add your services here (name and build context) when they have a Dockerfile.
IMAGES="verdict profile orchestrator agentops gateway ideation ui evaluation"
STUBS="kb niche validators critic"

has_stubs() {  # true when all of Bajwa's stub services are in this checkout
  for s in $STUBS; do [ -f "services/$s/Dockerfile" ] || return 1; done
}
if has_stubs; then IMAGES="$IMAGES $STUBS"; fi

build_args() {  # prints "dockerfile context" for an image
  case "$1" in
    ui) echo "services/ui/Dockerfile services/ui" ;;
    evaluation) echo "jobs/evaluation/Dockerfile ." ;;
    *) echo "services/$1/Dockerfile ." ;;
  esac
}
