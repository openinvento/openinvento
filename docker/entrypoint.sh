#!/bin/sh

set -e

try_chown() {
    chown "$@" 2>/dev/null || true
}

try_chmod() {
    chmod "$@" 2>/dev/null || true
}

if [ "$(id -u)" -eq 0 ]; then
    data_directory=${DATA_DIRECTORY:-/data}
    mkdir -p "$data_directory"
    try_chown app:app "$data_directory"
    try_chmod u+rwx "$data_directory"
    for database_file in "$data_directory"/*.sqlite3 "$data_directory"/*.sqlite3-wal "$data_directory"/*.sqlite3-shm; do
        [ -e "$database_file" ] || continue
        try_chown app:app "$database_file"
        try_chmod u+rw "$database_file"
    done
    if [ -d "$data_directory/cache" ]; then
        try_chown -R app:app "$data_directory/cache"
        try_chmod -R u+rwx "$data_directory/cache"
    fi
    chown -R app:app /tmp/nginx
    exec gosu app "$0" "$@"
fi

echo "Running database migrations..."
python manage.py migrate --noinput
python manage.py create_initial_admin

echo "Collecting static files..."
python manage.py collectstatic --noinput

echo "Configuring trusted proxy addresses..."
: > /tmp/trusted-proxies.conf
trusted_proxy_ips=${TRUSTED_PROXY_IPS:-127.0.0.1}
old_ifs=$IFS
IFS=','
for proxy_ip in $trusted_proxy_ips; do
    proxy_ip=$(printf '%s' "$proxy_ip" | tr -d '[:space:]')
    if [ -n "$proxy_ip" ]; then
        printf 'set_real_ip_from %s;\n' "$proxy_ip" >> /tmp/trusted-proxies.conf
    fi
done
IFS=$old_ifs

export DJANGO_WSGI_MODULE=openinvento.wsgi:application

echo "Starting Django..."
gunicorn \
    --bind 0.0.0.0:8000 \
    --control-socket /tmp/gunicorn.ctl \
    --workers "${GUNICORN_WORKERS:-3}" \
    --access-logfile "-" \
    --error-logfile "-" \
    "${DJANGO_WSGI_MODULE}" &
backend_pid=$!

scheduler_pid=""
case "${ENABLE_TASK_SCHEDULER:-true}" in
    1|true|TRUE|yes|YES|on|ON)
        echo "Starting the daily task scheduler..."
        python manage.py run_daily_scheduler &
        scheduler_pid=$!
        ;;
    *)
        echo "The daily task scheduler is disabled."
        ;;
esac

echo "Starting nginx..."
nginx -g "daemon off;" &
nginx_pid=$!

trap 'kill "$backend_pid" "$nginx_pid" 2>/dev/null || true; if [ -n "$scheduler_pid" ]; then kill "$scheduler_pid" 2>/dev/null || true; fi' INT TERM EXIT

status=$?
while kill -0 "$backend_pid" 2>/dev/null && kill -0 "$nginx_pid" 2>/dev/null; do
    sleep 1
done

if ! kill -0 "$backend_pid" 2>/dev/null; then
    wait "$backend_pid" || status=$?
else
    wait "$nginx_pid" || status=$?
fi

kill "$backend_pid" "$nginx_pid" 2>/dev/null || true
if [ -n "$scheduler_pid" ]; then
    kill "$scheduler_pid" 2>/dev/null || true
    wait "$scheduler_pid" 2>/dev/null || true
fi
wait "$backend_pid" "$nginx_pid" 2>/dev/null || true
exit "$status"
