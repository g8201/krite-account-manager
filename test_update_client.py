import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import update_client


class Updates(unittest.TestCase):
    def test_release_and_verified_download(self):
        data = b'installer bytes'
        digest = hashlib.sha256(data).hexdigest()
        release = {'tag_name': 'v1.0.2', 'draft': False, 'prerelease': False, 'assets': [
            {'name': update_client.INSTALLER, 'browser_download_url': 'https://github.com/download'},
            {'name': update_client.INSTALLER + '.sha256', 'browser_download_url': 'https://github.com/checksum'},
        ]}
        responses = [json.dumps(release).encode(), f'{digest}  {update_client.INSTALLER}'.encode(), data]
        with patch.object(update_client, 'read_url', side_effect=responses):
            candidate = update_client.available_release('1.0.1')
            with tempfile.TemporaryDirectory() as folder:
                target = update_client.download_verified(candidate, folder)
                self.assertEqual(target.read_bytes(), data)
                self.assertEqual(target.parent, Path(folder))

    def test_no_downgrade_and_checksum_failure(self):
        with patch.object(update_client, 'read_url', return_value=b'{"tag_name":"v1.0.1","assets":[]}'):
            self.assertIsNone(update_client.available_release('1.0.1'))
        with patch.object(update_client, 'read_url', side_effect=[b'0' * 64 + b'  krite-account-manager-setup.exe', b'bad']):
            with self.assertRaisesRegex(ValueError, 'checksum mismatch'):
                update_client.download_verified(('v1.0.3', 'https://github.com/download', 'https://github.com/checksum'))

    def test_rejects_non_https_and_unsupported_host(self):
        for url in ('http://github.com/file', 'https://example.com/file'):
            with self.assertRaises(ValueError):
                update_client.read_url(url, 100)

    def test_background_install_is_independent(self):
        import app
        import os
        from unittest.mock import Mock
        ui = Mock(busy=False, opening_sid=None, update_ready=Path(__file__).absolute())
        with patch.dict(os.environ, {'_PYI_APPLICATION_HOME_DIR': 'stale'}), patch.object(app.subprocess, 'Popen') as launch:
            app.App.install_update(ui)
        args = launch.call_args.args[0]
        self.assertIn('/VERYSILENT', args)
        self.assertIn('/KRITEUPDATE', args)
        self.assertIn('/NORESTART', args)
        env = launch.call_args.kwargs['env']
        self.assertNotIn('_PYI_APPLICATION_HOME_DIR', env)
        self.assertEqual(env['PYINSTALLER_RESET_ENVIRONMENT'], '1')
        ui.close.assert_called_once()
