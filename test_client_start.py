import subprocess
import unittest
from unittest.mock import Mock, patch
import app


class ClientStart(unittest.TestCase):
    def test_running_client(self):
        process = Mock()
        process.poll.return_value = None
        with patch.object(subprocess, 'run') as tasks:
            self.assertIn('запущен', app.client_failure_status(process))
            tasks.assert_not_called()

    def test_exit_and_handoff_without_restart(self):
        process = Mock()
        process.poll.return_value = 7
        with patch.object(subprocess, 'run') as tasks, patch.object(app.os, 'startfile', create=True) as launch:
            tasks.return_value.stdout = b''
            self.assertEqual(app.client_failure_status(process), 'Steam завершился · код 7')
            tasks.return_value.stdout = b'"Steam.exe","21"'
            self.assertIn('запущен', app.client_failure_status(process))
            launch.assert_not_called()

    def test_tasklist_failure(self):
        with patch.object(subprocess, 'run', side_effect=subprocess.TimeoutExpired('tasklist', 3)):
            self.assertEqual(app.client_failure_status(Mock()), app.FAILED_LOGIN)
        self.assertEqual(app.client_failure_status(None), app.FAILED_LOGIN)
