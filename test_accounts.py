from contextlib import contextmanager
from pathlib import Path
import os
import sys
import tempfile
import types
import unittest
from unittest.mock import patch

import app

A = '76561198000000000'
B = '76561198000000001'


@contextmanager
def fixture(fail=False):
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        steam = root / 'Steam'
        (steam / 'config').mkdir(parents=True)
        (steam / 'steam.exe').touch()
        doc = {'unrelated': 'preserve', 'users': {
            A: {'AccountName': 'first', 'PersonaName': 'Первый', 'RememberPassword': '1', 'Custom': 'keep'},
            B: {'AccountName': 'second', 'PersonaName': 'Второй', 'RememberPassword': '1', 'Custom': 'also keep'}}}
        path = steam / 'config' / 'loginusers.vdf'
        path.write_text(app.dump_vdf(doc), encoding='utf-8')
        registry = {'AutoLoginUser': ('first', 1), 'RememberPassword': (1, 4)}
        class Key:
            def __enter__(self):
                return self
            def __exit__(self, *args):
                pass
        def query(key, name):
            if name not in registry:
                raise FileNotFoundError(name)
            return registry[name]
        def delete(key, name):
            if name not in registry:
                raise FileNotFoundError(name)
            del registry[name]
        fake = types.SimpleNamespace(HKEY_CURRENT_USER=1, KEY_READ=1, KEY_WRITE=2, REG_SZ=1, REG_DWORD=4,
            OpenKey=lambda *args: Key(), QueryValueEx=query, DeleteValue=delete,
            SetValueEx=lambda key, name, reserved, kind, value: registry.__setitem__(name, (value, kind)))
        with patch.dict(sys.modules, winreg=fake), patch.dict(os.environ, LOCALAPPDATA=str(root / 'Local')), patch.object(app, 'close_steam'), patch.object(app, 'active_session', return_value=(9, 0)), patch.object(app.subprocess, 'Popen', side_effect=OSError('test') if fail else None) as launch:
            store = app.Accounts(steam, root / 'accounts.json')
            yield store, registry, launch


