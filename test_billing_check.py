import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from backup_storage import BackupStorage
from billing_check import check_billing
from minekuai import APIError, Minekuai


@unittest.skipUnless(os.name == "posix", "Linux billing service")
class BillingCheckTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.directory = Path(folder.name)
        self.storage = BackupStorage(self.directory / "cold")
        self.instance = "0123abcd"
        self.account = Minekuai(None, self.directory / "auth")
        self.account.billing_instances = Mock(return_value={
            self.instance: {"timingStatus": 1, "lastStartTime": "123"},
        })
        self.api = Mock(instance=self.instance)
        self.account.for_instance = Mock(return_value=self.api)
        self.api.instance_endpoint.return_value = ("node.example.net", 25565)
        self.api.power_state.return_value = "offline"
        self.api.billing_cycle.side_effect = ["123", None]
        self.sleep = self.enterContext(patch("billing_check.time.sleep"))
        self.probe = self.enterContext(patch("billing_check.online_count", return_value=None))

    def check(self):
        check_billing(self.account, self.directory, self.storage)
        snapshot = json.loads((self.directory / "billing-check.json").read_text())
        return snapshot["states"][self.instance]

    def test_paused_uses_cached_address_and_removes_deleted_instance(self):
        self.account.billing_instances.return_value[self.instance]["timingStatus"] = 0
        roster = self.directory / "instances.json"
        roster.write_text(json.dumps({self.instance: ["node.example.net", 25565], "0123abce": None}))
        self.assertEqual(self.check(), "paused")
        self.assertEqual(list(json.loads(roster.read_text())), [self.instance])
        self.account.billing_instances.assert_called_once_with(strict=True)
        self.account.for_instance.assert_not_called()
        self.sleep.assert_not_called()

    def test_confirmed_offline_pauses_and_verifies(self):
        self.assertEqual(self.check(), "paused")
        self.sleep.assert_called_once_with(300)
        self.api.pause_billing.assert_called_once()
        self.assertEqual(self.api.billing_cycle.call_count, 2)
        self.assertEqual(self.api.power_state.call_count, 2)

    def test_restarted_during_grace_period(self):
        self.api.power_state.side_effect = ["offline", "starting"]
        self.assertEqual(self.check(), "active")
        self.api.pause_billing.assert_not_called()

    def test_new_billing_cycle_is_protected(self):
        self.api.billing_cycle.side_effect = ["456"]
        self.assertEqual(self.check(), "active")
        self.api.pause_billing.assert_not_called()

    def test_manual_pause_is_not_repeated(self):
        self.api.billing_cycle.side_effect = [None]
        self.assertEqual(self.check(), "paused")
        self.api.pause_billing.assert_not_called()

    def test_responding_game_server_is_protected_even_at_zero(self):
        self.probe.return_value = 0
        self.assertEqual(self.check(), "active")
        self.api.pause_billing.assert_not_called()

    def test_backup_started_during_wait(self):
        area = self.storage.area(self.instance)
        area.mkdir(parents=True)
        self.sleep.side_effect = lambda _: (area / "billing.json").touch()
        self.assertEqual(self.check(), "active")
        self.api.pause_billing.assert_not_called()

    def test_keepalive_has_priority(self):
        journal = self.directory / f"keepalive-{self.instance}.json"
        journal.write_text('{"requested_at": 123}')
        self.assertEqual(self.check(), "active")
        self.sleep.assert_not_called()
        self.api.pause_billing.assert_not_called()

    def test_unknown_power_does_not_authorize_pause(self):
        self.api.power_state.side_effect = APIError("unknown")
        self.assertEqual(self.check(), "active")
        self.api.pause_billing.assert_not_called()

    def test_missing_confirmation_is_reported(self):
        self.api.billing_cycle.side_effect = ["123", "123"]
        self.assertEqual(self.check(), "unknown")
        self.api.pause_billing.assert_called_once()
