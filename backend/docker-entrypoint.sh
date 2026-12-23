#!/bin/sh
set -e

# Only one process prepares the database (RUN_MIGRATIONS=false for the others), so two never run
# Alembic at the same time.
if [ "${RUN_MIGRATIONS:-true}" = "true" ]; then
    echo "==> Preparing the database of this version..."
    python -m app.db.release

    # Seed initial plans and demo data if SEED_DEV_DATA flag is set
    if [ "$SEED_DEV_DATA" = "true" ] || [ "$SEED_DEV_DATA" = "1" ]; then
        echo "==> Seeding development and reference data..."
        python -m app.db.seed
    fi
elif [ "${WAIT_FOR_MIGRATIONS:-false}" = "true" ]; then
    echo "==> Waiting for the tables of this version..."
    python -m app.db.wait
fi

echo "==> Starting process: $@"
exec "$@"
