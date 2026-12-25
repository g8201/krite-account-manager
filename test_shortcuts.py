from types import SimpleNamespace
import unittest
from unittest.mock import Mock
import tkinter as tk

from app import App, clipboard_shortcut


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


class PasteButtonTests(unittest.TestCase):
    def test_paste_replaces_existing_text(self):
        owner = Mock()
        owner.clipboard_get.return_value = 'sample_text'
        entry = Mock()
        self.assertTrue(App.paste_into(owner, entry))
        owner.clipboard_get.assert_called_once_with()
        entry.delete.assert_called_once_with(0, 'end')
        entry.insert.assert_called_once_with(0, 'sample_text')
        entry.focus_set.assert_called_once_with()
        owner.start.assert_not_called()

    def test_empty_or_unavailable_clipboard_preserves_entry(self):
        for value in ('', '   ', tk.TclError('clipboard unavailable')):
            owner, entry = Mock(), Mock()
            if isinstance(value, Exception):
                owner.clipboard_get.side_effect = value
            else:
                owner.clipboard_get.return_value = value
            self.assertFalse(App.paste_into(owner, entry))
            self.assertFalse(entry.mock_calls)
            owner.start.assert_not_called()
