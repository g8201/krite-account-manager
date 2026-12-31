"""Local account discovery tests; no Steam or authentication exchange."""
from contextlib import ExitStack
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import app
import app_en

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
            reopened = app.Accounts(self.store.root, self.store.state)
            rows = {r['steam_id']: r for r in reopened.sync()}
            self.assertTrue(rows[NEW]['pinned'])
            self.assertNotIn('group_id',rows[NEW])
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

    def test_native_action_selects_requested_account(self):
        fake = SimpleNamespace(accounts=self.store, account_rows=self.store.sync(),
                               busy=False, opening_sid=None, set_status=Mock(), launch_operation=Mock())
        with patch.object(app, 'launch_external') as launch:
            app.App.account_action(fake, NEW)
            launch.assert_not_called()
        fake.launch_operation.assert_called_once_with(sid=NEW, remove=False)

    def test_native_action_queues_requested_account_while_busy(self):
        fake = SimpleNamespace(accounts=self.store, busy=True, opening_sid=OLD,
                               set_status=Mock(), launch_operation=Mock())
        app.App.account_action(fake, NEW)
        self.assertEqual(fake.next_request, (NEW, False))
        fake.launch_operation.assert_not_called()

    def test_native_only_selection_cannot_start_token_check(self):
        fake = SimpleNamespace(token_busy=False, busy=False, opening_sid=None,
                               cancel=SimpleNamespace(is_set=lambda: False),
                               accounts=self.store, account_rows=self.store.sync())
        # There is deliberately no checker or worker on this object.
        app.App.check_tokens(fake)
        self.assertFalse(fake.token_busy)

    def test_native_switch_preserves_saved_preferences_without_token_access(self):
        from test_accounts import fixture
        for sid in (OLD, NEW):
            with self.subTest(sid=sid), fixture() as (store, registry, launch):
                doc = store.document()
                doc['users'][sid] = {'AccountName': 'regular-user', 'PersonaName': 'Native profile',
                    'RememberPassword': '1', 'AllowAutoLogin': '1', 'Custom': 'preserve'}
                store.path.write_text(app.dump_vdf(doc), encoding='utf-8')
                store.sync()
                config = store.root / 'config' / 'config.vdf'
                config.write_text(app.dump_vdf({'InstallConfigStore': {'Software': {'Valve': {
                    'Steam': {'AlwaysShowUserChooser': '1'}}}}}), encoding='utf-8')
                with patch.object(app, 'saved_token', side_effect=AssertionError('no token access')), \
                     patch.object(app, 'install_token', side_effect=AssertionError('no token import')):
                    result = store.change(sid)
                users = store.document()['users']
                self.assertEqual(result['steam_id'], sid)
                self.assertEqual(result['warning'], '')
                self.assertEqual(registry['AutoLoginUser'][0], 'regular-user')
                self.assertEqual(users[sid]['MostRecent'], '1')
                self.assertEqual(users[sid]['AutoLogin'], '1')
                self.assertEqual(users[sid]['RememberPassword'], '1')
                self.assertEqual(users[sid]['AllowAutoLogin'], '1')
                self.assertEqual(users[sid]['Custom'], 'preserve')
                for other, fields in users.items():
                    if other != sid:
                        self.assertEqual(fields['MostRecent'], '0')
                        self.assertEqual(fields['AutoLogin'], '0')
                self.assertEqual(app.branch(app.parse_vdf(config.read_text()), 'InstallConfigStore',
                    'Software', 'Valve', 'Steam')['AlwaysShowUserChooser'], '1')
                self.assertEqual(store.load()['accounts'][sid]['source'], 'steam')
                persona, _ = app.invisible_preferences(store.root, sid)
                self.assertTrue(persona.is_file())
                launch.assert_called_once()

    def test_native_switch_failure_restores_metadata_and_registry(self):
        from test_accounts import fixture
        with fixture(fail=True) as (store, registry, _):
            doc = store.document()
            doc['users'][NEW] = {'AccountName': 'regular-user', 'RememberPassword': '1'}
            store.path.write_text(app.dump_vdf(doc), encoding='utf-8')
            store.sync()
            original = store.path.read_bytes(), store.state.read_bytes(), dict(registry)
            with self.assertRaises(OSError):
                store.change(NEW)
            self.assertEqual((store.path.read_bytes(), store.state.read_bytes(), registry), original)

    def test_native_switch_does_not_invent_remembered_session(self):
        from test_accounts import fixture
        with fixture() as (store, registry, launch):
            doc = store.document()
            doc['users'][NEW] = {'AccountName': 'regular-user', 'RememberPassword': '0',
                                 'AllowAutoLogin': '0'}
            store.path.write_text(app.dump_vdf(doc), encoding='utf-8')
            store.sync()
            store.change(NEW)
            target = store.document()['users'][NEW]
            self.assertEqual(target['RememberPassword'], '0')
            self.assertEqual(target['AllowAutoLogin'], '0')
            self.assertEqual(registry['AutoLoginUser'][0], 'regular-user')
            launch.assert_called_once()

    def test_native_id_support_does_not_change_imported_token_validation(self):
        self.store.sync()
        state = self.store.load()
        state['accounts'][NEW]['source'] = 'bulk'
        self.store.save(state)
        with patch.object(app, 'saved_token') as token, patch.object(app, 'launch_external') as launch:
            with self.assertRaises(ValueError):
                self.store.change(NEW)
            token.assert_not_called()
            launch.assert_not_called()


