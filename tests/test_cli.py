"""Run the shipped launcher and staging code outside the source layout."""
import fcntl
import json
import os
from pathlib import Path
import shutil
import subprocess
import tarfile
import tempfile
import unittest

import test_modules


PROJECT = Path(__file__).resolve().parents[1]


class PackagedCLITests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.fixture = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.fixture.cleanup)
        cls.workspace = Path(cls.fixture.name)
        build = cls.workspace / 'build'
        subprocess.run(['python', str(PROJECT / 'scripts/package-cli.py'), 'prepare', str(build)],
                       check=True, capture_output=True)
        cls.archive = next(build.glob('*.tar.gz'))
        with tarfile.open(cls.archive) as archive:
            archive.extractall(cls.workspace / 'source', filter='data')
        source = next((cls.workspace / 'source').iterdir())
        cls.prepared = cls.workspace / 'installed'
        subprocess.run(['python', str(source / 'scripts/package-cli.py'), 'stage',
                        str(source), str(cls.prepared)], check=True, capture_output=True)
        # The staged launcher must work after its build/source directory is gone.
        shutil.rmtree(cls.workspace / 'source')

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.installed = self.root / 'installed'
        shutil.copytree(self.prepared, self.installed, symlinks=True)
        self.code = self.installed / 'usr/lib/aska'
        self.launcher = self.installed / 'usr/bin/aska'
        self.cwd = self.root / 'unrelated'
        self.cwd.mkdir()

    def run_cli(self, *args, env=None):
        return subprocess.run([str(self.launcher), *args], cwd=self.cwd,
                              env=env, text=True, capture_output=True)

    def assert_parity(self, arguments):
        expected = subprocess.run(['/bin/bash', str(PROJECT / 'setup.sh'), *arguments],
                                  cwd=self.cwd, text=True, capture_output=True)
        actual = self.run_cli('setup', *arguments)
        self.assertEqual(actual.returncode, expected.returncode, actual.stderr)
        self.assertEqual(actual.stderr, expected.stderr)
        if '--json' in arguments:
            self.assertEqual(json.loads(actual.stdout), json.loads(expected.stdout))
        else:
            self.assertEqual(actual.stdout, expected.stdout)

    def test_reports_and_errors_match_checkout_across_desktops_and_options(self):
        catalog = json.loads(self.run_cli('setup', '--catalog', '--json').stdout)
        selections = [[], ['--desktop', 'default'], ['--preset', 'base'], ['--preset', 'chrome'],
                      ['--preset', 'security', 'vm', 'security'],
                      ['--preset', 'security', '--preset', 'vm'],
                      ['--preset', 'security', 'ssh', '--user', 'alex', '--ssh-from', '192.0.2.1',
                       '--ssh-key', '/missing/public-key-is-not-read-for-reports.pub'],
                      ['--preset', 'base', '--admin', 'alex'],
                      ['--preset', 'missing'], ['--preset'], ['--preset', 'hyprland', 'niri']]
        for desktop in catalog['desktops']['entries']:
            for name in [desktop['name'], *desktop['aliases']]:
                selections.append(['--desktop', name, '--preset', 'security', 'vm'])
        for selection in selections:
            with self.subTest(selection=selection):
                self.assert_parity(['--plan', '--json', *selection])
        for arguments in [['--catalog', '--json'], ['--list-desktops'], ['--list-presets'],
                          ['--plan', '--explain', '--preset', 'base', 'chrome'],
                          ['--plan', '--json', '--preset', 'base', '--check-installed'],
                          ['--apply', '--json'], ['--confirm', '--require-confirmation']]:
            with self.subTest(arguments=arguments):
                self.assert_parity(arguments)

    def test_discovery_never_loads_features_or_caller_directory_code(self):
        marker = self.root / 'executed'
        poison = f'touch "{marker}"; exit 99\n'
        for module in (self.code / 'scripts/modules').glob('*.sh'):
            module.write_text(poison)
        for name in ['scripts/lib/runner.sh', 'scripts/lib/cli.sh', 'presets/base.preset', 'readlink']:
            path = self.cwd / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text('#!/bin/bash\n' + poison)
            path.chmod(0o755)
        env = {**os.environ, 'project_dir': str(self.cwd), 'ASKA_ROOT': str(self.cwd),
               'PATH': str(self.cwd) + os.pathsep + os.environ['PATH']}
        for args in [[], ['--help'], ['--version'], ['setup', '--help'],
                     ['setup', '--list-presets'], ['setup', '--list-desktops'],
                     ['setup', '--catalog', '--json'], ['setup', '--plan', '--json']]:
            with self.subTest(args=args):
                result = self.run_cli(*args, env=env)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertFalse(marker.exists())
        self.assertEqual(self.run_cli('--version').stdout,
                         'aska ' + (PROJECT / 'VERSION').read_text())

    def test_unknown_commands_and_alias_operation_conflicts_fail(self):
        for args in [['update', '--invalid'], ['invalid'], ['--version', 'extra'],
                     ['verify', '--apply'], ['setup', '--apply', '--verify']]:
            result = self.run_cli(*args)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn('error:', result.stderr.lower())
        self.assertIn('Usage: aska setup', self.run_cli('setup', '--help').stdout)

    def test_update_plan_uses_packaged_resources_and_ignores_caller_python(self):
        marker = self.root / 'python-loaded-caller-code'
        for module in ['sitecustomize.py', 'json.py', 'subprocess.py', 'lucid_release.py']:
            (self.cwd / module).write_text(f'open({str(marker)!r}, "w").write("bad")\n')
        # An absolute interpreter and clean subprocess PATH must ignore both.
        for command in ['python', 'pacman', 'vercmp']:
            path = self.cwd / command
            path.write_text(f'#!/bin/sh\ntouch "{marker}"\nexit 99\n')
            path.chmod(0o755)
        env = {**os.environ, 'PYTHONPATH': str(self.cwd), 'PATH': str(self.cwd),
               'ASKA_ROOT': str(self.cwd), 'project_dir': str(self.cwd)}
        result = self.run_cli('update', '--plan', '--json', env=env)
        self.assertEqual(result.returncode, 0, result.stderr)
        plan = json.loads(result.stdout)
        self.assertEqual(plan['cli_bundle'], (PROJECT / 'VERSION').read_text().strip())
        self.assertIn('foreign_without_provider', plan)
        self.assertFalse(marker.exists())
        self.assertFalse(list(self.code.rglob('__pycache__')))
        self.assertFalse((self.installed / 'var').exists())

    def test_missing_selected_install_inputs_stop_before_package_or_state_changes(self):
        runner = self.code / 'scripts/lib/runner.sh'
        runner.write_text(runner.read_text().replace('state=/var/lib/aska', f'state={self.root}/state'))
        with (self.code / 'scripts/lib/bootstrap.sh').open('a') as helper:
            helper.write('\ncheck_platform() { :; }\npacman() { echo "unexpected pacman mutation" >&2; return 98; }\n')
        for name in ['scripts/install-google-chrome.sh', 'scripts/lib/chrome_download.py',
                     'packages/google-chrome/PKGBUILD.in']:
            path = self.code / name
            original = path.read_bytes()
            path.unlink()
            try:
                result = self.run_cli('setup', '--user', 'alex', '--preset', 'chrome', '--apply')
                self.assertNotEqual(result.returncode, 0)
                self.assertIn('configuration source:', result.stderr)
                self.assertIn(name, result.stderr)
                self.assertNotIn('unexpected pacman', result.stderr)
                self.assertFalse((self.root / 'state').exists())
            finally:
                path.write_bytes(original)

    def test_installed_resources_are_complete_and_do_not_own_managed_state(self):
        for name in ['scripts/lib/cli.sh', 'scripts/lib/chrome_download.py',
                     'scripts/modules/bluetooth.sh', 'scripts/modules/keyring.sh',
                     'scripts/session/aska-keyring-check', 'config/keyring/greetd.pam',
                     'packages/lucid/PKGBUILD', 'packages/google-chrome/PKGBUILD.in']:
            self.assertTrue((self.code / name).is_file(), name)
        paths = [str(p.relative_to(self.installed)) for p in self.installed.rglob('*')]
        self.assertFalse(any(p.startswith(('etc/', 'var/', 'usr/local/')) for p in paths))
        self.assertFalse(any(set(Path(path).parts) & {'.local', '.git', 'tests', 'vm'} for path in paths))
        self.assertFalse(any(Path(path).suffix in {'.key', '.pem', '.qcow2', '.iso'} for path in paths))
        self.assertFalse((self.code / 'scripts/export-plan-atlas.py').exists())
        metadata = json.loads((self.installed / 'usr/share/doc/aska-cli/build-info.json').read_text())
        self.assertRegex(metadata['source_revision'], r'^[a-f0-9]{40}$')
        self.assertEqual(metadata['version'], (PROJECT / 'VERSION').read_text().strip())
        self.assertEqual(metadata['package_release'], 1)

    def test_snapshot_tampering_is_rejected_before_staging(self):
        with tarfile.open(self.archive) as archive:
            archive.extractall(self.root / 'source', filter='data')
        source = next((self.root / 'source').iterdir())
        (source / 'scripts/modules/admin.sh').write_text('echo tampered\n')
        result = subprocess.run(['python', str(source / 'scripts/package-cli.py'), 'stage',
                                 str(source), str(self.root / 'tampered')], capture_output=True, text=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('Snapshot changed after preparation', result.stderr)
        self.assertFalse((self.root / 'tampered').exists())


class InstalledRunnerTests(test_modules.RunnerExtensionTests):
    """Repeat real lifecycle/failure tests through the installed dispatcher."""
    def setUp(self):
        super().setUp()
        self.stage = tempfile.TemporaryDirectory()
        self.addCleanup(self.stage.cleanup)
        prefix = Path(self.stage.name) / 'usr'
        (prefix / 'lib').mkdir(parents=True)
        code = prefix / 'lib/aska'
        shutil.move(self.root, code)
        self.root = code
        data = prefix / 'share/aska/cli'
        data.mkdir(parents=True)
        for name in ['presets', 'packages']:
            shutil.move(code / name, data / name)
            (code / name).symlink_to('../../share/aska/cli/' + name)
        (prefix / 'bin').mkdir()
        self.launcher = prefix / 'bin/aska'
        shutil.copy(PROJECT / 'packaging/aska-cli/aska', self.launcher)
        shutil.copy(PROJECT / 'VERSION', code / 'VERSION')

    def run_cli(self, *args, failure=''):
        return subprocess.run([str(self.launcher), 'setup', *args],
                              cwd=self.stage.name, text=True, capture_output=True,
                              env={**os.environ, 'TEST_FAILURE': failure})

    def test_concurrent_operation_refuses_before_package_mutation(self):
        state = self.root / 'state'
        state.mkdir()
        with (state / 'lock').open('w') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            result = self.run_cli('--apply', '--user', 'alex', '--preset', 'sample-tool')
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('Another Aska operation', result.stderr)
        self.assertEqual(self.trace(), [])

    def test_timed_confirmation_rejects_mismatched_account(self):
        result = self.run_cli('--apply', '--user', 'alex', '--preset', 'sample-tool', '--require-confirmation')
        self.assertEqual(result.returncode, 0, result.stderr)
        result = self.run_cli('--confirm', '--user', 'different', '--preset', 'sample-tool')
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('Admin does not match', result.stderr)
        self.assertTrue((self.root / 'state/pending').exists())
        self.assertNotIn('lock-root', self.trace())

    def test_legacy_saved_rollback_runs_without_feature_sources(self):
        # Exact emitted rollback body from de31fd7, before CLI packaging and
        # before the version-2 completed-install recovery format. Relocate only
        # the private state root; saved file restoration uses real file IO.
        state = self.root / 'state'
        backup = state / 'backups/apply.legacy'
        target = Path(self.stage.name) / 'managed.conf'
        target.write_text('changed\n')
        relative = str(target).lstrip('/')
        saved = backup / 'files' / relative
        saved.parent.mkdir(parents=True)
        saved.write_text('original\n')
        (backup / 'existing').write_text(relative + '\n')
        for name in ['absent', 'services']:
            (backup / name).touch()
        (state / 'pending').write_text(str(backup) + '\n')
        rollback = (PROJECT / 'tests/fixtures/rollback-v1.sh').read_text().replace(
            'state=/var/lib/aska', f'state={state}')
        (backup / 'rollback.sh').write_text(rollback)
        shutil.rmtree(self.root / 'scripts/modules')
        commands = Path(self.stage.name) / 'commands'
        commands.mkdir()
        (commands / 'logger').write_text('#!/bin/sh\nexit 0\n')
        (commands / 'logger').chmod(0o755)
        result = subprocess.run([str(self.launcher), 'setup', '--rollback'],
                                cwd=self.stage.name, capture_output=True, text=True,
                                env={**os.environ, 'PATH': str(commands) + ':' + os.environ['PATH']})
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(target.read_text(), 'original\n')
        self.assertFalse((state / 'pending').exists())
        self.assertEqual((backup / 'rollback.sh').read_text(), rollback)


if __name__ == '__main__':
    unittest.main()
