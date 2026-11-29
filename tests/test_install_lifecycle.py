"""Completed and timed installs retain safe, standalone configuration recovery."""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

PROJECT = Path(__file__).resolve().parents[1]


class InstallLifecycleTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.state = self.root / 'state'
        (self.state / 'backups').mkdir(parents=True)
        self.config = self.root / 'etc/example.conf'
        self.config.parent.mkdir()
        self.config.write_text('original\n')
        self.sudoers = self.root / 'etc/sudoers.d/10-alex'
        # Keep real file backups and captured recovery code, relocating only
        # system paths. Every privileged command is a fixture executable.
        (self.root / 'admin.sh').write_text(
            (PROJECT / 'scripts/modules/admin.sh').read_text().replace(
                'etc/sudoers', str(self.root / 'etc/sudoers').lstrip('/')))
        (self.root / 'transaction.sh').write_text(
            (PROJECT / 'scripts/lib/transaction.sh').read_text().replace(
                'state=/var/lib/aska', 'state="$TEST_STATE"'))
        commands = self.root / 'bin'
        commands.mkdir()
        mock = commands / 'mock'
        mock.write_text('''#!/bin/bash
set -eu
case ${0##*/} in
  systemctl)
    case $1 in
      is-active) test -f "$TEST_STATE/timer" ;;
      stop) rm -f "$TEST_STATE/timer" ;;
      *) exit 99 ;;
    esac ;;
  passwd)
    [[ $* == '-l root' ]] || exit 99
    printf 'locked\\n' > "$TEST_STATE/root-password"
    [[ ${TEST_COMPLETE_FAILURE:-false} == false ]]
    ;;
  sudo|visudo) [[ ${TEST_ACCESS_FAILURE:-false} == false ]] ;;
  cp) exec /usr/bin/cp --remove-destination "$@" ;;
  logger) : ;;
  *) exit 99 ;;
esac
''')
        mock.chmod(0o755)
        # Replacing read-only sudoers files emulates root's write access.
        for command in ['systemctl', 'passwd', 'sudo', 'visudo', 'logger', 'cp']:
            (commands / command).symlink_to(mock)
        self.env = {**os.environ, 'TEST_STATE': str(self.state),
                    'PATH': str(commands) + os.pathsep + os.environ['PATH']}

    def shell(self, body, **variables):
        return subprocess.run(['bash', '-c', r'''
set -euo pipefail
source "$1/scripts/lib/modules.sh"
source "$2/transaction.sh"
source "$2/admin.sh"
die() { printf '%s\n' "$*" >&2; exit 1; }
state=$TEST_STATE
config=$2/etc/example.conf
admin_user=alex
steps=(admin firewall)
selected_presets=(base ${TEST_PRESET:-security})
ssh_source=${TEST_SOURCE:-192.0.2.1}
require_confirmation=${TEST_TIMED:-false}
modules_run() {
  [[ $1 == backup ]] || exit 99
  module_admin_backup
  save_file "${config#/}"
}
arm_rollback() { touch "$state/timer"; }
verify_setup() { [[ ${TEST_VERIFY_FAILURE:-false} == false ]]; }
configure_fixture() {
  mkdir -p "${config%/*}/sudoers.d"
  printf 'alex ALL=(ALL:ALL) ALL\n' | install -m 0440 /dev/stdin "${config%/*}/sudoers.d/10-alex"
  printf '%s\n' "${TEST_CONFIG:-installed}" > "$config"
}
exec 9> "$state/lock"
flock -n 9
''' + body, 'test', str(PROJECT), str(self.root)], text=True, capture_output=True,
                              env={**self.env, **variables})

    def apply(self, **variables):
        result = self.shell('''
begin_transaction
configure_fixture
verify_setup
if [[ $require_confirmation == false ]]; then finish_transaction; fi
trap - EXIT
''', **variables)
        self.assertEqual(result.returncode, 0, result.stderr)
        marker = 'pending' if variables.get('TEST_TIMED') == 'true' else 'last-apply'
        return Path((self.state / marker).read_text().strip())

    def rollback(self, backup, manual=True, **variables):
        return subprocess.run(['bash', str(backup / 'rollback.sh'), *(['--manual'] if manual else [])],
                              text=True, capture_output=True, env={**self.env, **variables})

    def test_unreadable_or_unrestorable_service_state_aborts_before_access_changes(self):
        valid = 'LoadState=loaded\nUnitFileState=enabled\nActiveState=active'
        for properties, code in [(valid, '1'), ('', '0'),
                                 (valid.replace('loaded', 'not-found'), '0'),
                                 (valid.replace('enabled', ''), '0'),
                                 (valid.replace('ActiveState=active', 'ActiveState=activating'), '0')]:
            with self.subTest(properties=properties, code=code):
                result = self.shell(r'''
systemctl() { printf '%s\n' "$TEST_PROPERTIES"; return "$TEST_STATUS"; }
modules_run() { save_service sshd; }
begin_transaction
configure_fixture
finish_transaction
''', TEST_PROPERTIES=properties, TEST_STATUS=code)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn('sshd.service', result.stderr)
                self.assertEqual(self.config.read_text(), 'original\n')
                for name in ['pending', 'last-apply', 'root-password']:
                    self.assertFalse((self.state / name).exists())

    def test_default_completion_and_post_completion_rollback_preserve_admin_access(self):
        backup = self.apply()
        self.assertFalse((self.state / 'pending').exists())
        self.assertFalse((self.state / 'confirming').exists())
        self.assertFalse((self.state / 'timer').exists())
        self.assertEqual((self.state / 'root-password').read_text(), 'locked\n')
        self.assertEqual((self.state / 'ssh-source').read_text(), '192.0.2.1\n')
        # The saved recovery must survive checkout removal and process restart.
        (self.root / 'admin.sh').unlink()
        (self.root / 'transaction.sh').unlink()
        result = self.rollback(backup, manual=False)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.config.read_text(), 'installed\n')
        result = self.rollback(backup)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.config.read_text(), 'original\n')
        self.assertEqual(self.sudoers.read_text(), 'alex ALL=(ALL:ALL) ALL\n')
        self.assertEqual(self.sudoers.stat().st_mode & 0o777, 0o440)
        self.assertEqual((self.state / 'admin').read_text(), 'alex\n')
        self.assertEqual((self.state / 'root-password').read_text(), 'locked\n')
        self.assertFalse((self.state / 'presets').exists())
        self.assertFalse((self.state / 'ssh-source').exists())
        self.assertFalse((self.state / 'last-apply').exists())
        self.assertNotEqual(self.rollback(backup).returncode, 0)

    def test_timed_apply_requires_matching_confirmation_then_supports_manual_rollback(self):
        backup = self.apply(TEST_TIMED='true')
        self.assertTrue((self.state / 'timer').exists())
        self.assertFalse((self.state / 'root-password').exists())
        wrong = self.shell('confirm_transaction', TEST_PRESET='vm')
        self.assertNotEqual(wrong.returncode, 0)
        self.assertTrue((self.state / 'pending').exists())
        result = self.shell('confirm_transaction')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse((self.state / 'timer').exists())
        self.assertFalse((self.state / 'pending').exists())
        self.assertTrue((self.state / 'last-apply').exists())
        result = self.rollback(backup)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(self.sudoers.exists())

    def test_timer_rollback_restores_pending_configuration_without_finalizing(self):
        backup = self.apply(TEST_TIMED='true')
        result = self.rollback(backup, manual=False)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.config.read_text(), 'original\n')
        self.assertFalse(self.sudoers.exists())
        self.assertFalse((self.state / 'root-password').exists())
        self.assertFalse((self.state / 'pending').exists())
        self.assertFalse((self.state / 'last-apply').exists())

    def test_latest_completed_apply_restores_previous_metadata_and_rejects_older_backups(self):
        older = self.apply()
        latest = self.apply(TEST_CONFIG='updated', TEST_SOURCE='192.0.2.2', TEST_PRESET='vm')
        self.assertNotEqual(self.rollback(older).returncode, 0)
        self.assertEqual(self.config.read_text(), 'updated\n')
        result = self.rollback(latest)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.config.read_text(), 'installed\n')
        self.assertEqual((self.state / 'presets').read_text(), 'base\nsecurity\n')
        self.assertEqual((self.state / 'ssh-source').read_text(), '192.0.2.1\n')

    def test_pending_apply_takes_precedence_over_completed_backup(self):
        older = self.apply()
        latest = self.apply(TEST_TIMED='true', TEST_CONFIG='pending')
        self.assertNotEqual(self.rollback(older).returncode, 0)
        result = self.rollback(latest)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.config.read_text(), 'installed\n')
        self.assertEqual(Path((self.state / 'last-apply').read_text().strip()), older)

    def test_failed_normal_apply_recovers_immediately_without_a_timer(self):
        result = self.shell('begin_transaction\nconfigure_fixture\nfalse\n')
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(self.config.read_text(), 'original\n')
        self.assertFalse(self.sudoers.exists())
        self.assertFalse((self.state / 'pending').exists())
        self.assertFalse((self.state / 'timer').exists())
        self.assertFalse((self.state / 'root-password').exists())

    def test_failed_completed_rollback_retains_backup_for_retry(self):
        backup = self.apply()
        result = self.rollback(backup, TEST_ACCESS_FAILURE='true')
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('Restoration incomplete', result.stderr)
        self.assertTrue((self.state / 'last-apply').exists())
        self.assertTrue(self.sudoers.exists())
        result = self.rollback(backup)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse((self.state / 'last-apply').exists())

    def test_interrupted_normal_completion_preserves_access_and_resumes_without_timer(self):
        result = self.shell('''
begin_transaction
configure_fixture
verify_setup
finish_transaction
''', TEST_COMPLETE_FAILURE='true')
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('Completion interrupted', result.stderr)
        self.assertTrue(self.sudoers.exists())
        self.assertEqual(self.config.read_text(), 'installed\n')
        self.assertFalse((self.state / 'pending').exists())
        self.assertFalse((self.state / 'last-apply').exists())
        backup = Path((self.state / 'confirming').read_text().strip())
        self.assertEqual(self.rollback(backup, manual=False).returncode, 0)
        self.assertNotEqual(self.rollback(backup).returncode, 0)
        self.assertTrue(self.sudoers.exists())
        retry = self.shell('confirm_transaction')
        self.assertEqual(retry.returncode, 0, retry.stderr)
        self.assertFalse((self.state / 'confirming').exists())
        self.assertEqual(Path((self.state / 'last-apply').read_text().strip()), backup)

    def test_completion_failure_before_commit_recovers_without_locking_root(self):
        result = self.shell('''
begin_transaction
configure_fixture
verify_setup
mv() { return 1; }
finish_transaction
''')
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(self.config.read_text(), 'original\n')
        self.assertFalse(self.sudoers.exists())
        self.assertFalse((self.state / 'root-password').exists())
        self.assertFalse((self.state / 'pending').exists())
        self.assertFalse((self.state / 'confirming').exists())
        self.assertFalse((self.state / 'last-apply').exists())


if __name__ == '__main__':
    unittest.main()