class AccountTests(unittest.TestCase):
    def test_token_import_reuses_saved_login_and_disables_chooser(self):
        from test_app import token
        with fixture() as (store, registry, _):
            registry['SteamPath'] = (str(store.root), 1)
            with patch.object(sys, 'platform', 'win32'), patch.object(app, 'protect', return_value='encrypted'):
                app.install_token(token(sub=A), '')
            self.assertEqual(store.document()['users'][A]['AccountName'], 'first')
            self.assertEqual(registry['AutoLoginUser'][0], 'first')
            config = app.parse_vdf((store.root / 'config' / 'config.vdf').read_text())
            self.assertEqual(app.branch(config, 'InstallConfigStore', 'Software', 'Valve', 'Steam')['AlwaysShowUserChooser'], '0')
    def test_import_all_and_no_duplicates(self):
        with fixture() as (store, _, launch):
            self.assertEqual({r['steam_id'] for r in store.sync()}, {A, B})
            self.assertEqual(len(store.sync()), 2)
            launch.assert_not_called()

    def test_switch_updates_flags_and_preserves_unknown_fields(self):
        with fixture() as (store, registry, launch):
            store.sync()
            config_path=store.root/'config'/'config.vdf'
            config_path.write_text(app.dump_vdf({'InstallConfigStore':{'Software':{'Valve':{'Steam':{'AlwaysShowUserChooser':'1'}}}}}),encoding='utf-8')
            result = store.change(B)
            doc = store.document()
            self.assertEqual(doc['unrelated'], 'preserve')
            self.assertEqual(doc['users'][A]['Custom'], 'keep')
            self.assertEqual(doc['users'][A]['RememberPassword'], '1')
            self.assertEqual(doc['users'][B]['RememberPassword'], '1')
            self.assertNotIn('AllowAutoLogin',doc['users'][A])
            self.assertEqual(doc['users'][A]['AutoLogin'], '0')
            self.assertEqual(doc['users'][B]['AutoLogin'], '1')
            self.assertEqual(registry['AutoLoginUser'], ('second', 1))
            config = app.parse_vdf((store.root / 'config' / 'config.vdf').read_text())
            self.assertEqual(app.branch(config, 'InstallConfigStore', 'Software', 'Valve', 'Steam')['AlwaysShowUserChooser'], '1')
            self.assertTrue(Path(result['backup']).is_dir())
            launch.assert_called_once()

    def test_delete_persists_and_keeps_games_and_other_user(self):
        with fixture() as (store, registry, launch):
            store.sync()
            userdata = store.root / 'userdata' / '123' / 'save.dat'
            userdata.parent.mkdir(parents=True)
            userdata.write_bytes(b'keep')
            store.change(A, remove=True)
            self.assertEqual({r['steam_id'] for r in store.sync()}, {B})
            self.assertNotIn(A, store.document()['users'])
            self.assertEqual(userdata.read_bytes(), b'keep')
            self.assertEqual(registry['AutoLoginUser'], ('', 1))
            launch.assert_not_called()

    def test_history_survives_missing_login_file(self):
        with fixture() as (store, _, launch):
            store.sync()
            store.path.unlink()
            self.assertEqual(len(store.sync()), 2)
            store.change(B)
            self.assertIn(B, store.document()['users'])
            launch.assert_called_once()

    def test_launch_failure_rolls_back_files_and_registry(self):
        with fixture(fail=True) as (store, registry, _):
            store.sync()
            before = store.path.read_bytes(), store.state.read_bytes(), dict(registry)
            with self.assertRaises(OSError):
                store.change(B)
            self.assertEqual((store.path.read_bytes(), store.state.read_bytes(), registry), before)

    def test_corrupt_login_file_is_not_overwritten(self):
        with fixture() as (store, _, launch):
            store.sync()
            store.path.write_text('"users" {', encoding='utf-8')
            with self.assertRaises(ValueError):
                store.change(B)
            self.assertEqual(store.path.read_text(), '"users" {')
            launch.assert_not_called()

    def test_reboot_reappearing_entry(self):
        with fixture() as (store, _, _):
            store.sync()
            old = store.path.read_bytes()
            store.change(A, remove=True)
            store.path.write_bytes(old)
            restarted = app.Accounts(store.root, store.state)
            with patch.object(app, 'process_is_steam', return_value=False), patch.object(app, 'steam_is_running', return_value=True):
                self.assertEqual([x['steam_id'] for x in restarted.sync()], [B])
                self.assertEqual(store.path.read_bytes(), old)
            with patch.object(app, 'process_is_steam', return_value=False), patch.object(app, 'steam_is_running', return_value=False):
                self.assertEqual([x['steam_id'] for x in restarted.sync()], [B])
            self.assertEqual(set(store.document()['users']), {B})
            self.assertEqual(store.load()['removed'], [A])
            self.assertEqual(store.document()['unrelated'], 'preserve')
            store.path.write_bytes(old)
            self.assertEqual(len(restarted.sync(restore=A)), 2)
            self.assertEqual(restarted.load()['removed'], [])

    def test_skip_cleanup_if_process_check_fails(self):
        with fixture() as (store, _, _):
            store.sync()
            old = store.path.read_bytes()
            store.change(A, remove=True)
            store.path.write_bytes(old)
            with patch.object(app, 'steam_is_running', side_effect=OSError('unavailable')):
                self.assertEqual(len(store.sync()), 1)
            self.assertEqual(store.path.read_bytes(), old)

    def test_pins_survive_restart_and_metadata_sync(self):
        with fixture() as (store, _, launch):
            first, second = [x['steam_id'] for x in store.sync()]
            original = store.path.read_bytes()
            self.assertTrue(store.toggle_pin(second))
            restarted = app.Accounts(store.root, store.state)
            restarted.mark_result(second, 'success')
            self.assertEqual([x['steam_id'] for x in restarted.sync()], [second, first])
            self.assertFalse(restarted.toggle_pin(second))
            self.assertEqual([x['steam_id'] for x in restarted.sync()], [first, second])
            self.assertEqual(store.path.read_bytes(), original)
            launch.assert_not_called()

    def test_deleting_a_pin_removes_it(self):
        with fixture() as (store, _, _):
            store.sync()
            store.toggle_pin(A)
            store.change(A, remove=True)
            self.assertNotIn(A, store.load()['accounts'])
            with self.assertRaises(ValueError):
                store.toggle_pin(A)

