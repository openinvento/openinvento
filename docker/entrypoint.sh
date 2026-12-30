#!/bin/sh

set -e

if [ "$(id -u)" -eq 0 ]; then
    data_directory=${DATA_DIRECTORY:-/data}
    mkdir -p "$data_directory"
    # Named volumes can retain ownership and modes from an earlier container image.
    # Repair the whole application data tree before dropping privileges so Django can
    # write databases, uploads, cache files, and collectstatic output consistently.
    chown -R app:app "$data_directory"
    chmod -R u+rwX "$data_directory"
    chown -R app:app /tmp/nginx
    exec gosu app "$0" "$@"
fi

echo "Configuring trusted proxy addresses..."
trusted_proxy_ips=${TRUSTED_PROXY_IPS:-127.0.0.1,::1}
# Invalid entries stop the start-up here, before migrations and static files, with a message that names the entry.
python /net_config.py trusted-proxies "$trusted_proxy_ips" > /tmp/trusted-proxies.conf
echo "Configuring network addresses..."
python /net_config.py listen > /tmp/nginx-listen.conf
python /net_config.py upstream > /tmp/nginx-upstream.conf
gunicorn_binds=$(python /net_config.py gunicorn-binds)
# Globbing is off while the list is split, because "[::1]:8000" is a valid glob pattern.
set -f
set --
for bind_address in $gunicorn_binds; do
    set -- "$@" --bind "$bind_address"
done
set +f
echo "Running database migrations..."
python manage.py migrate --noinput
python manage.py create_initial_admin

echo "Collecting static files..."
python manage.py collectstatic --noinput

export DJANGO_ASGI_MODULE=openinvento.asgi:application

echo "Starting Django..."
gunicorn \
    "$@" \
    --control-socket /tmp/gunicorn.ctl \
    --workers "${GUNICORN_WORKERS:-3}" \
    --worker-class uvicorn.workers.UvicornWorker \
    --access-logfile "-" \
    --error-logfile "-" \
    "${DJANGO_ASGI_MODULE}" &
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
