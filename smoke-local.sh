#!/usr/bin/env bash
# Smoke-test the working tree's image without deploying it: builds it, runs it on a scratch
# SQLite database with a throwaway user, signs in and checks that the page, its files and the
# API answer. Needs Docker.
set -euo pipefail
cd "$(dirname "$0")"

IMAGE=rovester-smoke
run=rovester-smoke-$$
jar=$(mktemp)
# shellcheck disable=SC2329  # run by the trap
cleanup() {
  docker rm -f "$run" >/dev/null 2>&1 || true
  rm -f "$jar"
}
trap cleanup EXIT

docker build --quiet -t "$IMAGE" . >/dev/null
docker run -d --name "$run" -p 127.0.0.1::8000 "$IMAGE" >/dev/null
port=$(docker port "$run" 8000/tcp | head -1 | sed 's/.*://')
base="http://127.0.0.1:$port"
up=false
for _ in $(seq 30); do
  curl -sf -o /dev/null "$base/login" && { up=true; break; }
  sleep 1
done
if [ "$up" != true ]; then
  echo "smoke-local.sh: the app didn't start; its log:" >&2
  docker logs "$run" >&2 || true
  exit 1
fi

password=$(openssl rand -hex 16)
docker exec "$run" python -c '
import sys, accounts, app, db
db.save_user(app.open_db(), "smoke", accounts.hash_password(sys.argv[1]))' "$password"

fail=0
check() {  # check PATH EXPECTED-STATUS
  local got
  got=$(curl -s -o /dev/null -w '%{http_code}' -b "$jar" "$base$1")
  if [ "$got" = "$2" ]; then echo "ok   $1 $got"; else echo "FAIL $1 $got (expected $2)"; fail=1; fi
}
check / 303  # signed out: to the sign-in page
check /api/places 401
curl -s -o /dev/null -c "$jar" --data-urlencode email=smoke --data-urlencode "password=$password" "$base/login"
for path in / /plans /places /plans/1 /plans/1/chat /terminal.css /api/me /api/places /api/conversations/current \
    /vendor/topojson-client.min.js /vendor/countries-50m.json; do
  check "$path" 200
done
exit "$fail"
