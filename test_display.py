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
        for i in range(8):
            sid = str(76561198000000000 + i)
            rows[sid] = dict(steam_id=sid, name=f'Demo {i}', login=f'user_{i}')
        store.save(dict(accounts=rows, removed=[]))
        with patch.object(app, 'Accounts', return_value=store):
            root = app.App()
        errors = []
        root.report_callback_exception = lambda *args: errors.append(args)
        try:
            root.after(550, root.quit)
            root.mainloop()
            old = dict(root.tiles)
            status = root.status.cget('text')
            for _ in range(2):
                times = []
                step = root.animate_pin
                def collect(now):
                    times.append(now)
                    step(now)
                with patch.object(root, 'animate_pin', new=collect):
                    root.toggle_pin(sid)
                    root.after(850, root.quit)
                    root.mainloop()
                assert len(times) >= 5 and root.pin_motion is None, (errors, times)
                assert old == root.tiles and root.status.cget('text') == status
                print('Krite pin timing: %.1f Hz, max gap %.1f ms' % (
                    (len(times)-1)/(times[-1]-times[0]),
                    max(b-a for a,b in zip(times,times[1:]))*1000), flush=True)
            root.set_status(app.LOGIN_PROMPT, 'invalid')
            root.after(350, root.quit)
            root.mainloop()
            assert root.toast.winfo_viewable() and root.toast_title.cget('text') == 'Ошибка входа в Steam'
            assert not errors, errors
        finally:
            root.close()


if __name__ == '__main__':
    measure_pin()
