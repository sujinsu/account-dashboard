#!/usr/bin/env sh
set -eu

REDIS_HOST="${REDIS_HOST:-localhost}"
REDIS_PORT="${REDIS_PORT:-6379}"
REDIS_DB="${REDIS_DB:-0}"

if [ -n "${REDIS_PASSWORD:-}" ]; then
  REDIS_URL="redis://:${REDIS_PASSWORD}@${REDIS_HOST}:${REDIS_PORT}/${REDIS_DB}"
else
  REDIS_URL="redis://${REDIS_HOST}:${REDIS_PORT}/${REDIS_DB}"
fi

exec rq worker --url "${REDIS_URL}" insightflow
