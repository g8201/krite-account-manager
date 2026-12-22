import base64
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import types
import unittest
from unittest.mock import patch

import app


def token(**overrides):
    def encode(data):
        return base64.urlsafe_b64encode(json.dumps(data).encode()).decode().rstrip('=')
    data = dict(iss='steam', aud=['client'], exp=time.time() + 3600, sub='76561198000000000')
    data.update(overrides)
    return encode({'alg': 'EdDSA'}) + '.' + encode(data) + '.synthetic'


class Tests(unittest.TestCase):
    def test_preparation_reports_locked_file_without_exception_payload(self):
        error = OSError('secret exception payload')
        error.winerror = 32
        error.filename = r'C:\Steam\config\loginusers.vdf'
        status = app.preparation_error(error)
        self.assertIn('файл занят', status)
        self.assertIn('loginusers.vdf', status)
        self.assertIn('32', status)
        self.assertNotIn('secret exception payload', status)

    def test_unexpected_error_does_not_expose_exception_payload(self):
        self.assertEqual(app.preparation_error(RuntimeError('secret payload')),
                         'Ошибка подготовки входа (RuntimeError)')

    def test_chooser_is_disabled_without_dropping_fields(self):
        doc = {'other': 'keep', 'nested': {'AlwaysShowUserChooser': '1', 'value': 'keep'}}
        app.disable_chooser(doc)
        self.assertEqual(doc, {'other': 'keep', 'nested': {'AlwaysShowUserChooser': '0', 'value': 'keep'}})

    def test_confirmation_stops_on_cancel(self):
        import threading
        cancel = threading.Event()
        cancel.set()
        with patch.object(app, 'active_session') as read:
            self.assertFalse(app.wait_for_login('76561198000000000', cancel=cancel))
            read.assert_not_called()
    def test_vdf(self):
        original = {'Root': {'Path': 'C:\\Steam', 'Quote': 'a"b', 'Empty': {}, 'Other': 'remain'}}
        self.assertEqual(app.parse_vdf(app.dump_vdf(original)), original)
        self.assertEqual(app.parse_vdf('// comment\n"a" "b"'), {'a': 'b'})
        for text in ('"a" {', '"a" "x" "a" "y"', '"unterminated', '}'):
            with self.assertRaises(ValueError):
                app.parse_vdf(text)

    def test_claims(self):
        self.assertEqual(app.claims(token())['sub'], '76561198000000000')
        for bad in (token(exp=0), token(exp=float('nan')), token(aud=['web']), token(sub='bad'), token(iss='other'), 'bad'):
            with self.assertRaises(ValueError):
                app.claims(bad)

    def exercise(self, fail=False, running=False):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            steam = root / 'Steam'
            steam.mkdir()
            (steam / 'steam.exe').touch()
            (steam / 'config').mkdir()
            config = steam / 'config' / 'config.vdf'
            original = app.dump_vdf({'InstallConfigStore': {'Unrelated': 'preserved'}})
            config.write_text(original)
            values = {'SteamPath': (str(steam), 1), 'AutoLoginUser': ('previous', 1)}
            class Key:
                def __enter__(self):
                    return self
                def __exit__(self, *args):
                    pass
            def query(key, name):
                if name not in values:
                    raise FileNotFoundError(name)
                return values[name]
            def delete(key, name):
                if name not in values:
                    raise FileNotFoundError(name)
                del values[name]
            registry = types.SimpleNamespace(HKEY_CURRENT_USER=1, KEY_READ=1, KEY_WRITE=2, REG_SZ=1, REG_DWORD=4,
                OpenKey=lambda *args: Key(), QueryValueEx=query, DeleteValue=delete,
                SetValueEx=lambda key, name, reserved, kind, value: values.__setitem__(name, (value, kind)))
            result = subprocess.CompletedProcess([], 0, stdout=b'"steam.exe"' if running else b'"explorer.exe"')
            with patch.dict(sys.modules, winreg=registry), patch.object(sys, 'platform', 'win32'), patch.dict(app.os.environ, LOCALAPPDATA=str(root / 'Local')), patch.object(app, 'protect', return_value='encrypted-synthetic'), patch.object(app, 'close_steam', side_effect=ValueError('simulated shutdown failure') if running else None) as shutdown, patch.object(app.subprocess, 'run', return_value=result), patch.object(app.subprocess, 'Popen', side_effect=OSError('simulated launch failure') if fail else None) as launch:
                if running:
                    with self.assertRaises(ValueError):
                        app.install_token(token(), 'my_account')
                    launch.assert_not_called()
                elif fail:
                    with self.assertRaises(OSError):
                        app.install_token(token(), 'my_account')
                    self.assertEqual(values['AutoLoginUser'], ('previous', 1))
                    self.assertNotIn('RememberPassword', values)
                    self.assertFalse((steam / 'config' / 'loginusers.vdf').exists())
                else:
                    backup = Path(app.install_token(token(), 'my_account')['backup'])
                    self.assertTrue((backup / 'restore.json').is_file())
                    self.assertEqual(app.parse_vdf(config.read_text())['InstallConfigStore']['Unrelated'], 'preserved')
                    users = app.parse_vdf((steam / 'config' / 'loginusers.vdf').read_text())['users']
                    self.assertEqual(users['76561198000000000']['AccountName'], 'my_account')
                    self.assertEqual(values['AutoLoginUser'], ('my_account', 1))
                    local = app.parse_vdf((root / 'Local' / 'Steam' / 'local.vdf').read_text())
                    self.assertIn('encrypted-synthetic', app.branch(local, 'MachineUserConfigStore', 'Software', 'Valve', 'Steam', 'ConnectCache').values())
                    launch.assert_called_once()
                shutdown.assert_called_once_with(steam / 'steam.exe')
            if fail or running:
                self.assertEqual(config.read_text(), original)

    def test_success_with_simulated_windows(self):
        self.exercise()

    def test_rollback_with_simulated_windows(self):
        self.exercise(fail=True)

    def test_failed_shutdown_does_not_modify_files(self):
        self.exercise(running=True)

    def test_shutdown_not_needed(self):
        with patch.object(app, 'steam_is_running', return_value=False), patch.object(app.subprocess, 'Popen') as launch:
            app.close_steam(Path('steam.exe'))
            launch.assert_not_called()

    def test_graceful_shutdown(self):
        with patch.object(app, 'steam_is_running', side_effect=[True, True, False]), patch.object(app.subprocess, 'Popen') as launch, patch.object(app.subprocess, 'run') as kill, patch.object(app.time, 'monotonic', side_effect=[0, 1]), patch.object(app.time, 'sleep'):
            app.close_steam(Path('steam.exe'))
            self.assertEqual(launch.call_args.args[0], ['steam.exe', '-shutdown'])
            kill.assert_not_called()

    def test_forced_shutdown_after_timeout(self):
        with patch.object(app, 'steam_is_running', side_effect=[True, True, False]), patch.object(app.subprocess, 'Popen'), patch.object(app.subprocess, 'run') as kill, patch.object(app.time, 'monotonic', side_effect=[0, 20]), patch.object(app.time, 'sleep'):
            app.close_steam(Path('steam.exe'))
            self.assertEqual(kill.call_args.args[0], ['taskkill', '/F', '/IM', 'steam.exe', '/IM', 'steamwebhelper.exe'])

    def test_shutdown_failure(self):
        with patch.object(app, 'steam_is_running', return_value=True), patch.object(app.subprocess, 'Popen'), patch.object(app.subprocess, 'run'), patch.object(app.time, 'monotonic', side_effect=[0, 20]), patch.object(app.time, 'sleep'):
            with self.assertRaises(ValueError):
                app.close_steam(Path('steam.exe'))

    def test_login_confirmation_requires_matching_account_and_live_process(self):
        sid = '76561198000000000'
        account = int(sid) & 0xffffffff
        running = subprocess.CompletedProcess([], 0, stdout=b'"steam.exe","42"')
        with patch.object(app, 'active_session', side_effect=[(0, 0), (42, account), (42, account)]), patch.object(app, 'process_is_steam', return_value=True), patch.object(app.time, 'monotonic', side_effect=[0, 1, 2, 3]), patch.object(app.time, 'sleep'):
            self.assertTrue(app.wait_for_login(sid))

    def test_old_pid_cannot_confirm_login(self):
        sid = '76561198000000000'
        with patch.object(app, 'active_session', return_value=(42, int(sid) & 0xffffffff)), patch.object(app.subprocess, 'run') as process, patch.object(app.time, 'monotonic', side_effect=[0, 1, 3]), patch.object(app.time, 'sleep'):
            self.assertFalse(app.wait_for_login(sid, previous_pid=42, timeout=2))
            process.assert_not_called()

    def test_wrong_account_cannot_confirm_login(self):
        with patch.object(app, 'active_session', return_value=(42, 123)), patch.object(app.subprocess, 'run') as process, patch.object(app.time, 'monotonic', side_effect=[0, 1, 3]), patch.object(app.time, 'sleep'):
            self.assertFalse(app.wait_for_login('76561198000000000', timeout=2))
            process.assert_not_called()


if __name__ == '__main__':
    unittest.main()
