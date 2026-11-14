"""Account access regressions; no host user or system configuration changes."""
from pathlib import Path
import os
import subprocess
import tempfile
import unittest

PROJECT = Path(__file__).resolve().parents[1]


def run(program, **environment):
    return subprocess.run(
        ["bash", "-c", '''set -euo pipefail
source "$PROJECT/scripts/lib/accounts.sh"
die() { printf '%s\\n' "$*" >&2; exit 1; }
''' + program],
        env={**os.environ, "PROJECT": str(PROJECT), **environment},
        text=True, capture_output=True,
    )


class AccountsTests(unittest.TestCase):
    def test_sudo_denial_with_success_exit_is_accepted(self):
        result = run('sudo() { echo "User worker is not allowed to run sudo on test-vm."; }; assert_no_sudo worker')
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_sudo_grants_errors_and_mixed_output_are_rejected(self):
        for policy, status in [
            ("User worker may run the following commands on test-vm:\n    (ALL) ALL", "0"),
            ("User worker may run the following commands on test-vm:\n    (root) /usr/bin/id", "0"),
            ("User worker is not allowed to run sudo on test-vm.\nextra output", "0"),
            ("User worker is not allowed to run sudo on test-vm.", "1"),
            ("sudo: policy plugin failed", "1"),
        ]:
            with self.subTest(policy=policy):
                result = run('sudo() { printf "%s\\n" "$POLICY"; return "$STATUS"; }; assert_no_sudo worker', POLICY=policy, STATUS=status)
                self.assertNotEqual(result.returncode, 0)

    def test_confirmed_accounts_cannot_be_omitted(self):
        with tempfile.TemporaryDirectory() as temporary:
            Path(temporary, "accounts").write_text("worker hobby gamer\n")
            result = run('state=$STATE; has_step() { return 1; }; require_accounts_selection', STATE=temporary)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("include --preset accounts", result.stderr)
            result = run('state=$STATE; has_step() { return 0; }; require_accounts_selection', STATE=temporary)
            self.assertEqual(result.returncode, 0, result.stderr)

    def test_admin_cannot_be_a_role(self):
        for user in ["worker", "hobby", "gamer"]:
            result = run('admin_user=$USER_TO_TEST; read_accounts', USER_TO_TEST=user)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("conflicts", result.stderr)

    def test_conflicting_identity_and_groups_are_rejected(self):
        program = r'''getent() {
  if [[ $1 == passwd ]]; then
    echo 'worker:x:1001:1001::/home/worker:/bin/bash'
    if (($# == 1)); then printf '%s\n' "$OTHER"; fi
  else echo "worker:x:1001:$MEMBERS"; fi
}
id() { if [[ $1 == -gn ]]; then echo worker; else echo "$GROUPS_TEST"; fi; }
check_role_identity worker
'''
        for other, members, groups, expected in [
            ("other:x:1001:1002::/home/other:/bin/bash", "", "1001", "UID"),
            ("other:x:1002:1001::/home/other:/bin/bash", "", "1001", "Primary group"),
            ("", "other", "1001", "Shared primary group"),
            ("", "", "1001 10", "Unexpected group memberships"),
        ]:
            with self.subTest(expected=expected):
                result = run(program, OTHER=other, MEMBERS=members, GROUPS_TEST=groups)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn(expected, result.stderr)

    def test_role_keys_reject_private_keys_options_and_multiple_keys(self):
        for content in ["-----BEGIN OPENSSH PRIVATE KEY-----\n", 'command="id" ssh-ed25519 AAAA\n', "ssh-ed25519 AAAA\nssh-ed25519 BBBB\n"]:
            with tempfile.TemporaryDirectory() as temporary:
                key = Path(temporary, "key.pub")
                key.write_text(content)
                result = run('declare -A account_keys=(); read_role_key worker "$KEY"', KEY=str(key))
                self.assertNotEqual(result.returncode, 0)

    def test_ssh_public_key_validation(self):
        with tempfile.TemporaryDirectory() as temporary:
            key = Path(temporary, "worker")
            subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", str(key)], check=True)
            result = run('declare -A account_keys=(); read_role_key worker "$KEY"; [[ ${account_keys[worker]} == ssh-ed25519* ]]', KEY=str(key) + ".pub")
            self.assertEqual(result.returncode, 0, result.stderr)


if __name__ == "__main__":
    unittest.main()
