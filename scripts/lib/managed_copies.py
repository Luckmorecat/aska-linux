#!/usr/bin/env python3
"""Inspect/refresh only the reviewed installed Aska executable copies.

The caller owns the global operation lock. Baselines travel in every CLI bundle,
so replacement of aska-cli never erases proof of an older installed helper.
"""
import argparse
import json
import os
from pathlib import Path
import shutil
import stat
import sys
import tempfile
import uuid

sys.path.insert(0, str(Path(__file__).resolve().parent))
from lucid_release import BUNDLE, digest


class Copies:
    def __init__(self, bundle=BUNDLE, root=Path('/'), owner=0):
        self.bundle, self.root, self.owner = Path(bundle), Path(root), owner
        self.entries = json.loads((self.bundle / 'config/update/managed-copies.json').read_text())['files']

    def safe(self, path):
        for item in [path, *path.parents]:
            if not item.is_relative_to(self.root):
                break
            if not item.exists() and not item.is_symlink():
                continue
            info = item.lstat()
            if info.st_uid != self.owner or stat.S_ISLNK(info.st_mode) or info.st_mode & 0o022:
                raise ValueError(f'Unsafe owner, permissions or symlink: {item}')
            if not (stat.S_ISREG(info.st_mode) if item == path else stat.S_ISDIR(info.st_mode)):
                raise ValueError(f'Unsafe managed path type: {item}')

    def inspect(self):
        result = []
        for relative, entry in self.entries.items():
            target = self.root / relative
            source = self.bundle / entry['source']
            item = dict(path=str(target), source=entry['source'], state='unknown')
            try:
                if not target.exists() and not target.is_symlink():
                    item['state'] = 'absent'
                    result.append(item)
                    continue
                self.safe(target)
                expected = digest(source)
                item['target_sha256'] = expected
                if not target.exists():
                    item['state'] = 'absent'
                else:
                    actual = digest(target)
                    item['actual_sha256'] = actual
                    item['baseline_sha256'] = entry['baselines']
                    if stat.S_IMODE(target.stat().st_mode) != entry['mode']:
                        item.update(state='conflict', reason='Managed executable mode differs')
                    elif actual == expected:
                        item['state'] = 'current'
                    elif actual in entry['baselines']:
                        item['state'] = 'eligible'
                    else:
                        item.update(state='conflict', reason='Customized or unrecognized managed executable; retain and review')
            except (OSError, ValueError) as error:
                item.update(state='conflict', reason=str(error))
            result.append(item)
        return dict(state='conflict' if any(p['state'] == 'conflict' for p in result) else 'ready', paths=result)

    def apply(self, backup):
        result = self.inspect()
        if result['state'] != 'ready':
            return result
        if os.geteuid() != self.owner:
            raise ValueError('Managed copies must be refreshed by their system owner')
        for item in result['paths']:
            if item['state'] != 'eligible':
                continue
            target = Path(item['path'])
            self.safe(target)
            if digest(target) != item['actual_sha256']:
                raise ValueError(f'Managed executable changed after inspection: {target}')
            entry = self.entries[str(target.relative_to(self.root))]
            saved = backup / target.relative_to(self.root)
            saved.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            shutil.copy2(target, saved)
            temporary = None
            try:
                fd, name = tempfile.mkstemp(prefix='.aska-update-', dir=target.parent)
                temporary = Path(name)
                with os.fdopen(fd, 'wb') as output:
                    output.write((self.bundle / entry['source']).read_bytes())
                    output.flush()
                    os.fsync(output.fileno())
                temporary.chmod(entry['mode'])
                if digest(temporary) != item['target_sha256']:
                    raise ValueError(f'Bundle changed while copying {target}')
                temporary.replace(target)
                fd = os.open(target.parent, os.O_RDONLY | os.O_DIRECTORY)
                try:
                    os.fsync(fd)
                finally:
                    os.close(fd)
            finally:
                if temporary and temporary.exists():
                    temporary.unlink()
            item.update(state='updated', backup=str(saved))
        return dict(state='complete', paths=result['paths'], backup=str(backup))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command', choices=['inspect', 'apply'])
    parser.add_argument('--bundle', type=Path, default=BUNDLE)
    args = parser.parse_args()
    try:
        copies = Copies(args.bundle)
        if args.command == 'inspect':
            result = copies.inspect()
        else:
            os.umask(0o077)
            # Fixed private root; callers cannot redirect root backup writes.
            parent = Path('/var/lib/aska/update-helper-backups')
            copies.safe(parent / '.check')
            backup = parent / uuid.uuid4().hex
            result = copies.apply(backup)
        print(json.dumps(result, sort_keys=True))
        sys.exit(result['state'] == 'conflict')
    except (OSError, ValueError, KeyError) as error:
        print(json.dumps(dict(state='failed', reason=str(error))))
        sys.exit(1)
