#!/usr/bin/env bash
# Start the development Postgres in Docker if it isn't running, and wait until it accepts
# connections: container rovester-dev-pg on 127.0.0.1:5435 (the DATABASE_URL in .envrc), data
# kept in the volume rovester-dev-pg18. ./rovester runs this when DATABASE_URL names it.
# To start over with an empty database:
#   docker rm -f rovester-dev-pg && docker volume rm rovester-dev-pg18
set -euo pipefail

name=rovester-dev-pg volume=rovester-dev-pg18 port=5435 image=postgres:18

docker info >/dev/null 2>&1 || { echo "dev-postgres.sh: Docker isn't running." >&2; exit 1; }
[ -n "$(docker ps -q --filter "name=^${name}$")" ] && exit 0
if [ -n "$(docker ps -aq --filter "name=^${name}$")" ]; then
  docker start "$name" >/dev/null
else
  docker run -d --name "$name" --restart unless-stopped -p "127.0.0.1:$port:5432" \
    -v "$volume:/var/lib/postgresql" \
    -e POSTGRES_USER=rovester -e POSTGRES_PASSWORD=rovester -e POSTGRES_DB=rovester \
    "$image" >/dev/null
fi
# Over TCP: while the image initialises, its temporary server listens only on the socket.
for _ in $(seq 60); do
  docker exec "$name" pg_isready -q -h 127.0.0.1 -U rovester && exit 0
  sleep 0.5
done
echo "dev-postgres.sh: Postgres didn't start; its log:" >&2
docker logs "$name" >&2
exit 1
