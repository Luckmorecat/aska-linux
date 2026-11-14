"""Download Chrome through Google's signed APT metadata, without using AUR code."""
import hashlib
import json
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
import re
import subprocess
import sys

BASE = 'https://dl.google.com/linux/chrome/deb/'
# Published at https://www.google.com/linuxrepositories/ (active primary key).
FINGERPRINT = 'EB4C1BFD4F042F6DDDCCEC917721F63BD38B4796'
INDEX = 'main/binary-amd64/Packages'


def download(url, path):
    subprocess.run(['curl', '--fail', '--silent', '--show-error', '--location',
                    '--proto', '=https', '--proto-redir', '=https',
                    '--connect-timeout', '30', '--max-time', '600',
                    '--output', str(path), url], check=True)


def fields(text):
    result = {}
    key = None
    for line in text.splitlines():
        if line.startswith((' ', '\t')) and key:
            result[key] += '\n' + line.strip()
        elif ':' in line:
            key, value = line.split(':', 1)
            if key in result:
                raise ValueError('Duplicate metadata field: ' + key)
            result[key] = value.strip()
        elif line.strip():
            raise ValueError('Malformed repository metadata')
    return result


def verify_hash(path, checksum, size):
    if not re.fullmatch(r'[0-9a-f]{64}', checksum):
        raise ValueError('Invalid SHA256 metadata')
    with path.open('rb') as file:
        actual = hashlib.file_digest(file, 'sha256').hexdigest()
    if path.stat().st_size != int(size) or actual != checksum:
        raise ValueError('Signed size/SHA256 mismatch: ' + path.name)


def release_index(text, now=None):
    release = fields(text)
    if release.get('Origin') != 'Google LLC' or release.get('Suite') != 'stable':
        raise ValueError('Unexpected repository identity')
    now = now or datetime.now(timezone.utc)
    date = parsedate_to_datetime(release['Date'])
    if not now - timedelta(days=30) <= date <= now + timedelta(days=1):
        raise ValueError('Repository metadata is stale or dated in the future; check the system clock')
    entries = [line.split() for line in release['SHA256'].splitlines() if line.strip()]
    matches = [entry for entry in entries if len(entry) == 3 and entry[2] == INDEX]
    if len(matches) != 1:
        raise ValueError('Missing or ambiguous signed Chrome index')
    return matches[0][:2]


def stable_package(text):
    packages = [fields(block) for block in text.strip().split('\n\n')]
    matches = [p for p in packages if p.get('Package') == 'google-chrome-stable'
               and p.get('Architecture') == 'amd64']
    if len(matches) != 1:
        raise ValueError('Expected one stable amd64 Chrome package')
    package = matches[0]
    if not re.fullmatch(r'\d+\.\d+\.\d+\.\d+-\d+', package['Version']):
        raise ValueError('Unexpected Chrome version')
    expected = ('pool/main/g/google-chrome-stable/google-chrome-stable_'
                + package['Version'] + '_amd64.deb')
    if package['Filename'] != expected:
        raise ValueError('Unexpected Chrome download path')
    return package


def verify_signature(directory):
    home = directory / 'gnupg'
    home.mkdir(mode=0o700)
    gpg = ['gpg', '--batch', '--no-options', '--homedir', str(home)]
    subprocess.run([*gpg, '--import', str(directory / 'google.pub')], check=True)
    # Export only the pinned primary and its certified subkeys. Other keys in
    # the downloaded bundle must never become trusted verification keys.
    keyring = directory / 'google.gpg'
    with keyring.open('wb') as output:
        subprocess.run([*gpg, '--export', FINGERPRINT], stdout=output, check=True)
    if not keyring.stat().st_size:
        raise ValueError('Google signing key does not match the pinned fingerprint')
    subprocess.run(['gpgv', '--homedir', str(home), '--keyring', str(keyring),
                    str(directory / 'Release.gpg'), str(directory / 'Release')], check=True)


def fetch_verified(directory):
    directory = directory.resolve()
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    download('https://dl.google.com/linux/linux_signing_key.pub', directory / 'google.pub')
    for name in ['Release', 'Release.gpg']:
        download(BASE + 'dists/stable/' + name, directory / name)
    verify_signature(directory)
    checksum, size = release_index((directory / 'Release').read_text())
    download(BASE + 'dists/stable/' + INDEX, directory / 'Packages')
    verify_hash(directory / 'Packages', checksum, size)
    package = stable_package((directory / 'Packages').read_text())
    download(BASE + package['Filename'], directory / 'chrome.deb')
    verify_hash(directory / 'chrome.deb', package['SHA256'], package['Size'])
    provenance = {'url': BASE + package['Filename'], 'version': package['Version'],
                  'sha256': package['SHA256'], 'google_primary_fingerprint': FINGERPRINT,
                  'release_date': fields((directory / 'Release').read_text())['Date']}
    (directory / 'aska-source.json').write_text(json.dumps(provenance, indent=2) + '\n')
    version, revision = package['Version'].split('-')
    template = Path(__file__).resolve().parents[2] / 'packages/google-chrome/PKGBUILD.in'
    recipe = template.read_text().replace('@VERSION@', version).replace('@REVISION@', revision)
    recipe = recipe.replace('@SHA256@', package['SHA256'])
    (directory / 'PKGBUILD').write_text(recipe)
    print('Verified Google Chrome ' + package['Version'] + ' against Google’s signing key.')


if __name__ == '__main__':
    try:
        fetch_verified(Path(sys.argv[1]))
    except (ValueError, KeyError, OSError, subprocess.CalledProcessError) as error:
        sys.exit('Chrome verification failed: ' + str(error))
