import os
import tempfile
import unittest
from datetime import datetime, timedelta

import office


class TestOffice(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        office.LOG_FILE = os.path.join(self.tmp, "office.json")

    def test_log_and_states(self):
        office.log_event("Deepy", "Tänker", "working")
        office.log_event("Bollplank", "Klar", "done", "detalj")
        s = office.agent_states()
        self.assertEqual(s["Deepy"]["state"], "working")
        self.assertEqual(s["Bollplank"]["detail"], "detalj")
        self.assertEqual(s["Postaren"]["state"], "idle")

    def test_stale_working_becomes_idle(self):
        office.log_event("Deepy", "Tänker", "working")
        later = datetime.now() + timedelta(seconds=office.ACTIVE_SECONDS + 5)
        self.assertEqual(office.agent_states(now=later)["Deepy"]["state"], "idle")

    def test_log_is_capped_and_survives_bad_file(self):
        for i in range(office.MAX_EVENTS + 10):
            office.log_event("Deepy", str(i))
        self.assertEqual(len(office.load_events()), office.MAX_EVENTS)
        with open(office.LOG_FILE, "w") as f:
            f.write("{trasig")
        self.assertEqual(office.load_events(), [])


if __name__ == "__main__":
    unittest.main()


class TestPostFile(unittest.TestCase):
    def test_missing_file_and_not_ready(self):
        import factory
        self.assertEqual(factory.post_file("/finns/inte.mp4", "x")[0], "error")
        with tempfile.NamedTemporaryFile(suffix=".mp4") as f:
            old = {k: os.environ.pop(k, None) for k in ("TIKTOK_CLIENT_KEY", "TIKTOK_CLIENT_SECRET", "TIKTOK_POST")}
            try:
                status, msg = factory.post_file(f.name, "x")
            finally:
                for k, v in old.items():
                    if v is not None:
                        os.environ[k] = v
        self.assertEqual(status, "not_posted")
        self.assertIn("Inte redo", msg)
