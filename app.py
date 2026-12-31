"""Windows launcher. Authentication is ultimately validated by Steam."""
import token_status
import base64
import ctypes
from ctypes import wintypes
import json
import math
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import threading
import time
import tkinter as tk
import queue
import gc
from functools import lru_cache
import struct
import customtkinter as ctk
from krite_ui import Navigation, glyph, initial_color
from amethyst_ui import ProfilePanel, SourceTabs, GroupOverview, rounded_avatar
from account_canvas import AccountCanvas
from bulk_import_ui import BulkImportPanel
from group_widgets import GroupList, GroupPicker
import zlib
import uuid
from tkinter import messagebox
from PIL import Image, ImageDraw
from update_client import REPOSITORY
from io import BytesIO
from html import unescape
from urllib.parse import urlsplit, urlencode
from datetime import datetime, timezone
from urllib.request import Request, build_opener, HTTPRedirectHandler

try:
    from build_info import VERSION
except ImportError:
    VERSION = '1.0.0'
LANGUAGE = 'ru'

FAILED_LOGIN = 'Steam не подтвердил вход · время ожидания истекло'
LOGIN_PROMPT = 'Вход не подтверждён · проверьте окно Steam'
LOGIN_REJECTED = 'Неверные данные аккаунта · вход не завершён'


def clipboard_shortcut(event, platform=None):
    if not (getattr(event, 'state', 0) & 4):
        return None
    if (platform or sys.platform) == 'win32':
        action = {65: 'all', 67: 'copy', 86: 'paste', 88: 'cut'}.get(getattr(event, 'keycode', 0))
        if action:
            return action
    return {'a': 'all', 'c': 'copy', 'v': 'paste', 'x': 'cut', 'ф': 'all', 'с': 'copy', 'м': 'paste', 'ч': 'cut', 'cyrillic_ef': 'all', 'cyrillic_es': 'copy', 'cyrillic_em': 'paste', 'cyrillic_che': 'cut'}.get(getattr(event, 'keysym', '').casefold())


def allowed_avatar_url(url):
    parsed = urlsplit(url)
    host = (parsed.hostname or '').lower()
    return parsed.scheme == 'https' and parsed.port in (None, 443) and parsed.username is None and parsed.password is None and (host == 'steamcommunity.com' or host == 'steamstatic.com' or host.endswith('.steamstatic.com'))


class SteamRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not allowed_avatar_url(newurl):
            raise ValueError('Unexpected avatar redirect')
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def public_download(url, limit=2 * 1024 * 1024):
    if not allowed_avatar_url(url):
        raise ValueError('Unexpected avatar host')
    request = Request(url, headers={'User-Agent': 'krite-account-manager/5.0'})
    with build_opener(SteamRedirect()).open(request, timeout=5) as response:
        data = response.read(limit + 1)
    if len(data) > limit:
        raise ValueError('Avatar response too large')
    return data


def avatar_url(profile):
    match = re.search(r'<avatarFull>\s*(?:<!\[CDATA\[)?(https://[^<\]\s]+)(?:\]\]>)?\s*</avatarFull>', profile)
    if not match:
        for tag in re.findall(r'<meta\b[^>]+>', profile, flags=re.I):
            attributes = dict((key.lower(), value) for key, quote, value in re.findall(r'([\w:-]+)\s*=\s*([\"\x27])(.*?)\2', tag))
            if attributes.get('property', '').lower() == 'og:image':
                url = unescape(attributes.get('content', ''))
                if allowed_avatar_url(url):
                    return url
        raise ValueError('Avatar unavailable')
    url = unescape(match.group(1))
    if not allowed_avatar_url(url):
        raise ValueError('Unexpected avatar host')
    return url


def decode_avatar(data):
    with Image.open(BytesIO(data)) as source:
        if source.width > 1024 or source.height > 1024 or source.width < 1 or source.height < 1:
            raise ValueError('Avatar dimensions exceeded')
        source.load()
        side = min(source.size)
        left, top = (source.width - side) // 2, (source.height - side) // 2
        image = source.crop((left, top, left + side, top + side)).convert('RGBA').resize((192, 192), Image.Resampling.LANCZOS)
    image.putalpha(avatar_mask())
    return image


@lru_cache(maxsize=1)
def avatar_mask():
    # The same immutable alpha mask is used for every 192 px thumbnail.
    radius = 40
    mask = Image.new('L', (192, 192))
    pixels = []
    for y in range(192):
        for x in range(192):
            dx = max(radius - x - .5, 0, x + .5 - (192 - radius))
            dy = max(radius - y - .5, 0, y + .5 - (192 - radius))
            pixels.append(round(255 * max(0, min(1, radius + .5 - math.hypot(dx, dy)))))
    mask.putdata(pixels)
    return mask


def history_steam_id(sid):
    """Validate metadata identifiers without changing token claim validation."""
    return isinstance(sid, str) and re.fullmatch(r'[0-9]{17}', sid) is not None and (
        76561197960265728 < int(sid) <= 76561202255233023
        or re.fullmatch(r'7656119[0-9]{10}', sid) is not None)


def native_history_entry(raw, sid):
    fields = {key.casefold(): value for key, value in raw.items()}
    return fields.get('kritesource') != 'bulk' and fields.get('accountname') not in ('', None, 'user_' + sid)


class Avatars:
    def __init__(self, folder, steam=None):
        self.folder = Path(folder)
        self.steam = Path(steam) if steam else None

    def local(self, sid):
        """Read disk only, including stale copies while the network refreshes."""
        if not history_steam_id(sid):
            raise ValueError('Invalid SteamID')
        paths = []
        if self.steam is not None:
            paths.extend(self.steam / 'config' / 'avatarcache' / (sid + ext)
                         for ext in ('.png', '.jpg', '.jpeg'))
        cache = self.folder / (sid + '.png')
        paths.append(cache)
        for path in paths:
            try:
                info = path.stat()
                if info.st_size <= 2 * 1024 * 1024:
                    return decode_avatar(path.read_bytes()), path == cache and time.time()-info.st_mtime >= 86400
            except (OSError, ValueError, SyntaxError, Image.DecompressionBombError):
                continue
        return None, True

    def fetch(self, sid):
        cached, stale = self.local(sid)
        if not stale:
            return cached
        path = self.folder / (sid + '.png')
        try:
            try:
                profile = public_download(f'https://steamcommunity.com/profiles/{sid}?xml=1', limit=512 * 1024).decode('utf-8', errors='replace')
                url = avatar_url(profile)
            except Exception:
                profile = public_download(f'https://steamcommunity.com/profiles/{sid}', limit=1024 * 1024).decode('utf-8', errors='replace')
                url = avatar_url(profile)
            data = public_download(url)
            image = decode_avatar(data)
            atomic_write(path, data)
            return image
        except Exception:
            if cached is not None:
                return cached
            raise


def claims(token):
    if len(token) > 32768 or not re.fullmatch(r'[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+', token):
        raise ValueError('Нужен полный JWT из трёх частей.')
    part = token.split('.')[1]
    data = json.loads(base64.urlsafe_b64decode(part + '=' * (-len(part) % 4)))
    if not isinstance(data, dict):
        raise ValueError('Неверное содержимое токена.')
    audience = data.get('aud', [])
    if not isinstance(audience, list) or 'client' not in audience or data.get('iss') != 'steam':
        raise ValueError('Токен не предназначен для клиента Steam.')
    if type(data.get('exp')) not in (int, float) or not math.isfinite(data['exp']) or data['exp'] <= time.time():
        raise ValueError('Срок действия токена истёк или не указан.')
    sid = data.get('sub', '')
    if not isinstance(sid, str) or not re.fullmatch(r'7656119\d{10}', sid):
        raise ValueError('В токене отсутствует корректный SteamID64.')
    return data


def parse_vdf(text):
    pattern = re.compile(r'\s+|//[^\n]*|"(?:\\.|[^"\\])*"|[{}]|[^\s{}"]+')
    tokens = []
    end = 0
    for match in pattern.finditer(text.lstrip('\ufeff')):
        if match.start() != end:
            raise ValueError('Не удалось разобрать VDF. Изменения отменены.')
        end = match.end()
        raw = match.group()
        if raw.isspace() or raw.startswith('//'):
            continue
        tokens.append((raw, raw in ('{', '}')))
    if end != len(text.lstrip('\ufeff')):
        raise ValueError('Незавершённая строка VDF.')
    position = 0

    def atom(raw):
        return re.sub(r'\\(["\\])', r'\1', raw[1:-1]) if raw.startswith('"') else raw

    def block(nested=False):
        nonlocal position
        result = {}
        while position < len(tokens):
            raw, control = tokens[position]
            position += 1
            if control:
                if raw == '}' and nested:
                    return result
                raise ValueError('Неверная структура VDF.')
            key = atom(raw)
            if key in result:
                raise ValueError('Повторяющиеся ключи VDF. Изменения отменены.')
            if position == len(tokens):
                raise ValueError('Отсутствует значение VDF.')
            value, control = tokens[position]
            position += 1
            if control and value == '{':
                result[key] = block(True)
            elif control:
                raise ValueError('Отсутствует значение VDF.')
            else:
                result[key] = atom(value)
        if nested:
            raise ValueError('Незакрытый блок VDF.')
        return result

    return block()


def dump_vdf(data, level=0):
    def quote(value):
        return '"' + str(value).replace('\\', '\\\\').replace('"', '\\"') + '"'
    lines = []
    prefix = '\t' * level
    for key, value in data.items():
        if isinstance(value, dict):
            lines.extend([prefix + quote(key), prefix + '{', dump_vdf(value, level + 1).rstrip(), prefix + '}'])
        else:
            lines.append(prefix + quote(key) + '\t\t' + quote(value))
    return '\n'.join(lines) + '\n'


def branch(data, *keys):
    for key in keys:
        actual = next((k for k in data if k.casefold() == key.casefold()), key)
        data = data.setdefault(actual, {})
        if not isinstance(data, dict):
            raise ValueError('Неожиданная структура настроек Steam.')
    return data


def protect(token, login):
    class Blob(ctypes.Structure):
        _fields_ = [('cbData', wintypes.DWORD), ('pbData', ctypes.POINTER(ctypes.c_ubyte))]
    secret = ctypes.create_string_buffer(token.encode('ascii'))
    entropy = ctypes.create_string_buffer(login.encode('utf-8'))
    source = Blob(len(token), ctypes.cast(secret, ctypes.POINTER(ctypes.c_ubyte)))
    extra = Blob(len(login.encode('utf-8')), ctypes.cast(entropy, ctypes.POINTER(ctypes.c_ubyte)))
    output = Blob()
    library = ctypes.WinDLL('crypt32', use_last_error=True)
    library.CryptProtectData.argtypes = [ctypes.POINTER(Blob), wintypes.LPCWSTR, ctypes.POINTER(Blob), ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(Blob)]
    library.CryptProtectData.restype = wintypes.BOOL
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    kernel.LocalFree.argtypes = [ctypes.c_void_p]
    kernel.LocalFree.restype = ctypes.c_void_p
    try:
        if not library.CryptProtectData(ctypes.byref(source), None, ctypes.byref(extra), None, None, 1, ctypes.byref(output)):
            raise OSError('Windows DPAPI не смог сохранить токен.')
        return ctypes.string_at(output.pbData, output.cbData).hex()
    finally:
        ctypes.memset(secret, 0, ctypes.sizeof(secret))
        if output.pbData:
            kernel.LocalFree(output.pbData)


def token_vault_path():
    return Path(os.environ['LOCALAPPDATA']) / 'krite-token-login' / 'tokens.vdf'


def unprotect(encoded, login):
    """Use Windows DPAPI for the current Windows user's saved credential."""
    class Blob(ctypes.Structure):
        _fields_ = [('cbData', wintypes.DWORD), ('pbData', ctypes.POINTER(ctypes.c_ubyte))]
    raw = bytes.fromhex(encoded)
    secret = ctypes.create_string_buffer(raw)
    entropy = ctypes.create_string_buffer(login.encode('utf-8'))
    source = Blob(len(raw), ctypes.cast(secret, ctypes.POINTER(ctypes.c_ubyte)))
    extra = Blob(len(login.encode('utf-8')), ctypes.cast(entropy, ctypes.POINTER(ctypes.c_ubyte)))
    output = Blob()
    library = ctypes.WinDLL('crypt32', use_last_error=True)
    library.CryptUnprotectData.argtypes = [ctypes.POINTER(Blob), ctypes.c_void_p, ctypes.POINTER(Blob), ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(Blob)]
    library.CryptUnprotectData.restype = wintypes.BOOL
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    kernel.LocalFree.argtypes = [ctypes.c_void_p]
    kernel.LocalFree.restype = ctypes.c_void_p
    try:
        if not library.CryptUnprotectData(ctypes.byref(source), None, ctypes.byref(extra), None, None, 1, ctypes.byref(output)):
            raise ValueError('Не удалось прочитать сохранённый токен. Добавьте аккаунт повторно.')
        return ctypes.string_at(output.pbData, output.cbData).decode('ascii')
    finally:
        if output.pbData:
            ctypes.memset(output.pbData, 0, output.cbData)
            kernel.LocalFree(output.pbData)


def saved_token(root, sid, login, *, validate=True):
    path = token_vault_path()
    vault = parse_vdf(path.read_text(encoding='utf-8-sig')) if path.exists() else {}
    record = branch(vault, 'tokens').get(sid)
    if isinstance(record, dict):
        token = unprotect(record['data'], record['login'])
    else:
        path = Path(os.environ['LOCALAPPDATA']) / 'Steam' / 'local.vdf'
        local = parse_vdf(path.read_text(encoding='utf-8-sig')) if path.exists() else {}
        key = format(zlib.crc32(login.encode('utf-8')) & 0xffffffff, 'x') + '1'
        encoded = branch(local, 'MachineUserConfigStore', 'Software', 'Valve', 'Steam', 'ConnectCache').get(key)
        if not isinstance(encoded, str):
            raise ValueError('Сохранённый токен отсутствует. Повторите массовую загрузку.')
        token = unprotect(encoded, login)
    if validate and claims(token)['sub'] != sid:
        raise ValueError('SteamID сохранённого токена не совпадает с аккаунтом.')
    return token


def steam_is_running():
    processes = subprocess.run(['tasklist', '/FO', 'CSV', '/NH'], capture_output=True, creationflags=0x08000000, check=True, timeout=5).stdout.lower()
    return b'"steam.exe"' in processes or b'"steamwebhelper.exe"' in processes


_launch_lock = threading.Lock()


def launch_external(executable, *args):
    command = [str(executable), *args]
    if sys.platform != 'win32' or not getattr(sys, 'frozen', False):
        return subprocess.Popen(command, cwd=executable.parent)
    # PyInstaller's DLL search directory is inherited by Windows child processes.
    bundle = os.path.normcase(os.path.abspath(sys._MEIPASS))
    env = os.environ.copy()
    env['PATH'] = os.pathsep.join(
        entry for entry in env.get('PATH', '').split(os.pathsep)
        if entry and not (os.path.normcase(os.path.abspath(entry.strip('"'))) + os.sep).startswith(bundle + os.sep))
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    set_dir = kernel.SetDllDirectoryW
    set_dir.argtypes = [wintypes.LPCWSTR]
    set_dir.restype = wintypes.BOOL
    with _launch_lock:
        if not set_dir(None):
            raise ctypes.WinError(ctypes.get_last_error())
        try:
            return subprocess.Popen(command, cwd=executable.parent, env=env)
        finally:
            set_dir(sys._MEIPASS)


def close_steam(executable, timeout=6):
    if not steam_is_running():
        return
    launch_external(executable, '-shutdown')
    deadline = time.monotonic() + timeout
    while steam_is_running():
        if time.monotonic() >= deadline:
            subprocess.run(['taskkill', '/F', '/IM', 'steam.exe', '/IM', 'steamwebhelper.exe'], capture_output=True, creationflags=0x08000000, check=False, timeout=10)
            for attempt in range(20):
                if not steam_is_running():
                    return
                time.sleep(.25)
            raise ValueError('Не удалось закрыть Steam. Проверьте права доступа и повторите вход.')
        time.sleep(.25)


def active_session():
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r'Software\Valve\Steam\ActiveProcess') as key:
            return int(winreg.QueryValueEx(key, 'pid')[0]), int(winreg.QueryValueEx(key, 'ActiveUser')[0])
    except (OSError, ValueError, TypeError):
        return 0, 0


def process_is_steam(pid):
    if sys.platform != 'win32':
        return False
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    kernel.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel.OpenProcess.restype = wintypes.HANDLE
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel.CloseHandle.restype = wintypes.BOOL
    kernel.QueryFullProcessImageNameW.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD)]
    kernel.QueryFullProcessImageNameW.restype = wintypes.BOOL
    handle = kernel.OpenProcess(0x1000, False, pid)
    if not handle:
        return False
    try:
        buffer = ctypes.create_unicode_buffer(32768)
        length = wintypes.DWORD(len(buffer))
        return bool(kernel.QueryFullProcessImageNameW(handle, 0, buffer, ctypes.byref(length))) and buffer.value.replace('\\', '/').rsplit('/', 1)[-1].lower() == 'steam.exe'
    finally:
        kernel.CloseHandle(handle)


class LoginWindowWatch:
    def __init__(self):
        self.process = None
        if sys.platform != 'win32':
            return
        path = Path(getattr(sys, '_MEIPASS', Path(__file__).parent)) / 'assets' / 'steam_login_watch.ps1'
        try:
            script = path.read_text(encoding='utf-8')
            self.process = subprocess.Popen(['powershell.exe', '-NoProfile', '-NonInteractive', '-Command', script], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=0x08000000)
        except (OSError, ValueError):
            pass

    def detected(self):
        return self.process is not None and self.process.poll() in (42, 43)

    def rejected(self):
        return self.process is not None and self.process.poll() == 43

    def close(self):
        if self.process is not None and self.process.poll() is None:
            try:
                self.process.terminate()
                try:
                    self.process.wait(timeout=.3)
                except subprocess.TimeoutExpired:
                    self.process.kill()
                    self.process.wait(timeout=.3)
            except OSError:
                pass


