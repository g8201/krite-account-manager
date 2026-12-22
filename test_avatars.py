from io import BytesIO
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from PIL import Image
import app


def picture(size=(64, 64)):
    out = BytesIO()
    Image.new('RGB', size, '#a050e0').save(out, format='PNG')
    return out.getvalue()


class AvatarTests(unittest.TestCase):
    def test_local_steam_cache_works_without_internet(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            local = root / 'Steam' / 'config' / 'avatarcache'
            local.mkdir(parents=True)
            sid = '76561198000000000'
            (local / (sid + '.png')).write_bytes(picture())
            with patch('app.public_download', side_effect=OSError('offline')) as network:
                image = app.Avatars(root / 'krite', root / 'Steam').fetch(sid)
                self.assertEqual(image.size, (192, 192))
                network.assert_not_called()
    def test_profile_and_cdata(self):
        for value in ('https://avatars.steamstatic.com/test_full.jpg', '<![CDATA[https://avatars.steamstatic.com/test_full.jpg]]>'):
            self.assertEqual(app.avatar_url('<profile><avatarFull>' + value + '</avatarFull></profile>'), 'https://avatars.steamstatic.com/test_full.jpg')
        self.assertEqual(app.avatar_url('<meta property="og:image" content="https://avatars.steamstatic.com/a.jpg">'), 'https://avatars.steamstatic.com/a.jpg')

    def test_unexpected_urls_rejected(self):
        for url in ('http://avatars.steamstatic.com/a', 'https://127.0.0.1/a', 'https://evil.example/a', 'https://steamstatic.com.evil.example/a', 'https://user:password@steamcommunity.com/a'):
            self.assertFalse(app.allowed_avatar_url(url))

    def test_rounded_avatar_and_dimensions(self):
        image = app.decode_avatar(picture())
        self.assertEqual(image.size, (192, 192))
        self.assertEqual(image.getpixel((0, 0))[3], 0)
        self.assertEqual(image.getpixel((96, 96))[3], 255)
        with self.assertRaises(ValueError):
            app.decode_avatar(picture((1025, 1)))

    def test_download_cache_and_offline_fallback(self):
        with tempfile.TemporaryDirectory() as directory:
            store = app.Avatars(directory)
            sid = '76561198000000000'
            xml = b'<profile><avatarFull>https://avatars.steamstatic.com/test.jpg</avatarFull></profile>'
            with patch('app.public_download', side_effect=[xml, picture()]) as network:
                store.fetch(sid)
                self.assertEqual(network.call_count, 2)
            with patch('app.public_download', side_effect=OSError('offline')) as network:
                store.fetch(sid)
                network.assert_not_called()
                import os
                os.utime(Path(directory) / (sid + '.png'), (1, 1))
                image = store.fetch(sid)
                self.assertEqual(image.size, (192, 192))

    def test_result_survives_account_sync(self):
        from test_accounts import fixture, A
        with fixture() as (store, _, _):
            store.sync()
            store.mark_result(A, 'invalid')
            rows = store.sync()
            self.assertEqual(next(row for row in rows if row['steam_id'] == A)['result'], 'invalid')
