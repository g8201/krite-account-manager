"""Verify group avatar identity, selection, paging and layout on a Linux test display."""
import os
import subprocess
import time
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import patch


def check():
    server = subprocess.Popen(['/usr/lib/xorg/Xorg', ':96', '-config', '/etc/X11/xorg.conf',
        '-logfile', str(Path('xorg-groups.log').resolve()), '-noreset', '-nolisten', 'unix',
        '-nolisten', 'local', '-listen', 'tcp', '-ac'], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    root = None
    try:
        os.environ['DISPLAY'] = '127.0.0.1:96'
        import customtkinter as ctk
        import app
        from test_accounts import fixture, A, B
        from test_avatars import picture
        with ExitStack() as context:
            store, _, launch = context.enter_context(fixture())
            context.enter_context(patch('app.steam_root', return_value=store.root))
            context.enter_context(patch('app.Accounts', return_value=store))
            context.enter_context(patch('app.refresh_discord_icon', side_effect=lambda value: dict(value)))
            context.enter_context(patch('app.Avatars.fetch', return_value=app.decode_avatar(picture())))
            context.enter_context(patch('ban_status.public_status', return_value={'vac':False}))
            for _ in range(10):
                try:
                    root = app.App()
                    break
                except Exception:
                    time.sleep(.15)
            assert root is not None
            errors = []
            root.report_callback_exception = lambda *args: errors.append(args)
            root.tabs.set('Группы')
            root.group_name.insert(0, 'Avatar group')
            root.group_action('create')
            root.choose_group_account(A)
            root.group_action('assign')
            def run():
                end = time.monotonic() + .3
                while time.monotonic() < end:
                    root.update()
                    time.sleep(.01)
            run()
            root.tabs.set('Группы')
            run()
            assert len(root.group_avatar_labels[A]) == 2
            assert all(label.cget('image') is root.avatar_images[A] for label in root.group_avatar_labels[A])
            root.choose_group_account(B)
            assert all(frame.cget('border_color') == root.ACCENT for frame in root.group_card_frames[B])
            assert all(frame.cget('border_color') == root.EDGE for frame in root.group_card_frames[A])
            def bounds(parent):
                if isinstance(parent, ctk.CTkScrollableFrame):
                    return
                for widget in parent.winfo_children():
                    if widget.winfo_manager() == 'grid' and widget.winfo_viewable():
                        assert widget.winfo_x() >= -1, str(widget)
                        assert widget.winfo_y() >= -1, str(widget)
                        assert widget.winfo_x()+widget.winfo_width() <= parent.winfo_width()+2, str(widget)
                        assert widget.winfo_y()+widget.winfo_height() <= parent.winfo_height()+2, str(widget)
                    bounds(widget)
            for scale in (1, 1.25, 1.5, 2):
                ctk.set_widget_scaling(scale)
                ctk.set_window_scaling(scale)
                for width, height in ((900,600), (1280,800)):
                    root.geometry(f'{width}x{height}+0+0')
                    run()
                    bounds(root.tabs.tab('Группы'))
                assert all(abs(label.winfo_width() - 42*scale) <= 2 for labels in root.group_avatar_labels.values() for label in labels)
                print(f'Groups layout and avatars passed at {scale*100:g}%')
            ctk.set_widget_scaling(1)
            ctk.set_window_scaling(1)
            root.account_rows = [{'steam_id':str(int(A)+n), 'name':f'Account {n}', 'login':f'user{n}', 'group_id':''} for n in range(1000)]
            root.refresh_groups_ui()
            assert len(root.group_card_frames) <= 24
            first = set(root.group_card_frames)
            root.group_page(0, 1)
            assert not (first & set(root.group_card_frames))
            root.group_search.insert(0, 'Account 999')
            root.group_search_changed()
            assert len(root.group_card_frames) == 1
            assert not errors, errors
            launch.assert_not_called()
            print('Group avatar identity, click selection, 1000-account paging and search passed')
    finally:
        if root is not None:
            root.close()
        server.terminate()
        server.wait(timeout=3)

if __name__ == '__main__':
    check()
