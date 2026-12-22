import json
import sys
import unittest
from unittest.mock import patch

import app
from test_accounts import fixture, A, B
from test_app import token


class InvisibleTests(unittest.TestCase):
    def test_extra_json_escaping_keeps_other_preferences(self):
        preferences = {'ePersonaState': 1, 'keep': 'a "quote" and C:\\folder'}
        for value in (json.dumps(preferences), json.dumps(json.dumps(preferences)),
                      json.dumps(json.dumps(preferences))[1:-1]):
            self.assertEqual(app.friend_preferences(value), preferences)

    def test_token_login_accepts_extra_escaping(self):
        with fixture() as (store, registry, launch):
            registry['SteamPath'] = (str(store.root), 1)
            path, doc = app.invisible_preferences(store.root, A)
            key = 'FriendStoreLocalPrefs_' + str(int(A) & 0xffffffff)
            doc['UserLocalConfigStore']['WebStorage'][key] = json.dumps(json.dumps({'ePersonaState': 1, 'keep': True}))[1:-1]
            path.parent.mkdir(parents=True)
            path.write_text(app.dump_vdf(doc))
            with patch.object(sys, 'platform', 'win32'), patch.object(app, 'protect', return_value='encrypted'):
                result = app.install_token(token(sub=A), '')
            launch.assert_called_once()
            self.assertEqual(result['warning'], '')
            preferences = json.loads(app.parse_vdf(path.read_text())['UserLocalConfigStore']['WebStorage'][key])
            self.assertEqual(preferences, {'ePersonaState': 7, 'keep': True})

    def test_corrupt_persona_never_blocks_login_or_switch(self):
        for use_token in (True, False):
            with self.subTest(use_token=use_token), fixture() as (store, registry, launch):
                registry['SteamPath'] = (str(store.root), 1)
                store.sync()
                path, _ = app.invisible_preferences(store.root, A)
                path.parent.mkdir(parents=True)
                original = b'"UserLocalConfigStore" { broken'
                path.write_bytes(original)
                with patch.object(sys, 'platform', 'win32'), patch.object(app, 'protect', return_value='encrypted'):
                    result = app.install_token(token(sub=A), '') if use_token else store.change(A)
                launch.assert_called_once()
                self.assertIn('Невидимка', result['warning'])
                self.assertEqual(path.read_bytes(), original)
                self.assertEqual(registry['AutoLoginUser'][0], 'first')

    def test_persona_write_denied_does_not_block_login(self):
        from pathlib import Path
        original_write = Path.write_text
        with fixture() as (store, registry, launch):
            registry['SteamPath'] = (str(store.root), 1)
            def write(path, *args, **kwargs):
                if path.name == 'localconfig.vdf.token-client.tmp':
                    raise PermissionError(13, 'test', str(path))
                return original_write(path, *args, **kwargs)
            with patch.object(sys, 'platform', 'win32'), patch.object(app, 'protect', return_value='encrypted'), patch.object(Path, 'write_text', write):
                result = app.install_token(token(sub=A), '')
            launch.assert_called_once()
            self.assertIn('Невидимка', result['warning'])

    def test_new_preferences_are_invisible(self):
        with fixture() as (store, _, _):
            path, doc = app.invisible_preferences(store.root, A)
            account_id = str(int(A) & 0xffffffff)
            self.assertEqual(path, store.root / 'userdata' / account_id / 'config' / 'localconfig.vdf')
            root = doc['UserLocalConfigStore']
            self.assertEqual(json.loads(root['WebStorage']['FriendStoreLocalPrefs_' + account_id])['ePersonaState'], 7)
            self.assertEqual(root['friends']['PersonaState'], '7')

    def test_preserves_other_preferences_and_accounts(self):
        with fixture() as (store, _, _):
            path, doc = app.invisible_preferences(store.root, A)
            root = doc['UserLocalConfigStore']
            account_id = str(int(A) & 0xffffffff)
            own = 'FriendStoreLocalPrefs_' + account_id
            root['WebStorage'][own] = json.dumps({'ePersonaState': 1, 'keep': True})
            root['WebStorage']['FriendStoreLocalPrefs_123'] = '{"ePersonaState":1}'
            root['other'] = {'value': 'preserved', 'ePersonaState': '1'}
            path.parent.mkdir(parents=True)
            path.write_text(app.dump_vdf(doc), encoding='utf-8')
            _, updated = app.invisible_preferences(store.root, A)
            root = updated['UserLocalConfigStore']
            self.assertTrue(json.loads(root['WebStorage'][own])['keep'])
            self.assertEqual(json.loads(root['WebStorage'][own])['ePersonaState'], 7)
            self.assertEqual(root['WebStorage']['FriendStoreLocalPrefs_123'], '{"ePersonaState":1}')
            self.assertEqual(root['other']['value'], 'preserved')

    def test_switch_writes_invisible_before_launch(self):
        with fixture() as (store, _, launch):
            store.sync()
            store.change(B)
            path, _ = app.invisible_preferences(store.root, B)
            self.assertTrue(path.exists())
            self.assertEqual(app.parse_vdf(path.read_text())['UserLocalConfigStore']['friends']['PersonaState'], '7')
            launch.assert_called_once()

    def test_token_login_writes_invisible(self):
        with fixture() as (store, registry, _):
            registry['SteamPath'] = (str(store.root), 1)
            with patch.object(sys, 'platform', 'win32'), patch.object(app, 'protect', return_value='encrypted'):
                app.install_token(token(sub=A), '')
            path, _ = app.invisible_preferences(store.root, A)
            self.assertEqual(app.parse_vdf(path.read_text())['UserLocalConfigStore']['friends']['PersonaState'], '7')

    def test_launch_failure_restores_persona_file(self):
        with fixture(fail=True) as (store, _, _):
            store.sync()
            path, doc = app.invisible_preferences(store.root, B)
            doc['UserLocalConfigStore']['friends']['PersonaState'] = '1'
            path.parent.mkdir(parents=True)
            original = app.dump_vdf(doc).encode()
            path.write_bytes(original)
            with self.assertRaises(OSError):
                store.change(B)
            self.assertEqual(path.read_bytes(), original)
