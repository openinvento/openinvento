#!/bin/sh
# Tests how docker/test-backend.sh picks the container engine. It uses fake engines that only
# record their name, so no container runs.
#
#   sh docker/test-container-engine.sh
set -u
cd "$(dirname "$0")/.."
SCRIPT="docker/test-backend.sh"
WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT
failures=0

# make_engine DIR NAME: a fake engine that writes its own name to $ENGINE_LOG.
make_engine() {
    mkdir -p "$1"
    printf '#!/bin/sh\necho "%s $1" >> "$ENGINE_LOG"\n' "$2" > "$1/$2"
    chmod +x "$1/$2"
}

# check NAME EXPECTED_EXIT EXPECTED_ENGINE PATH_DIRS [ENV...]
# EXPECTED_ENGINE is the engine that must be called ("-" for none).
check() {
    name="$1"; expected_exit="$2"; expected_engine="$3"; dirs="$4"; shift 4
    export ENGINE_LOG="$WORK/log"
    : > "$ENGINE_LOG"
    output="$(env -i PATH="$dirs:/usr/bin:/bin" ENGINE_LOG="$ENGINE_LOG" "$@" sh "$SCRIPT" test 2>&1)"
    code=$?
    called="$(cut -d' ' -f1 "$ENGINE_LOG" | sort -u | tr '\n' ' ' | sed 's/ $//')"
    [ -z "$called" ] && called="-"
    if [ "$code" -eq "$expected_exit" ] && [ "$called" = "$expected_engine" ]; then
        echo "ok   $name"
    else
        echo "FAIL $name (exit $code, engine $called; expected exit $expected_exit, engine $expected_engine)"
        echo "$output" | sed 's/^/     /'
        failures=$((failures + 1))
    fi
}

make_engine "$WORK/both" podman
make_engine "$WORK/both" docker
make_engine "$WORK/only-docker" docker
make_engine "$WORK/only-podman" podman
mkdir -p "$WORK/none"

check "prefers podman when both are installed" 0 podman "$WORK/both"
check "falls back to docker" 0 docker "$WORK/only-docker"
check "uses podman when only podman is installed" 0 podman "$WORK/only-podman"
check "CONTAINER_ENGINE=docker wins over podman" 0 docker "$WORK/both" CONTAINER_ENGINE=docker
check "CONTAINER_ENGINE=podman wins" 0 podman "$WORK/both" CONTAINER_ENGINE=podman
check "stops without an engine" 1 - "$WORK/none"
check "rejects an unsupported engine" 1 - "$WORK/both" CONTAINER_ENGINE=nerdctl

[ "$failures" -eq 0 ] && echo "all engine checks passed"
exit "$failures"
