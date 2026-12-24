"""Read Steam ban information automatically from public sources."""
import sys
import subprocess
import webbrowser
from pathlib import Path
from html.parser import HTMLParser
from datetime import datetime, timezone
import json
import os
import re
import time
import xml.etree.ElementTree as ET
from urllib.request import HTTPRedirectHandler, Request, build_opener


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def api_status(ids, key):
    if not ids or len(ids) > 100 or not all(re.fullmatch(r'7656119\d{10}', sid) for sid in ids):
        raise ValueError('Invalid SteamID batch')
    request = Request('https://api.steampowered.com/ISteamUser/GetPlayerBans/v1/?steamids=' + ','.join(ids),
                      headers={'x-webapi-key': key, 'Accept': 'application/json'})
    with build_opener(NoRedirect()).open(request, timeout=6) as response:
        payload = json.loads(response.read(1024 * 1024))
    results = {}
    for player in payload['players']:
        sid = player.get('SteamId')
        if sid not in ids:
            continue
        games = player.get('NumberOfGameBans')
        vac = player.get('VACBanned')
        count = player.get('NumberOfVACBans')
        vac = vac if type(vac) is bool else None
        if type(count) is int and count > 0:
            vac = True
        game = games > 0 if type(games) is int and games >= 0 else None
        result = dict(vac=vac, game=game, source='Steam Web API')
        if type(player.get('CommunityBanned')) is bool:
            result['community'] = player['CommunityBanned']
        for record in player.get('bans') or []:
            if not isinstance(record, dict):
                continue
            result['record'] = True
            for appid, game in ((730, 'cs2'), (700330, 'scp')):
                if str(record.get('AppIdMin')) == str(record.get('AppIdMax')) == str(appid):
                    result[game] = True
        if result.get('record') and vac is False and game is False:
            result['vac'] = result['game'] = None
        results[sid] = result
    return results


def scan(ids, download, cancel):
    key = os.environ.get('KRITE_STEAM_WEB_API_KEY', '').strip()
    for pos in range(0, len(ids), 100):
        if cancel.is_set():
            return
        batch = ids[pos:pos+100]
        results = {}
        if key:
            try:
                results = api_status(batch, key)
            except Exception:
                key = ''
        for sid in batch:
            if cancel.is_set():
                return
            data = results.get(sid)
            if data is None or not (data.get('vac') and data.get('game')):
                try:
                    profile = public_status(sid, download)
                    if data is None:
                        data = dict(profile, source='Steam Community')
                    else:
                        for field in ('vac', 'game'):
                            if profile[field] is True or data.get(field) is None:
                                data[field] = profile[field]
                        data['source'] = 'Steam Web API + Community'
                except Exception:
                    if data is None:
                        data = dict(vac=None, game=None)
            yield sid, data


def due(data, now):
    if 'checked' not in data:
        return True
    failed = data.get('vac') is None and data.get('game') is None
    return now - data['checked'] >= (120 if failed else 900)


class Notices(HTMLParser):
    # Steam may place several notices in a single status block with nested tags.
    def __init__(self):
        super().__init__()
        self.depth = 0
        self.text = []

    def handle_starttag(self, tag, attrs):
        if tag != 'div':
            return
        classes = (dict(attrs).get('class') or '').split()
        if self.depth or {'profile_ban', 'profile_ban_status'}.intersection(classes):
            self.depth += 1

    def handle_endtag(self, tag):
        if tag == 'div' and self.depth:
            self.depth -= 1

    def handle_data(self, data):
        if self.depth:
            self.text.append(data)


