"""Read Steam ban information automatically from public sources."""
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed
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
        if vac is False and count == 0 and type(count) is int:
            result['vac_zero'] = True
        for record in player.get('bans') or []:
            if not isinstance(record, dict):
                continue
            result['record'] = True
            if str(record.get('AppIdMin')) == str(record.get('AppIdMax')) == '730':
                result['cs2'] = True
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
                pass

        def check(sid):
            data = results.get(sid, {})
            if data.get('community') is None:
                data['api_issue'] = 'failed' if key else 'key'
            try:
                profile = public_status(sid, download)
                for field in ('vac', 'game', 'community'):
                    if profile.get(field) is True or data.get(field) is None:
                        data[field] = profile.get(field)
                if any(value is not None for value in profile.values()):
                    data['source'] = 'Steam Web API + Community' if data.get('source') else 'Steam Community'
            except (OSError, ValueError):
                pass
            if not cancel.is_set():
                try:
                    page = download('https://steamcommunity.com/profiles/' + sid +
                                    '/gcpd/730/?tab=matchmaking&l=english').decode('utf-8', 'replace')
                    data['cooldown'] = parse_stats(page, sid)
                    if data['cooldown'] is None:
                        data['cd_issue'] = 'private' if 'login_form' in page or 'g_steamID = false' in page else 'hidden'
                except (ValueError, OSError):
                    data['cd_issue'] = 'network'
            return data

        with ThreadPoolExecutor(max_workers=3) as pool:
            jobs = {pool.submit(check, sid): sid for sid in batch if re.fullmatch(r'7656119[0-9]{10}', sid)}
            for job in as_completed(jobs):
                if cancel.is_set():
                    return
                try:
                    data = job.result()
                except Exception:
                    data = {'cd_issue': 'network', 'api_issue': 'failed'}
                yield jobs[job], data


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
        if re.search(r'\b(?:currently community banned|banned from (?:the )?steam community)\b', text, re.I):
            result['community'] = True
        for key in ('vac', 'game'):
            if re.search(r'\b(?:[1-9]\d*|multiple)\s+' + key + r'\s+bans?\b', text, re.I):
                result[key] = True
    except (OSError, ValueError):
        pass
    return result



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


class StatsTable(HTMLParser):
    def __init__(self):
        super().__init__()
        self.tables = []
        self.depth = 0
        self.cell = None
        self.row = None

    def handle_starttag(self, tag, attrs):
        if tag == 'table':
            self.depth += 1
            if self.depth == 1:
                self.tables.append([])
        elif self.depth == 1:
            if tag == 'tr':
                self.row = []
            elif tag in ('td', 'th') and self.row is not None:
                self.cell = []

    def handle_data(self, data):
        if self.depth == 1 and self.cell is not None:
            self.cell.append(data)

    def handle_endtag(self, tag):
        if tag == 'table':
            self.depth = max(0, self.depth - 1)
            if not self.depth:
                self.row = self.cell = None
        elif self.depth == 1:
            if tag in ('td', 'th') and self.cell is not None and self.row is not None:
                self.row.append(' '.join(''.join(self.cell).split()))
                self.cell = None
            elif tag == 'tr' and self.row is not None:
                self.tables[-1].append(self.row)
                self.row = self.cell = None


def parse_stats(page, sid):
    # Match the owner, not a SteamID mentioned in a match history row.
    owner = re.search(r'''\bg_steamID\s*=\s*["'](\d{17})["']''', page)
    if not owner or owner[1] != sid:
        return None
    parser = StatsTable()
    parser.feed(page)
    header = 'Competitive Cooldown Expiration'
    for table in parser.tables:
        for columns, row in zip(table, table[1:]):
            if columns.count(header) == 1 and 'Competitive Cooldown Level' in columns and len(row) == len(columns):
                return cooldown_timestamp(row[columns.index(header)])
    return None


def cs2_vac(data):
    # Do not interpret undocumented BanType numbers or conflate a game ban with VAC.
    if data.get('cs2') and data.get('vac') is True and data.get('game') is False:
        return True
    if data.get('vac_zero') and data.get('vac') is False and not data.get('record'):
        return False
    return None


def badge(data, en):
    if data.get('checking'):
        return ('Checking…' if en else 'Проверка…'), '#302846', '#dcc9ff'
    active = []
    if data.get('community'):
        active.append('Steam')
    if cs2_vac(data):
        active.append('VAC CS2')
    elif data.get('cs2'):
        active.append('CS2')
    elif data.get('vac'):
        active.append('VAC')
    elif data.get('game') or data.get('record'):
        active.append('Ban' if en else 'Бан')
    if (data.get('cooldown') or 0) > time.time():
        active.append('CD')
    if active:
        return ' + '.join(active), '#542839', '#ffadbe'
    return ('Bans' if en else 'Блокировки'), '#302947', '#d2c8e3'


