"""Exercise bulk import presentation with synthetic input and a mocked importer."""
from contextlib import ExitStack
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

import customtkinter as ctk

import app
import app_en


@unittest.skipUnless(sys.platform == 'win32', 'requires Windows desktop')
class BulkLayoutUI(unittest.TestCase):
    def exercise(self, module, screenshot=None):
        with tempfile.TemporaryDirectory() as folder, ExitStack() as stack:
            stack.enter_context(patch.dict(os.environ, LOCALAPPDATA=folder))
            store = module.Accounts(Path(folder) / 'Steam', Path(folder) / 'history.json')
            stack.enter_context(patch.object(module, 'steam_root', return_value=store.root))
            stack.enter_context(patch.object(module, 'Accounts', return_value=store))
            stack.enter_context(patch.object(module, 'active_session', return_value=(0, 0)))
            for obj, name in ((module.DiscordPresence, 'run'), (module.App, 'check_updates'),
                              (module.App, 'request_avatar'),
                              (module.App, 'auto_restore_steam_preferences')):
                stack.enter_context(patch.object(obj, name))
            launch = stack.enter_context(patch.object(module, 'launch_external'))
            ui = module.App()
            ui.tabs.set('Bulk import' if module.LANGUAGE == 'en' else 'Массовая загрузка')
            errors = []
            ui.report_callback_exception = lambda *args: errors.append(str(args[1]))

            def pump(predicate=lambda: True):
                end = time.monotonic() + 4
                while True:
                    ui.update()
                    if predicate() or time.monotonic() >= end:
                        break
                    time.sleep(.005)
                self.assertTrue(predicate(), errors)

            try:
                pump(lambda: ui.winfo_ismapped())
                panel = ui.bulk_panel
                # Minimum-size and enlarged windows must keep all actions in bounds.
                for scale in (1, 1.25, 1.5, 2):
                    ctk.set_widget_scaling(scale)
                    ctk.set_window_scaling(scale)
                    for width, height in ((1100, 720), (1440, 900)):
                        ui.geometry(f'{width}x{height}+0+0')
                        pump(lambda: abs(ui.winfo_width() - round(width * scale)) <= 1
                             and abs(ui.winfo_height() - round(height * scale)) <= 1)
                        ui.update_idletasks()
                        for widget in (panel.editor, panel.controls, panel.report, panel.submit,
                                       panel.tokens, panel.result, panel.paste,
                                       *panel.mode_cards.values()):
                            self.assertTrue(widget.winfo_viewable())
                            self.assertGreater(widget.winfo_width(), 2)
                            self.assertGreater(widget.winfo_height(), 2)
                            master = widget.master
                            self.assertGreaterEqual(widget.winfo_x(), 0)
                            self.assertGreaterEqual(widget.winfo_y(), 0)
                            self.assertLessEqual(widget.winfo_x() + widget.winfo_width(),
                                                 master.winfo_width() + 1)
                            self.assertLessEqual(widget.winfo_y() + widget.winfo_height(),
                                                 master.winfo_height() + 1,
                                                 (scale, width, height, str(widget)))
                        self.assertEqual(panel.editor.winfo_y(), panel.controls.winfo_y())
                        self.assertEqual(panel.editor.winfo_height(), panel.controls.winfo_height())
                        self.assertLessEqual(abs(panel.mode_cards['save'].winfo_width()-
                                         panel.mode_cards['launch'].winfo_width()),1)

                ctk.set_widget_scaling(1)
                ctk.set_window_scaling(1)
                ui.geometry('1180x760+0+0')
                pump()
                self.assertEqual(ui.bulk_mode.get(), 'save')
                panel.mode_buttons['launch'].invoke()
                self.assertEqual(ui.bulk_mode.get(), 'launch')
                self.assertEqual(panel.mode_cards['launch'].cget('border_color'), '#bf87e9')
                ui.bulk_mode.set('save')
                self.assertEqual(panel.mode_cards['save'].cget('border_color'), '#bf87e9')

                ui.clipboard_clear()
                ui.clipboard_append('first line\nsecond line')
                panel.paste.invoke()
                self.assertEqual(ui.bulk_tokens.get('1.0', 'end-1c'), 'first line\nsecond line')
                ui.bulk_tokens.tag_add('sel', '1.0', 'end-1c')
                panel.paste.invoke()
                self.assertEqual(ui.bulk_tokens.get('1.0', 'end-1c'), 'first line\nsecond line')
                # Existing callbacks still receive the same input and launch mode.
                report = dict(rows=[(1, 'saved', '76561198000000000'),
                                    (2, 'error', 'Synthetic input')],
                              saved=1, duplicates=0, errors=1, launched=False, launch_error='')
                with patch.object(module, 'import_tokens', return_value=report) as imported:
                    panel.submit.invoke()
                    pump(lambda: not ui.busy)
                    imported.assert_called_once()
                    self.assertEqual(imported.call_args.args, ('first line\nsecond line',))
                    self.assertFalse(imported.call_args.kwargs['launch'])
                self.assertEqual(ui.bulk_tokens.get('1.0', 'end-1c'), 'second line')
                self.assertIn('Synthetic input', ui.bulk_result.get('1.0', 'end-1c'))
                self.assertEqual(ui.bulk_tokens._textbox.cget('state'), 'normal')
                self.assertEqual(ui.bulk_save.cget('state'), 'normal')
                self.assertEqual(ui.bulk_result._textbox.cget('state'), 'disabled')
                launch.assert_not_called()
                self.assertFalse(errors, errors)
                if screenshot:
                    from PIL import ImageGrab
                    ui.tabs.version.configure(text='Krite · UI preview')
                    ui.dismiss_toast()
                    ui.set_status('Ready' if module.LANGUAGE == 'en' else 'Готов к работе', 'neutral')
                    ui.bulk_tokens.delete('1.0', 'end')
                    ui.bulk_result.configure(state='normal')
                    ui.bulk_result.delete('1.0', 'end')
                    ui.bulk_result.configure(state='disabled')
                    pump()
                    image = ImageGrab.grab(bbox=(ui.winfo_rootx(), ui.winfo_rooty(),
                        ui.winfo_rootx() + ui.winfo_width(), ui.winfo_rooty() + ui.winfo_height()),
                        xdisplay=os.environ.get('DISPLAY'))
                    image.save(screenshot)
            finally:
                ui.close()

    def test_russian(self):
        subprocess.run([sys.executable, __file__, '--exercise', 'ru'], check=True, timeout=30)

    def test_english(self):
        subprocess.run([sys.executable, __file__, '--exercise', 'en'], check=True, timeout=30)


if __name__ == '__main__':
    if len(sys.argv) >= 3 and sys.argv[1] == '--exercise':
        BulkLayoutUI().exercise(app_en if sys.argv[2] == 'en' else app,
                                sys.argv[3] if len(sys.argv) == 4 else None)
    else:
        unittest.main()
