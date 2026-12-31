import gzip
import io
import json
import struct
import threading
import unittest
from unittest.mock import Mock, patch
from urllib.error import HTTPError

import app
import token_status as tokens
from test_accounts import A, B, fixture
from test_app import token


def answer(code, sid=A, session=99):
    body = tokens.MESSAGES['LogonResponse'](eresult=code).SerializeToString()
    return tokens.packet(tokens.LOGON_RESPONSE, body, int(sid), session)


class TokenChecks(unittest.TestCase):
    def test_same_persistent_token_is_sent_unchanged_on_repeated_checks(self):
        credential = token()
        connections = [Mock(), Mock()]
        for connection in connections:
            connection.recv.return_value = answer(1)
        with patch.object(tokens.websocket, 'create_connection', side_effect=connections):
            checker = tokens.Checker()
            for _ in range(2):
                self.assertEqual(checker.logon('fixture', credential, A)['state'], 'valid')
        for connection in connections:
            connection.send_binary.assert_called_once()
            kind, _, payload = next(tokens.unpack(connection.send_binary.call_args.args[0]))
            logon = tokens.MESSAGES['Logon'].FromString(payload)
            self.assertEqual(kind, tokens.LOGON)
            self.assertEqual(logon.access_token, credential)
            self.assertTrue(logon.should_remember_password)
            connection.close.assert_called_once_with(timeout=0)

    def test_legacy_verdicts_reset_once_without_touching_credentials(self):
        with fixture() as (store, _, _):
            store.sync()
            state = store.load()
            old = dict(state='invalid', reason='rejected', code=15, checked=123)
            state['accounts'][A]['token_status'] = old
            state['accounts'][A]['group_id'] = 'fixture-group'
            state['accounts'][A]['pinned'] = True
            store.save(state)
            original_steam = store.path.read_bytes()
            with patch.object(app, 'saved_token') as load, patch.object(app, 'unprotect') as decrypt:
                rows = {row['steam_id']: row for row in store.sync()}
                load.assert_not_called()
                decrypt.assert_not_called()
            self.assertEqual(rows[A]['token_status']['state'], 'unknown')
            self.assertEqual(rows[A]['token_status']['reason'], 'checker_updated')
            self.assertNotIn('checked', rows[A]['token_status'])
            self.assertEqual(rows[A]['token_status_previous'], old)
            self.assertNotIn('group_id',rows[A])
            self.assertTrue(rows[A]['pinned'])
            self.assertEqual(store.path.read_bytes(), original_steam)
            migrated = store.state.read_bytes()
            store.sync()
            self.assertEqual(store.state.read_bytes(), migrated)
            store.mark_token_status(A, tokens.from_result(121))
            rows = {row['steam_id']: row for row in store.sync()}
            self.assertEqual(rows[A]['token_status']['state'], 'invalid')

    def test_badge_is_not_a_gate_for_saved_account_sign_in(self):
        with fixture() as (store, _, _):
            store.sync()
            state = store.load()
            state['accounts'][A].update(source='bulk', token_status=tokens.from_result(121))
            store.save(state)
            with patch.object(app, 'saved_token', return_value='fixture-token') as load, \
                 patch.object(app, 'install_token', return_value={'previous_pid': 0}) as install:
                self.assertEqual(store.change(A), {'previous_pid': 0})
            load.assert_called_once()
            install.assert_called_once_with('fixture-token', 'first')

    def test_running_client_prevents_any_connection(self):
        with patch.object(tokens.websocket, 'create_connection') as connect:
            result = tokens.Checker(can_logon=lambda: False).logon('unused', token(), A)
        self.assertEqual(result['reason'], 'client_running')
        connect.assert_not_called()

    def test_client_starting_during_connect_prevents_credential_send(self):
        connection = Mock()
        with patch.object(tokens.websocket, 'create_connection', return_value=connection):
            result = tokens.Checker(can_logon=Mock(side_effect=[True, False])).logon('unused', token(), A)
        self.assertEqual(result['state'], 'unknown')
        connection.send_binary.assert_not_called()
        connection.close.assert_called_once()

    def test_result_classification(self):
        self.assertEqual(tokens.from_result(1)['state'], 'valid')
        for code in (5, 15, 17, 18, 26, 27, 43, 51, 77, 114, 121):
            self.assertEqual(tokens.from_result(code)['state'], 'invalid', code)
        for code in (0, 2, 3, 6, 7, 8, 10, 16, 20, 25, 48, 50, 63, 73, 84, 85, 87, 105, 118, 999):
            self.assertEqual(tokens.from_result(code)['state'], 'unknown', code)

    def test_success_preserves_refresh_token_and_only_closes_transport(self):
        connection = Mock()
        connection.recv.return_value = answer(1)
        credential = token()
        with patch.object(tokens.websocket, 'create_connection', return_value=connection) as connect:
            result = tokens.Checker().logon('wss://test.steamserver.net:443/cmsocket/', credential, A)
        self.assertEqual(result['state'], 'valid')
        self.assertEqual(connect.call_args.kwargs['redirect_limit'], 0)
        sent = connection.send_binary.call_args_list
        self.assertEqual(len(sent), 1)
        kind, header, payload = next(tokens.unpack(sent[0].args[0]))
        self.assertEqual(kind, 5514)
        self.assertEqual(header.steamid, int(A))
        logon = tokens.MESSAGES['Logon'].FromString(payload)
        self.assertEqual(logon.protocol_version, 65580)
        self.assertEqual(logon.access_token, credential)
        self.assertTrue(logon.should_remember_password)
        self.assertNotIn(706, [next(tokens.unpack(call.args[0]))[0] for call in sent])
        connection.close.assert_called_once_with(timeout=0)

    def test_server_rejection_and_temporary_failures(self):
        for code in (5, 15, 26, 27, 43, 121, 84, 85, 48):
            connection = Mock()
            connection.recv.return_value = answer(code, session=0)
            with patch.object(tokens.websocket, 'create_connection', return_value=connection):
                result = tokens.Checker().logon('wss://test.steamserver.net:443/cmsocket/', token(), A)
            self.assertEqual(result['code'], code)
            self.assertEqual(result['state'], tokens.from_result(code)['state'])
            self.assertEqual(connection.send_binary.call_count, 1)
            connection.close.assert_called_once()

    def test_wrong_identity_or_missing_session_never_valid(self):
        for sid, session in ((B, 99), (A, 0)):
            connection = Mock()
            connection.recv.return_value = answer(1, sid, session)
            with patch.object(tokens.websocket, 'create_connection', return_value=connection):
                result = tokens.Checker().logon('wss://test.steamserver.net:443/cmsocket/', token(), A)
            self.assertEqual(result['state'], 'unknown')

    def test_malformed_expired_and_wrong_account_do_not_use_network(self):
        checker = tokens.Checker()
        for value, sid in (('bad', A), (token(exp=1), A), (token(sub=A), B),
                           (token(aud=['web']), A), (token(iss='other'), A)):
            with patch.object(checker, 'directory') as directory:
                self.assertEqual(checker.check(value, sid, app.claims)['state'], 'invalid')
                directory.assert_not_called()

    def test_well_formed_claims_alone_are_never_enough(self):
        checker = tokens.Checker()
        with patch.object(checker, 'directory', return_value=['wss://test.steamserver.net:443/cmsocket/']), \
             patch.object(checker, 'logon', return_value=tokens.from_result(121)) as logon:
            result = checker.check(token(), A, app.claims)
        logon.assert_called_once()
        self.assertEqual(result['state'], 'invalid')

    def test_connection_errors_and_unexpected_payloads_are_unknown(self):
        for error in (OSError('secret'), ValueError('secret'), KeyError('secret')):
            with patch.object(tokens.Checker, 'directory', side_effect=error):
                result = tokens.Checker().check(token(), A, app.claims)
            self.assertEqual(result['state'], 'unknown')
            self.assertNotIn('secret', str(result))

    def test_transport_fallback_is_bounded(self):
        checker = tokens.Checker()
        with patch.object(checker, 'directory', return_value=['one', 'two', 'three']), \
             patch.object(checker, 'logon', side_effect=[tokens.from_result(48), tokens.from_result(20), tokens.from_result(1)]) as logon:
            self.assertEqual(checker.check(token(), A, app.claims)['state'], 'valid')
            self.assertEqual(logon.call_count, 3)

    def test_cancelled_socket_is_closed(self):
        cancel = threading.Event()
        connection = Mock()
        def recv():
            cancel.set()
            raise tokens.websocket.WebSocketTimeoutException()
        connection.recv.side_effect = recv
        with patch.object(tokens.websocket, 'create_connection', return_value=connection), self.assertRaises(tokens.Cancelled):
            tokens.Checker(cancel).logon('wss://test.steamserver.net:443/cmsocket/', token(), A)
        connection.close.assert_called_once()

    def test_closed_socket_is_unknown(self):
        checker = tokens.Checker()
        connection = Mock()
        connection.recv.return_value = b''
        with patch.object(checker, 'directory', return_value=['one']), \
             patch.object(tokens.websocket, 'create_connection', return_value=connection):
            self.assertEqual(checker.check(token(), A, app.claims)['state'], 'unknown')

    def test_missing_tokens_do_not_contact_steam(self):
        rows = [dict(steam_id=A), dict(steam_id=B)]
        with patch.object(tokens.Checker, 'check') as check:
            data = dict(tokens.scan(rows, Mock(side_effect=ValueError('secret')), app.claims, threading.Event()))
        self.assertTrue(all(value['state'] == 'missing' for value in data.values()))
        check.assert_not_called()

    def test_batch_stops_at_steam_rate_limit(self):
        rows = [dict(steam_id=A), dict(steam_id=B)]
        for result in (tokens.from_result(84), tokens.report('unknown', 'rate_limit')):
            with patch.object(tokens.Checker, 'check', return_value=result) as check:
                data = dict(tokens.scan(rows, Mock(return_value=token()), app.claims, threading.Event()))
            self.assertEqual(set(data), {A})
            check.assert_called_once()

    def test_http_throttle_is_unknown(self):
        error = HTTPError(tokens.DIRECTORY_URL, 429, 'limited', {}, io.BytesIO())
        with patch.object(tokens.Checker, 'directory', side_effect=error):
            data = tokens.Checker().check(token(), A, app.claims)
        self.assertEqual((data['state'], data['reason']), ('unknown', 'rate_limit'))

    def test_cancelled_batch_does_not_load_credentials(self):
        cancel = threading.Event()
        cancel.set()
        load = Mock()
        self.assertEqual(list(tokens.scan([dict(steam_id=A)], load, app.claims, cancel)), [])
        load.assert_not_called()

    def test_directory_accepts_only_tls_valve_hosts_and_caches(self):
        servers = [dict(type='websockets', realm='steamglobal', endpoint=host, wtd_load=load)
                   for host, load in [('test.steamserver.net:443', 1), ('other.steampowered.com:443', 2),
                                      ('test.steamserver.net.attacker.test:443', 0),
                                      ('test.steamserver.net:80', 0), ('test.steamserver.net:443/path', 0)]]
        raw = json.dumps(dict(response=dict(success=True, serverlist=servers))).encode()
        opener = Mock()
        opener.open.return_value.__enter__ = Mock(return_value=io.BytesIO(raw))
        opener.open.return_value.__exit__ = Mock()
        with patch.object(tokens, 'build_opener', return_value=opener):
            checker = tokens.Checker()
            self.assertEqual(checker.directory(), ['wss://test.steamserver.net:443/cmsocket/',
                                                    'wss://other.steampowered.com:443/cmsocket/'])
            checker.directory()
        opener.open.assert_called_once()

    def test_raw_wire_field_compatibility(self):
        # Field 108, length-delimited = e2 06; field 1, varint result = 08.
        logon = tokens.MESSAGES['Logon'](access_token='fixture').SerializeToString()
        self.assertEqual(logon, b'\xe2\x06\x07fixture')
        self.assertEqual(tokens.MESSAGES['LogonResponse'].FromString(b'\x08\x7e').eresult, 126)

    def test_plain_and_gzip_multi(self):
        raw = answer(121)
        payload = struct.pack('<I', len(raw)) + raw
        for compressed in (False, True):
            body = tokens.MESSAGES['Multi'](size_unzipped=len(payload) if compressed else 0,
                                            message_body=gzip.compress(payload) if compressed else payload)
            messages = list(tokens.unpack(tokens.packet(1, body.SerializeToString())))
            self.assertEqual(len(messages), 1)
            self.assertEqual(tokens.MESSAGES['LogonResponse'].FromString(messages[0][2]).eresult, 121)

    def test_bad_envelopes_and_expansion_limit(self):
        for data in (b'', b'\x00' * 8, struct.pack('<II', 0x80000001, 500)):
            with self.assertRaises(ValueError):
                list(tokens.unpack(data))
        body = tokens.MESSAGES['Multi'](size_unzipped=tokens.MAX_MESSAGE + 1, message_body=b'x')
        with self.assertRaises(ValueError):
            list(tokens.unpack(tokens.packet(1, body.SerializeToString())))
        body = tokens.MESSAGES['Multi'](message_body=b'\x01\x00')
        with self.assertRaises(ValueError):
            list(tokens.unpack(tokens.packet(1, body.SerializeToString())))

    def test_status_storage_survives_sync_and_excludes_credentials(self):
        with fixture() as (store, _, _):
            store.sync()
            store.mark_result(A, 'invalid')
            store.mark_token_status(A, dict(tokens.report('valid', 'accepted', 1), token='secret'))
            rows = {row['steam_id']: row for row in store.sync()}
            self.assertEqual(rows[A]['token_status']['state'], 'valid')
            self.assertEqual(rows[A]['result'], '')
            self.assertNotIn('secret', store.state.read_text(encoding='utf-8'))
            store.clear_token_status([A])
            self.assertEqual(store.sync()[0]['token_status'], {})

    def test_removed_accounts_cannot_be_resurrected_by_results(self):
        with fixture() as (store, _, _):
            store.sync()
            data = store.load()
            data['accounts'].pop(A)
            data['removed'].append(A)
            store.save(data)
            store.mark_token_status(A, tokens.from_result(1))
            self.assertNotIn(A, store.load()['accounts'])

    def test_badges_and_diagnostics_in_both_languages(self):
        self.assertEqual(tokens.badge(tokens.from_result(1))[0], 'Валид')
        self.assertEqual(tokens.badge(tokens.from_result(121))[0], 'Невалид')
        self.assertEqual(tokens.badge(tokens.from_result(84))[0], 'Не проверен')
        self.assertEqual(tokens.badge(tokens.from_result(121), True)[0], 'Invalid')
        self.assertIn('121', tokens.description(tokens.from_result(121)))
        self.assertIn('Steam', tokens.description(tokens.from_result(1), True))


if __name__ == '__main__':
    unittest.main()
