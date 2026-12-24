#!/usr/bin/env bash
set -euo pipefail

umask 077
backend=${REPORT_BACKEND:-github}
repo=${REPORT_REPOSITORY:?set REPORT_REPOSITORY to owner/repository}
[[ "$repo" =~ ^[a-zA-Z0-9_-][a-zA-Z0-9_.-]*/[a-zA-Z0-9_-][a-zA-Z0-9_.-]*$ && "$repo" != OWNER/REPOSITORY ]] || exit 2
case "$backend" in
    github) host=ssh.github.com:443 ;;
    gitee) host=gitee.com ;;
    *) echo "Unsupported REPORT_BACKEND" >&2; exit 2 ;;
esac
stamp="$STATE_DIRECTORY/$backend-${repo/\//+}.stamp"

now=$(TZ=Asia/Shanghai date +%F-%H%M)
last=$(cat "$stamp" 2>/dev/null || true)
case "${now:11:2}" in
    04) threshold="${now:0:10}-0230" ;;
    08|12) threshold="${now:0:10}-0530" ;;
    *) threshold="" ;;
esac
if [[ -n "$threshold" && ! "$last" < "$threshold" ]]; then
    exit 0
fi

export GIT_SSH_COMMAND="ssh -F /dev/null -o BatchMode=yes -o IdentitiesOnly=yes -o ConnectTimeout=10 -o ServerAliveInterval=5 -o ServerAliveCountMax=2 -o StrictHostKeyChecking=yes -o UserKnownHostsFile=$CREDENTIALS_DIRECTORY/known_hosts -i $CREDENTIALS_DIRECTORY/write-key"
scratch=$(mktemp -d)
trap 'rm -rf -- "$scratch"' EXIT

git clone --quiet --depth 1 --no-tags --branch main \
    "ssh://git@$host/$repo.git" "$scratch/repo"
cd "$scratch/repo"
[[ ! -L status.json ]] || exit 1

python3 -I /usr/local/libexec/minekuai-report-render.py /var/lib/minekuai-report/status.json
python3 -I -c 'import json; from pathlib import Path; raise SystemExit(json.loads(Path("status.json").read_text())["availability"] != "available")'
git add -- status.json
if git diff --cached --quiet -- status.json; then
    exit 0
fi
git -c user.name='Minekuai VPS status' -c user.email='minekuai-vps-status@users.noreply.github.com' \
    commit --quiet -m 'Update VPS status'
git push --quiet origin HEAD:main
printf '%s\n' "$now" > "$stamp"
