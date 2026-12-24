"""Public Steam profile notices and local HTML reports. No authentication."""
from datetime import datetime, timezone
from html.parser import HTMLParser
import html
import math
import re
import time
import xml.etree.ElementTree as ET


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
        if not re.search(r'"steamid"\s*:\s*"' + sid + '"', page):
            return result
        for block in re.findall(r'<div[^>]*class=["\x27][^"\x27]*\bprofile_ban\b[^"\x27]*["\x27][^>]*>(.*?)</div>', page, re.S | re.I):
            text = ' '.join(html.unescape(re.sub('<[^>]+>', ' ', block)).split())
            for key in ('vac', 'game'):
                if re.search(r'\b[1-9]\d* ' + key + r' bans? on record\b', text, re.I):
                    result[key] = True
    except (OSError, ValueError):
        pass
    return result


# Local report parsing adapted from the supplied steam_token_checker.py.
def _iso(timestamp=None):
    return datetime.fromtimestamp(time.time() if timestamp is None else timestamp, timezone.utc).isoformat().replace('+00:00', 'Z')



class _Tables(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.tables, self.table, self.row, self.cell = [], None, None, None

    def handle_starttag(self, tag, attrs):
        if tag == 'table':
            self.table = []
        elif tag == 'tr' and self.table is not None:
            self.row = []
        elif tag in ('td', 'th') and self.row is not None:
            self.cell = []

    def handle_data(self, data):
        if self.cell is not None:
            self.cell.append(data)

    def handle_endtag(self, tag):
        if tag in ('td', 'th') and self.cell is not None:
            self.row.append(re.sub(r'\s+', ' ', ''.join(self.cell)).strip())
            self.cell = None
        elif tag == 'tr' and self.row is not None:
            self.table.append(self.row)
            self.row = None
        elif tag == 'table' and self.table is not None:
            self.tables.append(self.table)
            self.table = None


def parse_cooldown(page: str, steam_id: str, *, now: float | None = None) -> dict:
    result = {'status': 'unknown', 'seconds': None, 'expires_at': None, 'level': None, 'source': 'personal_stats_unrecognized'}
    if steam_id not in page:
        return result
    parser = _Tables()
    parser.feed(page)
    for table in parser.tables:
        for i, row in enumerate(table):
            if 'Competitive Cooldown Expiration' not in row or 'Competitive Cooldown Level' not in row or i + 1 >= len(table):
                continue
            column = row.index('Competitive Cooldown Expiration')
            values = table[i + 1]
            if len(values) <= column:
                return result
            value = values[column].strip()
            if value.lower() in ('none', 'no cooldown', 'n/a', 'never'):
                return {**result, 'status': 'clear', 'seconds': 0, 'source': 'steam_personal_matchmaking'}
            try:
                end = datetime.strptime(value, '%Y-%m-%d %H:%M:%S GMT').replace(tzinfo=timezone.utc).timestamp()
            except ValueError:
                return result
            seconds = max(0, math.ceil(end - (time.time() if now is None else now)))
            level_column = row.index('Competitive Cooldown Level')
            return {'status': 'cooldown' if seconds else 'clear', 'seconds': seconds, 'expires_at': _iso(end), 'level': values[level_column] or None if level_column < len(values) else None, 'source': 'steam_personal_matchmaking'}
    return result


def parse_bans(page: str, steam_id: str) -> dict:
    result = {'cs2_vac': 'unknown', 'cs2_game_ban': 'unknown', 'scp_game_ban': 'unknown', 'source': 'support_unrecognized'}
    if steam_id not in page or 'VAC and Game Bans for your account' not in page:
        return result
    if re.search(r'You don.t currently have any VAC or game bans', page, re.I):
        return {'cs2_vac': 'no', 'cs2_game_ban': 'no', 'scp_game_ban': 'no', 'source': 'steam_support'}

    def section(start, end):
        a = page.find(start)
        b = page.find(end, a + len(start)) if a >= 0 else -1
        return page[a + len(start):b] if a >= 0 and b >= 0 else None

    def match(text, pattern, appid):
        if text is None:
            return 'unknown'
        names = [html.unescape(re.sub(r'<[^>]+>', ' ', x)).strip() for x in re.findall(r'<span\s+class="help_highlight_text"[^>]*>(.*?)</span>', text, re.S | re.I)]
        if any(re.search(pattern, n, re.I) for n in names) or re.search(r'appid[=/:]' + str(appid) + r'(?:\D|$)', text):
            return 'yes'
        return 'no' if names or re.search(r'no (?:VAC |game )?bans|not banned', text, re.I) else 'unknown'

    vac = section('Bans applied by VAC', 'Read our FAQ on being VAC banned')
    game = section('Bans applied by the Game Developer', 'Game Bans are not VAC Bans')
    return {'cs2_vac': match(vac, r'Counter-Strike(?: 2|:?(?: Global Offensive))', 730), 'cs2_game_ban': match(game, r'Counter-Strike(?: 2|:?(?: Global Offensive))', 730), 'scp_game_ban': match(game, r'SCP:\s*Secret Laboratory', 700330), 'source': 'steam_support'}



def import_report(path, sid):
    with open(path, 'rb') as stream:
        raw = stream.read(8 * 1024 * 1024 + 1)
    if len(raw) > 8 * 1024 * 1024:
        raise ValueError('File too large')
    page = raw.decode('utf-8-sig')
    if not re.search(r'(?<!\d)' + re.escape(sid) + r'(?!\d)', page):
        raise ValueError('Account mismatch')
    owner = re.search(r'\bg_steamID\s*=\s*["\x27](\d{17})', page)
    if owner and owner[1] != sid:
        raise ValueError('Account mismatch')
    bans = parse_bans(page, sid)
    if bans['source'] == 'steam_support' and any(v in ('yes','no') for v in bans.values()):
        return {'support': bans}
    cd = parse_cooldown(page, sid)
    if cd['status'] != 'unknown':
        return {'cooldown': cd}
    raise ValueError('Report not recognized')


def cooldown_label(cd):
    if cd['status'] != 'cooldown':
        return cd['status']
    until = datetime.fromisoformat(cd['expires_at'])
    return until.astimezone().strftime('%d.%m.%Y %H:%M') if until.timestamp() > time.time() else 'clear'


def badge(data, en):
    support = data.get('support', {})
    active = []
    if data.get('vac') or support.get('cs2_vac') == 'yes':
        active.append('VAC')
    if data.get('game') or support.get('cs2_game_ban') == 'yes' or support.get('scp_game_ban') == 'yes':
        active.append('Game')
    if 'cooldown' in data and cooldown_label(data['cooldown']) not in ('clear', 'unknown'):
        active.append('CD')
    if active:
        return ' + '.join(active), '#542839', '#ffadbe'
    if data.get('checking'):
        return ('Checking…' if en else 'Проверка…'), '#302846', '#dcc9ff'
    if data.get('vac') is False:
        return ('No VAC' if en else 'VAC нет'), '#203f38', '#abebce'
    if support.get('cs2_vac') == support.get('cs2_game_ban') == 'no':
        return ('CS2 · no bans' if en else 'CS2 · без банов'), '#203f38', '#abebce'
    if 'vac' in data:
        return ('Unknown' if en else 'Нет данных'), '#363043', '#d2c8e3'
    return ('Bans' if en else 'Баны'), '#302846', '#cab8ec'


def details(owner, sid, en):
    from tkinter import filedialog
    import customtkinter as ctk
    import webbrowser
    def tr(ru, english):
        return english if en else ru
    window = ctk.CTkToplevel(owner, fg_color=owner.BG)
    window.title(tr('Блокировки Steam', 'Steam bans'))
    window.transient(owner)
    window.geometry('480x480')
    window.resizable(False, False)
    ctk.CTkLabel(window, text=tr('Блокировки', 'Bans') + '  ·  ' + sid,
                 font=ctk.CTkFont(owner.display_font, 17, 'bold')).pack(pady=(18, 12))
    panel = ctk.CTkFrame(window, fg_color=owner.CARD, corner_radius=16)
    panel.pack(fill='x', padx=20)
    panel.columnconfigure(1, weight=1)
    labels = []
    for i, caption in enumerate([tr('VAC по профилю', 'Profile VAC'), tr('Игровой бан по профилю', 'Profile game ban'),
                                 'CS2 · VAC', 'CS2 · Game Ban', 'SCP:SL · Game Ban', tr('Кулдаун CS2 до', 'CS2 cooldown until')]):
        ctk.CTkLabel(panel, text=caption).grid(row=i, column=0, sticky='w', padx=15, pady=3)
        label = ctk.CTkLabel(panel, text='')
        label.grid(row=i, column=1, sticky='e', padx=15)
        labels.append(label)
    hint = ctk.CTkLabel(window, text=tr('Для данных по играм откройте нужную страницу Steam, сохраните её как HTML и выберите файл ниже.',
                                       'For game details, open a Steam page below, save it as HTML, then import the file.'),
                        wraplength=415, text_color=owner.MUTED)
    hint.pack(pady=(12, 8))
    def update():
        data = owner.ban_results.get(sid, {})
        support = data.get('support', {})
        values = [data.get('vac'), data.get('game'), support.get('cs2_vac'), support.get('cs2_game_ban'),
                  support.get('scp_game_ban'), cooldown_label(data.get('cooldown', {'status':'unknown'}))]
        for label, value in zip(labels, values):
            if value in (None, 'unknown'):
                text, color = tr('Нет данных', 'Unknown'), owner.MUTED
            elif value in (False, 'no', 'clear'):
                text, color = tr('Нет', 'No'), '#9deac7'
            else:
                text, color = tr('Есть', 'Yes') if value in (True, 'yes') else value, '#ff9db7'
            if label.cget('text') != text:
                label.configure(text=text, text_color=color)
        window.after(750, update)
    def load():
        path = filedialog.askopenfilename(parent=window, filetypes=[('HTML', '*.html *.htm')])
        if not path:
            return
        try:
            report = import_report(path, sid)
        except (OSError, ValueError, IndexError, OverflowError):
            hint.configure(text=tr('Не удалось распознать отчёт. Проверьте SteamID и язык страницы (English).',
                                   'Unrecognized report. Check the SteamID and use the English page.'), text_color='#ffa8bc')
            return
        owner.ban_results.setdefault(sid, {}).update(report)
        owner.draw_ban(sid)
        hint.configure(text=tr('Отчёт загружен локально. Данные действуют до закрытия Krite.',
                               'Report loaded locally for this session.'), text_color='#a3eccc')
    links = ctk.CTkFrame(window, fg_color='transparent')
    links.pack(pady=5)
    for title, url in [('Steam Support', 'https://help.steampowered.com/en/wizard/VacBans/?l=english'),
                       (tr('Статистика CS2', 'CS2 stats'), f'https://steamcommunity.com/profiles/{sid}/gcpd/730/?tab=matchmaking&l=english')]:
        ctk.CTkButton(links, text=title, width=190, height=34, corner_radius=12, fg_color='#40325f',
                      command=lambda url=url: webbrowser.open(url)).pack(side='left', padx=5)
    ctk.CTkButton(window, text=tr('Импорт HTML', 'Import HTML'), width=390, height=36, corner_radius=12,
                  fg_color='#7754c8', command=load).pack(pady=5)
    update()
