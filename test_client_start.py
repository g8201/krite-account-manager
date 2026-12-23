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
        self.assertEqual(self.run_card(False), ('result', 1, ('sample', 'pending', app.FAILED_LOGIN)))

    def test_prompt_and_rejected_are_distinct(self):
        for message, kind in ((app.LOGIN_PROMPT, 'pending'), (app.LOGIN_REJECTED, 'invalid')):
            self.assertEqual(self.run_card(message)[2], ('sample', kind, message))
        self.assertNotEqual(app.LOGIN_PROMPT, app.LOGIN_REJECTED)

    def test_confirmed(self):
        self.assertEqual(self.run_card(True)[2][1], 'success')


class ExternalProcess(unittest.TestCase):
    def test_frozen_environment_restored_on_error(self):
        from pathlib import Path
        import os
        kernel = Mock()
        bundle = str(Path.cwd() / '_MEI123')
        keep = bundle + 'other'
        with patch.object(app.sys, 'platform', 'win32'), \
             patch.object(app.sys, 'frozen', True, create=True), \
             patch.object(app.sys, '_MEIPASS', bundle, create=True), \
             patch.object(app.ctypes, 'WinDLL', return_value=kernel, create=True), \
             patch.dict(os.environ, PATH=os.pathsep.join([bundle, os.path.join(bundle, 'lib'), keep])), \
             patch.object(app.subprocess, 'Popen', side_effect=OSError('launch failed')) as spawn:
            with self.assertRaises(OSError):
                app.launch_external(Path('Steam/steam.exe'))
            self.assertEqual(spawn.call_args.kwargs['env']['PATH'], keep)
            self.assertEqual([c.args for c in kernel.SetDllDirectoryW.call_args_list], [(None,), (bundle,)])

    @unittest.skipUnless(app.sys.platform == 'win32', 'requires Windows')
    def test_windows_child(self):
        from pathlib import Path
        import os
        import tempfile
        kernel = app.ctypes.WinDLL('kernel32')
        with tempfile.TemporaryDirectory() as bundle, \
             patch.object(app.sys, 'frozen', True, create=True), \
             patch.object(app.sys, '_MEIPASS', bundle, create=True):
            try:
                self.assertTrue(kernel.SetDllDirectoryW(bundle))
                child = app.launch_external(Path(os.environ['SystemRoot']) / 'System32' / 'where.exe', 'cmd.exe')
                self.assertEqual(child.wait(timeout=10), 0)
                directory = app.ctypes.create_unicode_buffer(32768)
                kernel.GetDllDirectoryW(len(directory), directory)
                self.assertEqual(directory.value, bundle)
            finally:
                kernel.SetDllDirectoryW(None)
