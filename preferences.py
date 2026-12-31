"""Language preference only. Account data stays in its existing store."""
import json
import os
import sys
from pathlib import Path
def path():
    return Path(os.environ.get('LOCALAPPDATA',str(Path.home()/'.cache')))/'krite-token-login'/'preferences.json'
def load_language():
    try:
        value=json.loads(path().read_text('utf8')).get('language')
        if value in ('ru','en'):return value
    except (OSError,ValueError,TypeError):pass
    try:
        ini=(Path(sys.executable).parent/'language.ini').read_text('utf-8-sig').casefold()
        if 'english' in ini:return 'en'
    except OSError:pass
    return 'ru'
def save_language(language):
    if language not in ('ru','en'):raise ValueError('Unsupported language')
    file=path()
    file.parent.mkdir(parents=True,exist_ok=True)
    pending=file.with_suffix('.tmp')
    pending.write_text(json.dumps({'language':language}),'utf8')
    pending.replace(file)
