"""Own-code trust, preservation, active-session and interrupted activation checks."""
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT / 'scripts/lib'))
from lucid_profile import Profile, SEEDS, active_processes
from lucid_release import digest, release, stamp


def fixture_bundle(base, runtime, commit='new', version='1.21'):
    """A small reviewed fixture exercises our own migration/trust decisions."""
    bundle = base / 'bundle'
    (bundle / 'packages/lucid').mkdir(parents=True, exist_ok=True)
    (bundle / 'config/update').mkdir(parents=True, exist_ok=True)
    files = {str(p.relative_to(runtime)): digest(p) for p in runtime.rglob('*')
             if p.is_file() and p.name not in {'ASKA_COMMIT', 'ASKA_RUNTIME.json'}}
    content = hashlib.sha256(json.dumps(files, sort_keys=True).encode()).hexdigest()
    (bundle / 'packages/lucid/release.json').write_text(json.dumps(dict(
        package='aska-lucid', version=version, pkgrel=2, commit=commit,
        archive_sha256='fixture', schema=1)))
    data = dict(schema=1, mutable_paths=[*SEEDS.values(), 'luciddocks/pinned.json', 'lucidbar/chrono.json'],
                releases={commit: dict(version=version, files=files, content_id=content)})
    (bundle / 'config/update/lucid-baselines.json').write_text(json.dumps(data))
    stamp(runtime, bundle)
    return bundle


class MigrationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.home = self.base / 'home'
        (self.home / '.config/hypr').mkdir(parents=True)
        (self.home / '.config/hypr/.aska-profile').write_text('lucid\n')
        self.old = self.base / 'old'
        self.new = self.base / 'new'
        for root in [self.old, self.new]:
            for name in ['shell.qml', 'support/lucid/launch-shell.sh', 'support/wallpaper/set-wallpaper.sh']:
                path = root / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text('old code\n' if root == self.old else 'new code\n')
        (self.new / 'support/lucid/wallpaper-mode.sh').write_text('new dependency\n')
        self.bundle = fixture_bundle(self.base, self.new)
        catalog = json.loads((self.bundle / 'config/update/lucid-baselines.json').read_text())
        old_files = {str(p.relative_to(self.old)): digest(p) for p in self.old.rglob('*') if p.is_file()}
        catalog['releases']['old'] = dict(version='1.20.1', content_id='old', files=old_files)
        (self.bundle / 'config/update/lucid-baselines.json').write_text(json.dumps(catalog))
        # supported_legacy is deliberately outside identity, but part of runtime metadata.
        stamp(self.new, self.bundle)
        self.root = self.home / '.config/quickshell'
        shutil.copytree(self.old, self.root)
        (self.root / 'ASKA_COMMIT').write_text('old\n')
        (self.root / 'lucidbar').mkdir()
        (self.root / 'lucidbar/chrono.json').write_text('{"timer": 37}\n')
        (self.root / 'my-notes.txt').write_text('retain unknown personal data\n')
        for source, relative in Profile(self.home, os.getuid(), self.new, self.bundle).copies(catalog['releases']['old']).items():
            destination = self.home / relative
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(self.old / source, destination)
        (self.home / '.config/lucid/themes').mkdir()
        (self.home / '.config/lucid/themes/personal.json').write_text('{"theme":"mine"}')
        self.profile = Profile(self.home, os.getuid(), self.new, self.bundle)
        self.processes = patch('lucid_profile.active_processes', return_value=[])
        self.processes.start()
        self.addCleanup(self.processes.stop)

    def test_read_only_inspection_and_real_activation_preserve_all_data_and_support(self):
        self.assertEqual(self.profile.inspect()['state'], 'eligible')
        self.assertFalse(self.profile.state.exists())
        result = self.profile.apply()
        self.assertEqual(result['state'], 'activated', result)
        self.assertEqual((self.root / 'shell.qml').read_text(), 'new code\n')
        self.assertEqual((self.root / 'lucidbar/chrono.json').read_text(), '{"timer": 37}\n')
        self.assertEqual((self.root / 'my-notes.txt').read_text(), 'retain unknown personal data\n')
        self.assertEqual((self.home / '.config/lucid/themes/personal.json').read_text(), '{"theme":"mine"}')
        self.assertEqual((self.home / '.config/lucid/wallpaper-mode.sh').read_text(), 'new dependency\n')
        backup = Path(result['backup'])
        self.assertEqual((backup / 'runtime/shell.qml').read_text(), 'old code\n')
        self.assertEqual((backup / 'data/.config/lucid/themes/personal.json').read_text(), '{"theme":"mine"}')
        self.assertEqual(backup.stat().st_mode & 0o777, 0o700)
        self.assertEqual(self.profile.apply()['state'], 'current')

    def test_legacy_modified_code_and_support_are_not_blessed(self):
        for path in [self.root / 'shell.qml', self.home / '.config/lucid/launch-shell.sh']:
            with self.subTest(path=path):
                saved = path.read_bytes()
                path.write_text('personal modification')
                result = self.profile.apply()
                self.assertEqual(result['state'], 'conflict', result)
                self.assertIn(str(path), [issue['path'] for issue in result['conflicts']])
                self.assertEqual(path.read_text(), 'personal modification')
                self.assertFalse(self.profile.state.exists())
                path.write_bytes(saved)

    def test_symlink_parent_is_preserved_and_not_followed(self):
        helper = self.home / '.config/lucid/launch-shell.sh'
        helper.unlink()
        personal = self.base / 'personal.sh'
        personal.write_text('private')
        helper.symlink_to(personal)
        result = self.profile.apply()
        self.assertEqual(result['state'], 'conflict')
        self.assertTrue(helper.is_symlink())
        self.assertEqual(personal.read_text(), 'private')

    def test_active_profile_defers_and_next_login_finishes(self):
        with patch('lucid_profile.active_processes', return_value=[dict(pid=123, name='quickshell')]):
            result = self.profile.apply()
        self.assertEqual(result['state'], 'deferred_active')
        self.assertEqual((self.root / 'shell.qml').read_text(), 'old code\n')
        self.assertEqual(json.loads(self.profile.journal.read_text())['phase'], 'deferred')
        self.assertEqual(self.profile.apply()['state'], 'activated')

    def test_interruption_between_runtime_and_support_recovers_idempotently(self):
        real_checkpoint = self.profile.checkpoint
        def interrupt(journal, phase):
            real_checkpoint(journal, phase)
            if phase == 'runtime_active':
                raise OSError('simulated process interruption')
        with patch.object(self.profile, 'checkpoint', side_effect=interrupt):
            with self.assertRaises(OSError):
                self.profile.apply()
        self.assertEqual((self.root / 'shell.qml').read_text(), 'new code\n')
        self.assertEqual((self.home / '.config/lucid/launch-shell.sh').read_text(), 'old code\n')
        self.assertTrue(self.profile.inspect()['recovery'])
        recovered = self.profile.apply()
        self.assertEqual(recovered['state'], 'activated', recovered)
        self.assertEqual((self.home / '.config/lucid/launch-shell.sh').read_text(), 'new code\n')
        self.assertEqual(self.profile.apply()['state'], 'current')

    def interrupt_activation(self, phase, *, before_checkpoint=False):
        checkpoint = self.profile.checkpoint
        def interrupt(journal, current):
            if current == phase and before_checkpoint:
                raise OSError('interrupted before journaling ' + current)
            checkpoint(journal, current)
            if current == phase:
                raise OSError('interrupted after journaling ' + current)
        with patch.object(self.profile, 'checkpoint', side_effect=interrupt):
            with self.assertRaises(OSError):
                self.profile.apply()

    def test_new_support_destination_collision_is_rejected_before_activation(self):
        helper = self.home / '.config/lucid/wallpaper-mode.sh'
        helper.write_text('personal helper\n')
        before = self.profile.inspect()
        self.assertEqual(before['state'], 'conflict', before)
        self.assertIn(str(helper), [item['path'] for item in before['conflicts']])
        self.assertEqual(self.profile.apply()['state'], 'conflict')
        self.assertEqual((self.root / 'shell.qml').read_text(), 'old code\n')
        self.assertEqual(helper.read_text(), 'personal helper\n')
        self.assertFalse(self.profile.state.exists())

    def test_support_parent_file_blocks_before_activation(self):
        parent = self.home / '.config/hypr/scripts/wallpaper'
        shutil.rmtree(parent)
        parent.write_text('personal file\n')
        result = self.profile.apply()
        self.assertEqual(result['state'], 'conflict', result)
        self.assertIn(str(parent), result['reason'])
        self.assertEqual(parent.read_text(), 'personal file\n')
        self.assertEqual((self.root / 'shell.qml').read_text(), 'old code\n')
        self.assertFalse(self.profile.state.exists())

    def test_personal_file_cannot_collide_with_new_runtime_directory(self):
        new_app = self.new / 'lucidlumen/Main.qml'
        new_app.parent.mkdir()
        new_app.write_text('new app\n')
        catalog_path = self.bundle / 'config/update/lucid-baselines.json'
        catalog = json.loads(catalog_path.read_text())
        baseline = catalog['releases']['new']
        baseline['files']['lucidlumen/Main.qml'] = digest(new_app)
        baseline['content_id'] = hashlib.sha256(json.dumps(baseline['files'], sort_keys=True).encode()).hexdigest()
        catalog_path.write_text(json.dumps(catalog))
        stamp(self.new, self.bundle)
        self.profile = Profile(self.home, os.getuid(), self.new, self.bundle)
        personal = self.root / 'lucidlumen'
        personal.write_text('personal data\n')
        self.assertEqual(self.profile.inspect()['state'], 'conflict')
        self.assertEqual(self.profile.apply()['state'], 'conflict')
        self.assertEqual(personal.read_text(), 'personal data\n')
        self.assertFalse(self.profile.state.exists())

    def test_unknown_staged_code_blocks_recovery_before_publication(self):
        self.interrupt_activation('prepared')
        journal = json.loads(self.profile.journal.read_text())
        injected = self.profile.state / journal['transaction'] / 'stage/added.qml'
        injected.write_text('unexpected code\n')
        result = self.profile.apply()
        self.assertEqual(result['state'], 'conflict', result)
        self.assertIn(str(injected), [item['path'] for item in result['conflicts']])
        self.assertEqual((self.root / 'shell.qml').read_text(), 'old code\n')
        self.assertFalse((self.root / 'added.qml').exists())
        self.assertEqual(json.loads(self.profile.journal.read_text())['phase'], 'prepared')
        injected.unlink()
        self.assertEqual(self.profile.apply()['state'], 'activated')

    def test_final_validation_failure_is_not_marked_complete(self):
        checkpoint = self.profile.checkpoint
        def modify_after_publish(journal, phase):
            checkpoint(journal, phase)
            if phase == 'runtime_active':
                (self.root / 'added.qml').write_text('unexpected code\n')
        with patch.object(self.profile, 'checkpoint', side_effect=modify_after_publish):
            result = self.profile.apply()
        self.assertEqual(result['state'], 'conflict', result)
        self.assertEqual(json.loads(self.profile.journal.read_text())['phase'], 'runtime_active')
        self.assertEqual(self.profile.apply()['state'], 'conflict')
        (self.root / 'added.qml').unlink()
        self.assertEqual(self.profile.apply()['state'], 'activated')

    def test_active_incomplete_activation_fails_login_until_recovered(self):
        self.interrupt_activation('runtime_active')
        with patch('lucid_profile.active_processes', return_value=[dict(pid=123, name='quickshell')]):
            result = self.profile.apply(allow_seed=True)
        self.assertEqual(result['state'], 'failed', result)
        self.assertTrue(result['activation_started'])
        self.assertEqual((self.home / '.config/lucid/launch-shell.sh').read_text(), 'old code\n')
        # Exercise the actual CLI exit consumed by the before-start launcher.
        process = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)'], cwd=self.root)
        try:
            command = [sys.executable, '-I', str(PROJECT / 'scripts/lib/lucid_profile.py'),
                       'apply', '--home', str(self.home), '--uid', str(os.getuid()),
                       '--bundle', str(self.bundle), '--runtime', str(self.new), '--seed']
            login = subprocess.run(command, text=True, capture_output=True)
            self.assertNotEqual(login.returncode, 0, login.stdout)
            self.assertEqual(json.loads(login.stdout)['state'], 'failed')
        finally:
            process.terminate()
            process.wait(timeout=5)
        self.assertEqual(self.profile.apply(allow_seed=True)['state'], 'activated')

    def test_prepared_recovery_keeps_data_changed_during_safe_deferral(self):
        self.interrupt_activation('prepared')
        with patch('lucid_profile.active_processes', return_value=[dict(pid=123, name='quickshell')]):
            status = self.profile.apply(allow_seed=True)
        self.assertEqual(status['state'], 'deferred_active', status)
        self.assertFalse(status['activation_started'])
        (self.root / 'lucidbar/chrono.json').write_text('{"timer": 99}\n')
        (self.root / 'my-notes.txt').unlink()
        result = self.profile.apply()
        self.assertEqual(result['state'], 'activated', result)
        self.assertEqual(json.loads((self.root / 'lucidbar/chrono.json').read_text())['timer'], 99)
        self.assertFalse((self.root / 'my-notes.txt').exists())

    def test_runtime_backup_rename_before_journal_write_recovers(self):
        self.interrupt_activation('runtime_saved', before_checkpoint=True)
        self.assertEqual(json.loads(self.profile.journal.read_text())['phase'], 'prepared')
        self.assertFalse(self.root.exists())
        status = self.profile.inspect()
        self.assertTrue(status['activation_started'])
        with patch('lucid_profile.active_processes', return_value=[dict(pid=123, name='quickshell')]):
            self.assertEqual(self.profile.apply(allow_seed=True)['state'], 'failed')
        self.assertEqual(self.profile.apply()['state'], 'activated')

    def test_runtime_publication_before_journal_write_recovers(self):
        self.interrupt_activation('runtime_active', before_checkpoint=True)
        self.assertEqual(json.loads(self.profile.journal.read_text())['phase'], 'runtime_saved')
        self.assertEqual((self.root / 'shell.qml').read_text(), 'new code\n')
        self.assertEqual(self.profile.apply()['state'], 'activated')

    def test_support_replacement_before_journal_completion_recovers(self):
        replace = Path.replace
        destination = self.home / '.config/lucid/launch-shell.sh'
        def interrupt_after_replace(path, target):
            result = replace(path, target)
            if Path(target) == destination:
                raise OSError('interrupted after support replacement')
            return result
        with patch.object(Path, 'replace', interrupt_after_replace):
            with self.assertRaises(OSError):
                self.profile.apply()
        self.assertEqual(destination.read_text(), 'new code\n')
        self.assertEqual((self.home / '.config/hypr/scripts/wallpaper/set-wallpaper.sh').read_text(), 'old code\n')
        self.assertEqual(self.profile.apply()['state'], 'activated')
        self.assertEqual(self.profile.apply()['state'], 'current')

    def test_relative_helper_process_in_profile_defers_real_inspection(self):
        self.processes.stop()
        process = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)'], cwd=self.root)
        try:
            result = self.profile.inspect()
            self.assertEqual(result['state'], 'deferred_active', result)
            self.assertIn(process.pid, [item['pid'] for item in result['processes']])
        finally:
            process.terminate()
            process.wait(timeout=5)

    def test_login_keeps_verified_old_profile_until_target_package_is_installed(self):
        profile = Profile(self.home, os.getuid(), self.old, self.bundle)
        self.assertEqual(profile.inspect()['state'], 'eligible')
        self.assertEqual(profile.apply(allow_seed=True)['state'], 'deferred_package')
        self.assertFalse(profile.state.exists())
        self.assertEqual((self.root / 'shell.qml').read_text(), 'old code\n')
        with self.assertRaises(OSError):
            profile.apply()

    def test_forged_current_marker_cannot_bless_old_runtime(self):
        forged = {**self.profile.target, 'commit': 'old'}
        (self.root / 'ASKA_PROFILE.json').write_text(json.dumps(forged))
        self.assertEqual(self.profile.inspect()['state'], 'eligible')
        (self.root / 'shell.qml').write_text('modified code')
        self.assertEqual(self.profile.inspect()['state'], 'conflict')

    def test_same_commit_packaging_revision_changes_identity_and_refuses_downgrade(self):
        self.assertEqual(self.profile.apply()['state'], 'activated')
        release_path = self.bundle / 'packages/lucid/release.json'
        data = json.loads(release_path.read_text())
        original = release(self.bundle)['identity']
        data['pkgrel'] = 3
        release_path.write_text(json.dumps(data))
        self.assertNotEqual(original, release(self.bundle)['identity'])
        stamp(self.new, self.bundle)
        profile = Profile(self.home, os.getuid(), self.new, self.bundle)
        self.assertEqual(profile.inspect()['state'], 'eligible')
        self.assertEqual(profile.apply()['state'], 'activated')
        data['pkgrel'] = 2
        release_path.write_text(json.dumps(data))
        profile = Profile(self.home, os.getuid(), self.new, self.bundle)
        self.assertEqual(profile.inspect()['state'], 'unsupported')


class ProcessClassificationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.proc = self.base / 'proc'
        self.proc.mkdir()
        self.home = self.base / 'home'
        self.home.mkdir()
        self.scope = f'/user.slice/user-{os.getuid()}.slice/user@{os.getuid()}.service'
        self.manager = self.process(200, 'systemd', ['/usr/lib/systemd/systemd', '--user'], parent=1)
        self.pam = self.process(201, '(sd-pam)', ['(sd-pam)'], parent=200, flags=0x40)
        self.proc_patch = patch('lucid_profile.PROC', self.proc)
        self.proc_patch.start()
        self.addCleanup(self.proc_patch.stop)
        self.query = patch('lucid_profile.subprocess.run', return_value=subprocess.CompletedProcess(
            [], 0, stdout=f'MainPID=200\nControlGroup={self.scope}\n'))
        self.query.start()
        self.addCleanup(self.query.stop)
        resolve = Path.resolve
        def inaccessible_cwd(path, *args, **kwargs):
            if path.parent.parent == self.proc and path.name == 'cwd':
                raise PermissionError('fixture nondumpable process')
            return resolve(path, *args, **kwargs)
        self.cwd_patch = patch.object(Path, 'resolve', inaccessible_cwd)
        self.cwd_patch.start()
        self.addCleanup(self.cwd_patch.stop)

    def process(self, pid, name, arguments, *, parent=200, group=200, session=200, flags=0, start=100):
        path = self.proc / str(pid)
        path.mkdir(exist_ok=True)
        (path / 'comm').write_text(name + '\n')
        (path / 'cmdline').write_bytes(('\0'.join(arguments) + '\0').encode())
        fields = ['S', str(parent), str(group), str(session), '0', '-1', str(flags)] + ['0'] * 12 + [str(start)]
        (path / 'stat').write_text(f'{pid} ({name}) ' + ' '.join(fields))
        (path / 'cgroup').write_text(f'0::{self.scope}/init.scope\n')
        return path

    def test_authenticated_manager_and_unexecuted_pam_are_not_active_apps(self):
        self.assertEqual(active_processes(os.getuid(), self.home), [])
        self.process(202, 'quickshell', ['quickshell'])
        self.process(203, 'python', ['python', str(self.home / '.config/lucid/helper.py')])
        self.process(204, 'other-app', ['other-app'])
        found = {row['pid']: row['name'] for row in active_processes(os.getuid(), self.home)}
        self.assertEqual(found, {202: 'quickshell', 203: 'python', 204: 'uninspectable'})

    def test_process_names_or_user_controlled_cgroup_do_not_grant_exception(self):
        variants = [dict(parent=1), dict(flags=0), dict(parent=999, flags=0x40),
                    dict(session=202, flags=0x40)]
        for settings in variants:
            with self.subTest(**settings):
                self.process(202, '(sd-pam)', ['(sd-pam)'], **settings)
                self.assertEqual(active_processes(os.getuid(), self.home),
                                 [dict(pid=202, name='uninspectable')])
        self.process(202, 'systemd', ['/usr/lib/systemd/systemd', '--user'], parent=1)
        self.assertEqual(active_processes(os.getuid(), self.home), [dict(pid=202, name='uninspectable')])
        self.process(202, '(sd-pam)', ['(sd-pam)'], flags=0x40)
        (self.proc / '202/cgroup').write_text('0::/another.scope\n')
        self.assertEqual(active_processes(os.getuid(), self.home), [dict(pid=202, name='uninspectable')])

    def test_stale_manager_recheck_keeps_live_protected_child_deferred(self):
        import lucid_profile
        identity = lucid_profile._process_identity
        for error in [FileNotFoundError, ValueError, IndexError]:
            with self.subTest(error=error.__name__):
                child_seen = False
                def stale_anchor(process):
                    nonlocal child_seen
                    if process == self.pam:
                        child_seen = True
                    elif process == self.manager and child_seen:
                        child_seen = False
                        raise error('manager identity unavailable during child recheck')
                    return identity(process)
                with patch('lucid_profile._process_identity', side_effect=stale_anchor):
                    found = active_processes(os.getuid(), self.home)
                self.assertTrue(self.pam.exists())
                self.assertEqual(found, [dict(pid=201, name='uninspectable')])

    def test_missing_system_manager_authority_keeps_conservative_deferral(self):
        with patch('lucid_profile.subprocess.run', side_effect=subprocess.CalledProcessError(1, 'systemctl')):
            self.assertEqual({row['pid'] for row in active_processes(os.getuid(), self.home)}, {200, 201})


