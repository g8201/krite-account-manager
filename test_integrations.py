import json
import threading
import unittest
from unittest.mock import patch, Mock

import app


class IntegrationTests(unittest.TestCase):
    def test_temporary_prompt_does_not_override_success(self):
        sid = '76561198000000000'
        active = (42, int(sid) & 0xffffffff)
        for rejected in (False, True):
            watcher = Mock()
            watcher.detected.return_value = True
            watcher.rejected.return_value = rejected
            with patch('app.LoginWindowWatch', return_value=watcher), \
                 patch('app.active_session', side_effect=[(0, 0), active, active]), \
                 patch('app.process_is_steam', return_value=True), patch('app.time.sleep'):
                self.assertIs(app.wait_for_login(sid), True)
                watcher.close.assert_called_once()

    def test_window_hint_is_only_used_at_timeout(self):
        for rejected, expected in ((False, app.LOGIN_PROMPT), (True, app.LOGIN_REJECTED)):
            watcher = Mock()
            watcher.detected.return_value = True
            watcher.rejected.return_value = rejected
            with patch('app.time.monotonic', side_effect=[0, 1, 4, 11, 12]), \
                 patch('app.active_session', return_value=(0, 0)) as active, patch('app.time.sleep'):
                self.assertEqual(app.monitor_login('76561198000000000', watcher=watcher), expected)
                self.assertEqual(active.call_count, 3)

    def test_watcher_is_closed_after_success(self):
        watcher = Mock()
        watcher.detected.return_value = False
        sid = '76561198000000000'
        with patch('app.LoginWindowWatch', return_value=watcher), patch('app.active_session', return_value=(42, int(sid) & 0xffffffff)), patch('app.process_is_steam', return_value=True), patch('app.time.sleep'):
            self.assertTrue(app.wait_for_login(sid))
            watcher.close.assert_called_once()

    def test_discord_payload_has_icon_and_project_button(self):
        payload = app.discord_activity('123456789012345678', 'krite_icon', pid=42)
        activity = payload['args']['activity']
        self.assertEqual(activity['type'], 0)
        self.assertEqual(activity['assets']['large_image'], 'krite_icon')
        self.assertEqual(activity['buttons'], [{'label': 'GitHub', 'url': 'https://github.com/g8201/krite-account-manager'}])
        self.assertEqual(payload['args']['pid'], 42)

    def test_discord_requires_owned_application_id(self):
        for value in ('', 'Krite Account Manager', 'https://discord.com'):
            with self.assertRaises(ValueError):
                app.discord_activity(value)

    def test_owned_app_icon_preserves_project_button(self):
        app_id = '1584013978512920680'
        url = 'https://cdn.discordapp.com/app-icons/' + app_id + '/85c0f8a428478c614dd4d6ff5b997e64.png'
        activity = app.discord_activity(app_id, url)['args']['activity']
        self.assertEqual(activity['assets']['large_image'], url)
        self.assertEqual(activity['buttons'][0]['url'], 'https://github.com/g8201/krite-account-manager')
        self.assertFalse({'details_url', 'state_url'} & set(activity))
        with self.assertRaises(ValueError):
            app.discord_activity(app_id, 'https://example.com/icon.png')

    def test_discord_handshake_activity_and_cleanup(self):
        cancel = threading.Event()
        sent = []
        class FakePipe:
            reads = 0
            closed = False
            def send(self, opcode, payload):
                sent.append((opcode, payload))
            def receive(self, timeout=3):
                self.reads += 1
                if self.reads == 1:
                    return {'evt': 'READY'}
                if self.reads == 2:
                    return {'cmd': 'SET_ACTIVITY'}
                cancel.set()
                return None
            def close(self):
                self.closed = True
        pipe = FakePipe()
        presence = app.DiscordPresence(cancel)
        with patch.object(presence, 'config', return_value={'client_id': '123456789012345678', 'large_image': 'krite_icon'}), patch('app.refresh_discord_icon', side_effect=lambda value: dict(value)), patch('app.DiscordPipe', return_value=pipe):
            presence.run()
        self.assertEqual(sent[0], (0, {'v': 1, 'client_id': '123456789012345678'}))
        self.assertIsNone(sent[1][1]['args']['activity'])
        self.assertEqual(sent[2][1]['cmd'], 'SET_ACTIVITY')
        self.assertIsNotNone(sent[2][1]['args']['activity'])
        self.assertIsNone(sent[-1][1]['args']['activity'])
        self.assertTrue(pipe.closed)

    def test_discord_icon_refresh_uses_new_hash(self):
        from io import BytesIO
        client_id = '1584013978512920680'
        data = {'id': client_id, 'icon': '1' * 32}
        response = BytesIO(json.dumps(data).encode())
        opener = Mock()
        opener.open.return_value = response
        with patch('app.build_opener', return_value=opener):
            updated = app.refresh_discord_icon({'client_id': client_id, 'large_image': 'old'})
        self.assertEqual(updated['large_image'], f'https://cdn.discordapp.com/app-icons/{client_id}/' + '1' * 32 + '.png')

    def test_discord_refresh_offline_keeps_existing_icon(self):
        original = {'client_id': '1584013978512920680', 'large_image': 'krite_icon'}
        with patch('app.build_opener', side_effect=OSError('offline')):
            self.assertEqual(app.refresh_discord_icon(original), original)

    @unittest.skipUnless(app.sys.platform == 'win32', 'requires Windows PowerShell')
    def test_login_watch_parses(self):
        path = app.Path(__file__).parent / 'assets' / 'steam_login_watch.ps1'
        script = path.read_text(encoding='utf-8')
        app.subprocess.run(['powershell.exe', '-NoProfile', '-NonInteractive', '-Command',
                            "$ErrorActionPreference='Stop'; [Console]::InputEncoding=[Text.Encoding]::UTF8; $null=[scriptblock]::Create([Console]::In.ReadToEnd())"],
                           input=script, encoding='utf-8', check=True, timeout=15)

    @unittest.skipUnless(app.sys.platform == 'win32', 'requires Windows PowerShell')
    def test_steam_form_labels(self):
        script = (app.Path(__file__).parent / 'assets' / 'steam_login_watch.ps1').read_text(encoding='utf-8')
        checks = script.split('\ntry {', 1)[0] + """
if (-not (Test-SteamSignInLabels @('ВОЙДИТЕ, ИСПОЛЬЗУЯ ИМЯ АККАУНТА', 'ИЛИ QR-КОД'))) { exit 1 }
if (-not (Test-SteamSignInLabels @('Sign in with account name', 'Password'))) { exit 2 }
if (Test-SteamSignInLabels @('Steam', 'Library', 'Password')) { exit 3 }
"""
        app.subprocess.run(['powershell.exe', '-NoProfile', '-NonInteractive', '-Command', checks],
                           check=True, timeout=15)
