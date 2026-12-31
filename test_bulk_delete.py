import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
from contextlib import ExitStack
from unittest.mock import Mock, patch

import app
import app_en
from test_accounts import A, B, fixture

C = str(int(B) + 1)


class BulkDelete(unittest.TestCase):
    def test_subset_removes_only_selected_vault_and_account_entries(self):
        with fixture() as (store, registry, launch):
            store.sync()
            vault = app.token_vault_path()
            vault.parent.mkdir(parents=True)
            vault.write_text(app.dump_vdf({'tokens': {A: {'data': 'fixture-a'}, B: {'data': 'fixture-b'}}}), encoding='utf-8')
            with patch.object(app, 'close_steam') as close:
                report = store.remove_many([A, A])
            close.assert_called_once_with(store.root / 'steam.exe')
            self.assertEqual(report['removed'], 1)
            self.assertTrue(Path(report['backup']).is_dir())
            self.assertEqual(set(store.load()['accounts']), {B})
            self.assertEqual(set(store.document()['users']), {B})
            self.assertEqual(set(app.parse_vdf(vault.read_text())['tokens']), {B})
            self.assertEqual(registry['AutoLoginUser'][0], '')
            self.assertEqual([r['steam_id'] for r in store.sync()], [B])
            launch.assert_not_called()

    def test_delete_all_preserves_games_saves(self):
        with fixture() as (store, _, launch):
            store.sync()
            game = store.root / 'userdata' / 'fixture-save.dat'
            game.parent.mkdir()
            game.write_bytes(b'preserve-game-save')
            state = store.load()
            state['groups'] = {'g': 'Fixture group'}
            store.save(state)
            with patch.object(app, 'close_steam') as close:
                self.assertEqual(store.remove_many([A, B])['removed'], 2)
            close.assert_called_once()
            self.assertEqual(store.sync(), [])
            self.assertEqual(store.load()['removed'], [A, B])
            self.assertNotIn('groups',store.load())
            self.assertEqual(game.read_bytes(), b'preserve-game-save')
            launch.assert_not_called()

    def test_empty_invalid_and_unknown_inputs_do_not_close_steam(self):
        with fixture() as (store, _, _), patch.object(app, 'close_steam') as close:
            store.sync()
            self.assertEqual(store.remove_many([]), {'removed': 0})
            for ids in ([A, 'bad'], [C], A):
                with self.assertRaises(ValueError):
                    store.remove_many(ids)
            close.assert_not_called()

    def test_failed_write_rolls_back_entire_batch(self):
        with fixture() as (store, registry, _):
            store.sync()
            before = store.path.read_bytes(), store.state.read_bytes(), dict(registry)
            write = app.atomic_write
            failed = False
            def flaky(path, data):
                nonlocal failed
                if path == store.state and not failed:
                    failed = True
                    raise OSError('fixture failure')
                write(path, data)
            with patch.object(app, 'atomic_write', side_effect=flaky):
                with self.assertRaises(OSError):
                    store.remove_many([A, B])
            self.assertEqual((store.path.read_bytes(), store.state.read_bytes(), registry), before)


@unittest.skipUnless(sys.platform == 'win32', 'requires Windows desktop')
class BulkDeleteUI(unittest.TestCase):
    def exercise(self, module):
        with tempfile.TemporaryDirectory() as temp, ExitStack() as stack:
            root = Path(temp)
            store = module.Accounts(root, root / 'accounts.json')
            rows = {sid: dict(steam_id=sid, login='fixture', name='Fixture ' + sid) for sid in (A, B, C)}
            store.save(dict(accounts=rows, removed=[]))
            for obj, method, value in ((module, 'Accounts', store), (module, 'steam_root', root),
                                       (module, 'active_session', (0, 0))):
                stack.enter_context(patch.object(obj, method, return_value=value))
            for obj, method in ((module.DiscordPresence, 'run'), (module.App, 'check_updates'),
                                (module.App, 'request_avatar'), (module.App, 'auto_restore_steam_preferences')):
                stack.enter_context(patch.object(obj, method))
            ui = module.App()
            errors = []
            ui.report_callback_exception = lambda *args: errors.append(str(args[1]))
            def pump(predicate):
                end = time.monotonic() + 4
                while not predicate() and time.monotonic() < end:
                    ui.update()
                    time.sleep(.005)
                self.assertTrue(predicate(), errors)
            def remove(ids):
                data = store.load()
                for sid in ids:
                    data['accounts'].pop(sid)
                data['removed'] = sorted(set(data['removed']) | set(ids))
                store.save(data)
                return {'removed': len(ids)}
            try:
                pump(lambda: ui.winfo_ismapped() and len(ui.account_list.visible) == 3)
                ui.account_list.invoke(A, 'row')
                ui.account_list.invoke(C, 'row')
                ui.account_list.paint()
                self.assertEqual(ui.selected_sids, {A, C})
                self.assertEqual(ui.account_list.canvas.itemcget(ui.account_list.visible[A]['select'], 'text'), '✓')
                ui.search.insert(0, B)
                ui.render_accounts()
                self.assertEqual(ui.selected_sids, {A, C})
                with patch.object(module, 'DeleteDialog', return_value=Mock(result=False)), \
                     patch.object(ui, 'wait_window'), patch.object(store, 'remove_many') as deleted:
                    ui.delete_selected_button.invoke()
                    deleted.assert_not_called()
                with patch.object(module, 'DeleteDialog', return_value=Mock(result=True)) as dialog, \
                     patch.object(ui, 'wait_window'), patch.object(store, 'remove_many', side_effect=remove) as deleted:
                    ui.delete_selected_button.invoke()
                    pump(lambda: not ui.busy)
                    self.assertEqual(set(deleted.call_args.args[0]), {A, C})
                    self.assertEqual(dialog.call_args.kwargs['count'], 2)
                self.assertEqual(set(store.load()['accounts']), {B})
                self.assertFalse(ui.selected_sids)
                # Delete all ignores the search/group filter and uses one confirmation.
                store.save(dict(accounts=rows, removed=[]))
                ui.refresh_accounts(force=True)
                with patch.object(module, 'DeleteDialog', return_value=Mock(result=True)) as dialog, \
                     patch.object(ui, 'wait_window'), patch.object(store, 'remove_many', side_effect=remove) as deleted:
                    ui.delete_all_button.invoke()
                    pump(lambda: not ui.busy)
                    self.assertEqual(set(deleted.call_args.args[0]), {A, B, C})
                    self.assertEqual(dialog.call_count, 1)
                self.assertEqual(store.sync(), [])
                self.assertFalse(errors, errors)
            finally:
                ui.close()

    def test_russian(self):
        subprocess.run([sys.executable, __file__, '--ui', 'ru'], check=True, timeout=20)

    def test_english(self):
        subprocess.run([sys.executable, __file__, '--ui', 'en'], check=True, timeout=20)


if __name__ == '__main__':
    if len(sys.argv) == 3 and sys.argv[1] == '--ui':
        BulkDeleteUI().exercise(app_en if sys.argv[2] == 'en' else app)
    else:
        unittest.main()
