#!/usr/bin/env python3
"""Data-only reviewed Lucid release lookup and package identity generation."""
import argparse
import hashlib
import json
from pathlib import Path

BUNDLE = Path(__file__).resolve().parents[2]


def digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def release(bundle=BUNDLE):
    data = json.loads((bundle / 'packages/lucid/release.json').read_text())
    baselines = json.loads((bundle / 'config/update/lucid-baselines.json').read_text())
    data['package_version'] = f"{data['version']}-{data['pkgrel']}"
    data['content_id'] = baselines['releases'][data['commit']]['content_id']
    # Packaging/schema changes at the same upstream commit are part of identity.
    data['identity'] = hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()
    data['supported_legacy'] = [dict(commit=commit, version=entry['version'])
                                for commit, entry in baselines['releases'].items()]
    data['source_url'] = f"https://codeload.github.com/Sn3akyy1/lucid/tar.gz/{data['commit']}"
    return data


def stamp(runtime, bundle=BUNDLE):
    data = release(bundle)
    baseline = json.loads((bundle / 'config/update/lucid-baselines.json').read_text())['releases'][data['commit']]
    actual = {str(p.relative_to(runtime)): digest(p) for p in runtime.rglob('*') if p.is_file()}
    actual.pop('ASKA_COMMIT', None)
    actual.pop('ASKA_RUNTIME.json', None)
    if actual != baseline['files']:
        raise ValueError('Extracted Lucid runtime differs from the reviewed source manifest')
    (runtime / 'ASKA_COMMIT').write_text(data['commit'] + '\n')
    (runtime / 'ASKA_RUNTIME.json').write_text(json.dumps(data, indent=2, sort_keys=True) + '\n')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command', choices=['show', 'stamp'])
    parser.add_argument('--bundle', type=Path, default=BUNDLE)
    parser.add_argument('--runtime', type=Path)
    args = parser.parse_args()
    if args.command == 'show':
        print(json.dumps(release(args.bundle), sort_keys=True))
    elif args.runtime:
        stamp(args.runtime, args.bundle)
    else:
        parser.error('stamp requires --runtime')
