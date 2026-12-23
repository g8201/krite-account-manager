"""Download a newer public GitHub Release installer and verify its SHA-256."""
import hashlib
import json
from pathlib import Path
import re
import tempfile
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

REPOSITORY = 'g8201/krite-account-manager'
INSTALLER = 'krite-account-manager-setup.exe'
MAX_INSTALLER = 120 * 1024 * 1024


def version_tuple(version):
    match = re.fullmatch(r'v?(\d+)\.(\d+)\.(\d+)', version)
    return tuple(map(int, match.groups())) if match else None


def read_url(url, limit):
    parsed = urlsplit(url)
    if parsed.scheme != 'https' or parsed.hostname not in (
            'api.github.com', 'github.com', 'release-assets.githubusercontent.com',
            'objects.githubusercontent.com'):
        raise ValueError('Unexpected update host')
    with urlopen(Request(url, headers={'User-Agent': 'Krite-Account-Manager/1.0', 'Accept': 'application/vnd.github+json'}), timeout=4 if parsed.hostname == 'api.github.com' else 12) as response:
        if response.url != url:
            final = urlsplit(response.url)
            if final.scheme != 'https' or final.hostname not in (
                    'github.com', 'release-assets.githubusercontent.com', 'objects.githubusercontent.com'):
                raise ValueError('Unexpected update redirect')
        data = response.read(limit + 1)
    if len(data) > limit:
        raise ValueError('Update download too large')
    return data


def available_release(current):
    if version_tuple(current) is None:
        return None
    url = f'https://api.github.com/repos/{REPOSITORY}/releases/latest'
    release = json.loads(read_url(url, 1024 * 1024))
    newest = version_tuple(release.get('tag_name', ''))
    if release.get('draft') or release.get('prerelease') or newest is None or newest <= version_tuple(current):
        return None
    assets = {item['name']: item['browser_download_url'] for item in release.get('assets', [])}
    if INSTALLER not in assets or INSTALLER + '.sha256' not in assets:
        return None
    return release['tag_name'], assets[INSTALLER], assets[INSTALLER + '.sha256']


def download_verified(release, destination=None):
    version, installer_url, checksum_url = release
    checksum = read_url(checksum_url, 1024).decode('ascii').strip().split()
    if len(checksum) != 2 or not re.fullmatch('[0-9a-fA-F]{64}', checksum[0]) or checksum[1].lstrip('*') != INSTALLER:
        raise ValueError('Invalid update checksum')
    data = read_url(installer_url, MAX_INSTALLER)
    if hashlib.sha256(data).hexdigest().lower() != checksum[0].lower():
        raise ValueError('Update checksum mismatch')
    folder = Path(destination or Path(tempfile.gettempdir()) / 'krite-account-manager-updates')
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / f'krite-account-manager-{version.lstrip("v")}-setup.exe'
    temporary = target.with_suffix('.tmp')
    temporary.write_bytes(data)
    temporary.replace(target)
    return target
