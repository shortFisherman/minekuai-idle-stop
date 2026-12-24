import json
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path

from optional.reporting.check_summary import CHINA, sync


class ReportSyncTest(unittest.TestCase):
    def test_freshness_and_first_sync(self):
        now = datetime(2026, 1, 2, 14, tzinfo=CHINA)

        def snapshot(age):
            stamp = (now - timedelta(hours=age)).isoformat()
            return json.dumps(dict(checked_at=stamp, last_success_at=stamp, availability="available",
                                   summary=dict(read_at=stamp, instances=[])))

        for previous, age, expected in [(None, 1, True), (9, 9, False), (1, 2, False),
                                        (30, 1, True), (30, 10, None), (30, 30, None),
                                        (None, -1, None)]:
            with self.subTest(previous=previous, age=age), tempfile.TemporaryDirectory() as d:
                target, source = Path(d) / "status.json", Path(d) / "incoming"
                source.write_text(snapshot(age))
                if previous is not None:
                    target.write_text(snapshot(previous))
                if expected is None:
                    with self.assertRaises(ValueError):
                        sync(source, target, now)
                else:
                    self.assertIs(sync(source, target, now), expected)
                if not expected and previous is None:
                    self.assertFalse(target.exists())
                else:
                    self.assertEqual(target.read_text(), snapshot(age if expected else previous))
