"""Twice-daily account check for stopped servers that are still being billed."""

import logging
import time

from backup_state import read_state, store_json
from backup_storage import BackupStorage, DEFAULT_BACKUP_ROOT
from inventory import Inventory
from minekuai import APIError, AuthError, Minekuai, RateLimitError, instance_operation_lock, online_count
from monitor import DEFAULT_AUTH, DEFAULT_CONFIG, DEFAULT_STATE, load_config

LOG = logging.getLogger("minekuai-billing")
GRACE_SECONDS = 300


def busy(directory, area, instance):
    return (
        area is None
        or (area / "billing.json").exists()
        or (directory / f"state-{instance}.json").exists()
        or "requested_at" in read_state(directory / f"keepalive-{instance}.json")
    )


def confirm_offline(api, endpoint, cycle):
    """Recheck under the instance lock after the grace period."""
    api.expected_endpoint = endpoint
    api.ensure_available()
    if online_count(*endpoint) is not None:
        return "active"
    current = api.billing_cycle()
    if current is None:
        return "paused"
    if current != cycle or api.power_state() != "offline":
        return "active"
    try:
        api.pause_billing()
    except (AuthError, RateLimitError):
        raise
    except APIError:
        LOG.warning("实例 %s：停费响应不明，重新读取计费状态", api.instance)
    if api.billing_cycle() is not None:
        raise APIError("未确认暂停计费")
    LOG.info("实例 %s：已确认停服并暂停计费", api.instance)
    return "paused"


def check_billing(account, directory, storage):
    rows, endpoints = Inventory(account, directory).refresh(reuse_addresses=True)
    checked = time.time()
    states = {}
    candidates = {}
    for instance, row in rows.items():
        try:
            cycle = account.cycle_from_record(row)
            states[instance] = "paused" if cycle is None else "active"
            if cycle is None or endpoints[instance] is None:
                continue
            with instance_operation_lock(directory, instance) as locked:
                if not locked or busy(directory, storage.area(instance), instance):
                    continue
                if account.for_instance(instance).power_state() == "offline":
                    candidates[instance] = cycle
        except (AuthError, RateLimitError):
            raise
        except (APIError, OSError, ValueError) as exc:
            LOG.warning("实例 %s：跳过计费核对，%s", instance, exc)

    # Wait once for the whole group without holding any instance locks.
    if candidates:
        LOG.info("%d 台已停服但仍在计费，5 分钟后复核", len(candidates))
        time.sleep(GRACE_SECONDS)
    for instance, cycle in candidates.items():
        try:
            with instance_operation_lock(directory, instance) as locked:
                if not locked or busy(directory, storage.area(instance), instance):
                    continue
                states[instance] = confirm_offline(account.for_instance(instance), endpoints[instance], cycle)
        except (AuthError, RateLimitError):
            raise
        except (APIError, OSError, ValueError) as exc:
            states[instance] = "unknown"
            LOG.warning("实例 %s：停费复核未完成，%s", instance, exc)
    store_json(directory / "billing-check.json", {"checked_at": checked, "states": states})
    LOG.info("计费核对完成：%d 台，%d 台暂停", len(rows), list(states.values()).count("paused"))


def main():
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    if load_config(DEFAULT_CONFIG).instance is not None:
        raise SystemExit("计费巡检仅适用于账号模式")
    directory = DEFAULT_STATE.parent
    account = Minekuai(None, DEFAULT_AUTH, state_directory=directory)
    try:
        check_billing(account, directory, BackupStorage(DEFAULT_BACKUP_ROOT))
    except AuthError as exc:
        LOG.warning("会话不可用，等待续登后复查：%s", exc)
        raise SystemExit(75) from None
    except (APIError, OSError, ValueError) as exc:
        raise SystemExit(str(exc)) from None


if __name__ == "__main__":
    main()
