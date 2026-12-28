"""Check user-supplied Steam client refresh tokens with a short CM logon.

Wire field definitions and message IDs: see TOKEN_CHECK.md. No token renewal,
persona updates, web cookies, account changes, or credential logging.
"""
import json
import math
import re
import secrets
import struct
import threading
import time
import zlib
from urllib.error import HTTPError
from urllib.request import HTTPRedirectHandler, Request, build_opener

import websocket
from google.protobuf import descriptor_pb2, descriptor_pool, message_factory
from google.protobuf.message import DecodeError


DIRECTORY_URL = ('https://api.steampowered.com/ISteamDirectory/'
                 'GetCMListForConnect/v1/?cellid=0&cmtype=websockets&format=json')
PROTOCOL_VERSION = 65580
PROTO_MASK = 0x80000000
LOGON, LOGON_RESPONSE, LOGGED_OFF, MULTI = 5514, 751, 757, 1
CHECKER_REVISION = 2
MAX_MESSAGE = 4 * 1024 * 1024
CONNECT_TIMEOUT, LOGON_TIMEOUT = 5, 10
INVALID_RESULTS = {5, 15, 17, 18, 26, 27, 43, 51, 77, 114, 121}
LIMIT_RESULTS = {25, 84, 87, 105}
CONFIRM_RESULTS = {63, 65, 66, 71, 72, 73, 74, 82, 85, 88, 101, 118}
RETRY_RESULTS = {3, 16, 20, 35, 38, 48}


def _schema():
    # A deliberately small subset; protobuf safely ignores other Valve fields.
    file = descriptor_pb2.FileDescriptorProto(name='krite_cm.proto', package='krite', syntax='proto2')
    F = descriptor_pb2.FieldDescriptorProto
    definitions = {
        'Header': [('steamid', 1, F.TYPE_FIXED64), ('client_sessionid', 2, F.TYPE_INT32)],
        'Address': [('v4', 1, F.TYPE_FIXED32)],
        'Logon': [('protocol_version', 1, F.TYPE_UINT32), ('client_language', 6, F.TYPE_STRING),
                  ('should_remember_password', 8, F.TYPE_BOOL),
                  ('obfuscated_private_ip', 11, F.TYPE_MESSAGE, '.krite.Address'),
                  ('machine_name', 96, F.TYPE_STRING), ('supports_rate_limit_response', 102, F.TYPE_BOOL),
                  ('access_token', 108, F.TYPE_STRING)],
        'LogonResponse': [('eresult', 1, F.TYPE_INT32)],
        'Multi': [('size_unzipped', 1, F.TYPE_UINT32), ('message_body', 2, F.TYPE_BYTES)],
    }
    for name, fields in definitions.items():
        message = file.message_type.add(name=name)
        for field in fields:
            item = message.field.add(name=field[0], number=field[1], type=field[2], label=F.LABEL_OPTIONAL)
            if len(field) == 4:
                item.type_name = field[3]
    pool = descriptor_pool.DescriptorPool()
    pool.Add(file)
    return {name: message_factory.GetMessageClass(pool.FindMessageTypeByName('krite.' + name))
            for name in definitions}


MESSAGES = _schema()


def packet(kind, body=b'', sid=0, session=0):
    header = MESSAGES['Header'](steamid=sid, client_sessionid=session).SerializeToString()
    return struct.pack('<II', kind | PROTO_MASK, len(header)) + header + body


def unpack(data, depth=0):
    """Yield bounded, validated protobuf envelopes, including gzip Multi frames."""
    if not isinstance(data, bytes) or not 8 <= len(data) <= MAX_MESSAGE or depth > 3:
        raise ValueError('Malformed CM envelope')
    raw, length = struct.unpack_from('<II', data)
    if not raw & PROTO_MASK or length > len(data) - 8:
        raise ValueError('Malformed CM header')
    header = MESSAGES['Header'].FromString(data[8:8 + length])
    body = data[8 + length:]
    kind = raw & ~PROTO_MASK
    if kind != MULTI:
        yield kind, header, body
        return
    multi = MESSAGES['Multi'].FromString(body)
    payload = multi.message_body
    if multi.size_unzipped:
        if multi.size_unzipped > MAX_MESSAGE:
            raise ValueError('CM expansion limit')
        decoder = zlib.decompressobj(16 + zlib.MAX_WBITS)
        payload = decoder.decompress(payload, MAX_MESSAGE + 1)
        if (not decoder.eof or decoder.unused_data or len(payload) != multi.size_unzipped
                or len(payload) > MAX_MESSAGE):
            raise ValueError('Malformed compressed CM frame')
    offset = 0
    while offset < len(payload):
        if offset + 4 > len(payload):
            raise ValueError('Truncated CM chunk')
        length = struct.unpack_from('<I', payload, offset)[0]
        offset += 4
        if length < 8 or offset + length > len(payload):
            raise ValueError('Malformed CM chunk')
        yield from unpack(payload[offset:offset + length], depth + 1)
        offset += length