def wait_for_login(steam_id, previous_pid=0, cancel=None, timeout=12):
    if cancel is not None and cancel.is_set():
        return False
    watcher = LoginWindowWatch()
    try:
        return monitor_login(steam_id, previous_pid, cancel, timeout, watcher)
    finally:
        watcher.close()


def monitor_login(steam_id, previous_pid=0, cancel=None, timeout=12, watcher=None):
    expected = int(steam_id) & 0xffffffff
    deadline = time.monotonic() + timeout
    confirmed = None
    while time.monotonic() < deadline:
        if cancel is not None and cancel.is_set():
            return False
        pid, user = active_session()
        if pid > 0 and pid != previous_pid and user == expected:
            if process_is_steam(pid):
                if confirmed == (pid, user):
                    return True
                confirmed = (pid, user)
            else:
                confirmed = None
        else:
            confirmed = None
        if cancel is not None:
            cancel.wait(.25)
        else:
            time.sleep(.25)
    # A sign-in window may flash during a successful startup. Only use its
    # message after the full confirmation period, never as an early failure.
    if cancel is not None and cancel.is_set():
        return False
    if watcher is not None and watcher.detected():
        return LOGIN_REJECTED if watcher.rejected() else LOGIN_PROMPT
    return False


def disable_chooser(document):
    found = False
    def visit(node):
        nonlocal found
        for key, value in list(node.items()):
            if key.casefold() == 'alwaysshowuserchooser':
                node[key] = '0'
                found = True
            elif isinstance(value, dict):
                visit(value)
    visit(document)
    if not found:
        branch(document, 'InstallConfigStore', 'Software', 'Valve', 'Steam')['AlwaysShowUserChooser'] = '0'


INVISIBLE_STATE = 7


def friend_preferences(value):
    # Some Steam localconfig files contain another layer of JSON escaping.
    for _ in range(3):
        if isinstance(value, dict):
            return value
        if not isinstance(value, str):
            break
        try:
            value = json.loads(value)
        except json.JSONDecodeError:
            if not value.lstrip().startswith('{\\"'):
                raise ValueError('Не удалось прочитать настройки статуса Steam.') from None
            try:
                value = json.loads('"' + value + '"')
            except json.JSONDecodeError:
                raise ValueError('Не удалось прочитать настройки статуса Steam.') from None
    if isinstance(value, dict):
        return value
    raise ValueError('Не удалось прочитать настройки статуса Steam.')


def invisible_preferences(steam, sid):
    if not history_steam_id(sid):
        raise ValueError('Неверный SteamID для статуса.')
    account_id = str(int(sid) & 0xffffffff)
    path = Path(steam) / 'userdata' / account_id / 'config' / 'localconfig.vdf'
    document = parse_vdf(path.read_text(encoding='utf-8-sig')) if path.exists() else {}
    root = branch(document, 'UserLocalConfigStore')
    matched = False
    def visit(node):
        nonlocal matched
        for key, value in list(node.items()):
            lower = key.casefold()
            if lower == 'epersonastate' and not isinstance(value, dict):
                node[key] = str(INVISIBLE_STATE)
            elif lower.startswith('friendstorelocalprefs_') and key[len('FriendStoreLocalPrefs_'):] in (account_id, f'[U:1:{account_id}]', f'U:1:{account_id}'):
                if not isinstance(value, str):
                    raise ValueError('Повреждены настройки статуса Steam.')
                preferences = friend_preferences(value)
                preferences['ePersonaState'] = INVISIBLE_STATE
                node[key] = json.dumps(preferences, ensure_ascii=False, separators=(',', ':'))
                matched = True
            elif isinstance(value, dict):
                visit(value)
    visit(root)
    if not matched:
        branch(root, 'WebStorage')['FriendStoreLocalPrefs_' + account_id] = json.dumps({'ePersonaState': INVISIBLE_STATE, 'strNonFriendsAllowedToMsg': ''}, separators=(',', ':'))
    friends = branch(root, 'friends')
    existing = next((key for key in friends if key.casefold() == 'personastate'), 'PersonaState')
    friends[existing] = str(INVISIBLE_STATE)
    return path, document


def optional_invisible_preferences(steam, sid):
    try:
        path, document = invisible_preferences(steam, sid)
        return path, document, ''
    except (ValueError, OSError, UnicodeError):
        # A nonessential presence preference must never block authentication.
        return None, None, 'Статус «Невидимка» не применён: настройки Steam недоступны'


def preparation_error(error):
    if isinstance(error, ValueError):
        return str(error)
    if isinstance(error, OSError):
        code = getattr(error, 'winerror', None) or error.errno
        detail = {2: 'файл не найден', 3: 'папка не найдена', 5: 'нет доступа',
                  13: 'нет доступа', 32: 'файл занят другой программой',
                  33: 'файл заблокирован'}.get(code, 'ошибка Windows' if code else 'ошибка доступа или запуска Steam')
        filename = getattr(error, 'filename', None)
        target = (' · ' + str(filename).replace('\\', '/').rsplit('/', 1)[-1]) if filename else ''
        return 'Не удалось подготовить вход: ' + detail + target + (f' (код {code})' if code else '')
    return 'Ошибка подготовки входа (' + type(error).__name__ + ')'


def install_token(token, login, *, launch=True, manage_client=True):
    if sys.platform != 'win32':
        raise OSError('Требуется Windows и установленный клиент Steam.')
    import winreg
    data = claims(token)
    requested_login = login.strip()
    login = requested_login or 'user_' + data['sub'][-6:]
    if not re.fullmatch(r'[A-Za-z0-9_]{2,64}', login):
        raise ValueError('Логин должен содержать 2–64 латинских символа, цифры или _.')
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r'Software\Valve\Steam') as key:
        steam = Path(winreg.QueryValueEx(key, 'SteamPath')[0])
    executable = steam / 'steam.exe'
    if not executable.is_file():
        raise FileNotFoundError('Не найден steam.exe.')
    known_path = steam / 'config' / 'loginusers.vdf'
    if not requested_login and known_path.exists():
        known = branch(parse_vdf(known_path.read_text(encoding='utf-8-sig')), 'users').get(data['sub'], {})
        if isinstance(known, dict):
            previous_login = next((value for key, value in known.items() if key.casefold() == 'accountname'), '')
            if isinstance(previous_login, str) and previous_login.strip():
                login = previous_login.strip()
    if manage_client:
        close_steam(executable)
    previous_pid = active_session()[0] if launch else 0
    encrypted = protect(token, login)
    paths = [steam / 'config' / 'config.vdf', steam / 'config' / 'loginusers.vdf', Path(os.environ['LOCALAPPDATA']) / 'Steam' / 'local.vdf']
    paths.append(token_vault_path())
    documents = [parse_vdf(p.read_text(encoding='utf-8-sig')) if p.exists() else {} for p in paths]
    branch(documents[3], 'tokens')[data['sub']] = {'login': login, 'data': encrypted}
    persona_path, persona_document, warning = optional_invisible_preferences(steam, data['sub']) if launch else (None, None, '')
    if persona_path is not None:
        paths.append(persona_path)
        documents.append(persona_document)
    if launch:
        disable_chooser(documents[0])
    account = branch(documents[0], 'InstallConfigStore', 'Software', 'Valve', 'Steam', 'Accounts').setdefault(login, {})
    if not isinstance(account, dict):
        raise ValueError('Повреждена запись аккаунта Steam.')
    account['SteamID'] = data['sub']
    users = branch(documents[1], 'users')
    for user in users.values() if launch else ():
        if isinstance(user, dict):
            user['MostRecent'] = '0'
            for field in list(user):
                if field.casefold() == 'autologin':
                    del user[field]
            user['AutoLogin'] = '0'
    entry = users.setdefault(data['sub'], {})
    if not isinstance(entry, dict):
        raise ValueError('Повреждена запись пользователя Steam.')
    entry.update(AccountName=login, RememberPassword='1', AllowAutoLogin='1', Timestamp=str(int(time.time())))
    if launch:
        entry.update(MostRecent='1', AutoLogin='1', WantsOfflineMode='0', SkipOfflineModeWarning='0')
    else:
        entry.setdefault('MostRecent', '0')
        entry.setdefault('AutoLogin', '0')
    if not launch:
        entry['KriteSource'] = 'bulk'
    entry.setdefault('PersonaName', login)
    cache_key = format(zlib.crc32(login.encode('utf-8')) & 0xffffffff, 'x') + '1'
    branch(documents[2], 'MachineUserConfigStore', 'Software', 'Valve', 'Steam', 'ConnectCache')[cache_key] = encrypted
    backup = Path(os.environ['LOCALAPPDATA']) / 'SteamTokenClient' / 'Backups' / (str(time.time_ns()) + '-' + uuid.uuid4().hex)
    backup.mkdir(parents=True)
    original = {}
    for i, path in enumerate(paths):
        original[path] = path.read_bytes() if path.exists() else None
        if path.exists():
            shutil.copy2(path, backup / f'{i}-{path.name}')
    registry_values = {}
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r'Software\Valve\Steam', 0, winreg.KEY_READ | winreg.KEY_WRITE) as key:
        for name in ('AutoLoginUser', 'RememberPassword'):
            try:
                registry_values[name] = winreg.QueryValueEx(key, name)
            except FileNotFoundError:
                registry_values[name] = None
        (backup / 'restore.json').write_text(json.dumps({'files': [str(p) for p in paths], 'existed': [original[p] is not None for p in paths], 'registry': registry_values}, indent=2), encoding='utf-8')
        changed = []
        try:
            for path, document in zip(paths, documents):
                try:
                    path.parent.mkdir(parents=True, exist_ok=True)
                    temporary = path.with_name(path.name + '.token-client.tmp')
                    try:
                        temporary.write_text(dump_vdf(document), encoding='utf-8')
                        os.replace(temporary, path)
                        changed.append(path)
                    finally:
                        temporary.unlink(missing_ok=True)
                except OSError:
                    if path != persona_path:
                        raise
                    warning = 'Статус «Невидимка» не применён: настройки Steam недоступны'
            if launch:
                winreg.SetValueEx(key, 'AutoLoginUser', 0, winreg.REG_SZ, login)
                winreg.SetValueEx(key, 'RememberPassword', 0, winreg.REG_DWORD, 1)
                launch_external(executable)
        except Exception:
            for path in reversed(changed):
                if original[path] is None:
                    path.unlink(missing_ok=True)
                else:
                    path.write_bytes(original[path])
            for name, value in registry_values.items():
                if value is not None:
                    winreg.SetValueEx(key, name, 0, value[1], value[0])
                else:
                    try:
                        winreg.DeleteValue(key, name)
                    except FileNotFoundError:
                        pass
            raise
    return {'backup': str(backup), 'steam_id': data['sub'], 'previous_pid': previous_pid, 'warning': warning}


def import_tokens(text, *, launch=False, progress=None):
    """Save each unique account once. Reports contain no credential values."""
    if len(text) > 4 * 1024 * 1024:
        raise ValueError('Слишком большой пакет: максимум 4 МБ.')
    lines = [(number, line.strip()) for number, line in enumerate(text.splitlines(), 1) if line.strip()]
    if not lines or len(lines) > 1000:
        raise ValueError('Вставьте от 1 до 1000 токенов, каждый с новой строки.')
    rows, pending, seen = [], [], set()
    for number, token in lines:
        try:
            data = claims(token)
        except Exception:
            rows.append((number, 'error', 'Некорректный или просроченный токен'))
            continue
        sid = data['sub']
        if sid in seen:
            rows.append((number, 'duplicate', sid))
            continue
        seen.add(sid)
        pending.append((number, sid, token))
    saved = []
    if pending:
        root = steam_root()
        close_steam(root / 'steam.exe')
        for number, sid, token in pending:
            try:
                install_token(token, '', launch=False, manage_client=False)
            except Exception as error:
                rows.append((number, 'error', preparation_error(error)))
            else:
                rows.append((number, 'saved', sid))
                saved.append(sid)
            if progress is not None:
                progress(len(rows), len(lines))
    launch_error = ''
    if launch and saved:
        try:
            Accounts(root).change(saved[-1])
        except Exception as error:
            launch_error = preparation_error(error)
    return {'rows': sorted(rows), 'saved': len(saved),
            'duplicates': sum(row[1] == 'duplicate' for row in rows),
            'errors': sum(row[1] == 'error' for row in rows),
            'launched': bool(launch and saved and not launch_error), 'launch_error': launch_error}


def steam_root():
    if sys.platform != 'win32':
        raise ValueError('Steam доступен только на Windows.')
    import winreg
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r'Software\Valve\Steam') as key:
        root = Path(winreg.QueryValueEx(key, 'SteamPath')[0])
    if not (root / 'steam.exe').is_file():
        raise ValueError('Не найден Steam. Установите и запустите клиент.')
    return root


def atomic_write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    stamp = f'{os.getpid()}.{threading.get_ident()}.{time.time_ns()}'
    temporary = path.with_name(path.name + '.' + stamp + '.tmp')
    try:
        temporary.write_bytes(data)
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


