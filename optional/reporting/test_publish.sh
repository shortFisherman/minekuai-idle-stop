#!/usr/bin/env bash
# Exercise actual Git commits with local remotes instead of production SSH endpoints.
set -euo pipefail
cd -- "$(dirname -- "$0")"
d=$(mktemp -d)
trap 'rm -rf -- "$d"' EXIT
export HOME="$d" GIT_CONFIG_NOSYSTEM=1 STATE_DIRECTORY="$d" CREDENTIALS_DIRECTORY="$d"
export REPORT_REPOSITORY=example/status
unset REPORT_BACKEND
git config --global user.name Test
git config --global user.email test@example.invalid
sed -e "s|/usr/local/libexec/minekuai-report-render.py|$d/render_status.py|" \
    -e "s|/var/lib/minekuai-report/status.json|$d/source|" publish.sh > "$d/run"
cp render_status.py "$d"
python3 - <<'PY'
import json, os
from datetime import datetime, timezone
from pathlib import Path

data = dict(read_at=datetime.now(timezone.utc).isoformat(), instances=[], events=[],
            private_field="must-not-leak", minekuai_session="no_rejection_recorded",
            monitor=dict(state="active", active_since=None, poll_seconds=60,
                         known_instances=0, last_game_check=None),
            keepalive=dict(enabled=True, next_known_check_at=None, has_instances_to_recheck=False),
            cold_backup=dict(timer_state="active", last_run_result="success", next_check_at=None,
                             instances_with_verified_archive=0, latest_verified_archive_date=None,
                             pending_billing_cleanups=0))
(Path(os.environ["HOME"]) / "source").write_text(json.dumps(data))
PY
for host in ssh.github.com:443 gitee.com; do
    git init -q -b main "$d/seed-$host"
    git -C "$d/seed-$host" commit -qm init --allow-empty
    git clone -q --bare "$d/seed-$host" "$d/$host.git"
    git config --global "url.file://$d/$host.git.insteadOf" "ssh://git@$host/example/status.git"
    if [[ $host == gitee.com ]]; then export REPORT_BACKEND=gitee; fi
    bash "$d/run"
    git --git-dir="$d/$host.git" show main:status.json > "$d/summary"
    grep -q '"availability": "available"' "$d/summary"
    if grep -q must-not-leak "$d/summary"; then exit 1; fi
done
if REPORT_BACKEND=invalid bash "$d/run" 2>/dev/null; then exit 1; fi
if REPORT_REPOSITORY='bad/path/extra' bash "$d/run"; then exit 1; fi
echo 'Both transports passed'
