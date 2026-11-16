#!/usr/bin/env python
"""Prepare an auditable source archive, or stage its runtime for makepkg."""
import argparse
import gzip
import hashlib
import io
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tarfile


PROJECT = Path(__file__).resolve().parents[1]
FIXED_RUNTIME = (
    'VERSION', 'setup.sh', 'scripts/setup-security.sh',
    'scripts/install-google-chrome.sh', 'scripts/install-lucid.sh',
    'packages/google-chrome/PKGBUILD.in', 'packages/lucid/PKGBUILD',
    'packages/lucid/release.json',
)
BUILD_FILES = ('aska', 'scripts/package-cli.py', 'packaging/aska-cli/aska',
               'packaging/aska-cli/PKGBUILD.in', 'docs/cli.md')


def regular_file(root, relative):
    path = root / relative
    if not path.is_file() or any(p.is_symlink() for p in [path, *path.parents] if p != root.parent):
        raise ValueError('Missing or symlinked source: ' + relative)
    return path


def runtime_files(root):
    files = set(FIXED_RUNTIME)
    for directory, pattern in [('scripts/lib', '*.sh'), ('scripts/lib', '*.py'),
                               ('scripts/modules', '*.sh'), ('scripts/session', '*'),
                               ('presets', '*.preset'), ('packages', '*.txt'),
                               ('packages/presets', '*.txt'), ('config', '**/*')]:
        paths = [p for p in (root / directory).glob(pattern) if not p.is_dir()]
        if not paths:
            raise ValueError('Missing runtime resources: ' + directory + '/' + pattern)
        files.update(str(p.relative_to(root)) for p in paths)
    for relative in sorted(files):
        regular_file(root, relative)
    # The data-only catalog checks registrations and manifests without running
    # feature code; every registered module must also have a packaged file.
    result = subprocess.run(['/bin/bash', str(root / 'setup.sh'), '--catalog', '--json'],
                            check=True, capture_output=True, text=True)
    catalog = json.loads(result.stdout)
    required = {m['file'] for m in catalog['modules']}
    required.update(m['path'] for m in catalog['manifests'])
    if missing := required - files:
        raise ValueError('Unpackaged registry resources: ' + ', '.join(sorted(missing)))
    return sorted(files)


def version_at(root):
    version = regular_file(root, 'VERSION').read_text().strip()
    if not re.fullmatch(r'[0-9]+\.[0-9]+\.[0-9]+', version):
        raise ValueError('VERSION must contain MAJOR.MINOR.PATCH')
    return version


def prepare(destination, pkgrel):
    version = version_at(PROJECT)
    files = sorted(set(runtime_files(PROJECT)) | set(BUILD_FILES))
    contents = {name: regular_file(PROJECT, name).read_bytes() for name in files}
    git = ['git', '-C', str(PROJECT)]
    revision = subprocess.check_output([*git, 'rev-parse', 'HEAD'], text=True).strip()
    dirty = bool(subprocess.check_output([*git, 'status', '--porcelain', '--untracked-files=all']))
    epoch = int(os.environ.get('SOURCE_DATE_EPOCH') or subprocess.check_output(
        [*git, 'show', '-s', '--format=%ct', 'HEAD'], text=True).strip())
    metadata = {'version': version, 'package_release': pkgrel,
                'source_revision': revision, 'dirty': dirty, 'source_date_epoch': epoch,
                'source_files': {name: hashlib.sha256(data).hexdigest() for name, data in contents.items()}}
    contents['BUILD-INFO.json'] = (json.dumps(metadata, indent=2, sort_keys=True) + '\n').encode()
    destination.mkdir(parents=True, exist_ok=True)
    if list(destination.iterdir()):
        raise ValueError('Build directory must be empty: ' + str(destination))
    archive = destination / f'aska-cli-{version}.tar.gz'
    with archive.open('wb') as output, gzip.GzipFile(fileobj=output, mode='wb', filename='', mtime=epoch) as compressed:
        with tarfile.open(fileobj=compressed, mode='w') as bundle:
            for name, data in sorted(contents.items()):
                item = tarfile.TarInfo(f'aska-cli-{version}/{name}')
                item.size, item.mtime = len(data), epoch
                item.mode = 0o755 if name == 'aska' or name.startswith('scripts/session/') or name.endswith('.sh') else 0o644
                bundle.addfile(item, io.BytesIO(data))
    digest = hashlib.sha256(archive.read_bytes()).hexdigest()
    recipe = contents['packaging/aska-cli/PKGBUILD.in'].decode()
    for key, value in [('VERSION', version), ('PKGREL', str(pkgrel)), ('SOURCE_SHA256', digest)]:
        recipe = recipe.replace('@' + key + '@', value)
    (destination / 'PKGBUILD').write_text(recipe)
    (destination / 'BUILD-INFO.json').write_bytes(contents['BUILD-INFO.json'])
    print(f'Prepared {archive}\nSHA256 {digest}\nBuild as a regular user: cd {destination} && makepkg --cleanbuild --clean')


