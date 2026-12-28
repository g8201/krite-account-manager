"""Restore only non-secret remember-login preferences from this app's own backups."""
import json
import os
import time
from pathlib import Path


def restore_manual_preferences(store, parse, dump, write, can_write=lambda: True):
    target=store.path
    original=target.read_bytes()
    document=parse(original.decode('utf-8-sig'))
    users=document.get('users',{})
    if not isinstance(users,dict):
        raise ValueError('Invalid users document')
    state=store.load()
    manual={}
    for sid,entry in users.items():
        if not isinstance(entry,dict):continue
        fields={str(k).casefold():v for k,v in entry.items()}
        login=fields.get('accountname','')
        if (fields.get('kritesource')=='bulk' or state.get('accounts',{}).get(sid,{}).get('source')=='bulk'
                or login=='user_'+sid):
            continue
        manual[sid]=entry
    base=Path(os.environ['LOCALAPPDATA'])/'SteamTokenClient'
    changes=set()
    # Earliest matching snapshots predate damage caused by repeated switching.
    for folder in sorted((base/'Backups').glob('*')):
        if not folder.is_dir():continue
        try:
            manifest=folder/'restore.json'
            if manifest.stat().st_size>2*1024*1024:continue
            record=json.loads(manifest.read_text(encoding='utf-8'))
            files=record.get('files',[])
            if not isinstance(files,list):continue
            for index,path in enumerate(files):
                if not isinstance(path,str) or os.path.normcase(str(Path(path).resolve()))!=os.path.normcase(str(target.resolve())):continue
                snapshot=folder/(str(index)+'-'+target.name)
                if snapshot.stat().st_size>16*1024*1024:continue
                prior=parse(snapshot.read_text(encoding='utf-8-sig')).get('users',{})
                if not isinstance(prior,dict):continue
                for sid,entry in manual.items():
                    previous=prior.get(sid,{})
                    if not isinstance(previous,dict):continue
                    old={str(k).casefold():v for k,v in previous.items()}
                    for field in ('RememberPassword','AllowAutoLogin'):
                        keys=[k for k in entry if k.casefold()==field.casefold()]
                        if keys and all(entry[k]=='0' for k in keys) and old.get(field.casefold())=='1':
                            for k in keys:entry[k]='1'
                            changes.add(sid)
        except (OSError,ValueError,TypeError):
            continue
    if not changes:return 0
    # No token/cache restoration, synthetic values, or edits to new/unrelated users.
    if not can_write():
        raise OSError('Steam started during recovery; retry after closing it')
    if target.read_bytes()!=original:
        raise OSError('Steam settings changed during recovery; retry after closing Steam')
    backup=base/'PreferenceRecovery'/str(time.time_ns())
    backup.mkdir(parents=True)
    (backup/target.name).write_bytes(original)
    write(target,dump(document).encode('utf-8'))
    return len(changes)


def migrate_manual_preferences(store, parse, dump, write, steam_closed):
    if not steam_closed():
        return None
    state=store.load()
    if state.get('manual_preferences_repair_v1'):
        return 0
    count=restore_manual_preferences(store,parse,dump,write,can_write=steam_closed)
    state=store.load()
    state['manual_preferences_repair_v1']=True
    store.save(state)
    return count
