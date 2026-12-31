"""Remove retired metadata from known account-state files, preserving other data."""
import json
import os
from pathlib import Path

def strip_group_data(data):
    changed='groups' in data
    data.pop('groups',None)
    for account in data.get('accounts',{}).values():
        if isinstance(account,dict) and 'group_id' in account:
            account.pop('group_id')
            changed=True
    return changed

def purge_legacy_groups(folder=None):
    root=Path(folder if folder is not None else os.environ['LOCALAPPDATA'])
    backup=root/'SteamTokenClient'/'Backups'
    current=root/'krite-token-login'/'accounts.json'
    paths=([current] if current.is_file() else [])+list(backup.glob('*/*-accounts.json'))
    changed=0
    failures=0
    for path in paths:
        # Only known state files under this user's app data are eligible.
        try:
            if not path.resolve().is_relative_to(root.resolve()):
                failures+=1
                continue
            raw=path.read_bytes()
            data=json.loads(raw.decode('utf-8-sig'))
            if not isinstance(data,dict) or not isinstance(data.get('accounts'),dict) or not isinstance(data.get('removed'),list):
                failures+=1
                continue
            if not strip_group_data(data):continue
            pending=path.with_name(path.name+'.migration.tmp')
            try:
                pending.write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf8')
                pending.replace(path)
            finally:
                if pending.exists():pending.unlink()
            changed+=1
        except (OSError,ValueError):
            failures+=1
    return changed,failures
