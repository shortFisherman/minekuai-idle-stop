"""Install a newer Gitee snapshot in the private GitHub checkout."""
import json
import sys
from datetime import datetime, timezone, timedelta
from pathlib import Path

CHINA = timezone(timedelta(hours=8))


def sync(incoming, target, now):
    if incoming.stat().st_size > 65536 or target.is_symlink():
        raise ValueError("Unexpected snapshot size or destination")
    raw = incoming.read_bytes()
    data = json.loads(raw)
    old = json.loads(target.read_bytes()) if target.exists() else {}
    stamp = datetime.fromisoformat(data["summary"]["read_at"])
    if (data["availability"] != "available" or stamp.tzinfo is None
            or data["summary"]["read_at"] != data["last_success_at"]
            or set(data) != {"checked_at", "availability", "last_success_at", "summary"}
            or not isinstance(data["summary"].get("instances"), list)
            or stamp > now + timedelta(minutes=2)):
        raise ValueError("Invalid Gitee snapshot")

    if old.get("last_success_at"):
        previous = datetime.fromisoformat(old["last_success_at"])
        if stamp <= previous:
            if (old.get("availability") == "available"
                    and previous.astimezone(CHINA).date() == now.astimezone(CHINA).date()):
                return False
            raise ValueError("No newer daily snapshot")
    if (now - stamp > timedelta(hours=6)
            or stamp.astimezone(CHINA).date() != now.astimezone(CHINA).date()):
        raise ValueError("Missing fresh daily snapshot")
    target.write_bytes(raw)
    return True


if __name__ == "__main__":
    changed = sync(Path(sys.argv[1]), Path("status.json"), datetime.now(CHINA))
    print("Updated" if changed else "Already synced today")
