# Developers

Python 3.12+, FastAPI under uvicorn. Docker for the development Postgres, the Postgres tests and
the image.

Dependencies are in `pyproject.toml`, locked in `uv.lock`. The scripts (`./rovester`, the test
scripts, the image) use [uv](https://docs.astral.sh/uv/). With another tool, install from
`pyproject.toml` and run `python app.py`. Plain `python` commands below run in the project's
environment.

## Running it

`./rovester` runs everything: with no arguments it starts the web app (on the first free port
from 8004, or `PORT`); anything else is a command.

    ./run-dev.sh                                  # the web app, restarting when a .py file changes
    ./rovester adduser you@example.com            # add a user or reset a password; offers an API token
    ./adduser.sh                                  # the same, prompting in a loop
    ./rovester adduser kid@example.com --guest-of you@example.com   # a guest of yours
    ./rovester token you@example.com              # a new API token (--revoke ends them all)
    ./rovester copy-db old.db --user you@example.com   # import places from an older SQLite file

There's no self-registration. Passwords are scrypt hashes; sessions last 30 days, and only the
session token's SHA-256 is stored.

Guests see their owner's plans and places (read-only), keep places of their own
(`/places/mine`), add and remove their own city pins, and write in the plans' chats.

## Configuration

All from the environment:

| Variable | Meaning |
|---|---|
| `DATABASE_URL` | Postgres (`postgresql://...`). Unset: SQLite at `DB_PATH` |
| `DB_PATH` | SQLite file (default `data/places.db`) |
| `PORT` | Port to listen on |
| `ROVESTER_DEMO` | `true`: demo mode (below) |
| `MORSOR_GUEST_KEY` | In demo mode, the key guest links are signed with |
| `ROVESTER_URL`, `ROVESTER_TOKEN` | For an assistant posting to the chat ([API](API.md)) |

To develop on Postgres instead of SQLite, set
`DATABASE_URL=postgresql://rovester:rovester@127.0.0.1:5435/rovester`: `./rovester` then starts
a local Postgres container (`./dev-postgres.sh`, data kept in a Docker volume) if it isn't
running.

## Database

The same SQL runs on SQLite and Postgres. Schema changes go in `migrations/NNN_*.sql`, applied
in order at startup and tracked in `schema_migrations`. Use `{id}` for an auto-numbered primary
key, and keep semicolons out of comments.

## Demo mode

With `ROVESTER_DEMO=true` the database is always in memory and password sign-in is off.
Visitors get in only through a signed guest link from another site,
`/login/guest?t=<payload>.<sig>`: the payload is unpadded base64url of
`{"exp": <unix seconds>, "nonce": "<random>"}`, the signature unpadded base64url of HMAC-SHA256
over it, keyed with `MORSOR_GUEST_KEY`. Each link works once, and each visitor gets a user of
their own, seeded from `demo/seed.json`. A restart forgets every visitor.

## Tests

    python -m unittest discover tests          # SQLite
    ./test-postgres.sh                         # the database tests on a throwaway Postgres (Docker)
    ./smoke-local.sh                           # build the image, sign in, check the page and API
    ./test-everything.sh [unit|postgres|smoke] # all of the above plus lint; a summary at the end

## Deploying

Production runs the Docker image with `DATABASE_URL` set to its Postgres, and `PORT`. Keep
production's credentials outside the repository.

`deploy/image.sh` releases: it refuses with uncommitted changes or unpulled commits, runs
`./test-everything.sh` (`--skip-tests` to skip), builds the image for linux/amd64, pushes it as
its version and as `latest`, tags the commit `release-v<version>`, and pushes the tag and the
branch. Set `ROVESTER_REGISTRY` to your image repository; `ROVESTER_ARCHITECTURE` and
`ROVESTER_VERSION` override the platform and version. Then redeploy wherever the image runs.
The first connection applies any new migrations.

Behind an HTTPS proxy that sends `X-Forwarded-Proto: https`, the sign-in cookie is marked Secure.
`/login` serves as a health check.