class Accounts:
    def __init__(self, root, state=None):
        self.root = Path(root)
        self.path = self.root / 'config' / 'loginusers.vdf'
        self.state = Path(state) if state is not None else Path(os.environ['LOCALAPPDATA']) / 'krite-token-login' / 'accounts.json'

    def load(self):
        if not self.state.exists():
            return {'accounts': {}, 'removed': []}
        result = json.loads(self.state.read_text(encoding='utf-8'))
        if not isinstance(result, dict) or not isinstance(result.get('accounts'), dict) or not isinstance(result.get('removed'), list):
            raise ValueError('Повреждён список аккаунтов krite. Исходный файл сохранён.')
        for sid, account in result['accounts'].items():
            if not history_steam_id(sid) or not isinstance(account, dict) or account.get('steam_id') != sid or not all(isinstance(account.get(field, ''), str) for field in ('name', 'login', 'timestamp', 'group_id', 'source')):
                raise ValueError('Повреждена запись истории krite. Исходный файл сохранён.')
        if not all(history_steam_id(sid) for sid in result['removed']):
            raise ValueError('Повреждён список удалённых аккаунтов.')
        groups = result.get('groups', {})
        if not isinstance(groups, dict) or not all(isinstance(k, str) and isinstance(v, str) for k, v in groups.items()):
            raise ValueError('Повреждён список групп.')
        return result

    def save(self, data):
        atomic_write(self.state, json.dumps(data, ensure_ascii=False, indent=2).encode('utf-8'))

    def document(self):
        if not self.path.exists():
            return {'users': {}}
        doc = parse_vdf(self.path.read_text(encoding='utf-8-sig'))
        branch(doc, 'users')
        return doc

    def sync(self, restore=None, *, clean_stale=True):
        state = self.load()
        # Previous checker sessions used explicit LogOff. Their cached verdicts
        # are not evidence of current validity; keep diagnostics for reference.
        for account in state['accounts'].values():
            report = account.get('token_status')
            if isinstance(report, dict) and report and report.get('checker_revision') != token_status.CHECKER_REVISION:
                account['token_status_previous'] = {key: report[key] for key in
                    ('state', 'reason', 'checked', 'code') if key in report}
                account['token_status'] = dict(state='unknown', reason='checker_updated',
                    checker_revision=token_status.CHECKER_REVISION)
        removed = set(state['removed'])
        restoring = {restore} if isinstance(restore, str) else set(restore or ())
        removed.difference_update(restoring)
        users = branch(self.document(), 'users')
        # A stale saved record alone is not a new sign-in. Only an actual
        # active Steam client can restore a previously excluded native profile.
        if removed.intersection(users) and sys.platform == 'win32':
            try:
                pid, active = active_session()
                if pid and active and process_is_steam(pid):
                    sid = str(76561197960265728 + active)
                    raw = users.get(sid)
                    if sid in removed and isinstance(raw, dict) and native_history_entry(raw, sid):
                        removed.remove(sid)
            except (OSError, ValueError, subprocess.SubprocessError):
                pass
        for sid, raw in users.items():
            if not history_steam_id(sid) or not isinstance(raw, dict):
                continue
            if sid in removed:
                continue
            fields = {key.casefold(): value for key, value in raw.items()}
            if not all(isinstance(fields.get(key, ''), str) for key in ('accountname', 'personaname', 'timestamp')):
                raise ValueError('Повреждена запись аккаунта в loginusers.vdf.')
            if not fields.get('accountname') and not fields.get('personaname'):
                continue
            previous = state['accounts'].get(sid, {})
            is_bulk = fields.get('kritesource') == 'bulk' or fields.get('accountname') == 'user_' + sid
            # IDs outside the legacy token range are metadata-only native
            # profiles; never admit them to token-related operations.
            legacy_id = re.fullmatch(r'7656119[0-9]{10}', sid) is not None
            if not legacy_id and (is_bulk or not native_history_entry(raw, sid)):
                continue
            source = 'bulk' if is_bulk else previous.get('source', '')
            if not is_bulk and (not legacy_id or (not previous and sid not in restoring and native_history_entry(raw, sid))):
                source = 'steam'
            state['accounts'][sid] = {'steam_id': sid, 'login': fields.get('accountname', ''), 'name': fields.get('personaname') or fields.get('accountname', sid), 'timestamp': fields.get('timestamp', '0'), 'remembered': fields.get('rememberpassword') == '1', 'result': previous.get('result', ''), 'pinned': previous.get('pinned') is True, 'group_id': previous.get('group_id', ''), 'token_status': previous.get('token_status', {}), 'source': source}
            if 'token_status_previous' in previous:
                state['accounts'][sid]['token_status_previous'] = previous['token_status_previous']
        # Steam can restore a stale copy after a reboot. Never edit a live client file.
        stale = removed.intersection(users)
        if stale and clean_stale:
            try:
                pid = active_session()[0]
                if not (sys.platform == "win32" and pid and process_is_steam(pid)) and not steam_is_running():
                    snapshot = self.path.read_bytes()
                    fresh = parse_vdf(snapshot.decode('utf-8-sig'))
                    records = branch(fresh, 'users')
                    for sid in stale:
                        records.pop(sid, None)
                    if self.path.read_bytes() == snapshot and self.load()['removed'] == state['removed']:
                        atomic_write(self.path, dump_vdf(fresh).encode('utf-8'))
            except (OSError, ValueError, subprocess.SubprocessError):
                pass  # Keep the exclusion and retry on the next refresh.
        state['removed'] = sorted(removed)
        for sid in removed:
            state['accounts'].pop(sid, None)
        if not self.state.exists() or self.load() != state:
            self.save(state)
        return sorted(state['accounts'].values(), key=lambda account: (
            not account.get('pinned', False), str(account.get('name', '')).casefold(), account['steam_id']))

    def edit_group(self, name, group_id=None, delete=False):
        state = self.load()
        groups = state.setdefault('groups', {})
        if group_id is not None and group_id not in groups:
            raise ValueError('Выберите группу.')
        if delete:
            del groups[group_id]
            for account in state['accounts'].values():
                if account.get('group_id') == group_id:
                    account['group_id'] = ''
        else:
            name = ' '.join(name.split())
            if name in ('Все группы', 'Без группы', 'Выберите группу.') or not 1 <= len(name) <= 60 or any(n.casefold() == name.casefold() for key, n in groups.items() if key != group_id):
                raise ValueError('Укажите уникальное название группы: 1–60 символов.')
            group_id = group_id or uuid.uuid4().hex
            groups[group_id] = name
        self.save(state)
        return group_id

    def assign_group(self, sid, group_id):
        state = self.load()
        if sid not in state['accounts'] or sid in state['removed']:
            raise ValueError('Аккаунт не найден. Обновите список.')
        if group_id and group_id not in state.get('groups', {}):
            raise ValueError('Выберите группу.')
        state['accounts'][sid]['group_id'] = group_id
        self.save(state)

    def toggle_pin(self, sid):
        state = self.load()
        account = state['accounts'].get(sid)
        if account is None or sid in state['removed']:
            raise ValueError('Аккаунт не найден. Обновите список.')
        account['pinned'] = not account.get('pinned', False)
        self.save(state)
        return account['pinned']

    def mark_result(self, sid, result):
        data = self.load()
        if sid in data['accounts']:
            data['accounts'][sid]['result'] = result
            self.save(data)

    def mark_token_status(self, sid, report):
        self.mark_token_statuses({sid: report})

    def mark_token_statuses(self, reports):
        data = self.load()
        for sid, report in reports.items():
            if sid not in data['accounts'] or sid in data['removed']:
                continue
            safe = {key: report[key] for key in ('state', 'reason', 'checked', 'code', 'checker_revision') if key in report}
            data['accounts'][sid]['token_status'] = safe
            if safe.get('state') == 'valid' and data['accounts'][sid].get('result') == 'invalid':
                data['accounts'][sid]['result'] = ''
        self.save(data)

    def clear_token_status(self, ids):
        data = self.load()
        for sid in ids:
            if sid in data['accounts']:
                data['accounts'][sid].pop('token_status', None)
                data['accounts'][sid]['result'] = ''
        self.save(data)

    def change(self, sid, remove=False):
        if not history_steam_id(sid):
            raise ValueError('Неверный SteamID.')
        state = self.load()
        doc = self.document()
        users = branch(doc, 'users')
        known = state['accounts'].get(sid)
        if sid not in users and known is None:
            raise ValueError('Аккаунт не найден. Обновите список.')
        raw = users.get(sid, known or {})
        login = next((v for k, v in raw.items() if k.casefold() in ('accountname', 'login')), '')
        imported = raw.get('KriteSource') == 'bulk' or (known or {}).get('source') == 'bulk' or login == 'user_' + sid
        if not remove and imported:
            if not re.fullmatch(r'7656119\d{10}', sid):
                raise ValueError('Неверный SteamID.')
            token = saved_token(self.root, sid, login)
            target_login = 'user_' + sid[-6:] if login == 'user_' + sid else login
            return install_token(token, target_login)
        executable = self.root / 'steam.exe'
        close_steam(executable)
        previous_pid = active_session()[0]
        # Steam may flush loginusers.vdf while shutting down. Read it again.
        doc = self.document()
        users = branch(doc, 'users')
        target = users.get(sid)
        if target is None and known is not None:
            target = {'AccountName': known.get('login', ''), 'PersonaName': known.get('name', '')}
        if not isinstance(target, dict):
            raise ValueError('Повреждена запись аккаунта.')
        login = next((value for key, value in target.items() if key.casefold() == 'accountname'), '')
        if not remove and not login:
            raise ValueError('У аккаунта нет сохранённого логина. Войдите в него в Steam и обновите список.')
        if remove:
            users.pop(sid, None)
            for previous in state['removed']:
                users.pop(previous, None)
            state['accounts'].pop(sid, None)
            state['removed'] = sorted(set(state['removed']) | {sid})
        else:
            users[sid] = target
            for user in users.values():
                if not isinstance(user, dict):
                    raise ValueError('Повреждена запись пользователя Steam.')
                for field in ('MostRecent', 'AutoLogin'):
                    for old in list(user):
                        if old.casefold() == field.casefold():
                            del user[old]
                    user[field] = '1' if user is target else '0'
            target.update(WantsOfflineMode='0', SkipOfflineModeWarning='0', Timestamp=str(int(time.time())))
        import winreg
        config_path = self.root / 'config' / 'config.vdf'
        if not remove:
            config_doc = parse_vdf(config_path.read_text(encoding='utf-8-sig')) if config_path.exists() else {}
            # Ordinary password accounts keep their existing chooser preference.
        paths = (self.path, self.state) if remove else (self.path, self.state, config_path)
        vault_path = token_vault_path()
        vault = None
        if remove and vault_path.exists():
            vault = parse_vdf(vault_path.read_text(encoding='utf-8-sig'))
            branch(vault, 'tokens').pop(sid, None)
            paths += (vault_path,)
        persona_path = None
        warning = ''
        if not remove:
            persona_path, persona_document, warning = optional_invisible_preferences(self.root, sid)
            if persona_path is not None:
                paths += (persona_path,)
        originals = {path: path.read_bytes() if path.exists() else None for path in paths}
        backup = Path(os.environ['LOCALAPPDATA']) / 'SteamTokenClient' / 'Backups' / (str(time.time_ns()) + '-' + uuid.uuid4().hex)
        backup.mkdir(parents=True)
        for index, (path, raw) in enumerate(originals.items()):
            if raw is not None:
                (backup / f'{index}-{path.name}').write_bytes(raw)
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r'Software\Valve\Steam', 0, winreg.KEY_READ | winreg.KEY_WRITE) as key:
            registry = {}
            for name in ('AutoLoginUser', 'RememberPassword'):
                try:
                    registry[name] = winreg.QueryValueEx(key, name)
                except FileNotFoundError:
                    registry[name] = None
            (backup / 'restore.json').write_text(json.dumps({'files': [str(p) for p in originals], 'existed': [v is not None for v in originals.values()], 'registry': registry}, indent=2), encoding='utf-8')
            try:
                atomic_write(self.path, dump_vdf(doc).encode('utf-8'))
                self.save(state)
                if vault is not None:
                    atomic_write(vault_path, dump_vdf(vault).encode('utf-8'))
                if not remove:
                    atomic_write(config_path, dump_vdf(config_doc).encode('utf-8'))
                    if persona_path is not None:
                        try:
                            atomic_write(persona_path, dump_vdf(persona_document).encode('utf-8'))
                        except OSError:
                            warning = 'Статус «Невидимка» не применён: настройки Steam недоступны'
                    winreg.SetValueEx(key, 'AutoLoginUser', 0, winreg.REG_SZ, login)
                    winreg.SetValueEx(key, 'RememberPassword', 0, winreg.REG_DWORD, 1)
                    client = launch_external(executable)
                elif registry['AutoLoginUser'] is not None and registry['AutoLoginUser'][0] == login:
                    winreg.SetValueEx(key, 'AutoLoginUser', 0, winreg.REG_SZ, '')
                    winreg.SetValueEx(key, 'RememberPassword', 0, winreg.REG_DWORD, 0)
            except Exception:
                for path, raw in originals.items():
                    if raw is None:
                        path.unlink(missing_ok=True)
                    else:
                        atomic_write(path, raw)
                for name, value in registry.items():
                    if value is None:
                        try:
                            winreg.DeleteValue(key, name)
                        except FileNotFoundError:
                            pass
                    else:
                        winreg.SetValueEx(key, name, 0, value[1], value[0])
                raise
        return {'backup': str(backup), 'steam_id': sid, 'previous_pid': previous_pid, 'warning': warning,
                'client': None if remove else client}

    def remove_many(self, ids):
        """Remove one confirmed snapshot in one transaction and one Steam shutdown."""
        if isinstance(ids, str):
            raise ValueError('Неверный SteamID.')
        ids = set(ids)
        if not ids:
            return {'removed': 0}
        if not all(history_steam_id(sid) for sid in ids):
            raise ValueError('Неверный SteamID.')
        state, doc = self.load(), self.document()
        if ids - (set(state['accounts']) | set(branch(doc, 'users'))):
            raise ValueError('Аккаунт не найден. Обновите список.')
        close_steam(self.root / 'steam.exe')
        # Steam may flush its account list during shutdown.
        state, doc = self.load(), self.document()
        users = branch(doc, 'users')
        logins = set()
        for sid in ids:
            raw = users.get(sid, state['accounts'].get(sid, {}))
            if isinstance(raw, dict):
                logins.update(v for k, v in raw.items() if k.casefold() in ('accountname', 'login') and isinstance(v, str))
            state['accounts'].pop(sid, None)
        state['removed'] = sorted(set(state['removed']) | ids)
        for sid in state['removed']:
            users.pop(sid, None)
        vault_path = token_vault_path()
        documents = {self.path: dump_vdf(doc).encode('utf-8'),
                     self.state: json.dumps(state, ensure_ascii=False, indent=2).encode('utf-8')}
        if vault_path.exists():
            vault = parse_vdf(vault_path.read_text(encoding='utf-8-sig'))
            for sid in ids:
                branch(vault, 'tokens').pop(sid, None)
            documents[vault_path] = dump_vdf(vault).encode('utf-8')
        originals = {p: p.read_bytes() if p.exists() else None for p in documents}
        backup = Path(os.environ['LOCALAPPDATA']) / 'SteamTokenClient' / 'Backups' / (str(time.time_ns()) + '-' + uuid.uuid4().hex)
        backup.mkdir(parents=True)
        for index, (path, raw) in enumerate(originals.items()):
            if raw is not None:
                (backup / f'{index}-{path.name}').write_bytes(raw)
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r'Software\Valve\Steam', 0, winreg.KEY_READ | winreg.KEY_WRITE) as key:
            registry = {}
            for name in ('AutoLoginUser', 'RememberPassword'):
                try:
                    registry[name] = winreg.QueryValueEx(key, name)
                except FileNotFoundError:
                    registry[name] = None
            (backup / 'restore.json').write_text(json.dumps({'files': [str(p) for p in originals],
                'existed': [raw is not None for raw in originals.values()], 'registry': registry}, indent=2), encoding='utf-8')
            try:
                for path, raw in documents.items():
                    atomic_write(path, raw)
                if registry['AutoLoginUser'] is not None and registry['AutoLoginUser'][0] in logins:
                    winreg.SetValueEx(key, 'AutoLoginUser', 0, winreg.REG_SZ, '')
                    winreg.SetValueEx(key, 'RememberPassword', 0, winreg.REG_DWORD, 0)
            except Exception:
                for path, raw in originals.items():
                    if raw is None:
                        path.unlink(missing_ok=True)
                    else:
                        atomic_write(path, raw)
                for name, value in registry.items():
                    if value is None:
                        try:
                            winreg.DeleteValue(key, name)
                        except FileNotFoundError:
                            pass
                    else:
                        winreg.SetValueEx(key, name, 0, value[1], value[0])
                raise
        return {'removed': len(ids), 'backup': str(backup)}


def discord_activity(client_id, image_key='krite_icon', pid=None):
    if not re.fullmatch(r'\d{15,22}', str(client_id)):
        raise ValueError('Discord Application ID is required')
    asset_key = re.fullmatch(r'[A-Za-z0-9_-]{1,128}', image_key)
    parsed = urlsplit(image_key)
    app_icon = parsed.scheme == 'https' and parsed.netloc == 'cdn.discordapp.com' and re.fullmatch(r'/app-icons/' + re.escape(str(client_id)) + r'/(?:a_)?[0-9a-f]{32}\.png', parsed.path) and not parsed.query and not parsed.fragment
    if not asset_key and not app_icon:
        raise ValueError('Discord image asset is invalid')
    activity = {'type': 0, 'assets': {'large_image': image_key, 'large_text': 'Krite Account Manager'},
                'buttons': [{'label': 'GitHub', 'url': 'https://github.com/' + REPOSITORY}]}
    return {'cmd': 'SET_ACTIVITY', 'args': {'pid': os.getpid() if pid is None else pid,
                                            'activity': activity}, 'nonce': str(time.time_ns())}


class DiscordPipe:
    def __init__(self, cancel):
        self.cancel = cancel
        self.handle = None
        if sys.platform != 'win32':
            raise OSError('Desktop Discord on Windows is required')
        self.kernel = ctypes.WinDLL('kernel32', use_last_error=True)
        self.kernel.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
        self.kernel.CreateFileW.restype = wintypes.HANDLE
        self.kernel.CloseHandle.argtypes = [wintypes.HANDLE]
        self.kernel.CloseHandle.restype = wintypes.BOOL
        self.kernel.PeekNamedPipe.argtypes = [wintypes.HANDLE, ctypes.c_void_p, wintypes.DWORD, ctypes.c_void_p, ctypes.POINTER(wintypes.DWORD), ctypes.c_void_p]
        self.kernel.PeekNamedPipe.restype = wintypes.BOOL
        self.kernel.ReadFile.argtypes = [wintypes.HANDLE, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD), ctypes.c_void_p]
        self.kernel.ReadFile.restype = wintypes.BOOL
        self.kernel.WriteFile.argtypes = self.kernel.ReadFile.argtypes
        self.kernel.WriteFile.restype = wintypes.BOOL
        for index in range(10):
            handle = self.kernel.CreateFileW(r'\\?\pipe\discord-ipc-' + str(index), 0xc0000000, 0, None, 3, 0, None)
            if handle not in (None, ctypes.c_void_p(-1).value):
                self.handle = handle
                return
        raise OSError('Desktop Discord IPC is unavailable')

    def send(self, opcode, value):
        data = value if isinstance(value, bytes) else json.dumps(value, ensure_ascii=False).encode('utf-8')
        frame = struct.pack('<II', opcode, len(data)) + data
        position = 0
        while position < len(frame):
            chunk = ctypes.create_string_buffer(frame[position:])
            written = wintypes.DWORD()
            if not self.kernel.WriteFile(self.handle, chunk, len(frame) - position, ctypes.byref(written), None) or written.value == 0:
                raise OSError('Discord IPC write failed')
            position += written.value

    def read(self, count, deadline):
        data = bytearray()
        while len(data) < count:
            if self.cancel.is_set():
                raise InterruptedError()
            if time.monotonic() >= deadline:
                raise TimeoutError()
            available = wintypes.DWORD()
            if not self.kernel.PeekNamedPipe(self.handle, None, 0, None, ctypes.byref(available), None):
                raise OSError('Discord IPC disconnected')
            if available.value:
                size = min(count - len(data), available.value)
                buffer = ctypes.create_string_buffer(size)
                received = wintypes.DWORD()
                if not self.kernel.ReadFile(self.handle, buffer, size, ctypes.byref(received), None) or not received.value:
                    raise OSError('Discord IPC read failed')
                data.extend(buffer.raw[:received.value])
            else:
                self.cancel.wait(.03)
        return bytes(data)

    def receive(self, timeout=3):
        deadline = time.monotonic() + timeout
        opcode, size = struct.unpack('<II', self.read(8, deadline))
        if size > 65536:
            raise ValueError('Discord IPC response too large')
        payload = self.read(size, deadline)
        if opcode == 3:
            self.send(4, payload)
            return None
        if opcode == 2:
            raise OSError('Discord IPC closed')
        return json.loads(payload.decode('utf-8')) if payload else {}

    def close(self):
        if self.handle is not None:
            self.kernel.CloseHandle(self.handle)
            self.handle = None


def refresh_discord_icon(config):
    updated = dict(config)
    client_id = str(config.get('client_id', ''))
    if not re.fullmatch(r'\d{15,22}', client_id):
        return updated
    request = Request('https://discord.com/api/v10/oauth2/applications/' + client_id + '/rpc', headers={'User-Agent': 'KriteAccountManager/9.0', 'Cache-Control': 'no-cache'})
    try:
        with build_opener().open(request, timeout=4) as response:
            raw = response.read(65537)
        if len(raw) > 65536:
            return updated
        data = json.loads(raw.decode('utf-8'))
        icon = data.get('icon', '')
        if str(data.get('id')) == client_id and isinstance(icon, str) and re.fullmatch(r'(?:a_)?[0-9a-f]{32}', icon):
            updated['large_image'] = f'https://cdn.discordapp.com/app-icons/{client_id}/{icon}.png'
    except Exception:
        pass
    return updated


