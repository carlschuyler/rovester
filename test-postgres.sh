#!/usr/bin/env bash
# Run the Postgres tests (tests/test_postgres.py) against a throwaway Postgres in Docker: starts
# it on a free local port, waits until it accepts connections, runs the tests, and removes it on
# exit.
set -euo pipefail
cd "$(dirname "$0")"
name=places-test-pg image=postgres:18
docker info >/dev/null 2>&1 || { echo "Docker isn't running." >&2; exit 1; }
docker rm -f "$name" >/dev/null 2>&1 || true  # one left from an interrupted run
trap 'docker rm -f "$name" >/dev/null 2>&1 || true' EXIT
docker run -d --name "$name" -e POSTGRES_PASSWORD=test -p 127.0.0.1::5432 "$image" >/dev/null
port=$(docker port "$name" 5432/tcp | head -1 | sed 's/.*://')
# Over TCP: while the image initialises, its temporary server listens only on the socket.
for _ in $(seq 60); do
  docker exec "$name" pg_isready -q -h 127.0.0.1 -U postgres && break
  sleep 0.5
done
docker exec "$name" pg_isready -q -h 127.0.0.1 -U postgres || { echo "Postgres didn't start." >&2; docker logs "$name" >&2; exit 1; }
TEST_DATABASE_URL="postgresql://postgres:test@127.0.0.1:$port/postgres" \
  uv run python -m unittest -v tests/test_postgres.py
