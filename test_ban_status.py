from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock
import ban_status as bans

SID = '76561198000000000'


class BanStatus(unittest.TestCase):
    def test_public_notices(self):
        xml = f'<profile><steamID64>{SID}</steamID64><vacBanned>0</vacBanned></profile>'
        page = f'<script>var g_rgProfileData = {{"steamid":"{SID}"}}</script><div class="profile_ban">1 game ban on record</div>'
        download = Mock(side_effect=[xml.encode(), page.encode()])
        result = bans.public_status(SID, download)
        self.assertEqual(result, {'vac':False, 'game':True})
        self.assertEqual(bans.badge(result, False)[0], 'Game')
        self.assertTrue(all(call.args[0].startswith('https://steamcommunity.com/profiles/'+SID) for call in download.call_args_list))

    def test_no_false_clear(self):
        for xml in (b'', b'<profile><steamID64>123</steamID64><vacBanned>0</vacBanned></profile>', OSError()):
            data = bans.public_status(SID, Mock(side_effect=[xml, OSError()]))
            self.assertEqual(bans.badge(data, False)[0], 'Нет данных')

    def test_account_scope(self):
        data = bans.public_status(SID, Mock(side_effect=[f'<profile><steamID64>{SID}</steamID64><vacBanned>1</vacBanned></profile>'.encode(), b'']))
        self.assertEqual(bans.badge(data, True)[0], 'VAC')
        self.assertIsNone(data['game'])
        self.assertNotIn('support', data)

    def test_html_import(self):
        with TemporaryDirectory() as folder:
            path = Path(folder)/'report.html'
            path.write_text(SID + ' VAC and Game Bans for your account Bans applied by VAC <span class="help_highlight_text">Team Fortress 2</span> Read our FAQ on being VAC banned Bans applied by the Game Developer <span class="help_highlight_text">Counter-Strike 2</span> Game Bans are not VAC Bans')
            result = bans.import_report(path, SID)['support']
            self.assertEqual((result['cs2_vac'], result['cs2_game_ban']), ('no','yes'))
            with self.assertRaises(ValueError):
                bans.import_report(path, '76561198000000001')
            path.write_text(SID + '<table><tr><th>Competitive Cooldown Expiration</th><th>Competitive Cooldown Level</th></tr><tr><td>2099-12-24 17:47:26 GMT</td><td>2</td></tr></table>')
            cd = bans.import_report(path, SID)
            self.assertEqual(bans.badge(cd, False)[0], 'CD')
            self.assertIn('2099', bans.cooldown_label(cd['cooldown']))

    def test_no_bans_is_explicit(self):
        result = bans.parse_bans(SID + " VAC and Game Bans for your account You don't currently have any VAC or game bans", SID)
        self.assertEqual(result['cs2_vac'], 'no')
        self.assertEqual(bans.parse_bans('Sign in', SID)['cs2_vac'], 'unknown')