@unittest.skipUnless(sys.platform == 'win32', 'requires Windows desktop')
class NativeHistoryUI(unittest.TestCase):
    def exercise(self, module):
        with tempfile.TemporaryDirectory() as folder, ExitStack() as stack:
            root = Path(folder)
            stack.enter_context(patch.dict(os.environ, LOCALAPPDATA=folder))
            steam = root / 'Steam'
            (steam / 'config').mkdir(parents=True)
            store = module.Accounts(steam, root / 'history.json')
            store.path.write_text(module.dump_vdf({'users': {}}), encoding='utf-8')
            stack.enter_context(patch.object(module, 'Accounts', return_value=store))
            stack.enter_context(patch.object(module, 'steam_root', return_value=steam))
            stack.enter_context(patch.object(module, 'active_session', return_value=(0, 0)))
            for obj, method in ((module.DiscordPresence, 'run'),
                                (module.App, 'check_updates'),
                                (module.App, 'request_avatar'),
                                (module.App, 'auto_restore_steam_preferences')):
                stack.enter_context(patch.object(obj, method))
            launch = stack.enter_context(patch.object(module, 'launch_external'))
            credentials = stack.enter_context(patch.object(module, 'saved_token',
                side_effect=AssertionError('native discovery must not read credentials')))
            ui = module.App()
            errors = []
            ui.report_callback_exception = lambda *args: errors.append(str(args[1]))

            def pump(predicate):
                end = time.monotonic() + 4
                while not predicate() and time.monotonic() < end:
                    ui.update()
                    time.sleep(.005)
                self.assertTrue(predicate(), errors)

            try:
                pump(lambda: ui.winfo_ismapped())
                # The official client writes a new entry after Krite starts.
                records = {NEW: {'AccountName': 'newuser', 'PersonaName': 'New profile'}}
                original = module.dump_vdf({'users': records}).encode('utf-8')
                store.path.write_bytes(original)
                ui.after_cancel(ui.accounts_refresh_job)
                ui.refresh_loop()
                pump(lambda: NEW in ui.account_list.visible)
                slot = ui.account_list.visible[NEW]
                canvas = ui.account_list.canvas
                self.assertEqual(canvas.itemcget(slot['token'], 'text'), 'Steam')
                self.assertEqual(canvas.itemcget(slot['enter'], 'text'),
                                 'Sign in' if module.LANGUAGE == 'en' else 'Войти')
                with patch.object(ui, 'launch_operation') as operation:
                    ui.account_list.invoke(NEW, 'enter')
                    operation.assert_called_once_with(sid=NEW, remove=False)
                launch.assert_not_called()
                self.assertEqual(store.path.read_bytes(), original)

                # Discovery continues while hidden, then reaches the visible list.
                ui.withdraw()
                ui.update()
                records[OLD] = {'AccountName': 'regular', 'PersonaName': 'Older profile'}
                original = module.dump_vdf({'users': records}).encode('utf-8')
                store.path.write_bytes(original)
                ui.after_cancel(ui.accounts_refresh_job)
                ui.refresh_loop()
                self.assertIn(OLD, store.load()['accounts'])
                self.assertEqual(store.path.read_bytes(), original)
                ui.deiconify()
                pump(lambda: ui.winfo_ismapped())
                ui.after_cancel(ui.accounts_refresh_job)
                ui.refresh_loop()
                pump(lambda: OLD in ui.account_list.visible)
                self.assertEqual(len(ui.account_rows), 2)
                credentials.assert_not_called()
                self.assertFalse(errors, errors)
            finally:
                ui.close()

    def test_russian(self):
        subprocess.run([sys.executable, __file__, '--exercise', 'ru'], check=True, timeout=20)

    def test_english(self):
        subprocess.run([sys.executable, __file__, '--exercise', 'en'], check=True, timeout=20)


if __name__ == '__main__':
    if len(sys.argv) == 3 and sys.argv[1] == '--exercise':
        NativeHistoryUI().exercise(app_en if sys.argv[2] == 'en' else app)
    else:
        unittest.main()
