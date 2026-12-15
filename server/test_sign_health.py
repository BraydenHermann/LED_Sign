"""Log rotation and the periodic "is the sign still replying?" check."""
import asyncio
import os
import tempfile
import time
import unittest
from unittest.mock import patch

import main


class LogRotationTests(unittest.TestCase):
    def test_rolls_over_past_the_cap(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "server.log")
            saved = (main.SafeStream.log_path, main.SafeStream.log_file)
            main.SafeStream.log_file = None
            try:
                with patch.object(main, "LOG_MAX_BYTES", 100):
                    out = main.SafeStream(None, path)
                    err = main.SafeStream(None, path)  # shares the handle, so rotation can rename
                    out.write("a" * 150)
                    err.write("next\n")
                main.SafeStream.log_file.close()
            finally:
                main.SafeStream.log_path, main.SafeStream.log_file = saved
            with open(path + ".1", encoding="utf-8") as f:
                self.assertEqual(f.read(), "a" * 150)
            with open(path, encoding="utf-8") as f:
                self.assertEqual(f.read(), "next\n")


class _Client:
    is_connected = True


class SignHealthTests(unittest.TestCase):
    def _probe(self, replies: bool, last_reply_age: float, force: bool = False):
        async def fake_read():
            if replies:
                main._last_ble_notification_monotonic = time.monotonic()
        with patch.object(main, "connected_client", _Client()), \
             patch.object(main, "connection_ready", True), \
             patch.object(main, "_last_ble_notification_monotonic", time.monotonic() - last_reply_age), \
             patch.object(main, "_ble_notifications_healthy", True), \
             patch.object(main, "_read_sign_password_state", fake_read) as read:
            asyncio.run(main._probe_sign_replies(force=force))
            return main._ble_notifications_healthy

    def test_silent_sign_is_flagged(self):
        self.assertFalse(self._probe(replies=False, last_reply_age=main.SIGN_HEALTH_INTERVAL + 1))

    def test_replying_sign_stays_healthy(self):
        self.assertTrue(self._probe(replies=True, last_reply_age=main.SIGN_HEALTH_INTERVAL + 1))

    def test_recent_reply_skips_the_probe(self):
        # No reply to the probe, but the sign answered recently, so nothing is sent or flagged.
        self.assertTrue(self._probe(replies=False, last_reply_age=5))

    def test_no_check_while_a_save_is_running(self):
        with patch.object(main, "hardware_saving", True):
            # Would be flagged silent if the probe ran; skipping leaves it healthy.
            self.assertTrue(self._probe(replies=False, last_reply_age=5, force=True))

    def test_check_after_preset_switch_ignores_recent_reply(self):
        self.assertFalse(self._probe(replies=False, last_reply_age=5, force=True))


if __name__ == "__main__":
    unittest.main()
