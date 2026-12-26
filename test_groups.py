from pathlib import Path
import unittest
from unittest.mock import patch
import app
from test_app import token
from test_accounts import fixture, A, B

class Groups(unittest.TestCase):
    def test_create_assign_rename_persist_and_delete(self):
        with fixture() as (store, registry, launch):
            store.sync()
            gid = store.edit_group('  Моя   группа ')
            store.assign_group(A, gid)
            store.edit_group('Новое имя', gid)
            fresh = app.Accounts(store.root, store.state)
            self.assertEqual(fresh.load()['groups'][gid], 'Новое имя')
            self.assertEqual(next(row for row in fresh.sync() if row['steam_id'] == A)['group_id'], gid)
            store.edit_group('', gid, delete=True)
            self.assertEqual(store.load()['accounts'][A]['group_id'], '')
            self.assertEqual(store.load()['groups'], {})
            launch.assert_not_called()

    def test_duplicate_empty_and_invalid_membership_do_not_modify_state(self):
        with fixture() as (store, registry, launch):
            store.sync()
            store.edit_group('Test')
            before = store.state.read_bytes()
            for name in ('', 'test', 'x'*61, 'Все группы'):
                with self.assertRaises(ValueError):
                    store.edit_group(name)
            with self.assertRaises(ValueError):
                store.assign_group(A, 'missing')
            self.assertEqual(store.state.read_bytes(), before)

    def test_bulk_origin_survives_sync_and_legacy_is_detected(self):
        with fixture() as (store, registry, launch):
            doc = store.document()
            doc['users'][A]['KriteSource'] = 'bulk'
            doc['users'][B]['AccountName'] = 'user_' + B
            store.path.write_text(app.dump_vdf(doc), encoding="utf-8")
            rows = store.sync()
            self.assertTrue(all(r['source'] == 'bulk' for r in rows))
            del doc['users'][A]['KriteSource']
            store.path.write_text(app.dump_vdf(doc), encoding="utf-8")
            self.assertTrue(all(r['source'] == 'bulk' for r in store.sync()))

    def test_legacy_bulk_card_replays_exact_token_and_normalizes_login(self):
        with fixture() as (store, registry, launch):
            doc = store.document()
            doc['users'][A]['AccountName'] = 'user_' + A
            store.path.write_text(app.dump_vdf(doc), encoding="utf-8")
            value = token(sub=A)
            with patch.object(app, 'saved_token', return_value=value) as read, patch.object(app, 'install_token', return_value={'previous_pid': 9}) as install:
                store.change(A)
            read.assert_called_once_with(store.root, A, 'user_' + A)
            install.assert_called_once_with(value, 'user_' + A[-6:])

    def test_saved_token_sid_mismatch_is_rejected(self):
        with fixture() as (store, registry, launch):
            path = app.token_vault_path()
            path.parent.mkdir(parents=True)
            path.write_text(app.dump_vdf({'tokens': {A: {'login': 'test', 'data': 'encrypted'}}}))
            with patch.object(app, 'unprotect', return_value=token(sub=B)):
                with self.assertRaises(ValueError):
                    app.saved_token(store.root, A, 'test')

    def test_deletion_removes_saved_credential(self):
        with fixture() as (store, registry, launch):
            store.sync()
            path = app.token_vault_path()
            path.parent.mkdir(parents=True)
            path.write_text(app.dump_vdf({'tokens': {A: {'login':'first', 'data':'encrypted'}}}))
            store.change(A, remove=True)
            self.assertNotIn(A, app.parse_vdf(path.read_text(encoding='utf-8'))['tokens'])
            launch.assert_not_called()

    @unittest.skipUnless(app.sys.platform == 'win32', 'Windows DPAPI required')
    def test_dpapi_roundtrip(self):
        value = token(sub=A)
        self.assertEqual(app.unprotect(app.protect(value, 'synthetic'), 'synthetic'), value)
