import queue
import threading
import unittest
from unittest.mock import Mock, patch
import app


class ClientStart(unittest.TestCase):
    def run_card(self, confirmed):
        ui = Mock(ticket=0, validation_cancel=threading.Event(), messages=queue.Queue())
        ui.accounts.change.return_value = {'previous_pid': 123}
        with patch.object(app, 'wait_for_login', return_value=confirmed) as wait, \
             patch.object(app.subprocess, 'run') as tasks, \
             patch.object(app.os, 'startfile', create=True) as restart:
            app.App.launch_operation(ui, 'sample')
            self.assertEqual(ui.messages.get(timeout=2), ('prepared', 1, ('sample', False, False)))
            result = ui.messages.get(timeout=2)
            ui.accounts.change.assert_called_once_with('sample', False)
            wait.assert_called_once_with('sample', 123, ui.validation_cancel, timeout=12)
            tasks.assert_not_called()
            restart.assert_not_called()
            return result

    def test_unconfirmed(self):
        self.assertEqual(self.run_card(False), ('result', 1, ('sample', 'invalid', app.FAILED_LOGIN)))

    def test_confirmed(self):
        self.assertEqual(self.run_card(True)[2][1], 'success')
