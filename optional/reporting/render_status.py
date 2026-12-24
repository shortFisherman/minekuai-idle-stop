"""Validate and minimize the VPS report before writing it to the private repository."""

import json
import re
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

OUTPUT = Path("status.json")
MAX_AGE = timedelta(minutes=40)
UNIT_STATES = {"active", "inactive", "activating", "deactivating", "failed", "reloading", "maintenance"}
RESULTS = {"success", "exit-code", "signal", "timeout", "resources", "start-limit-hit", "protocol", "core-dump", "watchdog"}
BILLING_SOURCES = ("shutdown", "keepalive", "cold_backup")
BLOCKED_BACKUPS = {"task_id_missing", "task_not_found", "storage_unavailable"}


def timestamp(value):
    if value is None:
        return None
    parsed = datetime.fromisoformat(value)
    if parsed.tzinfo is None:
        raise ValueError("Timestamp must include a timezone")
    return parsed.isoformat(timespec="seconds")


def count(value):
    if type(value) is not int or not 0 <= value <= 1000000:
        raise ValueError("Invalid count")
    return value


def optional_count(value):
    return None if value is None else count(value)


def choice(value, values):
    return value if value in values else None


def check_boolean(value):
    if type(value) is not bool:
        raise ValueError("Invalid boolean")
    return value


def minimize_instances(rows):
    if rows is None:
        return None
    if not isinstance(rows, list):
        raise ValueError("Invalid instance summary")
    instances = []
    for row in rows:
        suffix = row["instance_suffix"]
        backup_date = row["backup_date"]
        billing = row["pending_billing"]
        if not re.fullmatch(r"[a-f0-9]{4}", suffix) or not isinstance(billing, list):
            raise ValueError("Invalid instance fields")
        instances.append({
            "instance_suffix": suffix,
            "billing_status": choice(row.get("billing_status"), {"paused", "active", "unknown"}) or "unknown",
            "billing_checked_at": timestamp(row.get("billing_checked_at")),
            "backup_date": date.fromisoformat(backup_date).isoformat() if backup_date else None,
            "backup_failed_at": timestamp(row["backup_failed_at"]),
            "backup_blocked": choice(row["backup_blocked"], BLOCKED_BACKUPS),
            "pending_billing": [source for source in BILLING_SOURCES if source in billing],
        })
    return instances


def minimize(source):
    monitor, keepalive, backup = source["monitor"], source["keepalive"], source["cold_backup"]
    check = monitor["last_game_check"]
    archive_date = backup["latest_verified_archive_date"]
    return {
        "read_at": timestamp(source["read_at"]),
        "instances": minimize_instances(source.get("instances")),
        "monitor": {
            "state": choice(monitor["state"], UNIT_STATES),
            "active_since": timestamp(monitor["active_since"]),
            "poll_seconds": count(monitor["poll_seconds"]),
            "known_instances": optional_count(monitor["known_instances"]),
            "last_game_check": None if check is None else {
                "completed_at": timestamp(check["completed_at"]),
                "probed": count(check["probed"]),
                "responses": count(check["responses"]),
                "known": count(check["known"]),
            },
        },
        "minekuai_session": choice(source["minekuai_session"], {"no_rejection_recorded", "reauthorization_needed"}),
        "keepalive": {
            "enabled": check_boolean(keepalive["enabled"]),
            "next_known_check_at": timestamp(keepalive["next_known_check_at"]),
            "has_instances_to_recheck": check_boolean(keepalive["has_instances_to_recheck"]),
        },
        "cold_backup": {
            "timer_state": choice(backup["timer_state"], UNIT_STATES),
            "last_run_result": choice(backup["last_run_result"], RESULTS),
            "next_check_at": timestamp(backup["next_check_at"]),
            "instances_with_verified_archive": count(backup["instances_with_verified_archive"]),
            "latest_verified_archive_date": date.fromisoformat(archive_date).isoformat() if archive_date else None,
            "pending_billing_cleanups": count(backup["pending_billing_cleanups"]),
        },
    }


def daily_changes(source, summary, previous):
    cutoff = datetime.fromisoformat(summary["read_at"])
    last = previous.get("summary") or {}
    previous_at = last.get("read_at")
    china = timezone(timedelta(hours=8))
    same_day = previous_at and datetime.fromisoformat(previous_at).astimezone(china).date() == cutoff.astimezone(china).date()
    if same_day and last.get("events_since"):
        previous_at = last["events_since"]
    start = datetime.fromisoformat(previous_at) if previous_at else cutoff - timedelta(days=1)
    start = max(start, cutoff - timedelta(hours=48))
    summary["events_since"] = timestamp(start.isoformat())
    summary["events"] = None
    if isinstance(source.get("events"), list):
        summary["events"] = []
        for event in source["events"]:
            at = timestamp(event["at"])
            suffix = event.get("instance_suffix")
            if event["type"] not in {"idle_stop", "billing_paused", "backup", "keepalive", "session_renewed"}:
                continue
            if suffix is not None and not re.fullmatch(r"[a-f0-9]{4}", suffix):
                continue
            if start < datetime.fromisoformat(at) <= cutoff:
                summary["events"].append({"at": at, "type": event["type"], "instance_suffix": suffix})
    summary["roster_changes"] = None
    if isinstance(last.get("instances"), list) and isinstance(summary["instances"], list):
        old = {row["instance_suffix"] for row in minimize_instances(last["instances"])}
        if same_day and last.get("roster_changes"):
            changes = last["roster_changes"]
            old = (old - set(changes["added"])) | set(changes["removed"])
        new = {row["instance_suffix"] for row in summary["instances"]}
        summary["roster_changes"] = {"added": sorted(new - old), "removed": sorted(old - new)}


def main():
    now = datetime.now(timezone.utc)
    previous_read_at = None
    previous = {}
    if OUTPUT.is_file():
        previous = json.loads(OUTPUT.read_text(encoding="utf-8"))
        previous_read_at = timestamp(previous.get("last_success_at"))
    envelope = {
        "checked_at": now.isoformat(timespec="seconds"),
        "availability": "unavailable",
        "last_success_at": previous_read_at,
        "summary": None,
    }
    if len(sys.argv) == 2:
        try:
            incoming = Path(sys.argv[1])
            if incoming.stat().st_size > 16384:
                raise ValueError("Snapshot exceeds size limit")
            source = json.loads(incoming.read_text(encoding="utf-8"))
            summary = minimize(source)
            daily_changes(source, summary, previous)
            age = now - datetime.fromisoformat(summary["read_at"])
            if age < -timedelta(minutes=2) or age > MAX_AGE:
                envelope["availability"] = "stale"
            else:
                envelope.update(availability="available", last_success_at=summary["read_at"], summary=summary)
            if previous_read_at and datetime.fromisoformat(previous_read_at) > datetime.fromisoformat(summary["read_at"]):
                raise SystemExit("Snapshot predates published summary")
        except (OSError, ValueError, TypeError, KeyError, OverflowError):
            envelope["availability"] = "invalid"
    OUTPUT.write_text(json.dumps(envelope, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("VPS report: " + envelope["availability"])


if __name__ == "__main__":
    main()
