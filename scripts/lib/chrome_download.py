"""Download Chrome through Google's signed APT metadata, without using AUR code."""
import argparse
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
    home.mkdir(mode=0o700, exist_ok=True)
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


def read_metadata(directory):
    """Revalidate saved signed metadata; a JSON target alone is never authority."""
    verify_signature(directory)
    checksum, size = release_index((directory / 'Release').read_text())
    verify_hash(directory / 'Packages', checksum, size)
    package = stable_package((directory / 'Packages').read_text())
    if not re.fullmatch(r'[0-9a-f]{64}', package['SHA256']) or not package['Size'].isdigit():
        raise ValueError('Invalid Chrome payload digest/size')
    return package


def package_version(package):
    # The recipe deliberately adds Aska's packaging revision to Google's pkgrel.
    return package['Version'] + '.1'


def fetch_metadata(directory):
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    download('https://dl.google.com/linux/linux_signing_key.pub', directory / 'google.pub')
    for name in ['Release', 'Release.gpg']:
        download(BASE + 'dists/stable/' + name, directory / name)
    verify_signature(directory)
    checksum, size = release_index((directory / 'Release').read_text())
    download(BASE + 'dists/stable/' + INDEX, directory / 'Packages')
    verify_hash(directory / 'Packages', checksum, size)
    package = stable_package((directory / 'Packages').read_text())
    if not re.fullmatch(r'[0-9a-f]{64}', package['SHA256']) or not package['Size'].isdigit():
        raise ValueError('Invalid Chrome payload digest/size')
    return package


def fetch_payload(directory, package):
    payload = directory / 'chrome.deb'
    if not payload.exists():
        download(BASE + package['Filename'], payload)
    verify_hash(payload, package['SHA256'], package['Size'])
    provenance = {'url': BASE + package['Filename'], 'version': package['Version'],
                  'package_version': package_version(package),
                  'sha256': package['SHA256'], 'google_primary_fingerprint': FINGERPRINT,
                  'release_date': fields((directory / 'Release').read_text())['Date']}
    (directory / 'aska-source.json').write_text(json.dumps(provenance, indent=2) + '\n')
    version, revision = package['Version'].split('-')
    template = Path(__file__).resolve().parents[2] / 'packages/google-chrome/PKGBUILD.in'
    recipe = template.read_text().replace('@VERSION@', version).replace('@REVISION@', revision)
    recipe = recipe.replace('@SHA256@', package['SHA256'])
    (directory / 'PKGBUILD').write_text(recipe)


def fetch_verified(directory):
    directory = directory.resolve()
    package = fetch_metadata(directory)
    fetch_payload(directory, package)
    return package


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('directory', type=Path)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--metadata-only', action='store_true')
    mode.add_argument('--payload', action='store_true', help='revalidate saved metadata and stage its payload')
    mode.add_argument('--saved-metadata', action='store_true', help='revalidate saved metadata without payload')
    args = parser.parse_args()
    try:
        directory = args.directory.resolve()
        package = (read_metadata(directory) if args.payload or args.saved_metadata
                   else fetch_metadata(directory))
        if args.payload or not (args.metadata_only or args.saved_metadata):
            fetch_payload(directory, package)
        print(json.dumps(dict(package_version=package_version(package),
                              upstream_version=package['Version'], size=int(package['Size']),
                              sha256=package['SHA256'], url=BASE + package['Filename'],
                              google_primary_fingerprint=FINGERPRINT), sort_keys=True))
    except (ValueError, KeyError, OSError, subprocess.CalledProcessError) as error:
        parser.exit(1, 'Chrome verification failed: ' + str(error) + '\n')


if __name__ == '__main__':
    main()