class DiscordPresence:
    def __init__(self, cancel):
        self.cancel = cancel
        self.last_error = ''

    def config(self):
        root = Path(getattr(sys, '_MEIPASS', Path(__file__).parent))
        local = Path(os.environ.get('LOCALAPPDATA', str(Path.home()))) / 'krite-token-login' / 'discord.json'
        path = local if local.exists() else root / 'assets' / 'discord.json'
        return json.loads(path.read_text(encoding='utf-8'))

    def run(self):
        while not self.cancel.is_set():
            pipe = None
            try:
                config = refresh_discord_icon(self.config())
                client_id = str(config.get('client_id', ''))
                activity = discord_activity(client_id, config.get('large_image', 'krite_icon'))
                pipe = DiscordPipe(self.cancel)
                pipe.send(0, {'v': 1, 'client_id': client_id})
                ready = pipe.receive()
                if not isinstance(ready, dict) or ready.get('evt') != 'READY':
                    raise ValueError('Discord handshake was not acknowledged')
                pipe.send(1, {'cmd': 'SET_ACTIVITY', 'args': {'pid': os.getpid(), 'activity': None}, 'nonce': str(time.time_ns())})
                pipe.send(1, activity)
                acknowledged = pipe.receive()
                if acknowledged is not None and acknowledged.get('evt') == 'ERROR':
                    raise ValueError('Discord rejected activity')
                self.last_error = ''
                refresh_at = time.monotonic() + 60
                while not self.cancel.is_set():
                    if time.monotonic() >= refresh_at:
                        fresh = refresh_discord_icon(config)
                        if fresh.get('large_image') != config.get('large_image'):
                            pipe.send(1, {'cmd': 'SET_ACTIVITY', 'args': {'pid': os.getpid(), 'activity': None}, 'nonce': str(time.time_ns())})
                            pipe.send(1, discord_activity(client_id, fresh['large_image']))
                            config = fresh
                        refresh_at = time.monotonic() + 60
                    try:
                        response = pipe.receive(timeout=3)
                        if isinstance(response, dict) and response.get('evt') == 'ERROR':
                            raise ValueError('Discord activity error')
                    except TimeoutError:
                        continue
            except Exception as error:
                self.last_error = str(error)[:160]
            finally:
                if pipe is not None:
                    try:
                        pipe.send(1, {'cmd': 'SET_ACTIVITY', 'args': {'pid': os.getpid(), 'activity': None}, 'nonce': str(time.time_ns())})
                    except Exception:
                        pass
                    pipe.close()
            self.cancel.wait(10)


class DeleteDialog(tk.Toplevel):
    def __init__(self, owner, count=None):
        super().__init__(owner, bg='#010203')
        self.withdraw()
        self.result = False
        self.title('Вы уверены?')
        self.transient(owner)
        self.overrideredirect(True)
        if sys.platform == 'win32':
            self.attributes('-transparentcolor', '#010203')
        self.protocol('WM_DELETE_WINDOW', self.reject)
        card = ctk.CTkFrame(self, fg_color='#1b182b', border_color='#50436a',
                            border_width=1, corner_radius=22, bg_color='#010203')
        card.pack(fill='both', expand=True)
        ctk.CTkLabel(card, text='×', width=40, height=40, corner_radius=20,
                     fg_color='#402436', text_color='#ff96af',
                     font=ctk.CTkFont(owner.display_font, 27)).pack(pady=(22, 8))
        ctk.CTkLabel(card, text='Удалить аккаунт?' if count is None else f'Удалить аккаунтов: {count}?', text_color=owner.TEXT,
                     font=ctk.CTkFont(owner.display_font, 21, 'bold')).pack()
        ctk.CTkLabel(card, text='Steam закроется. Аккаунт исчезнет из списков\nKrite и Steam на этом компьютере.' if count is None else 'Steam закроется. Выбранные аккаунты и их токены\nбудут удалены из Krite. Игры и сохранения останутся.',
                     text_color='#beb6d5', justify='center', font=ctk.CTkFont(owner.display_font, 14)).pack(padx=30, pady=(6, 20))
        actions = ctk.CTkFrame(card, fg_color='transparent')
        actions.pack(padx=26, pady=(0, 24))
        ctk.CTkButton(actions, text='Отмена', width=164, height=40, corner_radius=13, fg_color='#302b45', hover_color='#443a60', command=self.reject).pack(side='left', padx=(0, 12))
        ctk.CTkButton(actions, text='Удалить', width=164, height=40, corner_radius=13, fg_color='#a53659', hover_color='#c74569', command=self.accept).pack(side='left')
        self.bind('<Escape>', lambda event: self.reject())
        self.update_idletasks()
        x = owner.winfo_rootx() + (owner.winfo_width() - self.winfo_reqwidth()) // 2
        y = owner.winfo_rooty() + (owner.winfo_height() - self.winfo_reqheight()) // 2
        self.geometry(f'+{x}+{y}')
        self.deiconify()
        self.lift()
        self.after(10, self.activate)

    def activate(self):
        self.grab_set()
        self.focus_set()

    def accept(self):
        self.result = True
        self.grab_release()
        self.destroy()

    def reject(self):
        self.result = False
        self.grab_release()
        self.destroy()


def display_scale(dpi, width, height):
    if dpi <= 0 or width <= 0 or height <= 0:
        return 1.0
    return max(1.0, min(dpi / 96, (width - 100) / 1080, (height - 110) / 720))


def pin_image(filled):
    image = Image.new('RGBA', (96, 96))
    draw = ImageDraw.Draw(image)
    ink = '#e0ceff' if filled else '#b3abc9'
    path = [(27, 14), (69, 14), (69, 21), (63, 24), (63, 45),
            (75, 58), (75, 62), (21, 62), (21, 58), (33, 45),
            (33, 24), (27, 21), (27, 14)]
    if filled:
        draw.polygon(path, fill=ink)
    draw.line(path, fill=ink, width=6, joint='curve')
    draw.line((48, 62, 48, 86), fill=ink, width=7)
    image = image.rotate(-34, resample=Image.Resampling.BICUBIC)
    return ctk.CTkImage(light_image=image, dark_image=image, size=(19, 19))