def public_status(sid, download):
    if not re.fullmatch(r'7656119\d{10}', sid):
        raise ValueError('Invalid SteamID')
    base = 'https://steamcommunity.com/profiles/' + sid
    result = {'vac': None, 'game': None}
    try:
        data = download(base + '/?xml=1')
        if b'<!ENTITY' in data.upper():
            raise ValueError('Unexpected XML declaration')
        profile = ET.fromstring(data)
        if profile.tag == 'profile' and profile.findtext('steamID64') == sid:
            result['vac'] = {'1': True, '0': False}.get(profile.findtext('vacBanned'))
    except (OSError, ValueError, ET.ParseError):
        pass
    try:
        page = download(base + '/?l=english').decode('utf-8', 'replace')
        identity = re.search(r'g_rgProfileData\s*=\s*\{[^}]*?"steamid"\s*:\s*"(\d+)"', page)
        if not identity:
            identity = re.search(r'data-steamid=["\x27](\d{17})["\x27]', page)
        if not identity or identity[1] != sid:
            return result
        parser = Notices()
        parser.feed(page)
        text = ' '.join(' '.join(parser.text).split())
        for key in ('vac', 'game'):
            if re.search(r'\b(?:[1-9]\d*|multiple)\s+' + key + r'\s+bans?\b', text, re.I):
                result[key] = True
    except (OSError, ValueError):
        pass
    return result



def badge(data, en, cooldown=None):
    active = [name for key, name in [('cs2','CS2'), ('scp','SCP'), ('vac','VAC'), ('game','Game')] if data.get(key)]
    if cooldown and cooldown > time.time():
        active.insert(0, 'CD')
    if active:
        return ' + '.join(active[:2]), '#542839', '#ffadbe'
    if data.get('record'):
        return ('Ban' if en else 'Бан'), '#542839', '#ffadbe'
    if data.get('community'):
        return 'Community', '#542839', '#ffadbe'
    if data.get('checking'):
        return ('Checking…' if en else 'Проверка…'), '#302846', '#dcc9ff'
    if data.get('vac') is False or data.get('game') is False:
        return ('Partial data' if en else 'Неполные данные'), '#40354a', '#ecd8aa'
    return ('Unknown' if en else 'Нет данных'), '#363043', '#d2c8e3'


def cooldown_timestamp(value):
    # Same GMT column and explicit empty-state rules as the supplied parser.
    value = value.strip()
    if value.lower() in ('none', 'no cooldown', 'never'):
        return 0
    try:
        until = datetime.strptime(value, '%Y-%m-%d %H:%M:%S GMT').replace(tzinfo=timezone.utc)
        return until.timestamp() if until.timestamp() > time.time() else 0
    except (ValueError, OverflowError, OSError):
        return None


def read_cooldown(sid):
    if sys.platform != 'win32' or not re.fullmatch(r'7656119[0-9]{10}', sid):
        raise ValueError('Windows and SteamID required')
    source = Path(getattr(sys, '_MEIPASS', Path(__file__).parent)) / 'assets' / 'cs2_stats.ps1'
    script = source.read_text(encoding='utf-8')
    exe = Path(os.environ['SystemRoot']) / 'System32' / 'WindowsPowerShell' / 'v1.0' / 'powershell.exe'
    return subprocess.Popen([str(exe), '-NoProfile', '-NonInteractive', '-Command',
                             '& {\n' + script + '\n} ' + sid],
                            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, creationflags=0x08000000)


