"""Read Steam ban information automatically from public sources."""
import html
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
        if type(vac) is not bool or type(games) is not int or games < 0:
            continue
        result = dict(vac=vac, game=games > 0, source='Steam Web API')
        if type(player.get('CommunityBanned')) is bool:
            result['community'] = player['CommunityBanned']
        if not vac and not games:
            result.update(cs2=False, scp=False)
        for record in player.get('bans') or []:
            for appid, game in ((730, 'cs2'), (700330, 'scp')):
                if record.get('AppIdMin') == record.get('AppIdMax') == appid:
                    result[game] = True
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
            if data is None:
                try:
                    data = public_status(sid, download)
                    data['source'] = 'Steam Community'
                except Exception:
                    data = dict(vac=None, game=None)
            yield sid, data


def due(data, now):
    if 'checked' not in data:
        return True
    failed = data.get('vac') is None and data.get('game') is None
    return now - data['checked'] >= (120 if failed else 900)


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



def badge(data, en):
    active = [name for key, name in [('cs2','CS2'), ('scp','SCP'), ('vac','VAC'), ('game','Game')] if data.get(key)]
    if active:
        return ' + '.join(active[:2]), '#542839', '#ffadbe'
    if data.get('community'):
        return 'Community', '#542839', '#ffadbe'
    if data.get('checking'):
        return ('Checking…' if en else 'Проверка…'), '#302846', '#dcc9ff'
    if data.get('vac') is False:
        if data.get('game') is False:
            return ('No VAC / Game' if en else 'VAC / Game нет'), '#203f38', '#abebce'
        return ('No VAC' if en else 'VAC нет'), '#203f38', '#abebce'
    return ('Unknown' if en else 'Нет данных'), '#363043', '#d2c8e3'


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
    ctk.CTkLabel(window, text=tr('Бан профиля может относиться к другой игре. Закрытые кулдауны здесь не отображаются.',
                                 'A profile ban may apply to another game. Private cooldowns are not shown.'),
                 wraplength=390, text_color=owner.MUTED).pack(padx=14, pady=(2, 16))
    def update():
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
