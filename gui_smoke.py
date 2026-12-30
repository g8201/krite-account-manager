"""Optional Linux GUI check using a local dummy X server. No Steam is launched."""
import os
from pathlib import Path
import subprocess
import time
from contextlib import ExitStack


def check():
    server = subprocess.Popen(['/usr/lib/xorg/Xorg', ':94', '-config', '/etc/X11/xorg.conf', '-logfile', str(Path('xorg-smoke.log').resolve()), '-noreset', '-nolisten', 'unix', '-nolisten', 'local', '-listen', 'tcp', '-ac'], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    root = None
    context = ExitStack()
    try:
        os.environ['DISPLAY'] = '127.0.0.1:94'
        import customtkinter as ctk
        ctk.set_widget_scaling(float(os.environ.get('KRITE_SMOKE_SCALE', '1')))
        ctk.set_window_scaling(float(os.environ.get('KRITE_SMOKE_SCALE', '1')))
        from app import App
        from test_accounts import fixture, A, B
        from unittest.mock import patch
        store, registry, launch = context.enter_context(fixture())
        store.sync()
        context.enter_context(patch('app.steam_root', return_value=store.root))
        context.enter_context(patch('app.Accounts', return_value=store))
        context.enter_context(patch('app.refresh_discord_icon', side_effect=lambda value: dict(value)))
        download = context.enter_context(patch('app.public_download'))
        def synthetic_scan(rows, *args):
            return [(row['steam_id'], {'state':'valid', 'reason':'accepted'}) for row in rows]
        context.enter_context(patch('token_status.scan', side_effect=synthetic_scan))
        from test_avatars import picture
        from app import decode_avatar
        context.enter_context(patch('app.Avatars.fetch', return_value=decode_avatar(picture())))
        for attempt in range(12):
            try:
                root = App()
                break
            except Exception:
                time.sleep(.25)
        if root is None:
            print('GUI unavailable: local X server connection failed')
            return 77
        errors = []
        root.report_callback_exception = lambda *args: errors.append(args)
        root.geometry('+0+0')
        root.update()
        root.tabs.set('Массовая загрузка')
        root.update()
        assert root.bulk_tokens.winfo_viewable()
        from types import SimpleNamespace
        paste = SimpleNamespace(state=4, keycode=86, keysym='Cyrillic_em')
        root.clipboard_clear()
        root.clipboard_append('first\nsecond')
        root.bulk_clipboard_event(paste, platform='win32')
        assert root.bulk_tokens.get('1.0', 'end-1c') == 'first\nsecond'
        root.bulk_tokens.tag_add('sel', '1.0', 'end-1c')
        root.bulk_clipboard_event(paste, platform='win32')
        assert root.bulk_tokens.get('1.0', 'end-1c') == 'first\nsecond'
        root.bulk_tokens.delete('1.0', 'end')
        assert root.bulk_mode.get() == 'save'
        root.bulk_mode.set('launch')
        assert root.bulk_mode.get() == 'launch'
        root.bulk_tokens.insert('1.0', 'synthetic input')
        report = {'rows': [(1, 'saved', A)], 'saved': 1, 'duplicates': 0, 'errors': 0,
                  'launched': False, 'launch_error': ''}
        with patch('app.import_tokens', return_value=report) as imported:
            root.start_bulk()
            deadline = time.monotonic() + 3
            while root.busy and time.monotonic() < deadline:
                root.update()
                time.sleep(.02)
            assert not root.busy
            imported.assert_called_once()
            assert imported.call_args.kwargs['launch'] is True
        assert root.bulk_tokens.get('1.0', 'end-1c') == ''
        assert 'Сохранено: 1' in root.bulk_result.get('1.0', 'end-1c')
        launch.assert_not_called()
        root.tabs.set('Аккаунты')
        root.update()
        root.tabs.set('Группы')
        root.update()
        root.group_name.insert(0, 'Smoke group')
        root.group_action('create')
        assert root.group_pick.get() == 'Smoke group'
        root.group_account.set(next(key for key, value in root.group_accounts.items() if value == A))
        root.group_action('assign')
        root.group_filter.set('Smoke group')
        root.render_accounts()
        assert [row['steam_id'] for row in root.shown_rows] == [A]
        root.group_name.delete(0, 'end')
        root.group_name.insert(0, 'Renamed group')
        root.group_action('rename')
        assert root.group_pick.get() == 'Renamed group'
        root.group_action('delete')
        assert store.load()['groups'] == {}
        root.group_filter.set('Все группы')
        root.render_accounts()
        root.tabs.set('Аккаунты')
        root.update()
        initial_phase = root.phase
        end = time.monotonic() + .6
        while time.monotonic() < end:
            root.update()
            time.sleep(.02)
        assert root.phase > initial_phase
        assert not root.token_busy and not root.token_results and not download.called
        root.token_check.invoke()
        end = time.monotonic() + 2
        while root.token_busy and time.monotonic() < end:
            root.update()
        assert not root.token_busy and set(root.token_results) == {A,B}
        assert all(b.cget('text') == 'Валид' for b in root.token_buttons.values())
        root.refresh_accounts()
        download.assert_not_called()
        def bounds(parent):
            for widget in parent.winfo_children():
                if widget.winfo_manager() in ('grid', 'pack'):
                    if not widget.winfo_viewable():
                        continue
                    assert widget.winfo_y() >= 0, str(widget)
                    assert widget.winfo_y() + widget.winfo_height() <= parent.winfo_height() + 2, str(widget)
                bounds(widget)
        bounds(root)
        root.tabs.set('Массовая загрузка')
        root.geometry('900x600+0+0')
        root.update()
        bounds(root)
        root.tabs.set('Аккаунты')
        root.geometry('1080x720+0+0')
        root.update()
        time.sleep(.15)
        root.update()
        root.tabs.set('Аккаунты')
        root.update()
        assert not hasattr(root, 'login')
        assert not hasattr(root, 'show_token')
        root.toggle_tokenbar()
        root.update()
        assert root.token.winfo_viewable()
        assert root.token.cget('show') == ''
        assert not hasattr(root, 'rail')
        assert not hasattr(root, 'progress')
        from types import SimpleNamespace
        root.token.focus_force()
        root.update()
        root.clipboard_clear()
        root.clipboard_append('clipboard_test_123')
        russian_paste = SimpleNamespace(state=4, keycode=86, keysym='Cyrillic_em')
        assert root.clipboard_event(russian_paste, root.token, platform='win32') == 'break'
        assert root.token.get() == 'clipboard_test_123'
        root.token.select_range(0, 'end')
        root.clipboard_event(russian_paste, root.token, platform='win32')
        assert root.token.get() == 'clipboard_test_123', 'Paste duplicated the selected token'
        root.token.delete(0, 'end')
        root.token._entry.event_generate('<Control-KeyPress-v>', state=4)
        root.update()
        assert root.token.get() == 'clipboard_test_123', 'Native Tk shortcut pasted incorrectly'
        assert root.paste_button.winfo_viewable()
        assert root.paste_button.cget('text') == 'Вставить'
        root.clipboard_clear()
        root.clipboard_append('button_test_123')
        with patch.object(root, 'start') as start:
            root.paste_button.invoke()
            root.paste_button.invoke()
            root.update()
            assert root.token.get() == 'button_test_123'
            start.assert_not_called()
        root.clipboard_clear()
        root.paste_button.invoke()
        assert root.token.get() == 'button_test_123'
        root.token.delete(0, 'end')
        bounds(root)
        assert len(root.account_rows) == 2
        # Exercise the actual nested widgets, including CTk's internal canvas.
        root.tiles[A].update_idletasks()
        tile = root.tiles[A]
        for widget in (root.avatar_labels[A], *root.account_labels[A],
                       *(tile.grid_slaves(row=0, column=i)[0] for i in (3, 4, 5))):
            widget.event_generate('<Motion>', warp=True, x=widget.winfo_width()//2, y=widget.winfo_height()//2)
            root.update()
            root.update()
            assert root.hovered_tile() is tile, str(widget)
        tile = root.tiles[A]
        before_pin = root.status.cget('text')
        original = dict(root.tiles)
        start_y = tile.winfo_y()
        tile.grid_slaves(row=0, column=4)[0].invoke()
        root.update()
        assert root.status.cget('text') == before_pin
        assert next(iter(root.tiles)) == A and store.load()['accounts'][A]['pinned']
        positions = [tile.winfo_y()]
        end = time.monotonic() + 1
        while root.pin_motion and time.monotonic() < end:
            root.update()
            positions.append(tile.winfo_y())
            time.sleep(.01)
        assert not root.pin_motion and root.tiles == original
        assert len(set(positions)) == 1 and tile.winfo_y() < start_y, positions
        assert positions == sorted(positions, reverse=True), positions
        root.pin_filter.invoke()
        assert list(root.tiles) == [A]
        with patch.object(root, 'render_accounts', side_effect=AssertionError('last pin triggered rebuild')):
            root.tiles[A].grid_slaves(row=0, column=4)[0].invoke()
        assert root.status.cget('text') == before_pin
        assert not root.tiles
        root.pin_filter.invoke()
        root.update()
        assert len(root.tiles) == 2
        root.search.insert(0, 'second')
        root.render_accounts()
        assert root.account_count.cget('text').startswith('1 /')
        root.search.delete(0, 'end')
        root.render_accounts()
        root.start()
        assert 'некорректен' in root.status.cget('text')
        assert not root.busy
        root.update()
        assert root.toast.winfo_viewable(), 'Desktop notification did not appear'
        assert root.toast_title.cget('text') == 'Ошибка входа'
        width, height, right_x, top_y = root.toast_geometry
        assert right_x + width <= root.winfo_screenwidth()
        assert top_y >= 0
        assert root.toast_detail.winfo_y() + root.toast_detail.winfo_height() <= height
        assert not hasattr(root, 'glow_slider')
        assert root.update_button.cget('text') == 'Проверить обновления'
        root.set_status('Подготавливаю вход…', 'progress')
        assert all(root.toast_track.type(item) != 'oval' for item in root.toast_track.find_all())
        def strip_colors():
            w, h = root.strip_mask.size
            return tuple(root.tk.call(str(root.strip_photo), 'get', w * i // 4, h // 2) for i in (1, 2, 3))
        start_color = strip_colors()
        lights = {root.light_level}
        end = time.monotonic() + .2
        while time.monotonic() < end:
            root.update()
            time.sleep(.01)
            lights.add(root.light_level)
        assert len(lights)>1
        assert strip_colors() != start_color, 'Notification gradient did not animate'
        from app import LOGIN_PROMPT
        root.set_status(LOGIN_PROMPT, 'pending')
        root.update()
        assert root.toast_title.cget('text') == 'Вход в Steam'
        assert root.toast_detail.cget('text') == LOGIN_PROMPT
        assert root.toast_until is not None
        with patch('update_client.available_release', return_value=None) as lookup:
            root.update_action()
            deadline = time.monotonic() + 2
            while root.update_checking and time.monotonic() < deadline:
                root.update()
                time.sleep(.01)
            assert not root.update_checking
            assert root.status.cget('text') == 'Обновлений нет'
            assert root.update_button.cget('state') == 'normal'
            root.update_action()
            lookup.assert_called_once()
        import threading
        gate_download = threading.Event()
        root.last_checked = -100.
        with patch('update_client.available_release', return_value=('v9.0.0', 'url', 'hash')), patch(
                'update_client.download_verified', side_effect=lambda release: gate_download.wait(3) and Path('sample')):
            root.update_action()
            deadline = time.monotonic() + 2
            while root.update_checking and time.monotonic() < deadline:
                root.update()
                time.sleep(.01)
            assert root.update_downloading and 'Загрузка' in root.update_button.cget('text')
            gate_download.set()
            while root.update_downloading and time.monotonic() < deadline:
                root.update()
                time.sleep(.01)
            assert root.update_ready == Path('sample')
        root.update_ready = None
        root.set_status('Готов к входу')
        from unittest.mock import patch
        from test_app import token
        for confirmed, expected in ((True, 'Успешный вход'), (False, 'Steam не подтвердил вход')):
            root.token.delete(0, 'end')
            root.token.insert(0, token())
            with patch('app.install_token', return_value={'steam_id': '76561198000000000', 'previous_pid': 0}), patch('app.wait_for_login', return_value=confirmed):
                root.start()
                deadline = time.monotonic() + 3
                while (root.busy or expected not in root.status.cget('text')) and time.monotonic() < deadline:
                    root.update()
                    time.sleep(.02)
                assert not root.busy
                assert expected in root.status.cget('text'), root.status.cget('text')
                if confirmed:
                    assert root.toast_detail.cget('text') == 'Первый'
                    assert root.toast_avatar.cget('image') is root.avatar_images[A]
                else:
                    assert root.toast_detail.cget('text') == root.status.cget('text')[:180]
                    assert root.toast_avatar.cget('image') is root.brand_image
                assert root.toast_title.cget('text') == ('Успешный вход в аккаунт' if confirmed else 'Вход в Steam')
                assert root.enter.cget('state') == 'normal'
                if not confirmed:
                    assert store.load()['accounts'][A]['result'] == 'pending'
        root.token.delete(0, 'end')
        root.token.insert(0, token())
        with patch('app.install_token', side_effect=ValueError('Тестовая ошибка')):
            root.start()
            deadline = time.monotonic() + 3
            while (root.busy or 'Тестовая ошибка' not in root.status.cget('text')) and time.monotonic() < deadline:
                root.update()
                time.sleep(.02)
            assert 'Тестовая ошибка' in root.status.cget('text')
            assert not root.busy
        root.token.delete(0, 'end')
        root.set_status('Готов к входу')
        import threading
        checks = []
        def pump(predicate):
            deadline = time.monotonic() + 8
            while not predicate() and time.monotonic() < deadline:
                root.update()
                time.sleep(.01)
            if not predicate():
                import faulthandler
                faulthandler.dump_traceback()
            assert predicate(), (root.busy, root.status.cget('text'), root.ticket, root.next_request)
        # The Steam form can briefly appear while an existing session opens.
        with patch('app.LoginWindowWatch') as watch, patch('app.process_is_steam', return_value=True), \
             patch('app.active_session', return_value=(42, int(A) & 0xffffffff)), \
             patch.object(store, 'change', return_value={'previous_pid': 9}), \
             patch.object(root, 'set_status', wraps=root.set_status) as statuses:
            watch.return_value.detected.return_value = True
            watch.return_value.rejected.return_value = False
            root.account_action(A)
            pump(lambda: root.opening_sid is None)
            assert root.status_kind == 'success' and root.toast_title.cget('text') == 'Успешный вход в аккаунт'
            assert store.load()['accounts'][A]['result'] == 'success'
            assert all(call.args[1] not in ('invalid', 'error') for call in statuses.call_args_list if len(call.args) > 1)
        def waiting(sid, previous, cancel, timeout=12):
            checks.append((sid, cancel))
            if sid == A:
                cancel.wait(2)
                return False
            return True
        with patch('app.wait_for_login', side_effect=waiting):
            root.geometry('1500x840')
            root.update()
            button = root.tiles[A].grid_slaves(row=0, column=3)[0]
            assert button.winfo_viewable()
            launch.reset_mock()
            button._canvas.event_generate('<Button-1>', x=8, y=8)
            pump(lambda: bool(checks) and not root.busy)
            assert checks[0][0] == A
            launch.assert_called_once_with([str(store.root / 'steam.exe')], cwd=store.root)
            root.geometry('900x600')
            root.update()
            ticket_before_repeat = root.ticket
            button.invoke()
            assert root.ticket == ticket_before_repeat, 'Repeated click restarted Steam during sign-in'
            old_ticket = root.ticket
            root.account_action(B)
            pump(lambda: not root.busy and 'Успешный вход' in root.status.cget('text'))
            assert root.toast_detail.cget('text') == 'Второй'
            assert root.toast_avatar.cget('image') is root.avatar_images[B]
            root.messages.put(('avatar', A, decode_avatar(picture())))
            pump(lambda: root.messages.empty())
            assert root.toast_avatar.cget('image') is root.avatar_images[B]
            assert checks[0][1].is_set(), 'Previous validation was not cancelled'
            assert root.ticket > old_ticket
            root.messages.put(('result', old_ticket, (A, 'invalid', 'STALE RESULT')))
            end = time.monotonic() + .1
            while time.monotonic() < end:
                root.update()
                time.sleep(.01)
            assert 'STALE' not in root.status.cget('text')
        original_change = store.change
        gate = threading.Event()
        changes = []
        active_changes = [0]
        peak = [0]
        def slow_change(sid, remove=False):
            active_changes[0] += 1
            peak[0] = max(peak[0], active_changes[0])
            changes.append(sid)
            try:
                if len(changes) == 1:
                    gate.wait(1)
                return original_change(sid, remove)
            finally:
                active_changes[0] -= 1
        with patch.object(store, 'change', side_effect=slow_change), patch('app.wait_for_login', return_value=True):
            root.account_action(A)
            root.account_action(B)
            assert root.next_request == (B, False)
            gate.set()
            pump(lambda: changes == [A, B] and not root.busy and 'Успешный вход' in root.status.cget('text'))
            assert peak[0] == 1, 'Concurrent Steam configuration writes'
        with patch('app.wait_for_login', return_value=True):
            root.account_action(B)
            deadline = time.monotonic() + 3
            while (root.busy or 'Успешный вход' not in root.status.cget('text')) and time.monotonic() < deadline:
                root.update()
                time.sleep(.02)
            assert not root.busy
            assert registry['AutoLoginUser'][0] == 'second'
        with patch.object(root, 'confirm_delete', return_value=True):
            root.account_action(A, True)
            deadline = time.monotonic() + 3
            while root.busy and time.monotonic() < deadline:
                root.update()
                time.sleep(.02)
            assert not root.busy
            assert len(root.account_rows) == 1
            assert root.account_rows[0]['steam_id'] == B
        root.refresh_accounts(force=True)
        assert len(root.account_rows) == 1
        root.update()
        assert B in root.avatar_images
        assert root.avatar_labels[B].cget('image') is not None
        assert root.title() == 'krite account manager'
        assert root.status.cget('font').cget('size') >= 14
        assert root.status_panel.winfo_height() <= 60 * float(os.environ.get('KRITE_SMOKE_SCALE', '1'))
        assert 'можно выбрать' not in root.status.cget('text')
        assert root.status.cget('anchor') == 'w'
        assert root.status.winfo_x() > root.status_led.winfo_x() + root.status_led.winfo_width()
        assert root.status.winfo_x() + root.status.winfo_width() <= root.status_panel.winfo_width()
        assert root.tabs.version.cget('text').startswith('v')
        led_center = root.status_led.winfo_y() + root.status_led.winfo_height() / 2
        assert abs(led_center - root.status_panel.winfo_height() / 2) < 1.1
        assert root.brand_icon.cget('image') is not None
        assert not hasattr(root, 'checks')
        assert not hasattr(root, 'check_widgets')
        original_tile = root.tiles[B]
        root.refresh_accounts(force=True)
        root.update()
        assert root.tiles[B] is original_tile, 'Manual refresh rebuilt unchanged account rows'
        with patch('app.active_session', return_value=(0, int(B) & 0xffffffff)):
            root.refresh_accounts()
            root.update()
            assert root.tiles[B] is original_tile, 'Active account update rebuilt account rows'
            assert root.account_labels[B][2].cget('text') == '●  Сейчас'
        root.refresh_accounts()
        assert root.tiles[B] is original_tile, 'Session change rebuilt account rows'
        for size in ('900x600', '1500x840', '900x600', '1500x840'):
            root.geometry(size)
            root.update()
            assert root.tiles[B] is original_tile, 'Resize rebuilt account rows'
            assert root.tiles[B].winfo_width() <= root.account_list.winfo_width()

        from app import DeleteDialog
        dialog = DeleteDialog(root)
        root.update()
        assert dialog.overrideredirect()
        assert dialog.winfo_viewable()
        dialog.after(50, dialog.reject)
        root.wait_window(dialog)
        assert not dialog.result
        dialog = DeleteDialog(root)
        root.update()
        dialog.after(50, dialog.accept)
        root.wait_window(dialog)
        assert dialog.result
        # Exercise the animation clock with several cards, not just one tile.
        root.geometry('900x600')
        root.update()
        doc = store.document()
        for index in range(2, 9):
            sid = str(int(A) + index)
            doc['users'][sid] = {'AccountName': f'test_{index}', 'PersonaName': f'Test account {index}'}
        from app import dump_vdf
        store.path.write_text(dump_vdf(doc), encoding='utf-8')
        root.refresh_accounts(force=True)
        pump(lambda: not root.avatar_pending and not root.token_busy)
        root.token_check.invoke()
        pump(lambda: not root.token_busy)
        assert len(root.token_results) == 8 and A not in root.token_results
        assert all(data['state'] == 'valid' for data in root.token_results.values())
        end = time.monotonic() + .4
        while time.monotonic() < end:
            root.update()
            time.sleep(.005)
        root.geometry('900x600')
        root.update()
        viewport = root.account_list._parent_canvas
        viewport.yview_moveto(0)
        root.update()
        root.brand_icon.event_generate('<Motion>', warp=True, x=8, y=8)
        root.update()
        assert root.hovered_tile() is None
        cards = dict(root.tiles)
        from test_display import check_scroll
        check_scroll(root)
        assert cards == root.tiles
        bottom = list(root.tiles)[-1]
        for _ in range(2):
            ticks = []
            advance = root.animate_pin
            def measured(now):
                ticks.append(now)
                advance(now)
            with patch.object(root, 'animate_pin', side_effect=measured):
                root.toggle_pin(bottom)
                root.after(650, root.quit)
                root.mainloop()
            assert root.pin_motion is None and cards == root.tiles
            assert len(ticks) > 5
            print('8-row pin motion: %.1f Hz, longest interval %.1f ms' % (
                (len(ticks) - 1) / (ticks[-1] - ticks[0]), 1000 * max(b-a for a,b in zip(ticks,ticks[1:]))))
        viewport.yview_moveto(.35)
        root.update()
        anchor = viewport.yview()[0]
        with patch.object(root, 'render_accounts', side_effect=AssertionError('pin rebuilt list')), patch.object(root,'request_avatar', side_effect=AssertionError('pin reloaded image')):
            for _ in range(2):
                root.toggle_pin(bottom)
                pump(lambda: root.pin_motion is None)
                root.refresh_accounts()
                assert abs(viewport.yview()[0] - anchor) < .001 and cards == root.tiles
        root.toggle_pin(bottom)
        root.toggle_pin(bottom)
        pump(lambda: root.pin_motion is None)
        root.update()
        assert cards == root.tiles and abs(viewport.yview()[0] - anchor) < .001
        for index, tile in enumerate(root.tiles.values()):
            assert abs(tile.winfo_y() - (root.ROW_STEP*index + 4)*root.status._get_widget_scaling()) < 2
        with patch('token_status.scan', side_effect=lambda rows, *args:
                   [(row['steam_id'], {'state':'invalid', 'reason':'rejected', 'code':121}) for row in rows]):
            root.token_check.invoke()
            pump(lambda: not root.token_busy)
            assert all(button.cget('text') == 'Невалид' for button in root.token_buttons.values())
            assert cards == root.tiles
            root.token_details(bottom)
            assert '121' in root.toast_text[0]
        viewport.yview_moveto(0)
        root.update()
        hidden = [tile for tile in cards.values()
                  if tile.winfo_rooty() >= viewport.winfo_rooty() + viewport.winfo_height()]
        assert hidden
        expected_colors = {fx["frame"]: root.ACTIVE_CARD if fx["active"] else root.CARD for fx in root.card_effects}
        scale = float(os.environ.get('KRITE_SMOKE_SCALE', '1'))
        for w, h in ((1920, 1080), (2560, 1440), (3840, 2160)):
            root.geometry(f'{round(w/scale)}x{round(h/scale)}')
            root.update()
            end = time.monotonic() + .16
            while time.monotonic() < end:
                root.update()
                for tile in hidden:
                    if tile.winfo_rooty() < viewport.winfo_rooty() + viewport.winfo_height():
                        assert tile.cget('fg_color') == expected_colors[tile], 'Newly visible card flashed'
                time.sleep(.008)
            assert cards == root.tiles
            assert root.winfo_width() <= w + 2
            root.geometry('900x600')
            root.update()
        root.frame_intervals.clear()
        if root.card_effects:
            root.card_effects[0]['frame'].event_generate('<Motion>', warp=True, x=75, y=28)
        root.after(1600, root.quit)
        root.mainloop()
        intervals = sorted(root.frame_intervals)
        if intervals:
            median = intervals[len(intervals) // 2]
            print(f'Animation callback cadence with {len(root.account_rows)} cards: median {1000 * median:.2f} ms, {1 / median:.1f} Hz on Linux test display')
        if root.card_effects:
            assert root.card_effects[0]['value'] > .8
        root.update()
        from PIL import ImageGrab
        ImageGrab.grab(bbox=(0, 0, root.winfo_width(), root.winfo_height()), xdisplay=os.environ['DISPLAY']).save('krite-preview.png')
        assert not errors, errors
        print('GUI passed: visible token, Russian-layout clipboard handler, native Ctrl+V without duplicate paste, compact status, removed lines, animation, avatars, switching during checks, queued switching and deletion')
        return 0
    finally:
        if root is not None:
            root.close()
        context.close()
        server.terminate()
        try:
            server.wait(timeout=3)
        except subprocess.TimeoutExpired:
            server.kill()
            server.wait(timeout=3)


if __name__ == '__main__':
    raise SystemExit(check())

