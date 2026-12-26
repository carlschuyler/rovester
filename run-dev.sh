#!/usr/bin/env bash
# Run the web app for development, restarting whenever a .py file changes (a browser refresh
# shows changes in static/). On the database the environment names, as ./rovester (which starts
# the development Postgres first when DATABASE_URL names it): SQLite unless DATABASE_URL is set.
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")"
exec ./rovester serve --reload
