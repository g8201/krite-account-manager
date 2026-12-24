import json
import threading
import os
from unittest.mock import patch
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


    def test_automatic_schedule(self):
        self.assertTrue(bans.due({}, 1))
        self.assertFalse(bans.due({'checked': 0, 'vac': False}, 899))
        self.assertTrue(bans.due({'checked': 0, 'vac': True}, 900))
        self.assertFalse(bans.due({'checked': 0}, 119))
        self.assertTrue(bans.due({'checked': 0}, 120))

    def test_api_matches_ids_and_game(self):
        from io import BytesIO
        other = str(int(SID)+1)
        payload = {'players': [
            {'SteamId':other, 'VACBanned':False, 'NumberOfGameBans':0},
            {'SteamId':SID, 'VACBanned':True, 'NumberOfGameBans':0, 'CommunityBanned':False,
             'bans':[{'AppIdMin':730, 'AppIdMax':730}]}]}
        with patch.object(bans, 'build_opener') as opener:
            opener.return_value.open.return_value = BytesIO(json.dumps(payload).encode())
            result = bans.api_status([SID], 'synthetic')
            request = opener.return_value.open.call_args.args[0]
            self.assertNotIn('synthetic', request.full_url)
        self.assertEqual(list(result), [SID])
        self.assertIs(result[SID]['cs2'], True)
        self.assertNotIn('scp', result[SID])

    def test_fallback_and_cancel(self):
        cancel = threading.Event()
        with patch.dict(os.environ, KRITE_STEAM_WEB_API_KEY='synthetic'), patch.object(bans, 'api_status', side_effect=OSError()), patch.object(bans, 'public_status', return_value={'vac':True}) as public:
            iterator = bans.scan([SID, str(int(SID)+1)], Mock(), cancel)
            self.assertTrue(next(iterator)[1]['vac'])
            cancel.set()
            self.assertEqual(list(iterator), [])
            public.assert_called_once()

    def test_partial_never_gets_green_badge(self):
        for result in ({'vac':False}, {'game':False}, {'vac':False, 'game':False}):
            self.assertEqual(bans.badge(result, False)[0], 'Неполные данные')
        self.assertIn('CD', bans.badge({'vac':False}, True, 4070908800)[0])

    def test_nested_notice_overrides_xml(self):
        xml = f'<profile><steamID64>{SID}</steamID64><vacBanned>0</vacBanned></profile>'
        page = f'<script>g_rgProfileData = {{"steamid":"{SID}"}}</script><div class="profile_ban_status"><div>1&nbsp;VAC <b>ban</b></div>Multiple game bans on record</div>'
        result = bans.public_status(SID, Mock(side_effect=[xml.encode(),page.encode()]))
        self.assertEqual(result, {'vac':True, 'game':True})

    def test_zero_counts_do_not_clear_cs2(self):
        from io import BytesIO
        row = dict(SteamId=SID, VACBanned=False, NumberOfGameBans=0, NumberOfVACBans=0)
        with patch.object(bans, 'build_opener') as opener:
            for count in (0, 1):
                row['NumberOfVACBans'] = count
                opener.return_value.open.return_value = BytesIO(json.dumps({'players':[row]}).encode())
                data = bans.api_status([SID], 'test')[SID]
                self.assertIs(data['vac'], bool(count))
                self.assertNotIn('cs2', data)

    def test_cooldown_time(self):
        self.assertIsNone(bans.cooldown_timestamp(''))
        self.assertIsNone(bans.cooldown_timestamp('unknown'))
        self.assertIsNone(bans.cooldown_timestamp('N/A'))
        self.assertEqual(bans.cooldown_timestamp('None'), 0)
        self.assertEqual(bans.cooldown_timestamp('2001-01-01 10:00:00 GMT'), 0)
        self.assertEqual(bans.cooldown_timestamp('2099-01-01 00:00:00 GMT'),4070908800)

    @unittest.skipUnless(os.name == 'nt', 'Windows PowerShell')
    def test_table_and_url(self):
        source = (bans.Path(__file__).parent / 'assets' / 'cs2_stats.ps1').read_text(encoding='utf-8')
        checks = source.split('Add-Type -AssemblyName')[0] + """
$url = 'https://steamcommunity.com/profiles/76561198000000000/gcpd/730/?tab=matchmaking&l=english'
if (-not (Test-StatsPage $url $SteamID)) { exit 1 }
if (Test-StatsPage $url '76561198000000001') { exit 2 }
if (Test-StatsPage ($url.Replace('steamcommunity.com','example.org')) $SteamID) { exit 3 }
$headers = @('Other', 'Competitive Cooldown Expiration', 'Competitive Cooldown Level')
$value = '2099-01-01 00:00:00 GMT'
if ((Read-CooldownCell $headers @('x',$value,'2')) -ne $value) { exit 4 }
if (Read-CooldownCell $headers @('x','','2')) { exit 5 }
"""
        bans.subprocess.run(['powershell.exe','-NoProfile','-NonInteractive','-Command',
                             '& {\n'+checks+'\n} '+SID], check=True, timeout=15)
        with bans.read_cooldown(SID) as probe:
            try:
                self.assertIsNone(probe.poll())
                with self.assertRaises(bans.subprocess.TimeoutExpired):
                    probe.wait(timeout=2)
            finally:
                probe.kill()
