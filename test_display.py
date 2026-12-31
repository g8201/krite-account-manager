import sys
import unittest
from app import display_scale


class DisplayScaleTests(unittest.TestCase):
    def test_scroll_drops_only_obsolete_avatar_jobs(self):
        import queue
        from types import SimpleNamespace
        from app import App
        jobs = queue.Queue()
        for sid in ('away', 'visible', 'toast'):
            jobs.put(sid)
        state = SimpleNamespace(avatar_queue=jobs, toast_sid='toast',
                                tabs=SimpleNamespace(get=lambda: 'Аккаунты'),
                                avatar_attempts=dict.fromkeys(('away', 'visible', 'toast', 'inflight'), 1),
                                avatar_pending={'away', 'visible', 'toast', 'inflight'})
        App.trim_avatar_queue(state, {'visible'})
        self.assertEqual(state.avatar_pending, {'visible', 'toast', 'inflight'})
        self.assertNotIn('away', state.avatar_attempts)
        self.assertEqual([jobs.get_nowait(), jobs.get_nowait()], ['visible', 'toast'])
        self.assertTrue(jobs.empty())

    def test_windows_dpi_and_available_space(self):
        self.assertEqual(display_scale(96, 1920, 1080), 1)
        self.assertEqual(display_scale(144, 2560, 1440), 1.5)
        self.assertAlmostEqual(display_scale(192, 1920, 1080), 970 / 720)
        self.assertEqual(display_scale(0, 2560, 1440), 1)

    @unittest.skipUnless(sys.platform == 'win32', 'requires Windows desktop')
    def test_native_pin_timing(self):
        import subprocess
        import sys
        subprocess.run([sys.executable, __file__], check=True, timeout=90)


if __name__ == '__main__':
    from gui_canvas_smoke import check
    check()
