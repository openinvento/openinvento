#!/bin/sh
# Runs the backend checks in a container, like the CI does.
#
#   docker/test-backend.sh              tests, ruff and bandit
#   docker/test-backend.sh test [args]  manage.py test, e.g. test inventory.tests.tests_barcodes
#   docker/test-backend.sh lint [args]  ruff check, e.g. lint inventory/views.py
#   docker/test-backend.sh security     bandit, as in .github/workflows/security.yml
#   docker/test-backend.sh coverage     manage.py test with a coverage report
#
# The container engine is taken from CONTAINER_ENGINE (podman or docker). Without it, the
# script uses podman if installed, otherwise docker.
set -eu

cd "$(dirname "$0")/.."

ENGINE="${CONTAINER_ENGINE:-}"
if [ -z "$ENGINE" ]; then
    for candidate in podman docker; do
        if command -v "$candidate" >/dev/null 2>&1; then
            ENGINE="$candidate"
            break
        fi
    done
fi
case "$ENGINE" in
    podman|docker) ;;
    "") echo "No container engine found. Install podman or docker, or set CONTAINER_ENGINE." >&2; exit 1 ;;
    *) echo "Unsupported container engine: $ENGINE (use podman or docker)." >&2; exit 1 ;;
esac


IMAGE="openinvento-backend-test"

"$ENGINE" build --quiet --file docker/backend-test.Containerfile --tag "$IMAGE" backend >/dev/null

run() {
    "$ENGINE" run --rm \
        --volume "$PWD/backend:/app:ro" \
        --env SECRET_KEY=temporary-secret-key-for-tests \
        --env OPENINVENTO_MODULES=loans \
        --env DATA_DIRECTORY=/tmp/data \
        "$IMAGE" "$@"
}

mode="${1:-all}"
[ "$#" -gt 0 ] && shift

case "$mode" in
    test) run python manage.py test "$@" ;;
    lint)
        [ "$#" -eq 0 ] && set -- .
        run ruff check --no-cache "$@"
        ;;
    security) run bandit -r . --exclude .venv,data,build ;;
    coverage)
        run sh -c 'COVERAGE_FILE=/tmp/.coverage coverage run manage.py test "$@" && COVERAGE_FILE=/tmp/.coverage coverage report' sh "$@"
        ;;
    all)
        run python manage.py test
        run ruff check --no-cache .
        run bandit -r . --exclude .venv,data,build
        ;;
    *)
        echo "Unknown mode: $mode (use test, lint, security, coverage or all)" >&2
        exit 2
        ;;
esac
