"""Windows UI checks against temporary synthetic accounts, no real Steam data."""
from contextlib import ExitStack
from pathlib import Path
import sys
import subprocess
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

import app
import app_en
import token_status

A, B, C = (str(76561198000000000 + i) for i in range(3))


@unittest.skipUnless(sys.platform == 'win32', 'requires Windows desktop')
class TokenUI(unittest.TestCase):
    def exercise(self, module):
        with tempfile.TemporaryDirectory() as folder, ExitStack() as stack:
            root = Path(folder)
            store = module.Accounts(root, root / 'accounts.json')
            store.save(dict(accounts={sid: dict(steam_id=sid, name='Fixture ' + sid, login='fixture')
                                      for sid in (A, B, C)}, removed=[]))
            for obj, method, value in ((module, 'Accounts', store), (module, 'steam_root', root),
                                       (module, 'active_session', (0, 0))):
                stack.enter_context(patch.object(obj, method, return_value=value))
            stack.enter_context(patch.object(module.DiscordPresence, 'run'))
            stack.enter_context(patch.object(module.App, 'check_updates'))
            stack.enter_context(patch.object(module.App, 'request_avatar'))
            stack.enter_context(patch.object(module.App, 'auto_restore_steam_preferences'))
            stack.enter_context(patch.object(module, 'steam_is_running', return_value=False))
            stack.enter_context(patch.object(module, 'refresh_discord_icon', side_effect=lambda value: dict(value)))
            ui = module.App()
            ui.update()
            errors = []
            ui.report_callback_exception = lambda *args: errors.append(str(args[1]))

            def pump(predicate):
                end = time.monotonic() + 4
                while not predicate() and time.monotonic() < end:
                    ui.update()
                    time.sleep(.005)
                self.assertTrue(predicate(), errors)

            try:
                pump(lambda: ui.winfo_ismapped() and len(ui.account_list.visible) == 3)
                self.assertFalse(hasattr(ui, 'ban_check'))
                expected = {A: token_status.from_result(1), B: token_status.from_result(121),
                            C: token_status.from_result(84)}
                def batch(rows, *args, **kwargs):
                    for row in rows:
                        yield row['steam_id'], expected[row['steam_id']]
                with patch.object(token_status, 'scan', side_effect=batch), \
                     patch.object(module, 'close_steam') as close:
                    ui.token_check.invoke()
                    pump(lambda: not ui.token_busy)
                    close.assert_called_once_with(store.root / 'steam.exe')
                for sid, result in expected.items():
                    self.assertEqual(store.load()['accounts'][sid]['token_status']['state'], result['state'])
                    ui.account_list.paint()
                    slot = ui.account_list.visible[sid]
                    self.assertEqual(ui.account_list.canvas.itemcget(slot['token'], 'text'),
                                     token_status.badge(result, module.LANGUAGE == 'en')[0])
                ui.token_details(B)
                self.assertIn('121', ui.toast_text[0])
                # The badge rechecks only its own account, even after virtual row reuse.
                with patch.object(token_status, 'scan', side_effect=batch) as scan:
                    ui.account_list.invoke(B, 'token')
                    pump(lambda: not ui.token_busy)
                    self.assertEqual([r['steam_id'] for r in scan.call_args.args[0]], [B])
                # Cancelled generations cannot overwrite a newer import/check.
                stale_generation = ui.token_generation
                ui.stop_token_check()
                ui.messages.put(('token_status', A, (stale_generation, token_status.from_result(121), 1, 3)))
                pump(lambda: ui.messages.empty())
                self.assertEqual(store.load()['accounts'][A]['token_status']['state'], 'valid')
                # A server throttle marks the rest unconfirmed, not invalid.
                with patch.object(token_status, 'scan', return_value=[(A, token_status.from_result(84))]):
                    ui.check_tokens()
                    pump(lambda: not ui.token_busy)
                for sid in (A, B, C):
                    self.assertEqual(store.load()['accounts'][sid]['token_status']['state'], 'unknown')
                # A failed shutdown must never send a token to Steam.
                with patch.object(module, 'close_steam', side_effect=OSError('fixture')), \
                     patch.object(token_status, 'scan') as scan:
                    ui.check_tokens()
                    pump(lambda: not ui.token_busy)
                    scan.assert_not_called()
                    self.assertFalse(ui.busy)
                    self.assertTrue(all(value.get('state') == 'unknown' for value in ui.token_results.values()))
                # Stop remains usable while a batch worker is in flight.
                def waiting(rows, load, validate, cancel, **kwargs):
                    cancel.wait(2)
                    return
                    yield
                with patch.object(token_status, 'scan', side_effect=waiting):
                    ui.check_tokens()
                    self.assertTrue(ui.token_busy)
                    ui.token_check.invoke()
                    self.assertFalse(ui.token_busy)
                    self.assertTrue(ui.token_cancel.is_set())
                self.assertFalse(errors, errors)
                # A saved result is reloaded by a new Accounts instance after restart.
                self.assertEqual(module.Accounts(root, root / 'accounts.json').load()['accounts'][A]
                                 ['token_status']['state'], 'unknown')
            finally:
                ui.close()

    def test_russian(self):
        subprocess.run([sys.executable, __file__, '--exercise', 'ru'], check=True, timeout=20)

    def test_english(self):
        subprocess.run([sys.executable, __file__, '--exercise', 'en'], check=True, timeout=20)


if __name__ == '__main__':
    if len(sys.argv) == 3 and sys.argv[1] == '--exercise':
        TokenUI().exercise(app_en if sys.argv[2] == 'en' else app)
    else:
        unittest.main()
