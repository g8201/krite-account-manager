from pathlib import Path
import unittest
from unittest.mock import patch
import app
from test_app import token
from test_accounts import fixture, A, B

class Groups(unittest.TestCase):
    def test_legacy_groups_are_removed_without_account_or_steam_changes(self):
        import json
        with fixture() as (store, registry, launch):
            store.sync()
            original=store.load()
            state=json.loads(json.dumps(original))
            state['groups']={'g':'Legacy group'}
            state['accounts'][A]['group_id']='g'
            store.state.write_text(json.dumps(state),encoding='utf8')
            steam=store.path.read_bytes()
            cleaned=store.load()
            self.assertEqual(cleaned,original)
            self.assertNotIn('groups',json.loads(store.state.read_text('utf8')))
            self.assertNotIn('group_id',cleaned['accounts'][A])
            self.assertEqual(store.path.read_bytes(),steam)
            first=store.state.read_bytes()
            store.load()
            self.assertEqual(store.state.read_bytes(),first)
            launch.assert_not_called()

    def test_save_does_not_reintroduce_groups(self):
        with fixture() as (store,registry,launch):
            store.sync()
            state=store.load()
            state['groups']={'g':'Legacy group'}
            state['accounts'][A]['group_id']='g'
            store.save(state)
            self.assertNotIn('groups',store.load())
            self.assertNotIn('group_id',store.load()['accounts'][A])
            self.assertFalse(hasattr(store,'edit_group'))
            self.assertFalse(hasattr(store,'assign_group'))

    def test_legacy_backup_cleanup_preserves_unrelated_files(self):
        import json,tempfile
        from state_migration import purge_legacy_groups
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            backup=root/'SteamTokenClient'/'Backups'/'fixture'
            backup.mkdir(parents=True)
            history=backup/'1-accounts.json'
            history.write_text(json.dumps({'accounts':{A:{'steam_id':A,'group_id':'g','pinned':True}},
                'removed':[],'groups':{'g':'Test'}}),'utf8')
            vault=backup/'2-vault.vdf'
            vault.write_bytes(b'unchanged synthetic credential data')
            self.assertEqual(purge_legacy_groups(root),(1,0))
            data=json.loads(history.read_text('utf8'))
            self.assertNotIn('groups',data)
            self.assertEqual(data['accounts'][A],{'steam_id':A,'pinned':True})
            self.assertEqual(vault.read_bytes(),b'unchanged synthetic credential data')
            self.assertEqual(purge_legacy_groups(root),(0,0))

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
