#!/bin/sh
# docker-compose only (k8s uses the postgres-init ConfigMap): creates the app and kb databases.
set -eu
psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" <<SQL
CREATE USER app WITH PASSWORD '${APP_DB_PASSWORD}';
CREATE DATABASE app OWNER app;
CREATE USER kb WITH PASSWORD '${KB_DB_PASSWORD}';
CREATE DATABASE kb OWNER kb;
SQL
