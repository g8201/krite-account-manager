"""Launch the separate English UI against synthetic accounts on a local X display."""
import os
from pathlib import Path
import subprocess
from contextlib import ExitStack
from unittest.mock import patch


def check():
    server = subprocess.Popen(['/usr/lib/xorg/Xorg', ':95', '-config', '/etc/X11/xorg.conf',
                               '-logfile', str(Path('xorg-en-smoke.log').resolve()), '-noreset',
                               '-nolisten', 'unix', '-nolisten', 'local', '-listen', 'tcp', '-ac'],
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    root = None
    with ExitStack() as context:
        try:
            os.environ['DISPLAY'] = '127.0.0.1:95'
            from app_en import App, LANGUAGE
            from test_accounts import fixture
            store, _, _ = context.enter_context(fixture())
            context.enter_context(patch('app_en.steam_root', return_value=store.root))
            context.enter_context(patch('app_en.Accounts', return_value=store))
            context.enter_context(patch('app_en.refresh_discord_icon', side_effect=lambda value: dict(value)))
            context.enter_context(patch('token_status.Checker.check', return_value={'state':'valid','reason':'accepted'}))
            root = App()
            root.after(1200,root.quit)
            root.mainloop()
            root.update()
            root.tabs.set('Bulk import')
            root.update()
            assert root.bulk_tokens.winfo_viewable()
            assert root.bulk_save.cget('text') == 'Save batch'
            root.tabs.set('Groups')
            root.update()
            assert root.group_name.winfo_viewable()
            root.tabs.set('Accounts')
            assert LANGUAGE == 'en'
            assert root.add_button.cget('text') == 'Add account'
            assert root.enter.cget('text') == 'Sign in with token'
            root.toggle_tokenbar()
            root.update()
            assert root.paste_button.cget('text') == 'Paste'
            root.clipboard_clear()
            root.clipboard_append('english_clipboard_sample')
            with patch.object(root, 'start') as start:
                root.paste_button.invoke()
                assert root.token.get() == 'english_clipboard_sample'
                start.assert_not_called()
            root.token.delete(0, 'end')
            root.clipboard_clear()
            root.toggle_tokenbar()
            assert root.update_button.cget('text') == 'Check for updates'
            assert not hasattr(root, 'glow_slider')
            print('English GUI passed: separate language, account list and update button')
        finally:
            if root:
                root.close()
            server.terminate()
            server.wait(timeout=3)


if __name__ == '__main__':
    check()