class App(ctk.CTk):
    LANGUAGE_UI = LANGUAGE
    BG = '#100c1e'
    CARD = '#2d2044'
    ACTIVE_CARD = '#43285d'
    CARD_HOVER = '#302b42'
    EDGE = '#57416f'
    ACCENT = '#d2a4ff'
    GLOW = '#72dbce'
    TEXT = '#f3effa'
    MUTED = '#b8a5cd'

    def __init__(self):
        # Tk font/image cycles must be finalized on the Tk thread, never by
        # automatic cyclic collection during allocations in a network worker.
        gc.disable()
        if sys.platform == 'win32':
            user32 = ctypes.windll.user32
            user32.SetProcessDPIAware()
            ctk.deactivate_automatic_dpi_awareness()
            scale = display_scale(user32.GetDpiForSystem(), user32.GetSystemMetrics(0), user32.GetSystemMetrics(1))
            ctk.set_widget_scaling(scale)
            ctk.set_window_scaling(scale)
        ctk.set_appearance_mode('dark')
        ctk.set_default_color_theme('dark-blue')
        super().__init__(fg_color=self.BG)
        self.withdraw()
        self.startup_deadline=time.monotonic()+1.0
        self.title('krite account manager')
        window_scale=self._get_window_scaling()
        initial_width=max(1100,min(1440,int(self.winfo_screenwidth()/window_scale)-60))
        initial_height=max(720,min(900,int(self.winfo_screenheight()/window_scale)-90))
        self.geometry(f'{initial_width}x{initial_height}')
        self.minsize(1100, 720)
        self.protocol('WM_DELETE_WINDOW', self.close)
        self.busy = False
        self.phase = 0.0
        self.animation_last = time.perf_counter()
        self.animation_next = self.animation_last
        self.frame_intervals = []
        self.messages = queue.Queue()
        self.cancel = threading.Event()
        self.discord = DiscordPresence(self.cancel)
        self.discord_thread = threading.Thread(target=self.discord.run, daemon=True)
        self.discord_thread.start()
        self.validation_cancel = threading.Event()
        self.ticket = 0
        self.opening_sid = None
        self.next_request = None
        self.token_open = False
        self.token_position=0.0
        self.token_animating=False
        self.active_sid=None
        self.session_picture_key=None
        self.account_rows = []
        self.selected_sids = set()
        self.account_signature = None
        self.token_results = {}
        self.token_buttons = {}
        self.token_busy = False
        self.token_generation = 0
        self.token_cancel = threading.Event()
        self.token_preparing = None
        self.pinned_only = False
        self.pin_motion = None
        self.row_motion = {}
        self.motion_timer = None
        self.pin_icons = (pin_image(False), pin_image(True))
        self.accounts = None
        self.avatar_images = {}
        self.avatar_stale = set()
        self.disk_pending = set()
        self.disk_queue = queue.Queue()
        self.avatar_first_paint = True
        self.disk_seen=set()
        self.avatar_labels = {}
        self.avatar_pending = set()
        self.avatar_attempts = {}
        self.avatar_failures = {}
        self.avatar_queue = queue.Queue()
        self.card_effects = []
        self.tiles = {}
        self.token_buttons = {}
        self.account_labels = {}
        self.resize_job = None
        self.toast = None
        self.toast_job = None
        self.toast_started = 0.0
        self.toast_until = None
        self.toast_text = None
        self.toast_kind = None
        self.toast_sid = None
        self.update_ready = None
        self.update_checking = False
        self.update_downloading = False
        self.last_checked = -100.0
        self.report_callback_exception = self.gui_error
        families = {str(name).casefold(): str(name) for name in self.tk.call('font', 'families')}
        self.display_font = next((families[name.casefold()] for name in ('Segoe UI Variable Display', 'Inter', 'Segoe UI', 'DejaVu Sans') if name.casefold() in families), 'Segoe UI')
        cache = Path(os.environ.get('LOCALAPPDATA', str(Path.home() / '.cache'))) / 'krite-token-login' / 'avatars'
        self.avatars = Avatars(cache)
        threading.Thread(target=self.disk_worker, daemon=True).start()
        for _ in range(3):
            threading.Thread(target=self.avatar_worker, daemon=True).start()
        asset_root = Path(getattr(sys, '_MEIPASS', Path(__file__).parent))
        icon = asset_root / 'assets' / 'krite.ico'
        if icon.is_file() and sys.platform == 'win32':
            self.iconbitmap(default=str(icon))

        self.columnconfigure(0, weight=1)
        self.rowconfigure(1, weight=1)
        with Image.open(icon) as source:
            app_icon = source.convert('RGBA')
        self.app_icon_image = ctk.CTkImage(app_icon, app_icon, size=(46,46))
        self.brand_image = self.app_icon_image
        self.tabs = Navigation(self, REPOSITORY, english=LANGUAGE == 'en')
        self.tabs.grid(row=1,column=0,sticky='nsew')
        self.tabs.version.configure(text='v' + VERSION)
        self.brand_icon = self.tabs.brand_icon
        self.header_panel = self.tabs.bar
        self.profile_panel=ProfilePanel(self.tabs.profile_host,self,english=LANGUAGE=='en')
        self.profile_panel.grid(row=0,column=0,sticky='nsew')
        self.current_avatar=self.profile_panel.avatar
        self.current_account=self.profile_panel.name
        self.session_dot=self.profile_panel.state
        accounts_tab = self.tabs.add('Аккаунты')
        accounts_tab.columnconfigure(0,weight=1)
        accounts_tab.rowconfigure(4,weight=1)
        bulk_tab = self.tabs.add('Массовая загрузка')
        self.build_bulk_tab(bulk_tab)
        self.build_groups_tab(self.tabs.add('Группы'))
        self.update_button = ctk.CTkButton(self.tabs.bar,text='Проверить обновления',
                       image=glyph('down','#bbaad8'), compound='left', width=184,
                       font=ctk.CTkFont(self.display_font,11,'bold'),height=36,corner_radius=11,
                       fg_color='transparent',text_color='#c4bad8',hover_color='#312a42',
                       command=self.update_action)
        self.update_button.grid(row=7,column=0,sticky='ew',padx=14,pady=(0,8))

        tools = ctk.CTkFrame(accounts_tab, fg_color='transparent',corner_radius=0)
        self.tools_panel = tools
        tools.grid(row=0,column=0,sticky='ew',pady=(0,9))
        tools.columnconfigure(0,weight=1)
        title = ctk.CTkLabel(tools,text='Аккаунты',anchor='w',text_color=self.TEXT,
                            font=ctk.CTkFont(self.display_font,25,'bold'))
        title.grid(row=0,column=0,sticky='w',padx=(2,8))
        metrics = ctk.CTkFrame(tools,fg_color='transparent')
        metrics.grid(row=1,column=0,sticky='w',padx=3,pady=(2,4))
        self.add_button = ctk.CTkButton(tools,text='Добавить аккаунт',image=glyph('plus','#dfc6ff'),compound='left',width=175,height=43,
                       corner_radius=12,fg_color='#282033',hover_color='#3b2b50',text_color='#f2e8ff',
                       border_width=1,border_color='#8e68c3',
                       font=ctk.CTkFont(self.display_font,13,'bold'),command=self.toggle_tokenbar)
        self.add_button.grid(row=0,column=2,rowspan=2,sticky='e',padx=(3,2))
        self.language_button=ctk.CTkButton(tools,text='RU / EN',width=78,height=43,corner_radius=12,
            fg_color='#38234c',hover_color='#513267',border_width=1,border_color=self.EDGE,
            command=self.switch_language)
        self.language_button.grid(row=0,column=1,rowspan=2,sticky='e',padx=(8,9))
        self.source_tabs=SourceTabs(accounts_tab,self,self.filter_source,english=LANGUAGE=='en')
        self.source_tabs.grid(row=1,column=0,sticky='ew',pady=(4,12))

        self.total_metric = self.make_metric(metrics,'Аккаунты','#c8b5ff',0)
        self.pin_metric = self.make_metric(metrics,'Закреплённые','#e9bd94',1)
        self.group_metric = self.make_metric(metrics,'Группы','#8de8db',2)

        filters = ctk.CTkFrame(accounts_tab,fg_color=self.CARD,corner_radius=14,
                               border_width=1,border_color=self.EDGE)
        filters.grid(row=2,column=0,sticky='ew',pady=(0,9))
        filters.columnconfigure(0,weight=1)
        self.search = ctk.CTkEntry(filters,placeholder_text='Поиск аккаунта',height=38,
                      corner_radius=10,fg_color='#180e29',border_color='#57416f',
                      text_color=self.TEXT,placeholder_text_color=self.MUTED)
        self.search.grid(row=0,column=0,sticky='ew',padx=(10,7),pady=10)
        self.search.bind('<KeyRelease>',lambda event:self.render_accounts())
        self.search.bind('<Control-KeyPress>',lambda event:self.clipboard_event(event,self.search),add='+')
        self.group_filter = GroupPicker(filters,values=['Все группы'],
                      command=lambda _:self.render_accounts(),width=134,height=38,
                      corner_radius=10,dynamic_resizing=False,fg_color='#38234c',
                      button_color='#39304e',button_hover_color='#514364',
                      dropdown_fg_color=self.CARD,dropdown_hover_color=self.CARD_HOVER,
                      dropdown_text_color=self.TEXT)
        self.group_filter.grid(row=0,column=1,padx=(0,7))
        self.pin_filter = ctk.CTkButton(filters,text='Закреплённые',image=self.pin_icons[0],
                      width=116,height=38,corner_radius=10,fg_color='#38234c',
                      hover_color=self.CARD_HOVER,text_color='#dcd2ef',command=self.filter_pins)
        self.pin_filter.grid(row=0,column=2,padx=(0,7))
        ctk.CTkButton(filters,text='',image=glyph('refresh','#ddc1f4'),width=38,height=38,
                      corner_radius=10,fg_color='#38234c',hover_color=self.CARD_HOVER,
                      command=lambda:self.refresh_accounts(reload_avatars=True)).grid(row=0,column=3,padx=(0,10))

        section = ctk.CTkFrame(accounts_tab,fg_color='transparent',corner_radius=0)
        section.grid(row=3,column=0,sticky='ew',pady=(4,10),padx=(14,16))
        section.columnconfigure(0,weight=1)
        self.account_count = ctk.CTkLabel(section,text='0 / 0',anchor='w',
                      text_color=self.MUTED,font=ctk.CTkFont(self.display_font,11))
        self.account_count.grid(row=0,column=0,sticky='w')
        self.token_check = ctk.CTkButton(section,text='Проверить на валид',image=glyph('shield','#97e9d4'),
                      width=152,height=34,corner_radius=10,font=ctk.CTkFont(self.display_font,11,'bold'),fg_color='#233d3e',
                      hover_color='#335657',text_color='#b9f3e6',command=self.check_tokens)
        self.delete_selected_button = ctk.CTkButton(section, text='Удалить выбранные', width=144,
            height=34, corner_radius=10, font=ctk.CTkFont(self.display_font,11,'bold'),fg_color='#592c41', hover_color='#7a3b54',
            state='disabled', command=self.delete_selected_accounts)
        self.delete_selected_button.grid(row=0,column=1,padx=(8,8))
        self.delete_all_button = ctk.CTkButton(section, text='Удалить все', width=98,
            height=34, corner_radius=10,font=ctk.CTkFont(self.display_font,11,'bold'),fg_color='#592c41', hover_color='#7a3b54',
            command=lambda: self.delete_selected_accounts(all_accounts=True))
        self.delete_all_button.grid(row=0,column=2,padx=(0,8))
        self.token_check.grid(row=0,column=3,sticky='e')
        self.account_list = AccountCanvas(accounts_tab,self,fg_color='transparent',corner_radius=0,
                      scrollbar_button_color='#40394f',scrollbar_button_hover_color='#956fe4')
        self.account_list.grid(row=4,column=0,sticky='nsew',pady=(0,1))
        self.tabs.on_change = self.update_filter_visibility

        self.token_bar=ctk.CTkFrame(self.tabs.profile_host,corner_radius=20,fg_color='#251833',
                                   border_width=1,border_color='#7b5599')
        self.token_bar.columnconfigure(0,weight=1)
        self.token_bar.rowconfigure(7,weight=1)
        ctk.CTkLabel(self.token_bar,text='Добавить аккаунт',font=(self.display_font,20,'bold'),
                    anchor='w').grid(row=0,column=0,sticky='ew',padx=20,pady=(30,20))
        ctk.CTkButton(self.token_bar,text='',image=glyph('close'),height=24,width=24,
                     corner_radius=8,fg_color='transparent',hover_color='#513267',
                     command=self.toggle_tokenbar).place(relx=1,x=-12,y=10,anchor='ne')
        ctk.CTkLabel(self.token_bar,text='Вход в Steam',text_color=self.MUTED,
                    anchor='w').grid(row=1,column=0,sticky='ew',padx=20,pady=(0,20))
        ctk.CTkLabel(self.token_bar,text='Токен аккаунта',text_color='#e4c9fa',
                    anchor='w').grid(row=2,column=0,sticky='ew',padx=20,pady=(8,6))
        self.token=ctk.CTkEntry(self.token_bar,placeholder_text='Вставьте токен аккаунта',height=46,
               corner_radius=12,fg_color='#180e29',border_color=self.EDGE,font=('Consolas',12))
        self.token.grid(row=3,column=0,sticky='ew',padx=20)
        self.token.bind('<Return>',lambda event:self.start())
        self.token.bind('<Control-KeyPress>',lambda event:self.clipboard_event(event,self.token),add='+')
        self.paste_button=ctk.CTkButton(self.token_bar,text='Вставить',height=39,corner_radius=11,
               fg_color='#38234c',hover_color='#513267',command=lambda:self.paste_into(self.token))
        self.paste_button.grid(row=4,column=0,sticky='ew',padx=20,pady=12)
        self.enter=ctk.CTkButton(self.token_bar,text='Войти по токену',height=43,corner_radius=12,
               fg_color='#603783',hover_color='#744799',border_width=1,border_color='#cb8eff',command=self.start)
        self.enter.grid(row=8,column=0,sticky='ew',padx=20,pady=(10,12))
        ctk.CTkButton(self.token_bar,text='Отмена',height=36,corner_radius=11,fg_color='transparent',
               hover_color='#38234c',command=self.toggle_tokenbar).grid(row=9,column=0,sticky='ew',padx=20,pady=(0,20))
        self.token_bar.place_forget()

        self.status_panel = ctk.CTkFrame(self,corner_radius=0,fg_color='#201632')
        self.status_panel.grid(row=3,column=0,sticky='ew')
        self.status_panel.columnconfigure(1, weight=1)
        scale = self.status_panel._get_widget_scaling()
        self.status_led = tk.Canvas(self.status_panel,width=round(24*scale),height=round(24*scale),
                                    highlightthickness=0, bd=0, bg='#201632')
        self.status_led.grid(row=0,column=0,padx=(round(18*scale),round(6*scale)))
        for radius in (11,8,5,3):
            self.status_led.create_oval(*[v*scale for v in (12-radius,12-radius,12+radius,12+radius)],
                                        outline='',tags='light')
        self.prepare_light(self.ACCENT,'#201632')
        self.status = ctk.CTkLabel(self.status_panel, text='Готов к работе', text_color=self.TEXT,
                                   anchor='w', justify='left', wraplength=560,
                                   font=ctk.CTkFont(self.display_font, 12, 'bold'), height=24)
        self.status.grid(row=0, column=1, sticky='ew', pady=7)
        self.status_panel.columnconfigure(2,minsize=12)
        self.status_kind = 'neutral'
        self.shown_rows = []
        self.free_cards = []
        self.view_span = None
        self.empty_label = None
        self.window_origin = 0
        self.account_list.viewport_callback = self.sync_viewport
        self.bind('<Configure>', self.on_resize, add='+')
        self.account_list._parent_canvas.bind('<Map>', self.on_map, add='+')
        self.refresh_accounts()
        self.auto_restore_steam_preferences()
        self.accounts_refresh_job = self.after(4000, self.refresh_loop)
        self.animate()
        self.poll()
        self.after(700,self.auto_restore_steam_preferences)
        self.reveal_job=self.after(16,self.reveal_workspace)
        self.gc_job = self.after(2000, self.collect_ui_cycles)
        if sys.platform == 'win32':
            self.after(350, self.check_updates)

    def reveal_workspace(self):
        visible=self.shown_rows[:16]
        ready=all(r['steam_id'] in self.disk_seen for r in visible)
        if not ready and time.monotonic()<self.startup_deadline:
            self.reveal_job=self.after(16,self.reveal_workspace)
            return
        self.reveal_job=None
        # AccountCanvas needs a mapped window with final dimensions to paint.
        # Keep the first native frame transparent until Tk processes paint events.
        hidden = sys.platform == 'win32'
        if hidden:
            self.attributes('-alpha',0.)
        try:
            self.deiconify()
            self.update_idletasks()
            self.sync_viewport()
            self.update_idletasks()
        finally:
            if hidden:
                self.attributes('-alpha',1.)

    def update_session_picture(self):
        sid=self.active_sid
        picture=self.avatar_images.get(sid)
        key=(sid,id(picture))
        self.profile_panel.update_state()
        if key==self.session_picture_key:return
        self.session_picture_key=key
        if picture:
            self.session_picture=ctk.CTkImage(rounded_avatar(picture.cget('light_image')),
                                            size=(208,208))
            self.current_avatar.configure(image=self.session_picture,text='',fg_color='transparent')
        else:
            row=next((r for r in self.account_rows if r['steam_id']==sid),{})
            initial=str(row.get('name') or sid or '—')[:1].upper()
            self.current_avatar.configure(image=None,text=initial,fg_color=initial_color(sid) if sid else '#39274b')
            self.current_avatar._label.configure(image='')
            self.session_picture=None
        if sid:self.request_avatar(sid)

    def filter_source(self,index):
        self.render_accounts()

    def switch_language(self):
        if self.busy or self.token_busy or self.opening_sid is not None:
            self.set_status('Дождитесь завершения операции','pending')
            return
        from preferences import save_language
        language='ru' if LANGUAGE=='en' else 'en'
        try:
            save_language(language)
        except OSError:
            self.set_status('Не удалось сохранить язык','error')
            return
        self.language_request=language
        self.language_state=dict(bulk=self.bulk_tokens.get('1.0','end-1c'),mode=self.bulk_mode.get(),
            token=self.token.get(),source=self.source_tabs.index,pinned=self.pinned_only,
            query=self.search.get(),page=tuple(self.tabs.pages).index(self.tabs.get()),
            geometry=self.geometry(),drawer=self.token_open,selected=list(self.selected_sids),
            group=self.group_filter.get(),group_id=self.group_ids.get(self.group_filter.get()))
        self.close()

    def token_badge(self,sid):
        return token_status.badge(self.token_results.get(sid,{}),LANGUAGE == 'en')

    @staticmethod
    def avatar_color(sid):
        return initial_color(sid)

    def make_metric(self,parent,title,color,index):
        card=ctk.CTkFrame(parent,fg_color='transparent',corner_radius=0)
        card.grid(row=0,column=index,padx=(0,17),sticky='w')
        ctk.CTkLabel(card,text=title,anchor='w',text_color=self.MUTED,height=19,
                     font=ctk.CTkFont(self.display_font,12)).pack(side='left')
        value=ctk.CTkLabel(card,text='0',anchor='w',text_color=color,
                           font=ctk.CTkFont(self.display_font,12,'bold'),height=19)
        value.pack(side='left',padx=(6,0))
        return value

    def refresh_metrics(self):
        for label, number in ((self.total_metric,len(self.account_rows)),
                              (self.pin_metric,sum(bool(r.get('pinned')) for r in self.account_rows)),
                              (self.group_metric,len(self.group_names))):
            if label.cget('text') != str(number):
                label.configure(text=str(number))

    def account_detail(self, account):
        detail = (account.get('login') or account['steam_id'])[:24]
        if account.get('source') == 'bulk':
            detail += ' · Массовая загрузка'
        elif account.get('source') == 'steam':
            detail += ' · Steam'
        group = self.group_names.get(account.get('group_id'))
        if group:
            detail += ' · ' + group
        return detail

    def page_title(self,tab,title):
        ctk.CTkLabel(tab,text=title,anchor='w',text_color=self.TEXT,
                     font=ctk.CTkFont(self.display_font,25,'bold')).grid(row=0,column=0,
                     sticky='ew',padx=5,pady=(3,10))

    def build_groups_tab(self, tab):
        host=tab
        host.columnconfigure(0,weight=1)
        host.rowconfigure(0,weight=1)
        self.group_overview=GroupOverview(host,self,self.open_group,self.new_group,english=LANGUAGE=='en')
        self.group_overview.grid(row=0,column=0,sticky='nsew')
        self.group_details=ctk.CTkFrame(host,fg_color=self.BG,corner_radius=0)
        tab=self.group_details
        self.group_details_visible=False
        self.group_detail_offset=0.
        self.group_ids = {}
        self.group_names = {}
        self.group_avatar_labels = {}
        self.group_card_frames = {}
        self.group_items={}
        self.group_empty={}
        self.group_rendered_pages=[-1,-1]
        self.group_pages = [0, 0]
        self.group_card_signature = None
        self.group_account = tk.StringVar(value='')
        tab.columnconfigure(0, weight=1)
        tab.rowconfigure(3, weight=1)
        top=ctk.CTkFrame(tab,fg_color='transparent')
        top.grid(row=0,column=0,sticky='ew',pady=(0,8))
        ctk.CTkButton(top,text='Все группы',image=glyph('folder'),height=36,
                     fg_color='#38234c',hover_color='#513267',command=self.show_group_overview).pack(side='left')

        panel = ctk.CTkFrame(tab, corner_radius=18, fg_color=self.CARD, border_width=1, border_color=self.EDGE)
        panel.grid(row=1, column=0, sticky='ew', padx=8, pady=(8, 10))
        panel.columnconfigure((0, 1), weight=1, uniform='fields')
        menu_style = dict(height=36, corner_radius=11, fg_color='#2c283c', button_color='#49375f',
                          button_hover_color='#604b7e', text_color=self.TEXT, dropdown_fg_color=self.CARD,
                          dropdown_hover_color=self.CARD_HOVER, dropdown_text_color=self.TEXT,
                          font=ctk.CTkFont(self.display_font, 12))
        self.group_pick = GroupPicker(panel, dynamic_resizing=False, values=['Выберите группу.'], command=self.select_group, **menu_style)
        self.group_pick.grid(row=0, column=0, sticky='ew', padx=(14, 7), pady=12)
        self.group_name = ctk.CTkEntry(panel, placeholder_text='Название группы', height=36, corner_radius=11,
                                      fg_color='#180e29', border_color=self.EDGE, text_color=self.TEXT,
                                      font=ctk.CTkFont(self.display_font, 12))
        self.group_name.grid(row=0, column=1, sticky='ew', padx=(7, 14), pady=12)
        self.group_name.bind('<Control-KeyPress>', lambda event: self.clipboard_event(event, self.group_name), add='+')
        self.group_name.bind('<Return>', lambda _: self.group_action('create'))
        buttons = ctk.CTkFrame(tab, fg_color='transparent')
        buttons.grid(row=2, column=0, sticky='ew', padx=8, pady=(0, 10))
        buttons.columnconfigure((0, 1, 2), weight=1, uniform='actions')
        for column, (title, action) in enumerate([('Создать группу', 'create'), ('Переименовать', 'rename'), ('Удалить группу', 'delete')]):
            ctk.CTkButton(buttons, text=title, height=34, corner_radius=11, fg_color=('#603783', '#2c293c', '#3c2938')[column],
                          hover_color=('#9570f5','#444056','#58283d')[column], border_width=1,
                          border_color=('#a88be9','#41394f','#63324b')[column], text_color=('#ffffff','#e2e7fe','#ffabc1')[column],
                          font=ctk.CTkFont(self.display_font, 12), command=lambda a=action: self.group_action(a)
                          ).grid(row=0, column=column, sticky='ew', padx=(0 if column == 0 else 5, 0 if column == 2 else 5))
        columns = ctk.CTkFrame(tab, fg_color='transparent')
        columns.grid(row=3, column=0, sticky='nsew', padx=8, pady=(0, 8))
        columns.columnconfigure((0, 1), weight=1, uniform='lists')
        columns.rowconfigure(0, weight=1)
        self.group_lists, self.group_page_labels, self.group_page_buttons = [], [], []
        for column, title in enumerate(('Выберите аккаунт', 'Аккаунты группы')):
            pane = ctk.CTkFrame(columns, corner_radius=18, fg_color=self.CARD, border_width=1, border_color=self.EDGE)
            pane.grid(row=0, column=column, sticky='nsew', padx=(0, 5) if column == 0 else (5, 0))
            pane.columnconfigure(0, weight=1)
            pane.rowconfigure(2, weight=1)
            heading = ctk.CTkLabel(pane, text=title, text_color=self.GLOW if column else '#d3baff', anchor='w',
                                   font=ctk.CTkFont(self.display_font, 15, 'bold'))
            heading.grid(row=0, column=0, sticky='ew', padx=14, pady=(10, 4))
            if column == 0:
                self.group_search = ctk.CTkEntry(pane, placeholder_text='Поиск аккаунта', height=32, corner_radius=10,
                                                fg_color='#180e29', border_color=self.EDGE)
                self.group_search.grid(row=1, column=0, sticky='ew', padx=12, pady=(0, 8))
                self.group_search.bind('<KeyRelease>', self.group_search_changed)
                self.group_search.bind('<Control-KeyPress>', lambda event: self.clipboard_event(event, self.group_search), add='+')
            else:
                self.group_member_count = ctk.CTkLabel(pane, text='0', anchor='w', text_color=self.MUTED, height=32)
                self.group_member_count.grid(row=1, column=0, sticky='ew', padx=14, pady=(0, 8))
            listing = GroupList(pane,self)
            listing.grid(row=2, column=0, sticky='nsew', padx=6)
            listing.columnconfigure(0, weight=1)
            self.group_lists.append(listing)
            paging = ctk.CTkFrame(pane, fg_color='transparent')
            paging.grid(row=3, column=0, sticky='ew', padx=12, pady=4)
            paging.columnconfigure(1, weight=1)
            arrows = []
            for index, direction in ((0, -1), (2, 1)):
                button = ctk.CTkButton(paging, text='‹' if direction == -1 else '›', width=30, height=26,
                                       corner_radius=9, fg_color='#2c283c', hover_color=self.CARD_HOVER,
                                       command=lambda c=column, d=direction: self.group_page(c, d))
                button.grid(row=0, column=index)
                arrows.append(button)
            self.group_page_buttons.append(arrows)
            label = ctk.CTkLabel(paging, text='1 / 1', text_color=self.MUTED, height=26)
            label.grid(row=0, column=1)
            self.group_page_labels.append(label)
            action = 'assign' if column == 0 else 'unassign'
            button = ctk.CTkButton(pane, text='Добавить в группу' if column == 0 else 'Убрать из группы',
                                   height=36, corner_radius=11, fg_color='#603783' if column == 0 else '#2b4447',
                                   hover_color=self.ACCENT if column == 0 else '#493977',
                                   text_color=self.TEXT, font=ctk.CTkFont(self.display_font, 12),
                                   command=lambda a=action: self.group_action(a))
            button.grid(row=4, column=0, sticky='ew', padx=12, pady=(4, 12))


    def open_group(self,gid):
        name=self.group_names.get(gid)
        if name:
            self.group_pick.set(name)
            self.select_group(name)
        self.group_details_visible=True
        self.group_details.grid(row=0,column=0,sticky='nsew')
        self.group_details.update_idletasks()
        self.group_details.grid_remove()
        self.group_detail_offset=14.
        self.group_details.place(x=14,y=0,relwidth=1,relheight=1)
        self.group_details.lift()
        self.group_overview.grid_remove()
        self.begin_motion()

    def animate_group_detail(self,dt):
        if not self.group_details_visible or not self.group_detail_offset:return False
        self.group_detail_offset*=math.exp(-26*dt)
        if self.group_detail_offset<.15:self.group_detail_offset=0.
        self.group_details.place_configure(x=round(self.group_detail_offset))
        return bool(self.group_detail_offset)

    def new_group(self):
        self.open_group(None)
        self.group_name.delete(0,'end')
        self.group_name.focus_set()

    def show_group_overview(self):
        self.group_details_visible=False
        self.group_overview.grid(row=0,column=0,sticky='nsew')
        self.group_overview.update_idletasks()
        self.group_overview.lift()
        self.group_details.place_forget()
        self.group_detail_offset=0.
        self.group_overview.reveal()

    def group_search_changed(self, event=None):
        self.group_pages[0] = 0
        self.refresh_group_cards()

    def group_page(self, column, delta):
        self.group_pages[column] = max(0, self.group_pages[column] + delta)
        self.refresh_group_cards()

    def choose_group_account(self,sid):
        key=next((key for key,value in self.group_accounts.items() if value==sid),'')
        if self.group_account.get()!=key:self.group_account.set(key)
        for listing in self.group_lists:listing.select(sid)

    def refresh_group_cards(self):
        if self.accounts is None or not hasattr(self, 'group_accounts'):
            return
        gid = self.group_ids.get(self.group_pick.get())
        query = self.group_search.get().strip().casefold()
        rows = [row for row in self.account_rows if not query or query in ' '.join(str(row.get(k, '')) for k in ('name', 'login', 'steam_id')).casefold()]
        members = [row for row in self.account_rows if gid and row.get('group_id') == gid]
        self.group_member_count.configure(text=str(len(members)))
        pages = [rows, members]
        slices = []
        for column, data in enumerate(pages):
            last = max(0, (len(data) - 1) // 24)
            self.group_pages[column] = min(self.group_pages[column], last)
            page = self.group_pages[column]
            self.group_page_labels[column].configure(text=f'{page + 1} / {last + 1}')
            self.group_page_buttons[column][0].configure(state='normal' if page else 'disabled')
            self.group_page_buttons[column][1].configure(state='normal' if page < last else 'disabled')
            slices.append(data[page * 24:(page + 1) * 24])
        selected=self.group_accounts.get(self.group_account.get())
        visible={r['steam_id'] for data in slices for r in data}
        if selected not in visible:selected=None
        for column,data in enumerate(slices):
            reset=self.group_rendered_pages[column]!=self.group_pages[column]
            self.group_rendered_pages[column]=self.group_pages[column]
            empty=('Ничего не найдено' if query else 'Нет сохранённых аккаунтов') if column==0 else 'В группе пока нет аккаунтов'
            self.group_lists[column].set_rows(data,empty,reset=reset)
        self.group_card_frames={sid:[] for sid in visible}
        self.choose_group_account(selected)

    def select_group(self, name):
        self.group_pages[1] = 0
        self.group_name.delete(0, 'end')
        if name in self.group_ids:
            self.group_name.insert(0, name)
        self.refresh_groups_ui()

    def refresh_groups_ui(self):
        state = self.accounts.load()
        self.group_names = state.get('groups', {})
        self.group_ids = {name: key for key, name in self.group_names.items()}
        names = sorted(self.group_ids, key=str.casefold)
        selected = self.group_pick.get()
        if self.group_pick.cget('values') != (names or ['Выберите группу.']):
            self.group_pick.configure(values=names or ['Выберите группу.'])
        if selected not in names:
            self.group_pick.set(names[0] if names else 'Выберите группу.')
        filters = ['Все группы', 'Без группы'] + names
        selected = self.group_filter.get()
        if self.group_filter.cget('values') != filters:
            self.group_filter.configure(values=filters)
        if selected not in filters:
            self.group_filter.set('Все группы')
        self.group_accounts = {row['steam_id'] + ' · ' + str(row.get('name', '')): row['steam_id'] for row in self.account_rows}
        if self.group_account.get() not in self.group_accounts:
            self.group_account.set('')
        self.refresh_group_cards()
        self.group_overview.set_groups(self.group_names,self.account_rows)

    def group_action(self, action):
        if self.busy or self.accounts is None:
            self.set_status('Дождитесь завершения операции', 'pending')
            return
        gid = self.group_ids.get(self.group_pick.get())
        try:
            if action in ('assign', 'unassign'):
                sid = self.group_accounts.get(self.group_account.get())
                if not sid:
                    raise ValueError('Выберите аккаунт')
                if action == 'unassign' and not any(r['steam_id'] == sid and r.get('group_id') == gid and gid for r in self.account_rows):
                    raise ValueError('Выберите аккаунт')
                if action == 'assign' and not gid:
                    raise ValueError('Выберите группу.')
                self.accounts.assign_group(sid, gid if action == 'assign' else '')
            elif action == 'create':
                gid = self.accounts.edit_group(self.group_name.get())
            else:
                if not gid:
                    raise ValueError('Выберите группу.')
                self.accounts.edit_group(self.group_name.get(), gid, delete=action == 'delete')
            self.refresh_accounts(force=True)
            if gid in self.group_names:
                self.group_pick.set(self.group_names[gid])
            self.refresh_groups_ui()
            self.render_accounts()
        except (ValueError, OSError) as error:
            self.set_status(preparation_error(error), 'error', context='groups')

    def build_bulk_tab(self, tab):
        tab.columnconfigure(0, weight=1)
        tab.rowconfigure(0, weight=1)
        self.bulk_mode = tk.StringVar(value='save')
        self.bulk_panel = BulkImportPanel(tab, font=self.display_font, mode=self.bulk_mode,
            on_submit=self.start_bulk, on_shortcut=self.bulk_clipboard_event, text={
                'title': 'Массовая загрузка',
                'subtitle': 'Несколько аккаунтов — один пакет',
                'tokens': 'Список токенов',
                'empty_tokens': 'Вставьте список токенов\nчерез кнопку или Ctrl+V',
                'empty_result': 'Здесь появится результат сохранения',
                'paste': 'Вставить',
                'line_hint': 'Каждый токен с новой строки',
                'mode': 'Режим сохранения',
                'save': 'Без запуска Steam',
                'save_hint': 'Steam останется закрытым',
                'launch': 'С запуском Steam',
                'launch_hint': 'Последний аккаунт из пакета',
                'steam_hint': 'Перед сохранением пакета\nоткрытый Steam будет закрыт.',
                'submit': 'Сохранить пакет',
                'result': 'Результат загрузки',
                'limits': 'До 1000 токенов · 4 МБ',
            })
        self.bulk_panel.grid(row=0, column=0, sticky='nsew', padx=2, pady=(2, 2))
        self.bulk_tokens = self.bulk_panel.tokens
        self.bulk_save = self.bulk_panel.submit
        self.bulk_result = self.bulk_panel.result

    def bulk_clipboard_event(self, event, platform=None):
        action = clipboard_shortcut(event, platform)
        if action is None:
            return None
        widget = self.bulk_tokens
        try:
            selected = widget.tag_ranges('sel')
            if action == 'all':
                widget.tag_add('sel', '1.0', 'end-1c')
            elif action == 'paste':
                value = self.clipboard_get()
                if selected:
                    widget.delete('sel.first', 'sel.last')
                widget.insert('insert', value)
            elif action in ('copy', 'cut') and selected:
                self.clipboard_clear()
                self.clipboard_append(widget.get('sel.first', 'sel.last'))
                if action == 'cut':
                    widget.delete('sel.first', 'sel.last')
        except tk.TclError:
            pass
        return 'break'

    def start_bulk(self):
        if self.busy:
            return
        self.stop_token_check()
        text = self.bulk_tokens.get('1.0', 'end-1c')
        launch = self.bulk_mode.get() == 'launch'
        self.validation_cancel.set()
        self.ticket += 1
        ticket = self.ticket
        self.busy = True
        self.enter.configure(state='disabled')
        self.bulk_save.configure(state='disabled')
        self.bulk_tokens.configure(state='disabled')
        self.set_status('Сохраняю пакет…', 'progress')
        def worker():
            try:
                result = import_tokens(text, launch=launch, progress=lambda done, total:
                                       self.messages.put(('bulk_progress', ticket, (done, total))))
            except Exception as error:
                self.messages.put(('bulk_error', ticket, preparation_error(error)))
            else:
                self.messages.put(('bulk_done', ticket, result))
        threading.Thread(target=worker, daemon=False).start()

    def finish_bulk(self, report):
        self.release_preparation()
        self.bulk_save.configure(state='normal')
        self.bulk_tokens.configure(state='normal')
        if isinstance(report, str):
            summary, details, kind = report, report, 'error'
        else:
            summary = f"Сохранено: {report['saved']} · Повторы: {report['duplicates']} · Ошибки: {report['errors']}"
            labels = {'saved': 'Сохранён', 'duplicate': 'Повтор', 'error': 'Ошибка'}
            details = summary + '\n' + '\n'.join(f"{number}. {labels[state]} · {detail}" for number, state, detail in report['rows'])
            if report['launched']:
                details += '\nSteam запущен. Вход ещё не проверен.'
            if report['launch_error']:
                details += '\n' + report['launch_error']
            kind = 'success' if report['saved'] and not report['errors'] and not report['launch_error'] else 'pending'
            # Keep only failed input rows for retry; saved credentials leave the UI.
            lines = self.bulk_tokens.get('1.0', 'end-1c').splitlines()
            failed = {number for number, state, _ in report['rows'] if state == 'error'}
            self.bulk_tokens.delete('1.0', 'end')
            self.bulk_tokens.insert('1.0', '\n'.join(line for number, line in enumerate(lines, 1) if number in failed))
        self.bulk_result.configure(state='normal')
        self.bulk_result.delete('1.0', 'end')
        self.bulk_result.insert('1.0', details)
        self.bulk_result.configure(state='disabled')
        self.set_status(summary, kind)
        restored = [detail for _, state, detail in report['rows'] if state == 'saved'] if isinstance(report, dict) else None
        if restored and self.accounts is not None:
            self.accounts.clear_token_status(restored)
            for sid in restored:
                self.token_results.pop(sid, None)
        self.refresh_accounts(force=True, restore=restored)
        if self.next_request is not None:
            sid, remove = self.next_request
            self.next_request = None
            self.launch_operation(sid, remove=remove)

    def auto_restore_steam_preferences(self):
        if sys.platform!='win32' or self.busy or self.accounts is None or self.opening_sid is not None:
            return
        if getattr(self,'preferences_done',False) or getattr(self,'preferences_running',False):
            return
        self.preferences_running=True
        self.busy=True
        def worker():
            try:
                from steam_preferences import migrate_manual_preferences
                def closed():
                    pid=active_session()[0]
                    return not (pid and process_is_steam(pid)) and not steam_is_running()
                count=migrate_manual_preferences(self.accounts,parse_vdf,dump_vdf,atomic_write,closed)
                self.messages.put(('preferences_repaired',0,(count,None)))
            except Exception as error:
                self.messages.put(('preferences_repaired',0,(None,type(error).__name__)))
        threading.Thread(target=worker,daemon=True).start()

    def update_action(self):
        if self.update_ready is not None:
            self.install_update()
        else:
            self.check_updates(manual=True)

    def check_updates(self, manual=False):
        if self.update_checking or self.update_downloading or self.update_ready is not None:
            return
        if time.monotonic() - self.last_checked < 30:
            if manual:
                self.set_status('Обновлений нет', 'success')
            return
        self.update_checking = True
        self.update_button.configure(state='disabled', text='Проверяю обновления…')
        def worker():
            release = None
            try:
                from update_client import available_release, download_verified
                release = available_release(VERSION)
                if release is not None and not self.cancel.is_set():
                    self.messages.put(('release_found', 0, release[0]))
                    path = download_verified(release)
                    self.messages.put(('update', 0, (release[0], path)))
                else:
                    self.messages.put(('update_check', 0, (manual, None)))
            except Exception as error:
                self.messages.put(('update_check', 0, (manual or release is not None, type(error).__name__)))
        threading.Thread(target=worker, daemon=True).start()

    def install_update(self):
        if self.update_ready is None or self.busy or not self.update_ready.is_file():
            return
        if self.opening_sid is not None:
            self.set_status('Дождитесь завершения входа', 'pending')
            return
        self.set_status('Устанавливаю обновление…', 'progress')
        self.update_idletasks()
        language = 'english' if LANGUAGE == 'en' else 'russian'
        env = {k: v for k, v in os.environ.items() if not k.upper().startswith('_PYI_')}
        env['PYINSTALLER_RESET_ENVIRONMENT'] = '1'
        try:
            subprocess.Popen([str(self.update_ready), '/LANG=' + language, '/VERYSILENT',
                              '/NORESTART', '/NORESTARTAPPLICATIONS', '/KRITEUPDATE'],
                             cwd=self.update_ready.parent, env=env, creationflags=0x08000000)
        except OSError as error:
            self.set_status(str(error), 'error')
        else:
            self.close()

    def collect_ui_cycles(self):
        if self.pin_motion is not None or self.account_list.target is not None or self.account_list.drag_offset is not None or self.account_list.moves or self.token_animating or any(g.target is not None for g in self.group_lists):
            self.gc_job = self.after(500, self.collect_ui_cycles)
            return
        if not self.avatar_pending and self.messages.empty():
            gc.collect()
        self.gc_job = self.after(2000, self.collect_ui_cycles)

    def toggle_tokenbar(self):
        self.token_open=not self.token_open
        self.token_animating=True
        self.begin_motion()
        if self.token_open:
            self.token_bar.lift()
            self.animate_tokenbar(0)
            self.token.focus_set()
        else:
            self.search.focus_set()

    def animate_tokenbar(self,dt):
        if not self.token_animating:return False
        goal=1.0 if self.token_open else 0.0
        self.token_position+=(goal-self.token_position)*(1-math.exp(-25*dt))
        if abs(goal-self.token_position)<.003:
            self.token_position=goal
            self.token_animating=False
        if self.token_position<=0:
            self.token_bar.place_forget()
            return False
        self.token_bar.place(relx=1-self.token_position,rely=0,relwidth=1,relheight=1)
        self.token_bar.lift()
        return self.token_animating

    def paste_into(self, widget):
        # Only read the clipboard in response to an explicit paste action.
        try:
            value = self.clipboard_get()
        except tk.TclError:
            return False
        if not value.strip():
            return False
        widget.delete(0, 'end')
        widget.insert(0, value)
        widget.icursor('end')
        widget.focus_set()
        return True

    def clipboard_event(self, event, widget, platform=None):
        action = clipboard_shortcut(event, platform)
        if action is None:
            return None
        try:
            if action == 'all':
                widget.select_range(0, 'end')
                widget.icursor('end')
            elif action == 'paste':
                value = self.clipboard_get()
                if widget.select_present():
                    start, end = widget.index('sel.first'), widget.index('sel.last')
                    widget.delete(start, end)
                    widget.icursor(start)
                widget.insert('insert', value)
            elif action in ('copy', 'cut') and widget.select_present():
                start, end = widget.index('sel.first'), widget.index('sel.last')
                self.clipboard_clear()
                self.clipboard_append(widget.get()[start:end])
                if action == 'cut':
                    widget.delete(start, end)
                    widget.icursor(start)
        except tk.TclError:
            pass
        return 'break'

    def on_map(self, event):
        if not self.cancel.is_set():
            self.after_idle(self.sync_viewport)
            self.schedule_resize()

    def on_resize(self, event):
        if event.widget == self:
            self.schedule_resize()

    def schedule_resize(self):
        if self.resize_job is not None:
            self.after_cancel(self.resize_job)
        self.resize_job = self.after(120, self.finish_resize)

    def update_filter_visibility(self):
        self.group_pick.close_popup()
        self.group_filter.close_popup()
        if self.tabs.get() == 'Аккаунты':
            self.view_span=None
            self.after_idle(self.sync_viewport)

    def finish_resize(self):
        self.resize_job=None
        width=self.status.winfo_width()/self.status._get_widget_scaling()
        if width>1:
            self.status.configure(wraplength=max(1,int(width)-4))
        self.account_list.resize()
        if self.token_open or self.token_animating:
            self.token_animating=True
            self.animate_tokenbar(0)

    def refresh_loop(self):
        if not self.winfo_ismapped():
            # Keep metadata current without redrawing an iconic window.
            if not self.busy:
                try:
                    if self.accounts is None:
                        self.accounts = Accounts(steam_root())
                        self.avatars.steam = self.accounts.root
                    self.accounts.sync(clean_stale=False)
                except (OSError, ValueError, subprocess.SubprocessError):
                    pass
            self.accounts_refresh_job = self.after(4000, self.refresh_loop)
            return
        if self.pin_motion is not None or self.account_list.target is not None or self.account_list.drag_offset is not None or self.account_list.moves or self.token_animating or any(g.target is not None for g in self.group_lists):
            self.accounts_refresh_job = self.after(500, self.refresh_loop)
            return
        self.refresh_accounts()
        self.auto_restore_steam_preferences()
        self.accounts_refresh_job = self.after(4000, self.refresh_loop)

    def refresh_accounts(self, force=False, restore=None, reload_avatars=False):
        if self.busy:
            return
        try:
            if self.accounts is None:
                self.accounts = Accounts(steam_root())
                self.avatars.steam = self.accounts.root
            self.account_rows = self.accounts.sync(restore)
            self.selected_sids.intersection_update(row['steam_id'] for row in self.account_rows)
            self.update_selection_button()
            self.refresh_groups_ui()
            self.refresh_metrics()
            try:
                active = active_session()[1]
            except Exception:
                active = 0
            signature = (tuple((row['steam_id'], row.get('pinned', False)) for row in self.account_rows), active)
            previous = self.account_signature
            self.account_signature = signature
            if previous is None or signature[0] != previous[0]:
                self.render_accounts(active)
            else:
                # The last sync returns new row objects, even for an unchanged order.
                rows = {r['steam_id']: r for r in self.account_rows}
                if self.search.get().strip():
                    self.update_listing()
                else:
                    self.shown_rows = [rows[r['steam_id']] for r in self.shown_rows]
                    self.account_list.set_rows(self.shown_rows)
            current = next((row for row in self.account_rows if (int(row['steam_id']) & 0xffffffff) == active), None)
            self.active_sid=current['steam_id'] if current else None
            self.update_session_picture()
            caption=(current.get('name') or current['steam_id']) if current else 'Steam не запущен'
            self.session_dot.configure(text_color=self.GLOW if current else self.MUTED)
            if self.current_account.cget('text') != caption:
                self.current_account.configure(text=caption if len(caption) <= 25 else caption[:24] + '…')
            if reload_avatars:
                self.avatar_attempts.clear()
                for sid in self.tiles:
                    self.request_avatar(sid, force=True)
        except Exception as error:
            self.account_count.configure(text=str(error)[:80] if isinstance(error, ValueError) else 'Steam недоступен')
            return
        known = {row['steam_id'] for row in self.account_rows}
        for sid in self.token_results.keys() - known:
            del self.token_results[sid]
        for row in self.account_rows:
            sid = row['steam_id']
            if not self.token_results.get(sid, {}).get('checking'):
                if row.get('token_status'):
                    self.token_results[sid] = dict(row['token_status'])
                else:
                    self.token_results.pop(sid, None)
            self.draw_token_status(sid)

    def draw_token_status(self, sid):
        self.account_list.invalidate(sid)

    def stop_token_check(self):
        self.token_cancel.set()
        self.token_generation += 1
        self.token_busy = False
        for sid, data in self.token_results.items():
            if data.pop('checking', False):
                self.draw_token_status(sid)
        self.token_check.configure(text='Проверить на валид', state='normal')

    @staticmethod
    def token_check_allowed():
        try:
            return not steam_is_running()
        except Exception:
            return False

    def check_tokens(self, ids=None):
        if self.token_busy:
            self.stop_token_check()
            return
        if self.busy or self.opening_sid is not None or self.cancel.is_set() or self.accounts is None:
            return
        rows = tuple(dict(row) for row in self.account_rows if row.get('source') != 'steam' and (ids is None or row['steam_id'] in ids))
        if not rows:
            return
        self.token_busy = True
        self.token_cancel = threading.Event()
        cancel = self.token_cancel
        self.token_generation += 1
        generation = self.token_generation
        self.token_preparing = generation
        self.busy = True
        self.enter.configure(state='disabled')
        self.set_status('Закрываю Steam перед проверкой на валид…', 'progress')
        self.token_check.configure(text=f"Стоп: 0 / {len(rows)}")
        for row in rows:
            sid = row['steam_id']
            self.token_results[sid] = dict(self.token_results.get(sid, {}), checking=True)
            self.draw_token_status(sid)
        root = self.accounts.root

        def worker():
            issue = 'response'
            try:
                try:
                    if not cancel.is_set():
                        close_steam(root / 'steam.exe')
                    if not cancel.is_set() and not self.token_check_allowed():
                        raise ValueError('Не удалось закрыть Steam. Проверьте права доступа и повторите вход.')
                except Exception as error:
                    issue = 'client_running'
                    self.messages.put(('token_client_closed', generation, preparation_error(error)))
                    return
                self.messages.put(('token_client_closed', generation, None))
                if cancel.is_set():
                    return
                loader = lambda row: saved_token(root, row['steam_id'], row.get('login', ''), validate=False)
                for index, (sid, data) in enumerate(token_status.scan(rows, loader, claims, cancel,
                                                        can_logon=self.token_check_allowed), 1):
                    issue = data.get('reason', 'response')
                    self.messages.put(('token_status', sid, (generation, data, index, len(rows))))
            except Exception:
                issue = 'response'
            finally:
                self.messages.put(('token_done', generation, issue))
        threading.Thread(target=worker, daemon=True).start()

    def token_details(self, sid):
        if any(row['steam_id'] == sid and row.get('source') == 'steam' for row in self.account_rows):
            return
        data = self.token_results.get(sid, {})
        self.set_status(token_status.description(data, LANGUAGE == 'en'), 'pending')

    def filter_pins(self):
        self.pinned_only = not self.pinned_only
        self.pin_filter.configure(image=self.pin_icons[self.pinned_only],
                                  fg_color='#543a84' if self.pinned_only else self.CARD)
        self.render_accounts()
        self.account_list._parent_canvas.yview_moveto(0)

    def toggle_pin(self, sid):
        if self.busy or self.accounts is None:
            self.set_status('Дождитесь завершения операции', 'pending')
            return
        try:
            pinned = self.accounts.toggle_pin(sid)
        except (OSError, ValueError):
            self.set_status('Не удалось сохранить закрепление', 'error')
            return
        for row in self.account_rows:
            if row['steam_id'] == sid:
                row['pinned'] = pinned
        self.account_rows.sort(key=lambda row: (not row.get('pinned'), row['name'].casefold(), row['steam_id']))
        signature = tuple((row['steam_id'], row.get('pinned', False)) for row in self.account_rows)
        self.account_signature = (signature, self.account_signature[1])
        self.refresh_metrics()
        self.move_pin(sid, pinned)

    ROW_STEP = 80

    def move_pin(self,sid,pinned):
        self.account_list.reset_scroll()
        # Compute order without publishing an intermediate empty layout.
        rows=self.account_list.rows[:]
        self.account_list.rows=rows
        query=self.search.get().strip().casefold()
        selected=self.group_filter.get()
        gid=self.group_ids.get(selected)
        self.shown_rows=[r for r in self.account_rows if (not self.pinned_only or r.get('pinned'))
                        and (not getattr(getattr(self,'source_tabs',None),'index',0) or r.get('source')=='bulk')
                        and (selected == 'Все группы' or r.get('group_id','') == (gid or ''))
                        and (not query or query in ' '.join(str(r.get(k,'')) for k in ('name','login','steam_id')).casefold())]
        self.account_list.set_rows(self.shown_rows,animate=True)

    def begin_motion(self):
        if sys.platform == 'win32' and self.motion_timer is None:
            try:
                timer = ctypes.WinDLL('winmm')
                if timer.timeBeginPeriod(1) == 0:
                    self.motion_timer = timer
            except (OSError, AttributeError):
                pass

    def finish_pin(self):
        self.pin_motion=None
        self.row_motion={}
        if self.motion_timer is not None:
            self.motion_timer.timeEndPeriod(1)
            self.motion_timer=None

    def animate_pin(self,now):
        pass

    def empty_list(self):
        self.account_list.set_rows([])

    def render_accounts(self, active=None):
        self.finish_pin()
        self.account_list.reset_scroll()
        self.account_list._parent_canvas.yview_moveto(0)
        self.update_listing()

    def update_listing(self):
        query = self.search.get().strip().casefold()
        selected_group = self.group_filter.get()
        group_id = self.group_ids.get(selected_group)
        self.shown_rows = [r for r in self.account_rows if (not self.pinned_only or r.get('pinned'))
                        and (not getattr(getattr(self,'source_tabs',None),'index',0) or r.get('source')=='bulk')
                           and (selected_group == 'Все группы' or (r.get('group_id', '') == (group_id or '')))
                           and (not query or query in ' '.join(str(r.get(k, '')) for k in ('name', 'login', 'steam_id')).casefold())]
        count = len(self.shown_rows)
        caption = f'{count} / {len(self.account_rows)}'
        if caption != self.account_count.cget('text'):
            self.account_count.configure(text=caption)
        self.account_list.set_rows(self.shown_rows)
        self.preload_pictures(self.account_rows,0,len(self.account_rows))

    def sync_viewport(self):
        self.account_list.invalidate()
        self.account_list.paint()

    def account_action(self, sid, remove=False):
        if self.accounts is None:
            return
        if not remove and sid == self.opening_sid:
            return
        if remove and not self.confirm_delete():
            return
        if self.busy:
            self.next_request = (sid, remove)
            self.set_status('Следующий аккаунт выбран · завершаю текущую подготовку', 'progress')
            return
        self.launch_operation(sid=sid, remove=remove)

    def update_selection_button(self):
        self.delete_selected_button.configure(state='normal' if self.selected_sids else 'disabled',
            text=f'Удалить выбранные ({len(self.selected_sids)})' if self.selected_sids else 'Удалить выбранные')

    def toggle_account_selection(self, sid):
        if self.busy:
            return
        if sid in self.selected_sids:
            self.selected_sids.remove(sid)
        else:
            self.selected_sids.add(sid)
        self.update_selection_button()
        self.account_list.invalidate(sid)

    def delete_selected_accounts(self, all_accounts=False):
        if self.busy or self.accounts is None:
            return
        ids = tuple(row['steam_id'] for row in self.account_rows
                    if all_accounts or row['steam_id'] in self.selected_sids)
        if not ids:
            return
        dialog = DeleteDialog(self, count=len(ids))
        self.wait_window(dialog)
        if not dialog.result or self.busy:
            return
        self.stop_token_check()
        self.validation_cancel.set()
        self.ticket += 1
        ticket = self.ticket
        self.busy = True
        self.next_request = None
        self.opening_sid = None
        self.enter.configure(state='disabled')
        self.set_status('Удаляю аккаунты…', 'progress')
        def worker():
            try:
                report = self.accounts.remove_many(ids)
                self.messages.put(('accounts_deleted', ticket, (ids, report['removed'], None)))
            except Exception as error:
                self.messages.put(('accounts_deleted', ticket, (ids, 0, preparation_error(error))))
        threading.Thread(target=worker, daemon=False).start()

    def confirm_delete(self):
        dialog = DeleteDialog(self)
        self.wait_window(dialog)
        return dialog.result

    def start(self):
        if self.busy:
            return
        token = self.token.get().strip()
        try:
            data = claims(token)
        except ValueError as error:
            self.set_status('Токен некорректен · ' + str(error), 'error')
            return
        self.launch_operation(sid=data['sub'], token=token)

    def launch_operation(self, sid, token=None, remove=False):
        self.stop_token_check()
        self.validation_cancel.set()
        self.validation_cancel = threading.Event()
        validation_cancel = self.validation_cancel
        self.opening_sid = sid if not remove else None
        self.ticket += 1
        ticket = self.ticket
        self.busy = True
        self.enter.configure(state='disabled')
        self.set_status('Удаляю аккаунт…' if remove else 'Подготавливаю вход…', 'progress')
        def worker():
            try:
                result = install_token(token, '') if token is not None else self.accounts.change(sid, remove)
            except Exception as error:
                self.messages.put(('result', ticket, (sid, 'error', preparation_error(error))))
                return
            self.messages.put(('prepared', ticket, (sid, remove, token is not None)))
            if remove:
                self.messages.put(('result', ticket, (None, 'success', 'Аккаунт удалён из списка')))
                return
            try:
                confirmed = wait_for_login(sid, result['previous_pid'], validation_cancel, timeout=12)
            except Exception as error:
                if not validation_cancel.is_set():
                    self.messages.put(('result', ticket, (sid, 'error', 'Ошибка проверки Steam · ' + type(error).__name__)))
                return
            if not validation_cancel.is_set():
                if confirmed in (LOGIN_PROMPT, LOGIN_REJECTED):
                    kind = 'invalid' if confirmed == LOGIN_REJECTED else 'pending'
                    self.messages.put(('result', ticket, (sid, kind, confirmed)))
                    return
                status = (result.get('warning') or '') if confirmed else FAILED_LOGIN
                if not confirmed and result.get('client') is not None:
                    code = result['client'].poll()
                    status = ('Steam запущен · вход не подтверждён' if code is None else
                              f'Процесс запуска Steam завершён · код {code}')
                self.messages.put(('result', ticket, (sid, 'success' if confirmed else 'pending', status)))
        threading.Thread(target=worker, daemon=False).start()

    def trim_avatar_queue(self, keep):
        # Keep visible group avatars in the shared background fetch queue too.
        keep = keep | set(self.group_avatar_labels) if self.tabs.get() == 'Группы' else keep
        pending = []
        while True:
            try:
                sid = self.avatar_queue.get_nowait()
            except queue.Empty:
                break
            if sid in keep or sid == self.toast_sid:
                pending.append(sid)
            else:
                self.avatar_pending.discard(sid)
                self.avatar_attempts.pop(sid, None)
            self.avatar_queue.task_done()
        for sid in pending:
            self.avatar_queue.put(sid)

    def remember_picture(self, sid, image):
        # Retain two physical pixels per logical pixel. CTk adds scaled Tk
        # images only when a picture is actually displayed.
        if sid not in self.avatar_images and len(self.avatar_images) >= 1024:
            discard = next((key for key in self.avatar_images if key not in self.tiles
                            and key not in self.group_avatar_labels and key != self.toast_sid and key != self.active_sid), None)
            if discard is not None:
                self.avatar_images.pop(discard)
                self.avatar_attempts.pop(discard, None)
                self.avatar_stale.discard(discard)
        if image.width > 192:
            image = image.resize((192, 192), Image.Resampling.LANCZOS)
        existing=self.avatar_images.get(sid)
        if existing is not None:
            current=existing.cget('light_image')
            if current.size == image.size and current.tobytes() == image.tobytes():
                return
        self.avatar_images[sid]=ctk.CTkImage(image,image,size=(42,42))
        if hasattr(self,'account_list'):
            self.account_list.invalidate(sid)
        for listing in getattr(self,'group_lists',()):
            listing.avatar_changed(sid)
        if sid==self.active_sid:self.update_session_picture()


    def disk_worker(self):
        while not self.cancel.is_set():
            try:
                sid = self.disk_queue.get(timeout=.5)
            except queue.Empty:
                continue
            try:
                image, stale = self.avatars.local(sid)
                if image is not None:
                    image = image.resize((192, 192), Image.Resampling.LANCZOS)
            except Exception:
                image, stale = None, True
            self.messages.put(('disk', sid, (image, stale)))
            self.disk_queue.task_done()

    def preload_pictures(self,rows,first,capacity):
        for row in rows[first:first+capacity]:
            sid=row['steam_id']
            if sid not in self.disk_seen and sid not in self.disk_pending:
                self.disk_pending.add(sid)
                self.disk_queue.put(sid)

    def request_avatar(self, sid, force=False):
        if sid in self.avatar_pending:
            return
        if not force and ((sid in self.avatar_images and sid not in self.avatar_stale)
                          or time.monotonic() - self.avatar_attempts.get(sid, -1000) < 30):
            return
        self.avatar_pending.add(sid)
        self.avatar_attempts[sid] = time.monotonic()
        if sid in self.avatar_images:
            self.avatar_queue.put(sid)
        elif sid not in self.disk_pending:
            self.disk_pending.add(sid)
            self.disk_queue.put(sid)

    def avatar_worker(self):
        while not self.cancel.is_set():
            try:
                sid = self.avatar_queue.get(timeout=.5)
            except queue.Empty:
                continue
            try:
                image = self.avatars.fetch(sid)
                if image.width > 192:
                    image = image.resize((192,192),Image.Resampling.LANCZOS)
                self.avatar_failures.pop(sid, None)
            except Exception as error:
                image = None
                self.avatar_failures[sid] = type(error).__name__ + ': ' + str(error)[:160]
            self.messages.put(('avatar', sid, image))
            self.avatar_queue.task_done()

    @staticmethod
    def blend(first, second, fraction):
        a = tuple(int(first[i:i + 2], 16) for i in (1, 3, 5))
        b = tuple(int(second[i:i + 2], 16) for i in (1, 3, 5))
        return '#' + ''.join(f'{round(x + (y - x) * fraction):02x}' for x, y in zip(a, b))

    def animate(self):
        now=time.perf_counter()
        if not self.winfo_ismapped():
            self.finish_pin()
            self.animation_last=self.animation_next=now
            self.animation_job=self.after(80,self.animate)
            return
        self.begin_motion()
        elapsed=now-self.animation_last
        dt=max(.001,min(.08,elapsed))
        self.animation_last=now
        self.frame_intervals.append(elapsed)
        if len(self.frame_intervals)>600: del self.frame_intervals[:300]
        self.tabs.step(dt)
        overlay_moving=self.animate_tokenbar(dt)
        source_moving=self.source_tabs.step(dt)
        moving=self.account_list.step(dt) if self.tabs.get() == 'Аккаунты' else False
        if self.tabs.get() == 'Группы':
            moving=self.animate_group_detail(dt) or self.group_overview.step(dt) or moving
            moving=any([listing.step(dt) for listing in self.group_lists]) or moving
        if moving or overlay_moving or source_moving:
            self.begin_motion()

        # Keep the small status animation off the hot scrolling path.
        if not moving: self.draw_light(now)
        self.animation_next+=1/60
        if self.animation_next<time.perf_counter()-1/60:
            self.animation_next=time.perf_counter()
        self.animation_job=self.after(max(1,math.ceil((self.animation_next-time.perf_counter())*1000)),self.animate)

    def prepare_light(self,color,background):
        self.status_led.configure(bg=background)
        self.light_palette = [[self.blend(background,color,min(1.,a*(.62+i/48)))
                               for a in (.10,.23,.48,1.35)] for i in range(24)]
        self.light_level = None
        self.draw_light(time.perf_counter())

    def draw_light(self,now):
        level = round(11.5*(1+math.sin(now*2.2)))
        if level != self.light_level:
            self.light_level = level
            for item,shade in zip(self.status_led.find_withtag('light'),self.light_palette[level]):
                self.status_led.itemconfigure(item,fill=shade)

    def set_status(self, text, kind='neutral', account_sid=None, context=None):
        self.toast_context=context
        nickname = None
        if kind == 'success' and account_sid:
            row = next((item for item in self.account_rows if item['steam_id'] == account_sid), {})
            nickname = ' '.join((row.get('name') or account_sid).split())[:48] or account_sid
            warning = ' · ' + text if text else ''
            text = f'Успешный вход в аккаунт «{nickname}»' + warning
        self.toast_sid = account_sid if nickname else None
        colors = {'neutral': '#b6e5f3', 'progress': '#d4afff', 'success': '#9ce9bd', 'error': '#ff9bb2', 'invalid': '#ff9bb2', 'pending': '#dfc291'}
        color = colors[kind]
        self.status_kind = kind
        self.status.configure(text=text, text_color=color)
        background = self.blend(self.CARD, color, .05)
        self.status_panel.configure(fg_color=background)
        self.prepare_light(color, background)
        self.status_panel.configure(border_color=self.blend(self.EDGE, color, .4))
        if kind in ('progress', 'success', 'error', 'invalid', 'pending'):
            try:
                self.show_toast(text, kind, color, nickname)
            except tk.TclError:
                # A window manager failure must not stop the main status queue.
                if self.toast_job:
                    self.after_cancel(self.toast_job)
                self.toast_job = None
                if self.toast:
                    self.toast.destroy()
                self.toast = None

    def toast_position(self):
        # Windows work area excludes the taskbar; Tk screen dimensions are the fallback.
        left, top, right = 0, 0, self.winfo_screenwidth()
        if sys.platform == 'win32':
            try:
                class Rect(ctypes.Structure):
                    _fields_ = [('left', ctypes.c_long), ('top', ctypes.c_long),
                                ('right', ctypes.c_long), ('bottom', ctypes.c_long)]
                work = Rect()
                if ctypes.windll.user32.SystemParametersInfoW(48, 0, ctypes.byref(work), 0):
                    left, top, right = work.left, work.top, work.right
            except (AttributeError, OSError):
                pass
        scale = self.toast_detail._get_widget_scaling()
        width = min(round(460 * scale), max(round(280 * scale), right - left - 32))
        return width, max(left + 16, right - width - 18), top + 18

    def dismiss_toast(self):
        if self.toast_job is not None:
            self.after_cancel(self.toast_job)
            self.toast_job=None
        if self.toast is not None:
            self.toast.withdraw()
        self.toast_text=None
        self.toast_sid=None

    def show_toast(self,text,kind,color,nickname=None):
        if self.toast is None:
            self.toast_mask='#010203'
            self.toast=tk.Toplevel(self,bg=self.toast_mask)
            self.toast.withdraw()
            self.toast.overrideredirect(True)
            self.toast.attributes('-topmost',True)
            if sys.platform=='win32':
                self.toast.attributes('-transparentcolor',self.toast_mask)
            self.toast_panel=ctk.CTkFrame(self.toast,corner_radius=21,fg_color='#251833',
                bg_color=self.toast_mask,border_width=1,border_color='#73528e')
            self.toast_panel.pack(fill='both',expand=True)
            body=ctk.CTkFrame(self.toast_panel,fg_color='transparent')
            body.pack(fill='both',expand=True,padx=20,pady=(23,17))
            body.columnconfigure(1,weight=1)
            self.toast_badge=ctk.CTkFrame(body,width=76,height=76,corner_radius=0,fg_color='transparent')
            self.toast_badge.grid(row=0,column=0,rowspan=2,padx=(0,19))
            self.toast_badge.grid_propagate(False)
            scale=self.status._get_widget_scaling()
            self.toast_icon=tk.Canvas(self.toast_badge,width=round(76*scale),height=round(76*scale),
                bg='#251833',bd=0,highlightthickness=0)
            self.toast_icon.place(relx=.5,rely=.5,anchor='center')
            self.toast_avatar=ctk.CTkLabel(self.toast_badge,text='',width=68,height=68)
            self.toast_title=ctk.CTkLabel(body,text='',height=24,anchor='w',justify='left',
                wraplength=290,font=(self.display_font,15,'bold'),text_color=self.TEXT)
            self.toast_title.grid(row=0,column=1,sticky='sw',pady=(6,0))
            self.toast_detail=ctk.CTkLabel(body,text='',height=23,anchor='w',justify='left',
                wraplength=290,font=(self.display_font,12),text_color='#bfa7d2')
            self.toast_detail.grid(row=1,column=1,sticky='nw',pady=(3,4))
            ctk.CTkButton(self.toast_panel,text='',image=glyph('close','#b8a5cd'),width=24,height=24,
                corner_radius=8,fg_color='transparent',hover_color='#513267',
                command=self.dismiss_toast).place(relx=1,x=-13,y=10,anchor='ne')
            self.toast_track=tk.Canvas(self.toast_panel,height=3,bg='#251833',highlightthickness=0,bd=0)
            self.toast_track.pack(fill='x',padx=21,pady=(0,18))
            self.toast_track.create_rectangle(0,0,1,1,outline='',tags='track')
            self.toast_track.create_rectangle(0,0,1,1,outline='',tags='fill')
        continuing=self.toast.winfo_viewable() and self.toast_kind=='progress'
        if self.toast_job is not None:self.after_cancel(self.toast_job)
        self.toast_job=None
        self.toast_text=(text,kind);self.toast_kind=kind;self.toast_color=color
        self.toast_title.configure(text={'progress':'Выполнение действия','success':'Готово',
            'error':'Не удалось выполнить действие','invalid':'Вход не завершён','pending':'Ожидание'}[kind],
            text_color=self.TEXT)
        if kind=='error' and getattr(self,'toast_context',None)=='groups':
            self.toast_title.configure(text='Группы')
        if getattr(self,'toast_context',None)=='login' or text in (LOGIN_PROMPT,FAILED_LOGIN):
            self.toast_title.configure(text='Вход в Steam')
        if nickname:
            self.toast_title.configure(text='Успешный вход в аккаунт')
            self.toast_detail.configure(text=nickname)
        else:self.toast_detail.configure(text=text[:180])
        self.update_toast_symbol()
        width,x,y=self.toast_position()
        scale=self.status._get_widget_scaling()
        self.toast_detail.configure(wraplength=max(120,width/scale-132))
        self.toast_title.configure(wraplength=max(120,width/scale-132))
        track_width=width-2*round(21*scale)
        self.toast_track.configure(width=track_width,height=max(2,round(3*scale)))
        self.toast.update_idletasks()
        height=max(round(140*scale),self.toast_panel.winfo_reqheight())
        self.toast_geometry=(width,height,x,y)
        self.toast_started=time.monotonic()
        if not continuing:
            self.toast_entered=self.toast_started
            self.toast_pose=None
            self.toast.attributes('-alpha',0.)
        self.toast_until=None if kind=='progress' else self.toast_started+4.5
        self.toast_frame=self.toast_started
        self.prepare_strip(track_width,max(2,round(3*scale)),color)
        self.toast.deiconify()
        self.animate_toast()

    def update_toast_symbol(self):
        c=self.toast_icon
        c.delete('all')
        self.toast_avatar.place_forget()
        if self.toast_kind=='success' and self.toast_sid:
            picture=self.avatar_images.get(self.toast_sid)
            if picture:
                self.toast_picture=ctk.CTkImage(rounded_avatar(picture.cget('light_image')),size=(68,68))
                self.toast_avatar.configure(text='',image=self.toast_picture)
            else:
                row=next((r for r in self.account_rows if r['steam_id']==self.toast_sid),{})
                self.toast_avatar.configure(text=str(row.get('name') or '—')[:1].upper(),image=None,
                    font=(self.display_font,30,'bold'),text_color='#e5d5ff')
                self.request_avatar(self.toast_sid)
            self.toast_avatar.place(relx=.5,rely=.5,anchor='center')
            return
        scale=self.status._get_widget_scaling()
        def line(points):
            c.create_line(*[v*scale for point in points for v in point],fill=self.toast_color,width=2*scale,
                          capstyle='round',joinstyle='round')
        if self.toast_kind=='progress':
            c.create_arc(24*scale,24*scale,52*scale,52*scale,start=30,extent=285,style='arc',
                         outline=self.toast_color,width=2*scale,tags='spinner')
        elif self.toast_kind in ('error','invalid'):
            line([(28,28),(48,48)]);line([(48,28),(28,48)])
        elif self.toast_kind=='success':
            line([(25,38),(35,47),(51,28)])
        else:
            c.create_oval(25*scale,25*scale,51*scale,51*scale,outline=self.toast_color,width=2*scale)
            line([(38,30),(38,39),(44,42)])

    def prepare_strip(self,width,height,accent):
        self.toast_strip_size=(width,height)
        self.toast_track.coords('track',0,0,width,height)
        self.toast_track.itemconfigure('track',fill=self.blend('#251833',accent,.16))
        self.toast_track.itemconfigure('fill',fill=accent)

    def animate_toast(self):
        now=time.monotonic()
        if self.toast_until is not None and now >= self.toast_until+.22:
            self.toast_job=None
            self.dismiss_toast()
            return
        enter=min(1.,max(0.,(now-self.toast_entered)/.24))
        leave=1. if self.toast_until is None else min(1.,max(0.,(self.toast_until+.22-now)/.22))
        alpha=min(1.-(1.-enter)**3,leave*leave*(3.-2.*leave))
        width,height,x,y=self.toast_geometry
        pose=(width,height,x+round(26*(1-alpha)),y-round(9*(1-alpha)),round(alpha*.98,3))
        if pose != getattr(self,'toast_pose',None):
            self.toast.wm_geometry(f'{width}x{height}+{pose[2]}+{pose[3]}')
            self.toast.attributes('-alpha',pose[4])
            self.toast_pose=pose
        w,h=self.toast_strip_size
        if self.toast_until is None:
            self.toast_icon.itemconfigure('spinner',start=round(-now*210)%360)
            travel=(now-self.toast_started)*w*.75
            x0=int(travel%(w+w*.28)-w*.28)
            self.toast_track.coords('fill',max(0,x0),0,min(w,max(0,x0+int(w*.28))),h)
        else:
            fraction=max(0.,min(1.,(self.toast_until-now)/4.5))
            self.toast_track.coords('fill',0,0,round(w*fraction),h)
        self.toast_frame+=1/60
        if self.toast_frame < now-1/60:
            self.toast_frame=now
        self.toast_job=self.after(max(1,math.ceil((self.toast_frame-time.monotonic())*1000)),self.animate_toast)

    def release_preparation(self):
        self.busy = False
        self.enter.configure(state='normal')

    def poll(self):
        token_reports = {}
        token_refresh = False
        deadline=time.perf_counter()+.005
        try:
            while time.perf_counter()<deadline:
                stage, identifier, payload = self.messages.get_nowait()
                if stage == 'preferences_repaired':
                    self.busy=False
                    self.preferences_running=False
                    count,error=payload
                    self.preferences_done=count is not None and error is None
                    self.preference_recovery_error=error
                    if count:
                        self.refresh_accounts()
                    continue
                if stage == 'token_client_closed':
                    if self.token_preparing != identifier:
                        continue
                    self.token_preparing = None
                    self.release_preparation()
                    if self.next_request is not None:
                        sid, remove = self.next_request
                        self.next_request = None
                        self.launch_operation(sid, remove=remove)
                        continue
                    if identifier != self.token_generation:
                        continue
                    if payload:
                        self.set_status(payload, 'error')
                    continue
                if stage == 'token_status':
                    generation, data, index, count = payload
                    if generation != self.token_generation or self.token_cancel.is_set():
                        continue
                    if identifier not in {row['steam_id'] for row in self.account_rows}:
                        continue
                    self.token_results[identifier] = data
                    token_reports[identifier] = data
                    self.draw_token_status(identifier)
                    self.token_check.configure(text=f'Стоп: {index} / {count}')
                    continue
                if stage == 'token_done':
                    if identifier != self.token_generation:
                        continue
                    self.token_busy = False
                    for sid, data in tuple(self.token_results.items()):
                        if data.get('checking'):
                            reason = payload if payload in ('rate_limit', 'connection', 'timeout', 'response', 'client_running') else 'cancelled'
                            data = token_status.report('unknown', reason)
                            self.token_results[sid] = data
                            token_reports[sid] = data
                            self.draw_token_status(sid)
                    self.token_check.configure(text='Проверить на валид', state='normal')
                    token_refresh = True
                    continue
                if stage in ('avatar', 'disk'):
                    if stage == 'disk':
                        self.disk_pending.discard(identifier)
                        self.disk_seen.add(identifier)
                        payload, stale = payload
                        wanted = (identifier in self.tiles or identifier == self.toast_sid or identifier == self.active_sid or
                                  any(any(r['steam_id']==identifier for r in g.rows) for g in self.group_lists))
                        if stale:
                            if payload is not None:
                                self.avatar_stale.add(identifier)
                            if wanted and identifier in self.avatar_pending:
                                self.avatar_queue.put(identifier)
                            else:
                                self.avatar_pending.discard(identifier)
                                self.avatar_attempts.pop(identifier, None)
                        else:
                            self.avatar_pending.discard(identifier)
                            self.avatar_stale.discard(identifier)
                    else:
                        self.avatar_pending.discard(identifier)
                        if payload is not None:
                            self.avatar_stale.discard(identifier)
                    if payload is not None:
                        self.remember_picture(identifier, payload)
                        if identifier == self.toast_sid and self.toast is not None and self.toast_text:
                            self.update_toast_symbol()
                        for group_label in self.group_avatar_labels.get(identifier, ()):
                            if group_label.winfo_exists() and group_label.cget('image') is not self.avatar_images[identifier]:
                                group_label.configure(image=self.avatar_images[identifier], text='', corner_radius=0, fg_color='transparent')
                        label = self.avatar_labels.get(identifier)
                        if label is not None and label.winfo_exists() and label.cget('image') is not self.avatar_images[identifier]:
                            label.configure(image=self.avatar_images[identifier], text='', corner_radius=0, fg_color='transparent')
                    continue
                if stage == 'release_found':
                    self.update_checking = False
                    self.update_downloading = True
                    self.update_button.configure(text=f'Загрузка {payload}…', state='disabled')
                    continue
                if stage == 'update':
                    self.update_downloading = False
                    version, path = payload
                    self.update_checking = False
                    self.update_ready = path
                    self.update_button.configure(text=f'Установить {version}', state='normal')
                    if not self.busy:
                        self.set_status(f'Доступно обновление {version}', 'pending')
                    continue
                if stage == 'update_check':
                    self.update_checking = False
                    self.update_button.configure(text='Проверить обновления', state='normal')
                    manual, error = payload
                    downloading = self.update_downloading
                    self.update_downloading = False
                    if not error:
                        self.last_checked = time.monotonic()
                    if downloading and error:
                        self.set_status('Не удалось скачать обновление', 'error')
                    elif manual:
                        self.set_status('Не удалось проверить обновления' if error else 'Обновлений нет',
                                        'error' if error else 'success')
                    continue
                if identifier != self.ticket:
                    continue
                if stage == 'accounts_deleted':
                    ids, count, error = payload
                    self.release_preparation()
                    if not error:
                        self.selected_sids.difference_update(ids)
                        for sid in ids:
                            self.token_results.pop(sid, None)
                        self.set_status(f'Удалено аккаунтов: {count}', 'success')
                    else:
                        self.set_status(error, 'error')
                    self.refresh_accounts(force=True)
                    if self.next_request is not None:
                        sid, remove = self.next_request
                        self.next_request = None
                        self.launch_operation(sid, remove=remove)
                    continue
                if stage == 'bulk_progress':
                    done, total = payload
                    self.status.configure(text=f'Сохранение пакета: {done} / {total}')
                    continue
                if stage in ('bulk_done', 'bulk_error'):
                    self.finish_bulk(payload)
                    continue
                if stage == 'prepared':
                    sid, remove, is_token = payload
                    self.release_preparation()
                    if is_token:
                        self.token.delete(0, 'end')
                        if self.accounts is not None:
                            self.accounts.clear_token_status((sid,))
                        self.token_results.pop(sid, None)
                    self.refresh_accounts(force=True, restore=sid if is_token else None)
                    if self.next_request is not None:
                        next_sid, next_remove = self.next_request
                        self.next_request = None
                        self.launch_operation(next_sid, remove=next_remove)
                        continue
                    if not remove:
                        self.set_status('Проверяю аккаунт…', 'progress')
                    continue
                if stage == 'result':
                    self.opening_sid = None
                    sid, kind, text = payload
                    self.release_preparation()
                    self.set_status(text, kind, sid if kind == 'success' else None, context='login')
                    if self.accounts is not None and sid is not None:
                        try:
                            self.accounts.mark_result(sid, kind)
                        except Exception:
                            pass
                    self.refresh_accounts(force=True)
                    if self.next_request is not None:
                        next_sid, next_remove = self.next_request
                        self.next_request = None
                        self.launch_operation(next_sid, remove=next_remove)
        except queue.Empty:
            pass
        finally:
            if token_reports:
                try:
                    self.accounts.mark_token_statuses(token_reports)
                except (OSError, ValueError):
                    self.set_status('Не удалось сохранить результаты проверки токенов.', 'error')
            if token_refresh:
                self.refresh_accounts(force=True)
            if not self.cancel.is_set():
                self.poll_job = self.after(8 if not self.messages.empty() else 32, self.poll)

    def gui_error(self, error_type, error, traceback):
        self.set_status('Ошибка интерфейса. Перезапустите приложение.', 'error')

    def close(self):
        self.account_list.viewport_callback = None
        self.finish_pin()
        self.group_pick.close_popup()
        self.group_filter.close_popup()
        self.cancel.set()
        self.token_cancel.set()
        self.validation_cancel.set()
        self.discord_thread.join(timeout=.25)
        for job in (getattr(self, 'animation_job', None), getattr(self, 'poll_job', None), getattr(self, 'accounts_refresh_job', None), getattr(self, 'gc_job', None), getattr(self,'reveal_job',None), self.resize_job, self.toast_job):
            if job is not None:
                self.after_cancel(job)
        if self.toast is not None:
            self.toast.destroy()
        for job in self.tk.call('after','info'):
            try:self.tk.call('after','cancel',job)
            except tk.TclError:pass
        self.destroy()
        from customtkinter.windows.widgets.scaling.scaling_tracker import ScalingTracker
        from customtkinter.windows.widgets.appearance_mode.appearance_mode_tracker import AppearanceModeTracker
        ScalingTracker.update_loop_running=False
        AppearanceModeTracker.update_loop_running=False
        gc.collect()


if __name__ == '__main__':
    from launcher import run
    run()

