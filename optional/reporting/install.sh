#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "$0")"
(( EUID == 0 )) || { echo "Run as root" >&2; exit 1; }
test -x /opt/minekuai-stop/venv/bin/python
test -f /opt/minekuai-stop/status.py
for cmd in git ssh python3 systemctl; do command -v "$cmd" >/dev/null; done
getent group minekuai-report >/dev/null || groupadd --system minekuai-report
install -d -m 0700 /etc/minekuai-report
install -d -m 0750 -g minekuai-report /var/lib/minekuai-report
install -d /usr/local/libexec
install -m 0755 refresh.sh /usr/local/libexec/minekuai-report-refresh
install -m 0755 publish.sh /usr/local/libexec/minekuai-report-publish
install -m 0644 render_status.py /usr/local/libexec/minekuai-report-render.py
install -m 0644 minekuai-report{,-publish}.{service,timer} /etc/systemd/system/
systemctl daemon-reload
echo "Configure report.conf, write-key and known_hosts before enabling timers."
