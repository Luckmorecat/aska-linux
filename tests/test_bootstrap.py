"""Access-policy and recovery regressions; never changes host configuration."""
from pathlib import Path
import os
import subprocess
import tempfile
import time
import unittest

PROJECT = Path(__file__).resolve().parents[1]
POLICY = """PermitRootLogin no
PasswordAuthentication no
KbdInteractiveAuthentication no
PubkeyAuthentication yes
AuthorizedKeysFile .ssh/authorized_keys
AllowUsers admin
Port 22
"""


class AccessPolicyTests(unittest.TestCase):
    def verify(self, policy, user="admin"):
        program = r'''
set -euo pipefail
source "$1/scripts/modules/ssh.sh"
source "$1/scripts/modules/firewall.sh"
die() { printf '%s\n' "$*" >&2; exit 1; }
sshd() { if [[ $1 == -T ]]; then printf '%s\n' "$POLICY"; fi; }
admin_user=$PRIMARY_USER
ssh_source=192.0.2.1
module_ssh_verify_policy
'''
        return subprocess.run(
            ["bash", "-c", program, "test", str(PROJECT)],
            env={**os.environ, "POLICY": policy, "PRIMARY_USER": user}, capture_output=True, text=True,
        )

    def test_expected_policy_accepts_mixed_case_option_names(self):
        result = self.verify(POLICY)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_additional_allowusers_entry_is_not_hidden_by_admin_entry(self):
        result = self.verify(POLICY + "AllowUsers other\n")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Unexpected extra SSH login users", result.stderr)

    def test_password_login_and_extra_ports_are_rejected(self):
        for policy in [POLICY.replace("PasswordAuthentication no", "PasswordAuthentication yes"),
                       POLICY + "Port 2222\n"]:
            with self.subTest(policy=policy):
                self.assertNotEqual(self.verify(policy).returncode, 0)

    def test_ssh_policy_uses_only_the_selected_primary_user(self):
        policy = POLICY.replace("AllowUsers admin", "AllowUsers alex")
        result = self.verify(policy, user="alex")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotEqual(self.verify(POLICY, user="alex").returncode, 0)
        for extra in ["AllowUsers admin\n", "AllowUsers other\n", "AllowUsers alex other\n"]:
            self.assertNotEqual(self.verify(policy + extra, user="alex").returncode, 0)

    def test_unreadable_firewall_state_is_not_treated_as_empty(self):
        program = r'''
set -euo pipefail
source "$1/scripts/modules/ssh.sh"
source "$1/scripts/modules/firewall.sh"
die() { printf '%s\n' "$*" >&2; exit 1; }
has_step() { [[ $1 == ssh ]]; }
systemctl() { return 1; }
ufw() { return 1; }
state=$2
module_firewall_check_policy
'''
        with tempfile.TemporaryDirectory() as temporary:
            result = subprocess.run(
                ["bash", "-c", program, "test", str(PROJECT), temporary],
                capture_output=True, text=True,
            )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Cannot inspect UFW", result.stderr)