class ProcessLivenessTests(unittest.TestCase):
    def test_zombie_leader_with_live_sibling_still_defers_affected_process(self):
        with tempfile.TemporaryDirectory() as temporary:
            home = Path(temporary)
            cwd = home / '.config/quickshell'
            cwd.mkdir(parents=True)
            child = subprocess.Popen([sys.executable, '-I', '-c', """
import ctypes
import threading
import time
libc = ctypes.CDLL(None)
libc.prctl(15, b'quickshell', 0, 0, 0)
def worker():
    print('worker-ready', flush=True)
    time.sleep(30)
threading.Thread(target=worker).start()
libc.pthread_exit(None)
"""], cwd=cwd, stdout=subprocess.PIPE, text=True)
            process = Path('/proc') / str(child.pid)
            try:
                self.assertEqual(child.stdout.readline().strip(), 'worker-ready')
                deadline = time.monotonic() + 3
                while time.monotonic() < deadline:
                    state = (process / 'stat').read_text().rsplit(')', 1)[1].split()[0]
                    if state == 'Z':
                        break
                    time.sleep(.01)
                self.assertEqual(state, 'Z')
                states = [(task / 'stat').read_text().rsplit(')', 1)[1].split()[0]
                          for task in (process / 'task').iterdir()]
                self.assertGreater(len(states), 1)
                self.assertTrue(any(state not in {'Z', 'X', 'x'} for state in states))
                self.assertIsNone(child.poll())
                self.assertIn(dict(pid=child.pid, name='quickshell'),
                              active_processes(os.getuid(), home))
                self.assertIsNone(child.poll())
            finally:
                if child.poll() is None:
                    child.kill()
                child.wait(timeout=5)
                child.stdout.close()

    def test_live_deleted_cwd_defers_but_zombie_and_reaped_child_do_not(self):
        with tempfile.TemporaryDirectory() as temporary:
            home = Path(temporary) / 'home'
            home.mkdir()
            cwd = Path(temporary) / 'working'
            cwd.mkdir()
            child = subprocess.Popen(
                [sys.executable, '-I', '-c',
                 'import sys; print("ready", flush=True); sys.stdin.read()'],
                cwd=cwd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
            process = Path('/proc') / str(child.pid)
            try:
                self.assertEqual(child.stdout.readline().strip(), 'ready')
                cwd.rmdir()
                self.assertIsNone(child.poll())
                with self.assertRaises(FileNotFoundError):
                    (process / 'cwd').resolve(strict=True)
                found = active_processes(os.getuid(), home)
                self.assertIn(dict(pid=child.pid, name='uninspectable'), found)
                self.assertIsNone(child.poll())
                # WNOWAIT observes exit without reaping, so the kernel still
                # exposes a genuine zombie entry during the classifier call.
                child.stdin.close()
                os.waitid(os.P_PID, child.pid, os.WEXITED | os.WNOWAIT)
                self.assertEqual((process / 'stat').read_text().rsplit(')', 1)[1].split()[0], 'Z')
                self.assertNotIn(child.pid, [item['pid'] for item in active_processes(os.getuid(), home)])
                child.wait(timeout=5)
                self.assertFalse(process.exists())
                self.assertNotIn(child.pid, [item['pid'] for item in active_processes(os.getuid(), home)])
            finally:
                if child.poll() is None:
                    child.terminate()
                    child.wait(timeout=5)
                if not child.stdin.closed:
                    child.stdin.close()
                child.stdout.close()


if __name__ == '__main__':
    unittest.main()
