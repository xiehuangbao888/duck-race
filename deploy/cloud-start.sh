#!/bin/bash
set -euo pipefail
umask 077
conf=/root/duck-race/deploy/cloud-supervisord.conf
exec 9>/root/duck-race/data/start.lock
flock -w 20 9
if supervisorctl -c "$conf" pid >/dev/null 2>&1; then
    status=$(supervisorctl -c "$conf" status duck-race || true)
    case "$status" in *STOPPED*|*EXITED*|*FATAL*) supervisorctl -c "$conf" start duck-race ;; esac
else
    /usr/bin/supervisord -c "$conf" 9>&-
fi
