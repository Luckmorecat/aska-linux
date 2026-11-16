"""Single-user migration metadata is retired only by matching confirmation."""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

PROJECT = Path(__file__).resolve().parents[1]


class ConfirmationTests(unittest.TestCase):
    def test_firewall_confirmation_retains_source_for_new_and_older_transactions(self):
        with tempfile.TemporaryDirectory() as temporary:
            state = Path(temporary)
            transaction = state / "backups/apply.test"
            transaction.mkdir(parents=True)
            (state / "pending").write_text(str(transaction) + "\n")
            (transaction / "admin").write_text("alex\n")
            (transaction / "ssh-source").write_text("192.0.2.1\n")
            (transaction / "presets").write_text("base\nsecurity\nssh\n")
            # No new module-specific metadata is required in old pending backups.
            script = r'''
set -euo pipefail
source "$1/scripts/lib/modules.sh"
source "$1/scripts/lib/transaction.sh"
die() { printf '%s\n' "$*" >&2; exit 1; }
state=$2
admin_user=alex
ssh_source=192.0.2.1
selected_presets=(base security ssh)
steps=(admin firewall ssh)
verify_setup() { :; }
systemctl() { :; }
passwd() { [[ $* == '-l root' ]]; }
confirm_transaction
'''
            result = subprocess.run(["bash", "-c", script, "test", str(PROJECT), temporary],
                                    capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual((state / "ssh-source").read_text(), "192.0.2.1\n")
            self.assertFalse((state / "pending").exists())

    def test_confirmation_retires_legacy_marker_without_account_commands(self):
        for selected in ["alex", "other"]:
            with self.subTest(selected=selected), tempfile.TemporaryDirectory() as temporary:
                state = Path(temporary)
                transaction = state / "backups/apply.test"
                transaction.mkdir(parents=True)
                (state / "pending").write_text(str(transaction) + "\n")
                (state / "accounts").write_text("legacy\n")
                (transaction / "admin").write_text("alex\n")
                (transaction / "ssh-source").write_text("\n")
                (transaction / "presets").write_text("base\n")
                script = r'''
set -euo pipefail
source "$1/scripts/lib/transaction.sh"
die() { printf '%s\n' "$*" >&2; exit 1; }
state=$2
admin_user=$3
ssh_source=
selected_presets=(base)
verify_setup() { :; }
systemctl() { :; }
passwd() { [[ $* == '-l root' ]]; }
modules_confirm_state() { :; }
confirm_transaction
'''
                result = subprocess.run(["bash", "-c", script, "test", str(PROJECT), temporary, selected],
                                        capture_output=True, text=True)
                if selected == "alex":
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertFalse((state / "accounts").exists())
                    self.assertFalse((state / "pending").exists())
                    self.assertEqual((state / "admin").read_text(), "alex\n")
                else:
                    self.assertNotEqual(result.returncode, 0)
                    self.assertTrue((state / "accounts").exists())
                    self.assertTrue((state / "pending").exists())


    def test_interrupted_confirmation_preserves_access_and_can_resume(self):
        # The same historical rollback body must remain safe after the fence.
        source = (PROJECT / 'scripts/lib/transaction.sh').read_text()
        rollback = source.split("<<'ROLLBACK'\n", 1)[1].split('\nROLLBACK', 1)[0]
        program = r"""
set -euo pipefail
source "$1/scripts/lib/modules.sh"
source "$1/scripts/lib/transaction.sh"
die() { printf '%s\n' "$*" >&2; exit 1; }
state=$2
failure=$3
admin_user=alex
ssh_source=192.0.2.1
selected_presets=(base security ssh)
steps=(admin firewall ssh)
verify_setup() { [[ $failure != verify ]]; }
systemctl() {
  if [[ $1 == is-active ]]; then [[ $failure != watchdog && ! -e $state/timer-stopped ]];
  else
    [[ ! -e $state/timer-stopped ]] || return 1
    : > "$state/timer-stopped"
    [[ $failure != stop ]]
  fi
}
cp() {
  if [[ $failure == prepare && $2 == */confirmation/ssh-source || $failure == publish && $2 == "$state/admin" ]]; then return 1; fi
  command cp "$@"
}
mv() {
  [[ $failure != fence ]] || return 1
  [[ $failure != latest || ${@: -1} != "$state/last-apply" ]] || return 1
  command mv "$@"
}
passwd() {
  [[ $* == '-l root' ]]
  : > "$state/root-locked"
  [[ $failure != root ]]
}
rm() {
  [[ $failure != cleanup || $1 != "$state/confirming" ]] || return 1
  command rm "$@"
}
confirm_transaction
"""
        for failure in ['watchdog', 'verify', 'prepare', 'fence', 'publish', 'stop', 'root', 'latest', 'cleanup']:
            with self.subTest(failure=failure), tempfile.TemporaryDirectory() as temporary:
                state = Path(temporary)
                transaction = state / 'backups/apply.test'
                transaction.mkdir(parents=True)
                (state / 'pending').write_text(str(transaction) + '\n')
                (state / 'accounts').write_text('legacy\n')
                (transaction / 'admin').write_text('alex\n')
                (transaction / 'ssh-source').write_text('192.0.2.1\n')
                (transaction / 'presets').write_text('base\nsecurity\nssh\n')
                (transaction / 'rollback-version').write_text('2\n')
                sudo = state / 'sudo-route'
                sudo.write_text('password-required sudo\n')
                (transaction / 'existing').write_text('')
                (transaction / 'absent').write_text(str(sudo.relative_to('/')) + '\n')
                (transaction / 'services').write_text('')
                saved = transaction / 'rollback.sh'
                saved.write_text(rollback.replace('state=/var/lib/aska', 'state="$TEST_STATE"'))
                commands = state / 'bin'
                commands.mkdir()
                logger = commands / 'logger'
                logger.write_text('#!/bin/sh\nexit 0\n')
                logger.chmod(0o755)
                environment = {**os.environ, 'TEST_STATE': temporary,
                               'PATH': str(commands) + ':' + os.environ['PATH']}
                result = subprocess.run(['bash', '-c', program, 'test', str(PROJECT), temporary, failure],
                                        text=True, capture_output=True)
                self.assertNotEqual(result.returncode, 0, result.stderr)
                before_fence = failure in ['watchdog', 'verify', 'prepare', 'fence']
                self.assertEqual((state / 'pending').exists(), before_fence)
                self.assertEqual((state / 'confirming').exists(), not before_fence)
                self.assertEqual((state / 'root-locked').exists(), failure in ['root', 'latest', 'cleanup'])
                recovery = subprocess.run(['bash', str(saved)], env=environment,
                                          text=True, capture_output=True)
                self.assertEqual(recovery.returncode, 0, recovery.stderr)
                self.assertEqual(sudo.exists(), not before_fence)
                if before_fence:
                    # A fresh apply can restore the sudo route after safe recovery.
                    sudo.write_text('password-required sudo\n')
                    (state / 'pending').write_text(str(transaction) + '\n')
                else:
                    # A failed verification during completion must not reopen rollback.
                    retry = subprocess.run(['bash', '-c', program, 'test', str(PROJECT), temporary, 'verify'],
                                           text=True, capture_output=True)
                    self.assertNotEqual(retry.returncode, 0)
                    self.assertFalse((state / 'pending').exists())
                    self.assertTrue((state / 'confirming').exists())
                result = subprocess.run(['bash', '-c', program, 'test', str(PROJECT), temporary, ''],
                                        text=True, capture_output=True)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertTrue(sudo.exists())
                self.assertTrue((state / 'root-locked').exists())
                self.assertFalse((state / 'pending').exists())
                self.assertFalse((state / 'confirming').exists())
                self.assertFalse((state / 'accounts').exists())
                self.assertEqual((state / 'last-apply').read_text().strip(), str(transaction))
                for name in ['admin', 'presets', 'ssh-source']:
                    self.assertEqual((state / name).read_text(), (transaction / name).read_text())


if __name__ == "__main__":
    unittest.main()
