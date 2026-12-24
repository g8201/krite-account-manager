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
        self.assertEqual(bans.badge(result, False)[0], 'Бан')
        self.assertTrue(all(call.args[0].startswith('https://steamcommunity.com/profiles/'+SID) for call in download.call_args_list))

    def test_no_false_clear(self):
        for xml in (b'', b'<profile><steamID64>123</steamID64><vacBanned>0</vacBanned></profile>', OSError()):
            data = bans.public_status(SID, Mock(side_effect=[xml, OSError()]))
            self.assertEqual(bans.badge(data, False)[0], 'Блокировки')

    def test_account_scope(self):
        data = bans.public_status(SID, Mock(side_effect=[f'<profile><steamID64>{SID}</steamID64><vacBanned>1</vacBanned></profile>'.encode(), b'']))
        self.assertEqual(bans.badge(data, True)[0], 'VAC')
        self.assertIsNone(data['game'])
        self.assertNotIn('support', data)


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
            iterator = bans.scan([SID, str(int(SID)+1)], Mock(return_value=b''), cancel)
            self.assertTrue(next(iterator)[1]['vac'])
            cancel.set()
            self.assertEqual(list(iterator), [])
            self.assertTrue(public.called)

    def test_partial_never_gets_green_badge(self):
        for result in ({'vac':False}, {'game':False}, {'vac':False, 'game':False}):
            self.assertEqual(bans.badge(result, False)[0], 'Блокировки')
        self.assertIn('CD', bans.badge({'vac':False, 'cooldown':4070908800}, True)[0])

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

    def stats(self, value):
        return f"""<script>var g_steamID = "{SID}"</script>
        <table><tr><th>Competitive Cooldown Level</th><th>Competitive Cooldown Expiration</th></tr>
        <tr><td>2</td><td><span>{value}</span></td></tr></table>"""

    def test_matchmaking(self):
        for value, expected in [('2099-01-01 00:00:00 GMT',4070908800), ('None',0), ('N/A',None), ('',None)]:
            self.assertEqual(bans.parse_stats(self.stats(value), SID), expected)
        self.assertIsNone(bans.parse_stats(self.stats('None'), str(int(SID)+1)))
        self.assertIsNone(bans.parse_stats(self.stats('None').replace('Cooldown Level','Other'), SID))
        self.assertIsNone(bans.parse_stats('Sign in', SID))

    def test_three_categories(self):
        self.assertEqual(len(bans.statuses({}, False)),3)
        data = dict(vac=True, game=False, community=True, cs2=True, cooldown=4070908800)
        self.assertEqual(bans.badge(data,False)[0], 'Steam + VAC CS2 + CD')
        self.assertEqual([x[0] for x in bans.statuses(data,False)][:2],['Есть','Есть'])
        self.assertTrue(bans.statuses(data, False)[2][0].startswith('До '))
        self.assertIsNone(bans.cs2_vac(dict(data,game=True)))
        self.assertIsNone(bans.cs2_vac(dict(data,cs2=False)))
        self.assertIsNone(bans.cs2_vac({'vac':False}))
        self.assertFalse(bans.cs2_vac({'vac':False,'vac_zero':True}))
        self.assertIsNone(bans.cs2_vac({'vac':False,'vac_zero':True,'record':True}))

    def test_scan_direct(self):
        download = Mock(side_effect=[b'', b'', self.stats('2099-01-01 00:00:00 GMT').encode()])
        with patch.dict(os.environ, KRITE_STEAM_WEB_API_KEY=''), patch('webbrowser.open', side_effect=AssertionError):
            data = dict(bans.scan([SID],download,threading.Event()))[SID]
        self.assertEqual(data['cooldown'], 4070908800)
        self.assertIn('/gcpd/730/', download.call_args.args[0])
        self.assertEqual(data['api_issue'],'key')

    def test_network_failure(self):
        with patch.dict(os.environ, KRITE_STEAM_WEB_API_KEY=''):
            data = dict(bans.scan([SID],Mock(side_effect=OSError()),threading.Event()))[SID]
        self.assertEqual(data['cd_issue'],'network')
        self.assertTrue(all(caption != 'Нет' for caption, color in bans.statuses(data,False)))

    def test_steam_community_notice(self):
        page = f'<script>g_rgProfileData = {{"steamid":"{SID}"}}</script><div class="profile_ban">Banned from the Steam Community</div>'
        result = bans.public_status(SID, Mock(side_effect=[b'', page.encode()]))
        self.assertIs(result['community'],True)