def details(owner, sid, en):
    import customtkinter as ctk
    def tr(ru, english):
        return english if en else ru
    window = ctk.CTkToplevel(owner, fg_color=owner.BG)
    window.title(tr('Блокировки Steam', 'Steam bans'))
    window.transient(owner)
    window.resizable(False, False)
    ctk.CTkLabel(window, text=tr('Блокировки', 'Bans') + '  ·  ' + sid,
                 font=ctk.CTkFont(owner.display_font, 17, 'bold')).pack(pady=(18, 12))
    panel = ctk.CTkFrame(window, fg_color=owner.CARD, corner_radius=16)
    panel.pack(fill='x', padx=20)
    panel.columnconfigure(1, weight=1)
    labels = {}
    for i, (key, caption) in enumerate([('vac', 'VAC'), ('game', tr('Игровой бан', 'Game ban')),
            ('community', tr('Сообщество Steam', 'Steam Community')), ('cs2', 'Counter-Strike 2'), ('scp', 'SCP:SL')]):
        ctk.CTkLabel(panel, text=caption).grid(row=i, column=0, sticky='w', padx=15, pady=3)
        labels[key] = ctk.CTkLabel(panel, text='')
        labels[key].grid(row=i, column=1, sticky='e', padx=15)
    note = ctk.CTkLabel(window, text='', width=400, text_color=owner.MUTED)
    note.pack(padx=16, pady=(8, 0))
    process = None
    status = ctk.CTkLabel(window, text='', wraplength=390)
    status.pack(padx=18, pady=(8, 4))
    help_text = tr('Откройте статистику в браузере и оставьте таблицу видимой. Krite прочитает дату окончания кулдауна для этого SteamID.',
                   'Keep the stats table visible in the browser. Krite reads the cooldown expiration for this SteamID.')
    hint = ctk.CTkLabel(window, text=help_text, wraplength=390, text_color=owner.MUTED)
    hint.pack(padx=18, pady=(0, 10))
    def cleanup(event):
        if event.widget is window and process is not None and process.poll() is None:
            process.kill()
            process.wait(timeout=2)
            process.stdout.close()
    window.bind('<Destroy>', cleanup, add='+')
    def start():
        nonlocal process
        if process is not None:
            return
        try:
            if owner.cooldowns.get(sid) == 0:
                owner.cooldowns.pop(sid, None)
            process = read_cooldown(sid)
            webbrowser.open(f'https://steamcommunity.com/profiles/{sid}/gcpd/730/?tab=matchmaking&l=english')
            button.configure(state='disabled')
            hint.configure(text=tr('Ожидание таблицы · до 60 секунд', 'Waiting for table · up to 60 seconds'))
        except (ValueError, OSError, webbrowser.Error):
            hint.configure(text=tr('Не удалось открыть статистику', 'Could not open statistics'))
    button = ctk.CTkButton(window, text=tr('Проверить кулдаун CS2', 'Check CS2 cooldown'),
                           fg_color='#7150c8', corner_radius=12, command=start)
    button.pack(pady=(0, 18))
    def update():
        nonlocal process
        if process is not None and process.poll() is not None:
            raw = process.communicate()[0].decode('ascii', 'ignore')
            until = cooldown_timestamp(raw) if process.returncode == 0 else None
            process = None
            button.configure(state='normal')
            if until is None:
                hint.configure(text=tr('Таблица не распознана. Откройте её в Edge, войдя в нужный профиль Steam.', 'Table unavailable. Use Edge and sign in to the matching Steam profile.'))
            else:
                owner.cooldowns[sid] = until
                owner.draw_ban(sid)
                hint.configure(text=tr('Проверено по таблице Steam', 'Checked against the Steam table'))
        until = owner.cooldowns.get(sid)
        cd = tr('Нет данных', 'Unknown')
        if until is not None:
            cd = (datetime.fromtimestamp(until).strftime('%d.%m.%Y %H:%M') if until > time.time()
                  else tr('Не активен', 'Inactive'))
        status.configure(text=tr('Кулдаун CS2 · ', 'CS2 cooldown · ') + cd)
        data = owner.ban_results.get(sid, {})
        for key, label in labels.items():
            value = data.get(key)
            text, color = tr('Нет данных', 'Unknown'), owner.MUTED
            if value is True:
                text, color = tr('Есть', 'Yes'), '#ff9db7'
            elif value is False:
                text, color = tr('Нет', 'No'), '#9deac7'
            if text != label.cget('text'):
                label.configure(text=text, text_color=color)
        note.configure(text=tr('Проверка…', 'Checking…') if data.get('checking') else
                       ' · '.join(filter(None, (data.get('source'), data.get('at')))))
        window.after(1000, update)
    update()
