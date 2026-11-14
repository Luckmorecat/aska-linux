"""Single-user migration metadata is retired only by matching confirmation."""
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


if __name__ == "__main__":
    unittest.main()