def statuses(data, en):
    def tr(ru, english):
        return english if en else ru
    def answer(value, fallback):
        if value is True:
            return tr('Есть', 'Banned'), '#ff99b1'
        if value is False:
            return tr('Нет', 'No'), '#8ee2bb'
        return fallback, '#c6bdd9'
    if data.get('checking') or not data:
        text = tr('Проверка…', 'Checking…') if data else tr('Не проверено', 'Not checked')
        return [(text, '#c6bdd9')] * 3
    community = answer(data.get('community'), tr('Нужен ключ Steam API', 'Steam API key required')
                       if data.get('api_issue') == 'key' else tr('API недоступен', 'API unavailable'))
    reason = tr('Игра не указана', 'Game unspecified') if data.get('vac') else tr('Steam не сообщил', 'Not reported')
    if data.get('cs2'):
        reason = tr('Бан CS2 · тип неизвестен', 'CS2 ban · type unknown')
    vac = answer(cs2_vac(data), reason)
    until = data.get('cooldown')
    if until is None:
        reasons = {'network': tr('Ошибка запроса', 'Request failed'),
                   'private': tr('Требуется вход', 'Sign-in required')}
        cd = (reasons.get(data.get('cd_issue'), tr('Статистика недоступна', 'Stats unavailable')), '#c6bdd9')
    elif until > time.time():
        cd = (tr('До ', 'Until ') + datetime.fromtimestamp(until).strftime('%d.%m.%Y %H:%M'), '#ff99b1')
    else:
        cd = (tr('Не активен', 'Inactive'), '#8ee2bb')
    return community, vac, cd


def details(owner, sid, en):
    import customtkinter as ctk
    import tkinter as tk
    def tr(ru, english):
        return english if en else ru
    window = tk.Toplevel(owner, bg='#010203')
    window.withdraw()
    window.transient(owner)
    window.overrideredirect(True)
    if sys.platform == 'win32':
        window.attributes('-transparentcolor', '#010203')
    frame = ctk.CTkFrame(window, fg_color='#1a182a', bg_color='#010203', corner_radius=22,
                         border_color='#514469', border_width=1)
    frame.pack(fill='both', expand=True)
    frame.columnconfigure(0, weight=1)
    name = next((r.get('name') for r in owner.account_rows if r['steam_id'] == sid), None)
    ctk.CTkLabel(frame, text=tr('Блокировки', 'Bans'), font=ctk.CTkFont(owner.display_font, 20, 'bold'),
                 text_color='#f6f2ff').grid(row=0, column=0, padx=22, pady=(18, 0), sticky='w')
    ctk.CTkButton(frame, text='×', command=window.destroy, width=30, height=30, corner_radius=12,
                  fg_color='#312b48', hover_color='#554675').grid(row=0, column=1, padx=18, pady=(16, 0))
    ctk.CTkLabel(frame, text=((name or '')[:24] + '  ·  ' + sid).strip(' ·'), text_color=owner.MUTED
                 ).grid(row=1, column=0, columnspan=2, padx=22, sticky='w', pady=(0, 9))
    labels = []
    for i, caption in enumerate((tr('Сообщество Steam', 'Steam Community'), 'VAC CS2', 'CS2 cooldown')):
        row = ctk.CTkFrame(frame, corner_radius=13, fg_color='#262139')
        row.grid(row=i+2, column=0, columnspan=2, sticky='ew', padx=16, pady=3)
        row.columnconfigure(1, weight=1)
        ctk.CTkLabel(row, text=caption, font=ctk.CTkFont(owner.display_font, 13, 'bold')
                     ).grid(row=0, column=0, padx=14, pady=9)
        label = ctk.CTkLabel(row, width=218, anchor='e', text='')
        label.grid(row=0, column=1, padx=14, sticky='e')
        labels.append(label)
    note = ctk.CTkLabel(frame, text='', width=402, text_color=owner.MUTED, wraplength=400)
    note.grid(row=5, column=0, columnspan=2, padx=18, pady=(8, 15))
    def update():
        data = owner.ban_results.get(sid, {})
        for label, (caption, color) in zip(labels, statuses(data, en)):
            if label.cget('text') != caption:
                label.configure(text=caption, text_color=color)
        info = ' · '.join(filter(None, (data.get('source'), data.get('at'))))
        if data.get('vac') and not cs2_vac(data):
            info = tr('VAC на аккаунте', 'Account VAC ban') + ' · ' + info
        if data.get('game'):
            info = tr('Игровой бан', 'Game ban') + ' · ' + info
        if not data:
            info = tr('Нажмите «Проверить баны» в списке аккаунтов', 'Click Check bans in the account list')
        elif not info:
            info = tr('Проверка…', 'Checking…')
        if note.cget('text') != info:
            note.configure(text=info)
        window.after(750, update)
    window.bind('<Escape>', lambda event: window.destroy())
    update()
    window.update_idletasks()
    x = owner.winfo_rootx() + (owner.winfo_width() - window.winfo_reqwidth()) // 2
    y = owner.winfo_rooty() + (owner.winfo_height() - window.winfo_reqheight()) // 2
    window.geometry(f'{x:+d}{y:+d}')
    window.deiconify()
    window.lift()
    window.focus_set()
    return window
