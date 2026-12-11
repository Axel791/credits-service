#!/bin/sh
set -eu

# Direct image inspection (for example, "id -u") needs no deployment configuration.
if [ -z "${DEPLOYMENT_ENV:-}" ] && [ "${1:-}" != gunicorn ]; then
    exec "$@"
fi
mode=${DEPLOYMENT_ENV:-prod}
environment=${APP_ENV:?Set APP_ENV}
level=${LOG_LEVEL:?Set LOG_LEVEL}
if [ "$mode" != "$environment" ]; then
    echo "APP_ENV must match the selected deployment." >&2
    exit 1
fi
case "$mode/$level" in
    prod/INFO|prod/WARNING|prod/ERROR|local/DEBUG|local/INFO|local/WARNING|local/ERROR) ;;
    *) echo "Invalid deployment or LOG_LEVEL. DEBUG is allowed only in local." >&2; exit 1 ;;
esac

if [ "${1:-}" = gunicorn ]; then
    shift
    # The parent process must apply the same policy before loading workers and logging its config.
    if [ -n "${GUNICORN_CMD_ARGS:-}" ]; then
        echo "Configure Gunicorn through APP_PORT, WEB_CONCURRENCY and LOG_LEVEL." >&2
        exit 1
    fi
    exec gunicorn "$@" --bind "0.0.0.0:${APP_PORT:?Set APP_PORT}" --log-level "$level"
fi
exec "$@"
