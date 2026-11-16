"""Selection reports share the real resolver without executing feature/host code."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

PROJECT = Path(__file__).resolve().parents[1]


class PlanReportTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        for name in ['scripts', 'presets', 'packages']:
            shutil.copytree(PROJECT / name, self.root / name)
        shutil.copy(PROJECT / 'setup.sh', self.root / 'setup.sh')

    def run_setup(self, *arguments, env=None):
        return subprocess.run(['bash', str(self.root / 'setup.sh'), *arguments],
                              capture_output=True, text=True, env=env)

    def report(self, *arguments, env=None, success=True):
        result = self.run_setup('--plan', '--json', *arguments, env=env)
        self.assertEqual(result.returncode == 0, success, result.stderr or result.stdout)
        self.assertEqual(result.stderr, '')
        report = json.loads(result.stdout)
        self.assertEqual(report['schema_version'], 1)
        self.assertEqual(report['valid'], success)
        return report

    def test_preset_lists_match_repeated_flags_and_stop_at_the_next_option(self):
        expected = self.report('--desktop', 'niri-noctalia', '--preset', 'game',
                               '--preset', 'hardware-amd', '--preset', 'security')
        for arguments in [
            ('--desktop', 'niri-noctalia', '--preset', 'game', 'hardware-amd', 'security'),
            ('--preset', 'game', 'hardware-amd', 'security', '--desktop', 'niri-noctalia'),
            ('--desktop', 'niri-noctalia', '--preset', 'game', 'hardware-amd', '--preset', 'security'),
            ('--preset', 'game', '--desktop', 'niri-noctalia', '--preset', 'hardware-amd', 'security'),
        ]:
            with self.subTest(arguments=arguments):
                self.assertEqual(self.report(*arguments), expected)
        result = self.run_setup('--desktop', 'niri-noctalia', '--preset', 'game',
                                'hardware-amd', 'security', '--plan', '--json')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout), expected)

    def test_preset_lists_preserve_deduplication_and_selection_errors(self):
        for names, success in [
            (('security', 'vm', 'security'), True),
            (('security', 'missing'), False),
            (('security', '../base'), False),
            (('hyprland', 'niri'), False),
        ]:
            with self.subTest(names=names):
                repeated = [argument for name in names for argument in ('--preset', name)]
                expected = self.report(*repeated, success=success)
                self.assertEqual(self.report('--preset', *names, success=success), expected)

    def test_empty_preset_lists_are_rejected_before_other_options(self):
        for arguments in [
            ('--preset',),
            ('--preset', '--plan'),
            ('--preset', '--desktop', 'niri'),
            ('--preset', '--preset', 'base'),
            ('--preset', 'base', '--preset'),
        ]:
            with self.subTest(arguments=arguments):
                report = self.report(*arguments, success=False)
                self.assertEqual(report['diagnostics'][0]['message'], 'Missing value for --preset')

    def test_shared_names_keep_every_preset_manifest_and_line_in_first_seen_order(self):
        (self.root / 'packages/a.txt').write_text('# comment\nshared\nfirst\n')
        (self.root / 'packages/b.txt').write_text('\nshared # inline\nsecond\n')
        (self.root / 'presets/a.preset').write_text('requires base\npackages a.txt\n')
        (self.root / 'presets/b.preset').write_text('requires base\npackages b.txt\n')
        report = self.report('--preset', 'a', '--preset', 'b', '--preset', 'a')
        packages = {p['name']: p for p in report['packages']}
        self.assertEqual(list(packages), ['git', 'perl', 'sudo', 'shared', 'first', 'second'])
        self.assertEqual(packages['shared']['origins'], [
            {'preset': 'a', 'manifest': 'packages/a.txt', 'line': 2},
            {'preset': 'b', 'manifest': 'packages/b.txt', 'line': 2},
        ])
        self.assertEqual(report['request']['presets'], ['a', 'b', 'a'])
        self.assertEqual(report['selection']['requested_presets'], ['a', 'b', 'a'])
        self.assertEqual(report['selection']['presets'], ['base', 'a', 'b'])

    def test_one_manifest_shared_by_presets_keeps_both_origins(self):
        for name in ['a', 'b']:
            (self.root / f'presets/{name}.preset').write_text('requires base\npackages bootstrap.txt\nstep admin\n')
        report = self.report('--preset', 'a', '--preset', 'b')
        self.assertEqual([o['preset'] for o in report['packages'][0]['origins']], ['base', 'a', 'b'])
        self.assertEqual(report['selection']['modules'][0]['selected_by'], ['base', 'a', 'b'])
        self.assertEqual(report['manifests'][0]['presets'], ['base', 'a', 'b'])

    def test_reports_do_not_load_modules_or_check_platform_accounts_or_pacman(self):
        for module in (self.root / 'scripts/modules').glob('*.sh'):
            module.write_text('echo unexpected-feature-code; exit 99\n')
        with (self.root / 'scripts/lib/bootstrap.sh').open('a') as file:
            file.write('\ncheck_platform() { echo unexpected-platform; exit 98; }\n')
        bindir = self.root / 'bin'
        bindir.mkdir()
        pacman = bindir / 'pacman'
        pacman.write_text('#!/bin/sh\necho unexpected-pacman >&2\nexit 97\n')
        pacman.chmod(0o755)
        report = self.report('--desktop', 'niri-noctalia', '--preset', 'game',
                             env={**os.environ, 'PATH': str(bindir) + ':' + os.environ['PATH']})
        self.assertEqual(report['scope'], 'selection')
        self.assertTrue(all(report['checks'][key] == 'not_checked' for key in
                            ['installed_packages', 'versions', 'platform', 'accounts', 'module_preflight', 'runtime']))
        self.assertEqual(report['checks']['selection'], 'passed')

    def test_all_existing_desktops_and_optional_presets_report_without_host_checks(self):
        catalog = json.loads(self.run_setup('--catalog', '--json').stdout)
        for desktop in catalog['desktops']['entries']:
            with self.subTest(desktop=desktop['name']):
                report = self.report('--desktop', desktop['name'], '--preset', 'game', '--preset', 'hardware-amd')
                self.assertIn(desktop['preset'], report['selection']['presets'])
                self.assertEqual(len([m for m in report['selection']['modules'] if 'desktop-shell' in m['provides']]), 1)

    def test_accumulates_existing_conflicts_and_returns_a_nonzero_json_report(self):
        report = self.report('--preset', 'lucid', '--preset', 'niri', success=False)
        diagnostics = report['diagnostics']
        self.assertTrue(any(d['code'] == 'exclusive_capability' and d['capability'] == 'desktop-compositor' for d in diagnostics))
        self.assertTrue(any(d['code'] == 'exclusive_capability' and d['capability'] == 'desktop-shell' for d in diagnostics))
        self.assertTrue(any(d['code'] == 'desktop_selection' for d in diagnostics))
        self.assertTrue(any(d['code'] == 'selected_package_conflict' for d in diagnostics))
        self.assertEqual(report['checks']['selection'], 'failed')

    def test_module_prerequisites_and_order_are_reported_using_the_registry(self):
        cases = [('step ssh\n', 'module_prerequisite'),
                 ('step ssh\nrequires base\n', None),
                 ('step ssh\nstep admin\n', 'module_order')]
        for contents, expected in cases:
            with self.subTest(expected=expected):
                (self.root / 'presets/order.preset').write_text(contents)
                report = self.report('--preset', 'order', success=expected is None)
                if expected:
                    self.assertIn(expected, [d['code'] for d in report['diagnostics']])

    def test_selector_aliases_preserve_real_normalization_and_other_request_order(self):
        canonical = self.report('--preset', 'security', '--preset', 'hyprland', '--preset', 'vm', '--desktop', 'lucid')
        alias = self.report('--preset', 'security', '--preset', 'hyprland', '--preset', 'vm', '--desktop', 'lucid-shell')
        self.assertEqual(canonical['selection'], alias['selection'])
        self.assertEqual(alias['selection']['requested_presets'], ['security', 'lucid', 'vm'])
        self.assertEqual(alias['request']['desktop'], 'lucid-shell')

    def test_catalog_and_errors_escape_json_and_never_evaluate_data(self):
        description = 'Quoted "text" \\ path\tcontrol\x01 $(touch unsafe) café'
        path = self.root / 'presets/base.preset'
        path.write_text('# Description: ' + description + '\npackages bootstrap.txt\nstep admin\n')
        result = self.run_setup('--catalog', '--json')
        self.assertEqual(result.returncode, 0, result.stderr)
        catalog = json.loads(result.stdout)
        self.assertEqual(next(p['description'] for p in catalog['presets'] if p['name'] == 'base'), description)
        self.assertFalse((self.root / 'unsafe').exists())
        for arguments in [('--preset', 'bad"name'), ('--desktop', 'bad\nname'), ('--preset', 'missing')]:
            with self.subTest(arguments=arguments):
                report = self.report(*arguments, success=False)
                self.assertEqual(report['diagnostics'][0]['code'], 'invalid_input')

    def test_optional_installed_check_reads_inventory_once_and_reports_conflicts(self):
        bindir = self.root / 'bin'
        bindir.mkdir()
        pacman = bindir / 'pacman'
        log = self.root / 'queries'
        pacman.write_text('#!/bin/sh\n[ "$*" = "-Q" ] || exit 99\nprintf query >> "' + str(log) + '"\nprintf "waybar 1.0-1\\ngit 2.0-1\\n"\n')
        pacman.chmod(0o755)
        env = {**os.environ, 'PATH': str(bindir) + ':' + os.environ['PATH']}
        report = self.report('--desktop', 'lucid', '--check-installed', env=env, success=False)
        self.assertEqual(log.read_text(), 'query')
        self.assertEqual(report['scope'], 'installed')
        self.assertEqual(report['checks']['selection'], 'passed')
        self.assertEqual(report['checks']['installed_packages'], 'failed')
        self.assertEqual(next(p['installed_version'] for p in report['packages'] if p['name'] == 'git'), '2.0-1')
        self.assertTrue(any(d['code'] == 'installed_package_conflict' and d['package'] == 'waybar' for d in report['diagnostics']))
        pacman.write_text('#!/bin/sh\nexit 1\n')
        report = self.report('--preset', 'base', '--check-installed', env=env, success=False)
        self.assertEqual(report['checks']['installed_packages'], 'unavailable')
        self.assertEqual(report['diagnostics'][0]['code'], 'installed_query_failed')

    def test_report_options_cannot_enter_mutating_operations(self):
        for mode in ['--apply', '--verify', '--confirm', '--rollback']:
            with self.subTest(mode=mode):
                result = self.run_setup(mode, '--json')
                self.assertNotEqual(result.returncode, 0)
                report = json.loads(result.stdout)
                self.assertFalse(report['valid'])
                self.assertIn('only supported with --plan', report['diagnostics'][0]['message'])

    def test_explain_contains_the_same_package_origins_and_diagnostics(self):
        arguments = ['--preset', 'lucid', '--preset', 'desktop-hyprland']
        report = self.report(*arguments, success=False)
        text = self.run_setup('--explain', *arguments)
        self.assertNotEqual(text.returncode, 0)
        for diagnostic in report['diagnostics']:
            self.assertIn(diagnostic['message'], text.stdout)
        for package in report['packages']:
            for origin in package['origins']:
                self.assertIn(f"{origin['preset']} -> {origin['manifest']}:{origin['line']}", text.stdout)
        self.assertIn('SHARED', text.stdout)


if __name__ == '__main__':
    unittest.main()
