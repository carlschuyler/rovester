#!/usr/bin/env bash
# Run every test: unit tests and lint (unit), the database tests on Postgres (./test-postgres.sh,
# in Docker) and the image's smoke test (./smoke-local.sh, in Docker). One failing doesn't stop
# the others; a summary at the end, and exit status 1 if any failed. Arguments pick the parts
# (unit, postgres, smoke), e.g. `./test-everything.sh smoke`; none: all of them.
set -uo pipefail
cd "$(dirname "$0")" || exit

results=()
run() {  # run NAME COMMAND...: record PASS or FAIL
    local name="$1"; shift
    echo "=== $name"
    if "$@"; then results+=("PASS  $name"); else results+=("FAIL  $name"); fi
}
unit() {
    uv run python -m unittest discover tests && uvx ruff check . \
        && uvx --from shellcheck-py shellcheck ./*.sh ./rovester deploy/*.sh
}

parts=("$@")
[ ${#parts[@]} -gt 0 ] || parts=(unit postgres smoke)
for part in "${parts[@]}"; do
    case "$part" in
        unit) run unit unit ;;
        postgres) run postgres ./test-postgres.sh ;;
        smoke) run smoke ./smoke-local.sh ;;
        *) echo "Unknown part: $part (unit, postgres or smoke)" >&2; exit 2 ;;
    esac
done

echo "=== summary"
printf '%s\n' "${results[@]}"
! grep -q '^FAIL' < <(printf '%s\n' "${results[@]}")
