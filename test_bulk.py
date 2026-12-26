"""Synthetic credentials only; never launches a real Steam client."""
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

import app
from test_app import token
from test_accounts import fixture, A, B

C = '76561198000000002'


class BulkTests(unittest.TestCase):
    def test_save_only_deduplicates_preserves_selection_and_does_not_launch(self):
        with fixture() as (store, registry, launch):
            registry['SteamPath'] = (str(store.root), 1)
            before = dict(registry)
            with patch.object(sys, 'platform', 'win32'), patch.object(app, 'protect', return_value='encrypted'), patch.object(app, 'unprotect', return_value=token(sub=C)), patch.object(app, 'close_steam') as close:
                report = app.import_tokens('\n' + token(sub=A) + '\n' + token(sub=C) + '\n' + token(sub=A) + '\nbad-token\n')
            self.assertEqual((report['saved'], report['duplicates'], report['errors']), (2, 1, 1))
            self.assertFalse(report['launched'])
            launch.assert_not_called()
            close.assert_called_once_with(store.root / 'steam.exe')
            self.assertEqual(registry, before)
            users = store.document()['users']
            self.assertEqual(users[A]['AccountName'], 'first')
            self.assertEqual(users[C]['AccountName'], 'user_' + C[-6:])
            self.assertEqual(users[C]['AutoLogin'], '0')
            self.assertEqual(users[B]['Custom'], 'also keep')
            self.assertEqual({row['steam_id'] for row in store.sync()}, {A, B, C})
            local = Path(app.os.environ.get('LOCALAPPDATA', str(store.root)))  # fixture env ended only at block exit
            cache = app.parse_vdf((local / 'Steam' / 'local.vdf').read_text())
            self.assertEqual(len(app.branch(cache, 'MachineUserConfigStore', 'Software', 'Valve', 'Steam', 'ConnectCache')), 2)
            self.assertNotIn(token(sub=A).split('.')[0], repr(report))

    def test_launch_mode_starts_once_after_all_accounts_saved(self):
        with fixture() as (store, registry, launch):
            registry['SteamPath'] = (str(store.root), 1)
            with patch.object(sys, 'platform', 'win32'), patch.object(app, 'protect', return_value='encrypted'), patch.object(app, 'unprotect', return_value=token(sub=C)):
                report = app.import_tokens(token(sub=A) + '\n' + token(sub=C), launch=True)
            self.assertEqual(report['saved'], 2)
            self.assertTrue(report['launched'])
            launch.assert_called_once()
            self.assertEqual(registry['AutoLoginUser'][0], 'user_' + C[-6:])
            self.assertEqual(store.document()['users'][C]['MostRecent'], '1')

    def test_invalid_only_never_touches_steam(self):
        with patch.object(app, 'steam_root') as root, patch.object(app, 'close_steam') as close:
            report = app.import_tokens('bad\n' + token(exp=0), launch=True)
        self.assertEqual(report['errors'], 2)
        root.assert_not_called()
        close.assert_not_called()

    def test_partial_failure_keeps_success_and_reports_no_token(self):
        with fixture() as (store, registry, launch):
            registry['SteamPath'] = (str(store.root), 1)
            with patch.object(app, 'steam_root', return_value=store.root), patch.object(app, 'install_token', side_effect=[RuntimeError('credential must not appear'), {}]):
                report = app.import_tokens(token(sub=A) + '\n' + token(sub=B))
            self.assertEqual((report['saved'], report['errors']), (1, 1))
            self.assertNotIn('credential must not appear', repr(report))
            launch.assert_not_called()

    def test_failed_launch_retains_saved_accounts(self):
        with fixture(fail=True) as (store, registry, launch):
            registry['SteamPath'] = (str(store.root), 1)
            with patch.object(sys, 'platform', 'win32'), patch.object(app, 'protect', return_value='encrypted'), patch.object(app, 'unprotect', return_value=token(sub=C)):
                report = app.import_tokens(token(sub=C), launch=True)
            self.assertEqual(report['saved'], 1)
            self.assertFalse(report['launched'])
            self.assertTrue(report['launch_error'])
            self.assertIn(C, store.document()['users'])

    def test_failed_save_rolls_back_that_account_and_continues(self):
        real_replace = app.os.replace
        with fixture() as (store, registry, launch):
            registry['SteamPath'] = (str(store.root), 1)
            count = 0
            def fail_once(source, target):
                nonlocal count
                if str(target).endswith('local.vdf'):
                    count += 1
                    if count == 1:
                        raise OSError('synthetic write failure')
                return real_replace(source, target)
            with patch.object(sys, 'platform', 'win32'), patch.object(app, 'protect', return_value='encrypted'), patch.object(app, 'unprotect', return_value=token(sub=C)), patch.object(app.os, 'replace', side_effect=fail_once):
                report = app.import_tokens(token(sub=C) + '\n' + token(sub=B))
            self.assertEqual((report['saved'], report['errors']), (1, 1))
            self.assertNotIn(C, store.document()['users'])
            self.assertIn(B, store.document()['users'])
            launch.assert_not_called()

    def test_input_limits(self):
        for value in ('  \n', 'x\n' * 1001, 'x' * (4 * 1024 * 1024 + 1)):
            with self.assertRaises(ValueError):
                app.import_tokens(value)

    def test_sync_restores_all_explicitly_reimported_accounts(self):
        with fixture() as (store, registry, launch):
            store.save({'accounts': {}, 'removed': [A, B]})
            rows = store.sync(restore=[A, B])
            self.assertEqual({row['steam_id'] for row in rows}, {A, B})
            self.assertEqual(store.load()['removed'], [])
            launch.assert_not_called()

    def test_batch_backups_remain_unique_with_coarse_windows_clock(self):
        with fixture() as (store, registry, launch):
            registry['SteamPath'] = (str(store.root), 1)
            with patch.object(sys, 'platform', 'win32'), patch.object(app, 'protect', return_value='encrypted'), patch.object(app, 'unprotect', return_value=token(sub=C)), patch.object(app.time, 'time_ns', return_value=12345):
                report = app.import_tokens(token(sub=A) + '\n' + token(sub=C), launch=True)
            self.assertEqual(report['saved'], 2, report)
            self.assertTrue(report['launched'], report)
            backups = Path(app.os.environ['LOCALAPPDATA']) / 'SteamTokenClient' / 'Backups'
            self.assertEqual(len(list(backups.iterdir())), 3)
