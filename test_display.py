import sys
import unittest
from app import display_scale


class DisplayScaleTests(unittest.TestCase):
    def test_windows_dpi_and_available_space(self):
        self.assertEqual(display_scale(96, 1920, 1080), 1)
        self.assertEqual(display_scale(144, 2560, 1440), 1.5)
        self.assertAlmostEqual(display_scale(192, 1920, 1080), 970 / 720)
        self.assertEqual(display_scale(0, 2560, 1440), 1)

    @unittest.skipUnless(sys.platform == 'win32', 'requires Windows desktop')
    def test_native_pin_timing(self):
        import subprocess
        import sys
        subprocess.run([sys.executable, __file__], check=True, timeout=30)


def check_scroll(root):
    view = root.account_list
    canvas = view._parent_canvas
    def run(ms):
        root.after(ms, root.quit)
        root.mainloop()
    canvas.yview_moveto(0)
    root.update()
    assert canvas.yview()[1] < 1
    tile = next(iter(root.tiles.values()))
    tile.event_generate('<MouseWheel>', delta=-120)
    assert view.target is not None
    run(350)
    assert 0 < canvas.yview()[0] < 1 and view.target is None
    bar = view._scrollbar._canvas
    pad, length, start, end = view.thumb_metrics()
    y = round(pad + (start + (end-start)*.25)*length)
    baseline = canvas.yview()[0]
    bar.event_generate('<ButtonPress-1>', x=5, y=y)
    run(60)
    assert abs(canvas.yview()[0] - baseline) < .008
    for pos in range(y, bar.winfo_height(), 3):
        bar.event_generate('<B1-Motion>', x=5, y=pos)
    bar.event_generate('<ButtonRelease-1>', x=5, y=bar.winfo_height())
    run(100)
    assert canvas.yview()[1] > .999 and view.drag_offset is None
    for _ in range(60):
        bar.event_generate('<MouseWheel>', delta=120)
    run(450)
    assert canvas.yview()[0] == 0 and view.target is None
    print('Wheel, thumb offset, rapid drag and edge clamping passed', flush=True)


def measure_pin():
    from pathlib import Path
    from tempfile import TemporaryDirectory
    from unittest.mock import patch
    import app
    with TemporaryDirectory() as tmp, patch.object(app.DiscordPresence, 'run'), \
         patch.object(app.App, 'check_updates'), patch.object(app.App, 'request_avatar'), \
         patch.object(app, 'active_session', return_value=(0, 0)), patch.object(app, 'steam_root', return_value=Path(tmp)):
        store = app.Accounts(tmp, Path(tmp) / 'state.json')
        rows = {}
        for i in range(32):
            sid = str(76561198000000000 + i)
            rows[sid] = dict(steam_id=sid, name=f'Demo {i}', login=f'user_{i}')
        store.save(dict(accounts=rows, removed=[]))
        with patch.object(app, 'Accounts', return_value=store), patch.object(app.ban_status, 'scan', return_value=[(key, {'vac':False}) for key in rows]):
            root = app.App()
            assert not root.ban_results
            root.ban_check.invoke()
            root.after(550, root.quit)
            root.mainloop()
        errors = []
        root.report_callback_exception = lambda *args: errors.append(args)
        try:
            assert set(root.ban_results) == set(rows) and not root.ban_busy
            assert all(button.cget('text') == 'Блокировки' for button in root.ban_buttons.values())
            root.geometry('900x600')
            root.update()
            root.toggle_tokenbar()
            root.update()
            assert root.paste_button.winfo_viewable()
            assert root.paste_button.cget('text') == 'Вставить'
            root.token.insert(0, 'previous_text')
            root.clipboard_clear()
            root.clipboard_append('clipboard_button_test')
            with patch.object(root, 'start') as start:
                root.paste_button.invoke()
                root.paste_button.invoke()
                root.update()
                assert root.token.get() == 'clipboard_button_test'
                start.assert_not_called()
            root.clipboard_clear()
            root.paste_button.invoke()
            assert root.token.get() == 'clipboard_button_test'
            root.token.delete(0, 'end')
            root.toggle_tokenbar()
            root.update()
            print('Paste button: replacement, repeated clicks, empty clipboard and no sign-in passed', flush=True)
            check_scroll(root)
            old = dict(root.tiles)
            canvas = root.account_list._parent_canvas
            canvas.yview_moveto(.5)
            root.update()
            anchor = canvas.yview()[0]
            status = root.status.cget('text')
            for _ in range(2):
                times = []
                samples = []
                step = root.animate_pin
                def collect(now):
                    times.append(now)
                    samples.append(tuple(t.winfo_y() for t in root.tiles.values()))
                    step(now)
                with patch.object(root, 'animate_pin', new=collect):
                    root.toggle_pin(sid)
                    root.after(850, root.quit)
                    root.mainloop()
                assert len(times) >= 5 and root.pin_motion is None, (errors, times)
                assert len(set(samples[1:])) == 1, 'Rows moved during accent animation'
                assert all(t.winfo_ismapped() for t in root.tiles.values())
                root.refresh_accounts()
                assert abs(canvas.yview()[0]-anchor) < .001
                assert old == root.tiles and root.status.cget('text') == status
                print('Krite pin timing: %.1f Hz, max gap %.1f ms' % (
                    (len(times)-1)/(times[-1]-times[0]),
                    max(b-a for a,b in zip(times,times[1:]))*1000), flush=True)
            avatar = app.ctk.CTkImage(light_image=app.Image.new('RGB', (42, 42), '#289fc8'), size=(42,42))
            root.avatar_images[sid] = avatar
            root.set_status('', 'success', sid)
            root.update()
            assert root.toast_detail.cget('text') == 'Demo 31'
            assert root.toast_avatar.cget('image') is avatar
            root.set_status(app.LOGIN_PROMPT, 'pending')
            assert root.toast_avatar.cget('image') is root.brand_image
            root.after(350, root.quit)
            root.mainloop()
            assert root.toast.winfo_viewable() and root.toast_title.cget('text') == 'Вход в Steam'
            assert not errors, errors
        finally:
            root.close()


if __name__ == '__main__':
    measure_pin()
