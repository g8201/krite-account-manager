from types import SimpleNamespace
import unittest

from app import clipboard_shortcut


class ShortcutTests(unittest.TestCase):
    def test_windows_physical_keys_ignore_russian_layout(self):
        for key, symbol, action in ((86, 'Cyrillic_em', 'paste'), (67, 'Cyrillic_es', 'copy'), (88, 'Cyrillic_che', 'cut'), (65, 'Cyrillic_ef', 'all')):
            self.assertEqual(clipboard_shortcut(SimpleNamespace(state=4, keycode=key, keysym=symbol), 'win32'), action)

    def test_russian_keysyms_fallback(self):
        for symbol in ('Cyrillic_em', 'м', 'М'):
            self.assertEqual(clipboard_shortcut(SimpleNamespace(state=4, keycode=0, keysym=symbol), 'linux'), 'paste')

    def test_plain_keys_are_unchanged(self):
        self.assertIsNone(clipboard_shortcut(SimpleNamespace(state=0, keycode=86, keysym='v'), 'win32'))

    def test_unknown_shortcuts_are_unchanged(self):
        self.assertIsNone(clipboard_shortcut(SimpleNamespace(state=4, keycode=90, keysym='z'), 'win32'))