class RollbackTests(unittest.TestCase):
    def test_watchdog_uses_a_fixed_boot_deadline_ten_minutes_ahead(self):
        program = r'''
set -euo pipefail
source "$1/scripts/lib/transaction.sh"
transaction=/unused/test-backup
systemd-run() { printf '%s\n' "$@"; }
arm_rollback
'''
        before = time.monotonic()
        result = subprocess.run(
            ["bash", "-c", program, "test", str(PROJECT)],
            capture_output=True, text=True, check=True,
        )
        after = time.monotonic()
        deadline_arg = next(line for line in result.stdout.splitlines() if line.startswith('--on-boot='))
        deadline = int(deadline_arg.removeprefix('--on-boot=').removesuffix('s'))
        self.assertGreaterEqual(deadline, int(before) + 600)
        self.assertLessEqual(deadline, int(after) + 600)
        self.assertNotIn('--on-active', result.stdout)

    def test_failed_immediate_recovery_keeps_watchdog_for_later_attempt(self):
        program = r'''
set -euo pipefail
source "$1/scripts/lib/transaction.sh"
transaction=$2
flock() { :; }
systemctl() { printf 'SYSTEMCTL %s\n' "$*"; }
apply_exit 1
'''
        for rollback_status in [0, 1]:
            with self.subTest(rollback_status=rollback_status), tempfile.TemporaryDirectory() as temporary:
                (Path(temporary) / "rollback.sh").write_text(f"exit {rollback_status}\n")
                result = subprocess.run(
                    ["bash", "-c", program, "test", str(PROJECT), temporary],
                    capture_output=True, text=True,
                )
                if rollback_status:
                    self.assertNotIn("SYSTEMCTL stop", result.stdout)
                    self.assertIn("rollback backup and any active watchdog retained", result.stderr)
                else:
                    self.assertIn("SYSTEMCTL stop aska-bootstrap-rollback.timer", result.stdout)

    def run_rollback(self, failure, desktop=False, firewall_enabled=False, missing_target=False):
        # Exercise the exact standalone recovery body emitted by the runner.
        source = (PROJECT / "scripts/lib/transaction.sh").read_text()
        script = source.split("<<'ROLLBACK'\n", 1)[1].split("\nROLLBACK", 1)[0]
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            transaction = root / "backups/apply.test"
            transaction.mkdir(parents=True)
            (root / "pending").write_text(str(transaction) + "\n")
            (root / "accounts").write_text("legacy account metadata\n")
            (transaction / "existing").write_text("etc/ssh/sshd_config\n")
            (transaction / "absent").write_text("etc/sudoers.d/10-admin\n")
            (transaction / "services").write_text("sshd enabled active\nufw disabled inactive\n")
            if desktop:
                (transaction / "default-target").write_text("multi-user.target\n")
                with (transaction / "services").open("a") as services:
                    services.write("greetd disabled inactive\ngetty@tty1 enabled active\n")
            (transaction / "rollback.sh").write_text(
                script.replace("state=/var/lib/aska", 'state="$TEST_STATE"')
            )
            if missing_target:
                (transaction / "default-target").unlink()
            (root / "ufw.conf").write_text("ENABLED=yes\n" if firewall_enabled else "ENABLED=no\n")
            # Capture real feature handlers, then remove their copied source.
            # Recovery must use only the immutable transaction artifacts.
            modules = root / "modules"
            modules.mkdir()
            for name in ["firewall", "desktop"]:
                (modules / (name + ".sh")).write_text(
                    (PROJECT / "scripts/modules" / (name + ".sh")).read_text()
                    .replace("/etc/ufw/ufw.conf", str(root / "ufw.conf")))
            capture = r'''
set -euo pipefail
project_dir=$1
source "$1/scripts/lib/transaction.sh"
source "$2/modules/firewall.sh"
source "$2/modules/desktop.sh"
transaction=$2/backups/apply.test
if [[ $3 == True ]]; then
  save_recovery before-files module_desktop_restore_before_files
fi
save_recovery before-files module_firewall_restore_before_files
save_recovery before-service module_firewall_restore_before_service
rm -r "$2/modules"
'''
            subprocess.run(["bash", "-c", capture, "test", str(PROJECT), str(root), str(desktop)],
                           capture_output=True, text=True, check=True)

            mock = root / "mock"
            mock.write_text('''#!/usr/bin/env python3
import os, sys
from pathlib import Path
name = Path(sys.argv[0]).name
args = sys.argv[1:]
with open(os.environ["TEST_TRACE"], "a") as trace:
    trace.write(name + " " + " ".join(args) + "\\n")
if name == os.environ["TEST_FAIL"]:
    sys.exit(1)
if name == "rm" and args[-1] == os.environ["TEST_STATE"] + "/pending":
    Path(args[-1]).unlink()
''')
            mock.chmod(0o755)
            for name in ["ufw", "systemctl", "cp", "rm", "logger"]:
                (root / name).symlink_to(mock)
            trace = root / "trace"
            result = subprocess.run(
                ["bash", str(transaction / "rollback.sh")], text=True, capture_output=True,
                env={**os.environ, "PATH": str(root) + ":" + os.environ["PATH"],
                     "TEST_STATE": str(root), "TEST_TRACE": str(trace), "TEST_FAIL": failure},
            )
            self.assertEqual((root / "accounts").read_text(), "legacy account metadata\n")
            return result, trace.read_text(), (root / "pending").exists()

    def test_success_clears_pending_after_restoring_services(self):
        result, trace, pending = self.run_rollback("")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("systemctl restart sshd.service", trace)
        self.assertFalse(pending)

    def test_desktop_rollback_restores_boot_target_and_console(self):
        result, trace, pending = self.run_rollback("", desktop=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertLess(trace.index("systemctl stop greetd.service"), trace.index("cp "))
        self.assertIn("systemctl set-default multi-user.target", trace)
        self.assertIn("systemctl disable greetd.service", trace)
        self.assertIn("systemctl restart getty@tty1.service", trace)
        self.assertFalse(pending)

    def test_desktop_service_failure_still_restores_access_and_retains_backup(self):
        result, trace, pending = self.run_rollback("systemctl", desktop=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("/etc/ssh/sshd_config", trace)
        self.assertIn("systemctl restart getty@tty1.service", trace)
        self.assertTrue(pending)

    def test_firewall_failure_still_restores_ssh_and_retains_backup(self):
        result, trace, pending = self.run_rollback("ufw")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("/etc/ssh/sshd_config", trace)
        self.assertIn("systemctl restart sshd.service", trace)
        self.assertIn("Restoration incomplete", result.stderr)
        self.assertTrue(pending)

    def test_saved_firewall_handler_enables_only_before_its_service_is_restored(self):
        result, trace, pending = self.run_rollback("", firewall_enabled=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertLess(trace.index("cp "), trace.index("ufw --force enable"))
        self.assertLess(trace.index("systemctl restart sshd.service"), trace.index("ufw --force enable"))
        self.assertLess(trace.index("ufw --force enable"), trace.index("systemctl stop ufw.service", trace.index("ufw --force enable")))
        self.assertEqual(trace.count("ufw --force enable"), 1)
        self.assertFalse(pending)

    def test_missing_saved_target_retains_pending_but_restores_other_features(self):
        result, trace, pending = self.run_rollback("", desktop=True, missing_target=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("ufw --force disable", trace)
        self.assertIn("systemctl restart sshd.service", trace)
        self.assertIn("systemctl restart getty@tty1.service", trace)
        self.assertTrue(pending)

    def test_copy_or_service_failure_keeps_pending_and_attempts_remaining_steps(self):
        for failure in ["cp", "systemctl"]:
            with self.subTest(failure=failure):
                result, trace, pending = self.run_rollback(failure)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("systemctl restart sshd.service", trace)
                self.assertIn("systemctl disable ufw.service", trace)
                self.assertTrue(pending)


if __name__ == "__main__":
    unittest.main()