class Cancelled(Exception):
    pass


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        raise ValueError('Unexpected Steam redirect')


def endpoint_url(endpoint):
    # Accept only Valve's CM hosts, even if the public directory is malformed.
    if not isinstance(endpoint, str) or not re.fullmatch(
            r'[a-zA-Z0-9-]+(?:\.[a-zA-Z0-9-]+)*\.(?:steamserver\.net|steampowered\.com):443', endpoint):
        raise ValueError('Unexpected CM endpoint')
    return 'wss://' + endpoint + '/cmsocket/'


class Checker:
    """One sequential batch; directory cache lives only for this batch."""
    def __init__(self, cancel=None, can_logon=None):
        self.cancel = cancel if cancel is not None else threading.Event()
        self.can_logon = can_logon
        self.endpoints = None

    def cancelled(self):
        if self.cancel.is_set():
            raise Cancelled()

    def directory(self):
        self.cancelled()
        if self.endpoints is not None:
            return self.endpoints
        request = Request(DIRECTORY_URL, headers={'User-Agent': 'krite-account-manager/token-check'})
        with build_opener(NoRedirect()).open(request, timeout=CONNECT_TIMEOUT) as response:
            raw = response.read(1024 * 1024 + 1)
        if len(raw) > 1024 * 1024:
            raise ValueError('Steam directory too large')
        data = json.loads(raw)['response']
        if data.get('success') is not True and data.get('success') != 1:
            raise ValueError('Steam directory unavailable')
        servers = data['serverlist']
        if isinstance(servers, dict):
            servers = list(servers.values())
        choices = []
        for server in servers:
            if server.get('type') != 'websockets' or server.get('realm') != 'steamglobal':
                continue
            try:
                url = endpoint_url(server.get('endpoint'))
                load = float(server.get('wtd_load', 0))
                if not math.isfinite(load):
                    continue
            except (ValueError, TypeError):
                continue
            choices.append((load, url))
        self.endpoints = [url for _, url in sorted(choices)[:3]]
        if not self.endpoints:
            raise ValueError('No Steam CM available')
        return self.endpoints

    def logon(self, url, token, sid):
        self.cancelled()
        if self.can_logon is not None and not self.can_logon():
            return report('unknown', 'client_running')
        connection = websocket.create_connection(url, timeout=CONNECT_TIMEOUT,
                                                   suppress_origin=True, redirect_limit=0)
        try:
            self.cancelled()
            if self.can_logon is not None and not self.can_logon():
                return report('unknown', 'client_running')
            body = MESSAGES['Logon'](protocol_version=PROTOCOL_VERSION,
                                     client_language='english', should_remember_password=True,
                                     machine_name='krite token check', supports_rate_limit_response=True,
                                     access_token=token)
            body.obfuscated_private_ip.v4 = secrets.randbits(32)
            connection.send_binary(packet(LOGON, body.SerializeToString(), int(sid)))
            deadline = time.monotonic() + LOGON_TIMEOUT
            connection.settimeout(.5)
            while time.monotonic() < deadline:
                self.cancelled()
                try:
                    frame = connection.recv()
                except websocket.WebSocketTimeoutException:
                    continue
                if not frame:
                    raise OSError('Steam closed the connection')
                for kind, header, data in unpack(frame):
                    if kind == LOGGED_OFF:
                        # A disconnect is not proof that the credential is revoked.
                        return report('unknown', 'connection')
                    if kind != LOGON_RESPONSE:
                        continue
                    result = MESSAGES['LogonResponse'].FromString(data)
                    code = result.eresult if result.HasField('eresult') else 2
                    if code == 1:
                        if header.steamid != int(sid) or not header.client_sessionid:
                            return report('unknown', 'response')
                        # Do not send ClientLogOff: Steam can revoke a persistent
                        # refresh token on explicit logout. Close transport only.
                    return from_result(code)
            return report('unknown', 'timeout')
        finally:
            try:
                connection.close(timeout=0)
            except (OSError, websocket.WebSocketException):
                pass

    def check(self, token, sid, validate):
        self.cancelled()
        try:
            if validate(token)['sub'] != sid:
                return report('invalid', 'identity')
        except (ValueError, TypeError, OverflowError):
            return report('invalid', 'claims')
        try:
            for url in self.directory():
                self.cancelled()
                try:
                    result = self.logon(url, token, sid)
                except (OSError, websocket.WebSocketException):
                    result = report('unknown', 'connection')
                if result.get('code') not in RETRY_RESULTS and result.get('reason') != 'connection':
                    return result
            return report('unknown', 'connection')
        except Cancelled:
            raise
        except HTTPError as error:
            return report('unknown', 'rate_limit' if error.code == 429 else 'connection')
        except (OSError, websocket.WebSocketException):
            return report('unknown', 'connection')
        except (ValueError, KeyError, TypeError, AttributeError, DecodeError, zlib.error):
            return report('unknown', 'response')


