from pathlib import Path
import unittest
from unittest.mock import Mock, patch
import app


class ClientStart(unittest.TestCase):
    def check_start(self, outputs, cancelled=False):
        process = Mock(returncode=7)
        process.poll.return_value = 7
        cancel = Mock()
        cancel.wait.return_value = False
        cancel.is_set.return_value = cancelled
        with patch.object(app.subprocess, 'run', side_effect=[Mock(stdout=data) for data in outputs]),                 patch.object(app.os, 'startfile', create=True) as launch:
            app.ensure_client_started(process, Path('Steam/steam.exe'), cancel)
            return launch.call_count

    def test_restart_after_early_exit(self):
        self.assertEqual(self.check_start([b'', b'"Steam.exe","21"']), 1)

    def test_handoff_or_cancel_prevents_duplicate(self):
        self.assertEqual(self.check_start([b'"steam.exe","12"']), 0)
        self.assertEqual(self.check_start([b''], True), 0)

    def test_launch_failure_has_exit_code(self):
        with self.assertRaisesRegex(ValueError, '7$'):
            self.check_start([b'', b''])
