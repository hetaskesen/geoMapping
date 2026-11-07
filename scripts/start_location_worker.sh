#!/usr/bin/env bash
set -euo pipefail

: "${DATABASE_URL:?Set DATABASE_URL to a direct/session PostgreSQL connection}"
: "${OPENAI_API_KEY:?Set OPENAI_API_KEY in the worker environment}"
: "${OPENAI_MODEL:?Set OPENAI_MODEL to an account-accessible structured-output model}"
: "${GEONAMES_DATABASE:?Set GEONAMES_DATABASE to a persistent storage path}"

if [[ ! -f "$GEONAMES_DATABASE" ]]; then
  python -m location_poc.gazetteer --global --database "$GEONAMES_DATABASE"
fi
exec python scripts/location_worker.py "$@"