def report(state, reason, code=None):
    data = dict(state=state, reason=reason, checked=int(time.time()), checker_revision=CHECKER_REVISION)
    if code is not None:
        data['code'] = code
    return data


def from_result(code):
    if code == 1:
        return report('valid', 'accepted', code)
    if code in INVALID_RESULTS:
        return report('invalid', 'rejected', code)
    if code in LIMIT_RESULTS:
        return report('unknown', 'rate_limit', code)
    if code in CONFIRM_RESULTS:
        return report('unknown', 'confirmation', code)
    return report('unknown', 'steam', code)


def scan(rows, load_token, validate, cancel, can_logon=None):
    checker = Checker(cancel, can_logon)
    for row in rows:
        if cancel.is_set():
            return
        sid = row['steam_id']
        try:
            token = load_token(row)
        except Exception:
            # A missing/unreadable local credential says nothing about the account.
            yield sid, report('missing', 'storage')
            continue
        try:
            result = checker.check(token, sid, validate)
        except Cancelled:
            return
        except Exception:
            result = report('unknown', 'response')
        finally:
            token = None
        yield sid, result
        # Stop global infrastructure failures rather than retrying every account.
        if result.get('reason') in ('rate_limit', 'connection', 'timeout', 'response', 'client_running'):
            return
        if cancel.wait(.35):
            return


def badge(data, en=False):
    state = data.get('state')
    if data.get('checking'):
        return ('Checking…' if en else 'Проверка…'), '#302846', '#dcc9ff'
    values = {
        'valid': ('Валид', 'Valid', '#193b37', '#b7e9c9'),
        'invalid': ('Невалид', 'Invalid', '#432539', '#ff99b1'),
        'missing': ('Нет токена', 'No token', '#302947', '#d2c8e3'),
        'unknown': ('Не проверен', 'Unconfirmed', '#403322', '#efd3a0'),
    }
    ru, english, bg, fg = values.get(state, ('Проверить токен', 'Check token', '#302947', '#d2c8e3'))
    return english if en else ru, bg, fg


def description(data, en=False):
    reasons = {
        'checker_updated': ('Старый результат сброшен после исправления проверки. Проверьте токен повторно.',
                            'Old result reset after the checker fix. Check the token again.'),
        'client_running': ('Проверка остановлена: закройте Steam и повторите её.',
                           'Check stopped: close Steam and try again.'),
        'accepted': ('Steam подтвердил вход по токену.', 'Steam accepted the token logon.'),
        'rejected': ('Steam отклонил вход по токену.', 'Steam rejected the token logon.'),
        'claims': ('Токен повреждён, просрочен или не подходит для клиента Steam.',
                   'Token is malformed, expired, or not for the Steam client.'),
        'identity': ('Токен относится к другому аккаунту.', 'Token belongs to a different account.'),
        'storage': ('Сохранённый токен отсутствует или недоступен. Импортируйте его повторно.',
                    'Saved token is missing or unreadable. Import it again.'),
        'rate_limit': ('Steam ограничил запросы. Повторите проверку позднее.',
                       'Steam rate limited the check. Try again later.'),
        'confirmation': ('Нужно подтверждение Steam. Валидность не установлена.',
                         'Steam requires confirmation. Validity is unconfirmed.'),
        'cancelled': ('Проверка остановлена. Повторите её.', 'Check stopped. Run it again.'),
        'timeout': ('Steam не ответил вовремя. Повторите проверку.', 'Steam timed out. Try again.'),
        'connection': ('Нет соединения с серверами Steam. Повторите проверку.',
                       'Could not connect to Steam servers. Try again.'),
    }
    pair = reasons.get(data.get('reason'), ('Результат не подтверждён. Повторите проверку.',
                                           'Result is unconfirmed. Try again.'))
    text = pair[bool(en)]
    if 'code' in data:
        text += f" (EResult {data['code']})"
    if data.get('checked'):
        text += '\n' + time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(data['checked']))
    return text