def stage(source, destination):
    version = version_at(source)
    files = runtime_files(source)
    metadata = json.loads(regular_file(source, 'BUILD-INFO.json').read_text())
    if metadata['version'] != version:
        raise ValueError('Build metadata and VERSION differ')
    if set(metadata['source_files']) != set(files) | set(BUILD_FILES):
        raise ValueError('Snapshot resource inventory changed after preparation')
    for name, digest in metadata['source_files'].items():
        if hashlib.sha256(regular_file(source, name).read_bytes()).hexdigest() != digest:
            raise ValueError('Snapshot changed after preparation: ' + name)
    code = destination / 'usr/lib/aska'
    data = destination / 'usr/share/aska/cli'
    code.mkdir(parents=True, exist_ok=True)
    data.mkdir(parents=True, exist_ok=True)
    for name in files:
        resource = name.startswith(('config/', 'packages/', 'presets/'))
        target = (data if resource else code) / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source / name, target)
        target.chmod(0o755 if name.startswith('scripts/session/') or name.endswith('.sh') else 0o644)
    # Preserve the common source layout through package-owned relative links.
    # Both installed and checkout execution use exactly the same resource paths.
    for directory in ['config', 'packages', 'presets']:
        (code / directory).symlink_to('../../share/aska/cli/' + directory)
    launcher = destination / 'usr/bin/aska'
    launcher.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source / 'packaging/aska-cli/aska', launcher)
    launcher.chmod(0o755)
    documentation = destination / 'usr/share/doc/aska-cli'
    documentation.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source / 'docs/cli.md', documentation / 'installation.md')
    shutil.copyfile(source / 'BUILD-INFO.json', documentation / 'build-info.json')
    # chmod directories explicitly; a private builder umask must not make the
    # installed command inaccessible to ordinary users.
    for path in destination.rglob('*'):
        if path.is_dir() and not path.is_symlink():
            path.chmod(0o755)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='command', required=True)
    prep = commands.add_parser('prepare', help='create a local source archive and PKGBUILD')
    prep.add_argument('destination', type=Path)
    prep.add_argument('--pkgrel', type=int, default=1)
    install = commands.add_parser('stage', help='install a prepared snapshot into a package root')
    install.add_argument('source', type=Path)
    install.add_argument('destination', type=Path)
    args = parser.parse_args()
    try:
        if args.command == 'prepare':
            if args.pkgrel < 1:
                raise ValueError('pkgrel must be a positive integer')
            prepare(args.destination.resolve(), args.pkgrel)
        else:
            stage(args.source.resolve(), args.destination.resolve())
    except (ValueError, OSError, subprocess.CalledProcessError) as error:
        parser.exit(1, f'Error: {error}\n')


if __name__ == '__main__':
    main()
