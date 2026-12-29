"""Local account discovery tests; no Steam or authentication exchange."""
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import app

OLD = '76561198000000000'
NEW = '76561200123456789'
BULK = '76561200123456790'


class NativeHistoryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        root = Path(self.temp.name)
        steam = root / 'Steam'
        (steam / 'config').mkdir(parents=True)
        self.store = app.Accounts(steam, root / 'history.json')
        self.original = app.dump_vdf({'users': {
            OLD: {'AccountName': 'regular', 'PersonaName': 'First'},
            NEW: {'AccountName': 'newuser', 'PersonaName': 'Second'},
            BULK: {'AccountName': 'bulk', 'KriteSource': 'bulk'},
        }}).encode()
        self.store.path.write_bytes(self.original)

    def test_new_native_ids_persist_without_authentication(self):
        with patch.object(app, 'launch_external') as launch, patch.object(app, 'saved_token', side_effect=AssertionError('no credentials')):
            rows = {r['steam_id']: r for r in self.store.sync()}
            self.assertEqual(set(rows), {OLD, NEW})
            self.assertEqual(rows[NEW]['source'], 'steam')
            self.assertEqual(rows[OLD]['source'], 'steam')
            self.store.toggle_pin(NEW)
            group = self.store.edit_group('Native')
            self.store.assign_group(NEW, group)
            reopened = app.Accounts(self.store.root, self.store.state)
            rows = {r['steam_id']: r for r in reopened.sync()}
            self.assertTrue(rows[NEW]['pinned'])
            self.assertEqual(rows[NEW]['group_id'], group)
            self.assertEqual(self.store.path.read_bytes(), self.original)
            launch.assert_not_called()

    def test_active_native_profile_restored_but_not_stale_record(self):
        self.store.save({'accounts': {}, 'removed': [OLD, NEW]})
        with patch.object(app.sys, 'platform', 'win32'), patch.object(app, 'active_session', return_value=(99, int(NEW) & 0xffffffff)), patch.object(app, 'process_is_steam', return_value=True), patch.object(app, 'steam_is_running', return_value=True):
            rows = self.store.sync()
        self.assertEqual([r['steam_id'] for r in rows], [NEW])
        self.assertEqual(rows[0]['source'], 'steam')
        self.assertEqual(self.store.load()['removed'], [OLD])
        self.assertEqual(self.store.path.read_bytes(), self.original)

    def test_minimized_refresh_is_metadata_only(self):
        fake = SimpleNamespace(winfo_ismapped=lambda: False, busy=False,
                               accounts=self.store, after=Mock(return_value='timer'),
                               refresh_loop=Mock(), refresh_accounts=Mock())
        app.App.refresh_loop(fake)
        self.assertIn(NEW, self.store.load()['accounts'])
        fake.refresh_accounts.assert_not_called()
        fake.after.assert_called_once_with(4000, fake.refresh_loop)

    def test_native_action_opens_stock_client(self):
        fake = SimpleNamespace(accounts=self.store, account_rows=self.store.sync(),
                               busy=False, set_status=Mock(), launch_operation=Mock())
        with patch.object(app, 'launch_external') as launch:
            app.App.account_action(fake, NEW)
            launch.assert_called_once_with(self.store.root / 'steam.exe')
        fake.launch_operation.assert_not_called()

    def test_native_only_selection_cannot_start_token_check(self):
        fake = SimpleNamespace(token_busy=False, busy=False, opening_sid=None,
                               cancel=SimpleNamespace(is_set=lambda: False),
                               accounts=self.store, account_rows=self.store.sync())
        # There is deliberately no checker or worker on this object.
        app.App.check_tokens(fake)
        self.assertFalse(fake.token_busy)

    def test_native_ids_do_not_expand_legacy_sign_in(self):
        self.store.sync()
        with patch.object(app, 'launch_external') as launch:
            with self.assertRaises(ValueError):
                self.store.change(NEW)
            launch.assert_not_called()
