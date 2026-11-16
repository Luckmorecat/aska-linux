#!/usr/bin/env python3
"""Export real CLI selection reports for the static Atlas; never resolve in JS."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import itertools
import json
from pathlib import Path
import subprocess

PROJECT = Path(__file__).resolve().parents[1]


def run_report(arguments):
    result = subprocess.run(['bash', str(PROJECT / 'setup.sh'), *arguments],
                            cwd=PROJECT, capture_output=True, text=True)
    report = json.loads(result.stdout)
    if report.get('schema_version') != 1:
        raise ValueError('Unsupported report schema')
    if report['kind'] == 'selection' and result.returncode != (0 if report['valid'] else 1):
        raise ValueError('Report validity and CLI exit status disagree')
    if result.stderr:
        raise ValueError(result.stderr)
    return report


class ReportTable:
    def __init__(self):
        self.tables = {name: [] for name in ['packages', 'modules', 'manifests', 'diagnostics', 'checks']}
        self.indices = {name: {} for name in self.tables}

    def intern(self, kind, value):
        key = json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(',', ':'))
        if key not in self.indices[kind]:
            self.indices[kind][key] = len(self.tables[kind])
            self.tables[kind].append(value)
        return self.indices[kind][key]

    def pack(self, report):
        packed = {key: report[key] for key in ['schema_version', 'kind', 'scope', 'valid', 'request']}
        packed['selection'] = {key: report['selection'][key] for key in ['requested_presets', 'presets']}
        packed['selection']['modules'] = [self.intern('modules', value) for value in report['selection']['modules']]
        for kind in ['packages', 'manifests', 'diagnostics']:
            packed[kind] = [self.intern(kind, value) for value in report[kind]]
        packed['checks'] = self.intern('checks', report['checks'])
        return packed


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', required=True, type=Path)
    parser.add_argument('--jobs', type=int, default=4, choices=range(1, 9))
    args = parser.parse_args()
    catalog = run_report(['--catalog', '--json'])
    desktop_presets = {desktop['preset'] for desktop in catalog['desktops']['entries']}
    dependencies = {name for preset in catalog['presets'] for name in preset['requires']}
    # Expose optional capabilities and explicit base; internal composition presets
    # remain inspectable/importable without multiplying the browser controls.
    capabilities = [preset['name'] for preset in catalog['presets']
                    if preset['name'] not in desktop_presets
                    and (preset['name'] not in dependencies or preset['name'] == 'base')]
    if len(capabilities) > 10:
        raise ValueError('Atlas matrix exceeds 10 capabilities; choose a bounded UI before exporting')
    desktop_choices = ['', 'default']
    for desktop in catalog['desktops']['entries']:
        desktop_choices.extend([desktop['name'], *desktop['aliases']])
    requests = []
    for desktop, mask in itertools.product(desktop_choices, range(1 << len(capabilities))):
        command = ['--plan', '--json']
        for bit, preset in enumerate(capabilities):
            if mask & (1 << bit):
                command.extend(['--preset', preset])
        if desktop:
            command.extend(['--desktop', desktop])
        requests.append((f'{desktop}|{mask}', command))
    examples = {
        'shell-conflict': ['--preset', 'desktop-hyprland', '--preset', 'lucid'],
        'compositor-conflict': ['--preset', 'hyprland', '--preset', 'niri'],
        'incomplete-core': ['--preset', 'desktop-core'],
    }
    for key, selection in examples.items():
        requests.append((key, ['--plan', '--json', *selection]))
    table = ReportTable()
    reports = {}
    with ThreadPoolExecutor(max_workers=args.jobs) as executor:
        for index, ((key, _), report) in enumerate(zip(requests, executor.map(run_report, [command for _, command in requests]))):
            reports[key] = table.pack(report)
            if (index + 1) % 256 == 0:
                print(f'Exported {index + 1}/{len(requests)} real CLI reports', flush=True)
    source_paths = {'setup.sh', 'GLOSSARY.md', 'docs/modules.md', 'docs/bootstrap.md',
                    'scripts/install-google-chrome.sh', 'scripts/install-lucid.sh', 'scripts/setup-security.sh',
                    'scripts/export-plan-atlas.py', 'vm/install/install-base.sh', 'packages/arch-base.txt'}
    source_paths.update(str(path.relative_to(PROJECT)) for directory in ['scripts/lib', 'scripts/session']
                        for path in (PROJECT / directory).iterdir() if path.is_file())
    source_paths.update(module['file'] for module in catalog['modules'])
    source_paths.update('presets/' + preset['name'] + '.preset' for preset in catalog['presets'])
    source_paths.update(manifest['path'] for manifest in catalog['manifests'])
    sources = {}
    for relative in sorted(source_paths):
        path = PROJECT / relative
        if path.is_symlink() or not path.resolve().is_relative_to(PROJECT) or not path.is_file():
            raise ValueError('Unsafe or missing source snapshot path: ' + relative)
        sources[relative] = path.read_text()
    revision = subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=PROJECT, text=True).strip()
    dirty = bool(subprocess.check_output(['git', 'status', '--porcelain'], cwd=PROJECT, text=True))
    payload = {'schema_version': 1, 'report_encoding': 'interned-v1', 'catalog': catalog,
               'capabilities': capabilities, 'desktop_choices': desktop_choices,
               'tables': table.tables, 'reports': reports, 'sources': sources,
               'source': {'revision': revision, 'dirty': dirty,
                          'captured_at': datetime.now(timezone.utc).isoformat()}}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(payload, ensure_ascii=False, separators=(',', ':')) + '\n')
    print(f'Wrote {len(reports)} CLI reports to {args.output} ({args.output.stat().st_size:,} bytes)')


if __name__ == '__main__':
    main()
