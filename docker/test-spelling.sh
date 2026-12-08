#!/bin/sh
# Runs the spelling and grammar check (LanguageTool) in containers, like the CI does.
#
#   docker/test-spelling.sh                  all checks
#   docker/test-spelling.sh -k README        pytest arguments, e.g. a single file
#
# LanguageTool runs as a local container on a private network. No text leaves the machine.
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

IMAGE="openinvento-spelling-test"
LT_IMAGE="docker.io/erikvl87/languagetool:6.8-dockerupdate-1"
LT_NAME="openinvento-lt"
NETWORK="openinvento-spelling"

cleanup() {
    "$ENGINE" rm -f "$LT_NAME" >/dev/null 2>&1 || true
    "$ENGINE" network rm "$NETWORK" >/dev/null 2>&1 || true
}
trap cleanup EXIT
cleanup

"$ENGINE" build --quiet --file docker/spelling-test.Containerfile --tag "$IMAGE" . >/dev/null
"$ENGINE" network create "$NETWORK" >/dev/null
"$ENGINE" run -d --name "$LT_NAME" --network "$NETWORK" --env Java_Xmx=1g "$LT_IMAGE" >/dev/null
"$ENGINE" run --rm \
    --network "$NETWORK" \
    --volume "$PWD:/repo:ro" \
    --env OPENINVENTO_LT_URL="http://$LT_NAME:8010" \
    --env OPENINVENTO_LT_REQUIRED=1 \
    --env OPENINVENTO_LT_TIMEOUT=180 \
    "$IMAGE" python -m pytest -p no:cacheprovider tests/test_spelling.py "$@"
