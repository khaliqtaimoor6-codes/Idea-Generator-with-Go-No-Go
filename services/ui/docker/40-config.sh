#!/bin/sh
# Writes the API address from the environment, so one image works in every cluster.
set -eu
API="${API_BASE_URL:-/api}"
case "$API" in *[\"\\<\>]*) echo "API_BASE_URL contains invalid characters" >&2; exit 1;; esac
printf 'window.APP_CONFIG = { apiBase: "%s" };\n' "$API" > /tmp/config.js
