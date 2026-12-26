#!/usr/bin/env bash
# Add users (or reset passwords) in the configured database: Postgres when DATABASE_URL is set,
# otherwise the local SQLite file. Prompts in a loop.
set -e
cd "$(dirname "$0")"

while true; do
  read -r -p "Username or email (blank to quit): " user
  [ -z "$user" ] && break
  ./rovester adduser "$user" || true
done
