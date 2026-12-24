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
