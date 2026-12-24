#!/bin/sh
set -eu
umask 027
pending=$(mktemp /var/lib/minekuai-report/.status-XXXXXX)
trap 'rm -f -- "$pending"' EXIT HUP INT TERM
/opt/minekuai-stop/venv/bin/python -B /opt/minekuai-stop/status.py > "$pending"
chgrp minekuai-report "$pending"
chmod 0640 "$pending"
mv -f -- "$pending" /var/lib/minekuai-report/status.json
