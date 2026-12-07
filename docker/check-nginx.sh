#!/bin/sh
# Checks docker/nginx.conf with the generated files for an IPv4 only and a dual stack host.
#
#   docker/check-nginx.sh                          uses docker, as the CI does
#   CONTAINER_ENGINE=podman docker/check-nginx.sh  uses Podman
set -eu
cd "$(dirname "$0")/.."
engine="${CONTAINER_ENGINE:-docker}"
work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT

test -f docker/nginx.conf || {
    echo "Error: docker/nginx.conf not found" >&2
    exit 1
}

check() {
    name="$1"
    ipv6="$2"
    mkdir -p "$work/$name"
    python3 - "$work/$name" "$ipv6" <<'PYTHON'
import sys
sys.path.insert(0, "docker")
import net_config

target, ipv6 = sys.argv[1], sys.argv[2] == "True"
with open(f"{target}/nginx-listen.conf", "w", encoding="ascii") as handle:
    handle.write(net_config.render_listen(ipv6))
with open(f"{target}/nginx-upstream.conf", "w", encoding="ascii") as handle:
    handle.write(net_config.render_upstream(ipv6))
with open(f"{target}/trusted-proxies.conf", "w", encoding="ascii") as handle:
    handle.write(net_config.render_trusted_proxies("127.0.0.1,::1,2001:db8::/32"))
PYTHON
    echo "Checking nginx.conf ($name)"
    "$engine" run --rm \
        -v "$PWD/docker/nginx.conf:/etc/nginx/nginx.conf:ro" \
        -v "$work/$name/nginx-listen.conf:/tmp/nginx-listen.conf:ro" \
        -v "$work/$name/nginx-upstream.conf:/tmp/nginx-upstream.conf:ro" \
        -v "$work/$name/trusted-proxies.conf:/tmp/trusted-proxies.conf:ro" \
        nginx:stable \
        sh -c 'mkdir -p /tmp/nginx/client_temp /tmp/nginx/proxy_temp /tmp/nginx/fastcgi_temp /tmp/nginx/uwsgi_temp /tmp/nginx/scgi_temp && nginx -t'
}

check ipv4 False
check dual-stack True

# The IPv6 line must be part of the dual stack variant and absent from the IPv4 variant.
grep -q '^listen \[::\]:80 default_server;$' "$work/dual-stack/nginx-listen.conf"
if grep -q '\[::\]' "$work/ipv4/nginx-listen.conf"; then
    echo "Error: the IPv4 variant must not listen on [::]" >&2
    exit 1
fi
echo "nginx.conf is valid for IPv4 and dual stack."
