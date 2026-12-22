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
            root = App()
            root.update()
            assert LANGUAGE == 'en'
            assert root.add_button.cget('text') == '+  Add account'
            assert root.enter.cget('text') == 'Sign in with token'
            assert root.glow_slider.get() == .75
            root.glow_slider.set(.2)
            root.set_animation_level(.2)
            root.update()
            assert root.animation_target == .2
            print('English GUI passed: separate language, account list and animated glow slider')
        finally:
            if root:
                root.close()
            server.terminate()
            server.wait(timeout=3)


if __name__ == '__main__':
    check()
