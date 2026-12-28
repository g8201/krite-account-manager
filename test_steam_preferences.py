import json
import os
import unittest
from pathlib import Path
import app
from test_accounts import fixture,A,B
from steam_preferences import restore_manual_preferences

class PreferenceRecoveryTests(unittest.TestCase):
    def test_backups_restore_only_regular_account_remember_fields(self):
        with fixture() as (store,_,launch):
            store.sync()
            prior=store.document()
            prior['users'][A]['AllowAutoLogin']='1'
            prior['users'][B]['AllowAutoLogin']='1'
            base=Path(os.environ['LOCALAPPDATA'])/'SteamTokenClient'/'Backups'/'1'
            base.mkdir(parents=True)
            (base/'restore.json').write_text(json.dumps({'files':[str(store.path)],'existed':[True]}))
            (base/'0-loginusers.vdf').write_text(app.dump_vdf(prior),encoding='utf-8')
            current=store.document()
            current['users'][A].update(RememberPassword='0',AllowAutoLogin='0',AutoLogin='0',MostRecent='0',Custom='new')
            current['users'][B].update(RememberPassword='0',AllowAutoLogin='0',KriteSource='bulk')
            store.path.write_text(app.dump_vdf(current),encoding='utf-8')
            self.assertEqual(restore_manual_preferences(store,app.parse_vdf,app.dump_vdf,app.atomic_write),1)
            result=store.document()['users']
            self.assertEqual(result[A]['RememberPassword'],'1')
            self.assertEqual(result[A]['AllowAutoLogin'],'1')
            self.assertEqual(result[A]['AutoLogin'],'0')
            self.assertEqual(result[A]['Custom'],'new')
            self.assertEqual(result[B]['RememberPassword'],'0')
            self.assertEqual(restore_manual_preferences(store,app.parse_vdf,app.dump_vdf,app.atomic_write),0)
            self.assertEqual(len(list((base.parent.parent/'PreferenceRecovery').glob('*/loginusers.vdf'))),1)
            launch.assert_not_called()

    def test_no_backup_does_not_guess_settings(self):
        with fixture() as (store,_,_):
            before=store.path.read_bytes()
            self.assertEqual(restore_manual_preferences(store,app.parse_vdf,app.dump_vdf,app.atomic_write),0)
            self.assertEqual(before,store.path.read_bytes())

    def test_other_steam_directory_is_not_restored(self):
        with fixture() as (store,_,_):
            base=Path(os.environ['LOCALAPPDATA'])/'SteamTokenClient'/'Backups'/'1'
            base.mkdir(parents=True)
            (base/'restore.json').write_text(json.dumps({'files':[str(store.root/'other'/'loginusers.vdf')]}))
            (base/'0-loginusers.vdf').write_text(app.dump_vdf(store.document()),encoding='utf-8')
            self.assertEqual(restore_manual_preferences(store,app.parse_vdf,app.dump_vdf,app.atomic_write),0)


class AutomaticMigrationTests(unittest.TestCase):
    def test_running_client_is_never_modified(self):
        from steam_preferences import migrate_manual_preferences
        with fixture() as (store,_,launch):
            original=store.path.read_bytes()
            self.assertIsNone(migrate_manual_preferences(store,app.parse_vdf,app.dump_vdf,app.atomic_write,lambda:False))
            self.assertEqual(original,store.path.read_bytes())
            self.assertNotIn('manual_preferences_repair_v1',store.load())
            launch.assert_not_called()

    def test_migration_is_recorded_once(self):
        from steam_preferences import migrate_manual_preferences
        from unittest.mock import patch
        with fixture() as (store,_,_):
            with patch('steam_preferences.restore_manual_preferences',return_value=2) as restore:
                self.assertEqual(migrate_manual_preferences(store,app.parse_vdf,app.dump_vdf,app.atomic_write,lambda:True),2)
                self.assertEqual(migrate_manual_preferences(store,app.parse_vdf,app.dump_vdf,app.atomic_write,lambda:True),0)
                self.assertEqual(restore.call_count,1)
                self.assertTrue(store.load()['manual_preferences_repair_v1'])
