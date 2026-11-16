"""Our updater's sequencing, trust, frozen-code and durable-result boundaries."""
from contextlib import redirect_stdout, redirect_stderr
import fcntl
import importlib.util
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

PROJECT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('aska_update', PROJECT / 'scripts/lib/update.py')
update = importlib.util.module_from_spec(spec)
spec.loader.exec_module(update)


class SimulatedHost(update.Updater):
    """Replace external OS/process boundaries; run our actual control flow."""
    def __init__(self, bundle, root):
        super().__init__(bundle, root)
        self.installed = {'aska-cli': '0.2.0-1', 'google-chrome': '1.0.0.0-2'}
        self.trace = []
        self.system_failure = False
        self.provider_failure = False
        self.interrupt_after_install = False
        self.replace_cli = False
        self.newer_lucid_during_system = False
        self.profile_state = 'absent'
        self.activation_state = 'activated'
        self.target = json.loads(subprocess.check_output([
            '/usr/bin/python', '-I', '-B', str(bundle / 'scripts/lib/lucid_release.py'), 'show'], text=True))

    def accounts(self):
        return [SimpleNamespace(pw_name='alice', pw_uid=1000, pw_dir=str(self.root / 'home/alice'))]

    def profiles(self):
        account = self.accounts()[0]
        return [dict(user=account.pw_name, uid=account.pw_uid, home=account.pw_dir,
                     state=self.profile_state, required_bytes=0)]

    def chrome_compatibility(self):
        return dict(state='compatible', provenance='No Aska receipt')

    def validate_runtime(self):
        pass

    def helper(self, name, *arguments, account=None):
        self.trace.append((name, [str(arg) for arg in arguments]))
        if name == 'lucid_release.py':
            return self.target
        if name == 'managed_copies.py':
            return dict(state='ready' if arguments[0] == 'inspect' else 'complete', paths=[])
        if name == 'chrome_download.py':
            return dict(package_version='2.0.0.0-1.1', size=100)
        if name == 'lucid_profile.py':
            return dict(state=self.activation_state, journal='/home/alice/private/journal.json',
                        backup='/home/alice/private/backup')
        raise AssertionError(name)

    def run(self, arguments, *, interactive=False):
        args = [str(arg) for arg in arguments]
        self.trace.append((Path(args[0]).name, args[1:]))
        output, status = '', 0
        if args[0] == '/usr/bin/pacman-conf':
            output = '/var/lib/pacman/\n'
        elif args[0] == '/usr/bin/vercmp':
            return subprocess.run(args, text=True, capture_output=True)
        elif args[0] == '/usr/bin/pacman':
            if args[1] == '-Q':
                output = ''.join(f'{name} {version}\n' for name, version in self.installed.items())
            elif args[1] == '-Qm':
                output = 'unmaintained-tool 1-1\n'
            elif args[1] == '-Syu':
                self.assert_frozen = self.bundle != self.original_bundle
                if self.replace_cli:
                    (self.original_bundle / 'scripts/install-google-chrome.sh').write_text('MIXED NEW CODE')
                    (self.original_bundle / 'packages/lucid/release.json').write_text('{}')
                    self.installed['aska-cli'] = '0.3.0-1'
                if self.newer_lucid_during_system:
                    self.installed['aska-lucid'] = '1.22-1'
                status = int(self.system_failure)
            else:
                raise AssertionError(args)
        elif args[0] == '/bin/bash':
            self.assert_no_mixed_code = 'MIXED NEW CODE' not in Path(args[1]).read_text()
            if self.provider_failure:
                status = 1
            else:
                self.installed['google-chrome'] = '2.0.0.0-1.1'
            if self.interrupt_after_install:
                self.interrupt_after_install = False
                raise InterruptedError('after package installation, before result receipt')
        else:
            raise AssertionError(args)
        return subprocess.CompletedProcess(args, status, output, 'simulated failure' if status else '')


class UpdateTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.bundle = self.base / 'source'
        for directory in ('scripts', 'packages', 'config', 'presets'):
            shutil.copytree(PROJECT / directory, self.bundle / directory)
        for file in ('setup.sh', 'VERSION'):
            shutil.copyfile(PROJECT / file, self.bundle / file)
        self.root = self.base / 'system'
        (self.root / 'var/tmp').mkdir(parents=True)
        (self.root / 'usr').mkdir()
        (self.root / 'var/lib/pacman').mkdir(parents=True)
        (self.root / 'home/alice').mkdir(parents=True)
        # Test files belong to this test UID under /tmp. Retain all actual path
        # type/mode checks inside the fixture, excluding the shared /tmp parent.
        def safe(path, **unused):
            for item in [path, *path.parents]:
                if not item.is_relative_to(self.base):
                    break
                if item.is_symlink():
                    raise ValueError('Unsafe symlink: ' + str(item))
                if item.exists() and (item.stat().st_uid != os.getuid() or item.stat().st_mode & 0o022):
                    raise ValueError('Unsafe owner/mode: ' + str(item))
        self.safety = patch.object(update, 'secure_path', side_effect=safe)
        self.safety.start()
        self.addCleanup(self.safety.stop)
        self.host = SimulatedHost(self.bundle, self.root)
        self.host.original_bundle = self.bundle

    def apply(self):
        with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            status = self.host.apply()
        record = json.loads((self.host.state / 'updates/latest.json').read_text())
        return status, record

    def mutations(self):
        return [args for name, args in self.host.trace if name == 'bash' or name == 'pacman' and args[0] == '-Syu']

    def test_plan_is_read_only_and_reports_foreign_and_unchecked_targets(self):
        plan = self.host.discover()
        self.assertEqual(plan['chrome']['target'], None)
        self.assertEqual(plan['foreign_without_provider'], {'unmaintained-tool': '1-1'})
        self.assertFalse(self.host.state.exists())
        self.assertFalse(self.host.cache.exists())
        self.assertEqual(self.mutations(), [])
        self.assertFalse(any(name == 'chrome_download.py' for name, _ in self.host.trace))

    def test_setup_pacman_and_operation_locks_stop_before_packages(self):
        self.host.state.mkdir(parents=True)
        for name in ('pending', 'confirming'):
            marker = self.host.state / name
            marker.write_text('unfinished')
            with self.assertRaisesRegex(ValueError, 'Unfinished setup'):
                self.apply()
            marker.unlink()
        lock = self.root / 'var/lib/pacman/db.lck'
        lock.write_text('owned by pacman')
        with self.assertRaisesRegex(ValueError, 'database lock exists'):
            self.apply()
        self.assertEqual(lock.read_text(), 'owned by pacman')
        lock.unlink()
        with (self.host.state / 'lock').open('w') as operation:
            fcntl.flock(operation, fcntl.LOCK_EX | fcntl.LOCK_NB)
            self.assertIn('Another Aska operation is running', self.host.discover()['blockers'])
            with self.assertRaisesRegex(ValueError, 'Another Aska operation'):
                self.apply()
        self.assertEqual(self.mutations(), [])

    def test_children_retain_operation_lock_if_parent_is_interrupted(self):
        with self.host.operation_lock():
            code = ('import fcntl,os,sys; os.fstat(int(sys.argv[1])); '
                    'fd=os.open(sys.argv[2], os.O_WRONLY); '
                    'fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)')
            result = update.Updater.run(self.host, ['/usr/bin/python', '-I', '-c', code,
                                                   str(self.host.lock_fd), str(self.host.state / 'lock')])
            self.assertNotEqual(result.returncode, 0)
            self.assertIn('BlockingIOError', result.stderr)
            self.assertNotIn('Bad file descriptor', result.stderr)

    def test_system_upgrade_failure_stops_all_provider_work(self):
        self.host.system_failure = True
        status, record = self.apply()
        self.assertEqual(status, 1)
        self.assertEqual(record['steps']['system']['state'], 'failed')
        self.assertEqual(record['steps']['chrome']['state'], 'not_attempted')
        self.assertEqual(len(self.mutations()), 1)
        self.assertIn('-Syu', self.mutations()[0])
        self.assertEqual(record['packages_after']['google-chrome'], '1.0.0.0-2')

    def test_unverifiable_source_prevents_any_package_changes(self):
        real_helper = self.host.helper
        def helper(name, *args, **kwargs):
            if name == 'chrome_download.py':
                raise ValueError('Chrome verification failed: bad signature')
            return real_helper(name, *args, **kwargs)
        with patch.object(self.host, 'helper', side_effect=helper):
            status, record = self.apply()
        self.assertEqual(status, 1)
        self.assertEqual(self.mutations(), [])
        self.assertIn('bad signature', record['reason'])

    def test_newer_lucid_from_system_upgrade_requires_newer_bundle_before_helpers(self):
        self.host.installed['aska-lucid'] = '1.21-2'
        self.host.newer_lucid_during_system = True
        status, record = self.apply()
        self.assertEqual(status, 1)
        self.assertIn('beyond this frozen reviewed target', record['reason'])
        self.assertEqual(record['packages_after']['aska-lucid'], '1.22-1')
        self.assertEqual(record['steps']['helpers']['state'], 'not_attempted')
        self.assertEqual(record['steps']['profiles']['state'], 'not_attempted')

    def test_absent_optional_packages_stay_absent(self):
        self.host.installed.pop('google-chrome')
        status, record = self.apply()
        self.assertEqual(status, 0)
        self.assertEqual(len(self.mutations()), 1)
        for name in ('chrome', 'lucid'):
            self.assertEqual(record['steps'][name]['result']['state'], 'absent')
        self.assertFalse(any(name == 'chrome_download.py' for name, _ in self.host.trace))

    def test_current_and_epoch_newer_chrome_skip_payload_and_provider(self):
        for version in ('2.0.0.0-1.1', '1:1.0.0.0-1', '2.0.0.0-2'):
            with self.subTest(version=version):
                self.host.installed['google-chrome'] = version
                self.host.trace = []
                status, record = self.apply()
                self.assertEqual(status, 0)
                self.assertFalse(any('--payload' in args for _, args in self.host.trace))
                self.assertEqual(len(self.mutations()), 1)
                self.assertEqual(record['packages_after']['google-chrome'], version)

    def test_changed_cli_during_pacman_does_not_mix_runtime_or_leak_checkout(self):
        (self.bundle / '.local').mkdir()
        (self.bundle / '.local/private-key').write_text('PRIVATE')
        self.host.replace_cli = True
        status, record = self.apply()
        self.assertEqual(status, 0)
        self.assertTrue(self.host.assert_frozen)
        self.assertTrue(self.host.assert_no_mixed_code)
        frozen = Path(record['bundle'])
        self.assertFalse((frozen / '.local').exists())
        self.assertEqual((frozen / 'packages/lucid/release.json').read_bytes(), (PROJECT / 'packages/lucid/release.json').read_bytes())
        self.assertEqual(frozen.stat().st_mode & 0o777, 0o755)
        self.assertEqual((self.host.state / 'updates/latest.json').stat().st_mode & 0o777, 0o600)
        self.assertIn('rerun after a CLI package replacement', record['guidance'])

    def test_interrupted_install_records_actual_success_then_rerun_skips(self):
        self.host.interrupt_after_install = True
        status, failed = self.apply()
        self.assertEqual(status, 1)
        self.assertEqual(failed['state'], 'interrupted')
        self.assertEqual(failed['packages_after']['google-chrome'], '2.0.0.0-1.1')
        self.host.bundle = self.bundle
        self.host.trace = []
        status, recovered = self.apply()
        self.assertEqual(status, 0)
        self.assertEqual(recovered['previous']['id'], failed['id'])
        self.assertEqual(recovered['steps']['chrome']['result']['state'], 'current')
        self.assertFalse(any(name == 'bash' for name, _ in self.host.trace))

    def test_profile_conflict_prevents_system_transaction_and_deferred_is_explicit(self):
        self.host.installed['aska-lucid'] = '1.21-2'
        self.host.profile_state = 'conflict'
        status, record = self.apply()
        self.assertEqual(status, 1)
        self.assertEqual(self.mutations(), [])
        self.host.profile_state = 'deferred_active'
        self.host.activation_state = 'deferred_active'
        status, record = self.apply()
        self.assertEqual(status, 0)
        self.assertEqual(record['state'], 'deferred')
        self.assertEqual(record['profile_results'][0]['state'], 'deferred_active')
        self.assertIn('journal', record['profile_results'][0])
        self.assertFalse(any('--seed' in args for _, args in self.host.trace))

    def test_failed_profile_activation_returns_nonzero_after_package_success(self):
        self.host.installed['aska-lucid'] = '1.21-2'
        self.host.profile_state = 'eligible'
        self.host.activation_state = 'failed'
        status, record = self.apply()
        self.assertEqual(status, 1)
        self.assertEqual(record['steps']['chrome']['result']['state'], 'installed')
        self.assertEqual(record['steps']['profiles']['state'], 'failed')
        self.assertEqual(record['profile_results'][0]['state'], 'failed')

    def test_insufficient_space_stops_before_payload_or_system_transaction(self):
        with patch.object(update.shutil, 'disk_usage', return_value=SimpleNamespace(free=10)):
            status, record = self.apply()
        self.assertEqual(status, 1)
        self.assertIn('Insufficient free space', record['reason'])
        self.assertEqual(self.mutations(), [])
        self.assertFalse(any('--payload' in args for _, args in self.host.trace))

    def test_absent_account_home_is_preserved_and_does_not_block_installed_updates(self):
        self.host.installed['aska-lucid'] = '1.21-2'
        home = self.root / 'home/alice'
        home.rmdir()
        self.host.profiles = update.Updater.profiles.__get__(self.host)
        status, record = self.apply()
        self.assertEqual(status, 0, record.get('reason'))
        self.assertFalse(home.exists())
        self.assertEqual(record['profile_results'][0]['state'], 'absent')
        self.assertEqual(record['steps']['chrome']['result']['state'], 'installed')
        self.assertEqual(record['steps']['system']['state'], 'complete')
        self.assertFalse(any(name == 'lucid_profile.py' for name, _ in self.host.trace))

    def test_current_profile_does_not_reserve_migration_space(self):
        self.host.installed.update({'aska-lucid': '1.21-2', 'google-chrome': '2.0.0.0-1.1'})
        self.host.profile_state = self.host.activation_state = 'current'
        inspect = self.host.profiles
        self.host.profiles = lambda: [dict(profile, required_bytes=1024**3) for profile in inspect()]
        with patch.object(update.shutil, 'disk_usage', return_value=SimpleNamespace(free=256 * 1024**2)):
            status, record = self.apply()
        self.assertEqual(status, 0, record.get('reason'))
        self.assertEqual(record['profile_results'][0]['state'], 'current')
        allocations = [allocation for device in record['discovery']['resources'] for allocation in device['allocations']]
        self.assertNotIn(str(self.root / 'home/alice'), [allocation['path'] for allocation in allocations])

    def test_installed_layout_links_are_materialized_with_complete_inventory(self):
        code = self.root / 'usr/lib/aska'
        data = self.root / 'usr/share/aska/cli'
        code.mkdir(parents=True)
        data.mkdir(parents=True)
        for directory in ('config', 'packages', 'presets'):
            shutil.copytree(self.bundle / directory, data / directory)
            (code / directory).symlink_to('../../share/aska/cli/' + directory)
        shutil.copytree(self.bundle / 'scripts', code / 'scripts')
        for file in ('setup.sh', 'VERSION'):
            shutil.copyfile(self.bundle / file, code / file)
        self.host.bundle = code
        status, record = self.apply()
        self.assertEqual(status, 0)
        frozen = Path(record['bundle'])
        self.assertFalse(any(path.is_symlink() for path in frozen.rglob('*')))
        manifest = json.loads((frozen / 'FROZEN.json').read_text())
        for name in ('packages/lucid/release.json', 'config/update/lucid-baselines.json',
                     'scripts/lib/lucid_profile.py', 'scripts/lib/chrome_download.py',
                     'packages/google-chrome/PKGBUILD.in'):
            self.assertEqual(manifest[name], update.digest(self.bundle / name))

    def test_untrusted_runtime_link_stops_before_pacman(self):
        (self.bundle / 'scripts/lib/lucid_release.py').unlink()
        (self.bundle / 'scripts/lib/lucid_release.py').symlink_to('/etc/passwd')
        status, record = self.apply()
        self.assertEqual(status, 1)
        self.assertEqual(record['steps']['freeze']['state'], 'failed')
        self.assertEqual(self.mutations(), [])

    def test_equal_version_corrupt_runtime_blocks_before_system_upgrade(self):
        from test_lucid_migration import fixture_bundle
        runtime = self.root / 'usr/share/aska/lucid'
        runtime.mkdir(parents=True)
        (runtime / 'shell.qml').write_text('reviewed bytes')
        fixture = fixture_bundle(self.base / 'small', runtime)
        for relative in ('config/update/lucid-baselines.json', 'packages/lucid/release.json'):
            shutil.copyfile(fixture / relative, self.bundle / relative)
        self.host.target = json.loads(subprocess.check_output([
            '/usr/bin/python', '-I', '-B', str(self.bundle / 'scripts/lib/lucid_release.py'), 'show'], text=True))
        self.host.installed['aska-lucid'] = '1.21-2'
        (runtime / 'shell.qml').write_text('corrupted bytes')
        def validator():
            with patch.object(self.host, 'run', wraps=update.Updater.run.__get__(self.host)):
                update.Updater.validate_runtime(self.host)
        self.host.validate_runtime = validator
        status, record = self.apply()
        self.assertEqual(status, 1)
        self.assertIn('Packaged runtime failed source integrity', record['reason'])
        self.assertEqual(self.mutations(), [])


if __name__ == '__main__':
    unittest.main()
