"""Local access must work without OpenSSH; selecting SSH retains access checks."""
from pathlib import Path
import os
import subprocess
import tempfile
import unittest

PROJECT = Path(__file__).resolve().parents[1]


class OptionalSSHTests(unittest.TestCase):
    def run_shell(self, body, *args):
        return subprocess.run(['bash', '-c', '''set -euo pipefail
source "$1/scripts/lib/presets.sh"
source "$1/scripts/lib/bootstrap.sh"
source "$1/scripts/lib/transaction.sh"
source "$1/scripts/modules/admin.sh"
source "$1/scripts/modules/ssh.sh"
source "$1/scripts/modules/firewall.sh"
die() { printf '%s\\n' "$*" >&2; exit 1; }
declare -A step_seen=()
declare -a steps=()
''' + body, 'test', str(PROJECT), *args], capture_output=True, text=True,
                              env={k: v for k, v in os.environ.items() if k != 'SSH_CONNECTION'})

    def test_reused_account_needs_a_working_shell_at_preflight_and_verification(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / 'admin.sh').write_text((PROJECT / 'scripts/modules/admin.sh').read_text()
                                           .replace('/etc/shells', str(root / 'shells')))
            nonexec = root / 'nonexecutable'
            nonexec.touch(mode=0o600)
            missing = root / 'removed-shell'
            (root / 'shells').write_text(f'/bin/bash\n{missing}\n{nonexec}\n{root}\n')
            for shell in [missing, nonexec, root, '/usr/bin/true']:
                for phase in ['account', 'verify']:
                    with self.subTest(shell=shell, phase=phase):
                        result = self.run_shell(r'''
source "$2/admin.sh"
admin_user=alex
shell_path=/bin/bash
getent() { printf 'alex:x:1000:1000::/home/alex:%s\n' "$shell_path"; }
setpriv() { [[ ${*: -2} == "-x $shell_path" ]] && test -x "$shell_path"; }
module_admin_preflight account
shell_path=$3
if [[ $4 == verify ]]; then module_admin_verify; else module_admin_preflight account; fi
''', tmp, str(shell), phase)
                        self.assertNotEqual(result.returncode, 0)
                        self.assertIn('executable login shell', result.stderr)

    def test_new_local_user_needs_no_key_but_ssh_user_does(self):
        body = '''
admin_user=aska_test_new
key_file=
getent() { return 2; }
if [[ $2 == ssh ]]; then step_seen[ssh]=1; fi
module_admin_read
if has_step ssh; then module_ssh_read_key; fi
[[ $admin_exists == false && $admin_home == /home/aska_test_new ]]
'''
        self.assertEqual(self.run_shell(body, 'local').returncode, 0)
        remote = self.run_shell(body, 'ssh')
        self.assertNotEqual(remote.returncode, 0)
        self.assertIn('Supply --ssh-key', remote.stderr)

    def test_local_admin_does_not_create_or_touch_ssh_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            # Redirect system policy paths into a fixture; all other file IO is real.
            (root / 'bootstrap.sh').write_text((PROJECT / 'scripts/modules/admin.sh').read_text()
                                               .replace('/etc/sudoers', tmp + '/sudoers'))
            (root / 'home').mkdir()
            result = self.run_shell('''
source "$2/bootstrap.sh"
admin_user=$(id -un)
admin_home=$2/home
admin_exists=true
passwd() { printf '%s P\\n' "$admin_user"; }
visudo() { :; }
sudo() { :; }
module_admin_configure
[[ ! -e $admin_home/.ssh ]]
[[ $(stat -c %a "$admin_home") == 700 ]]
[[ $(cat "$2/sudoers.d/10-$admin_user") == "$admin_user ALL=(ALL:ALL) ALL" ]]
''', tmp)
            self.assertEqual(result.returncode, 0, result.stderr)

    def test_local_verification_does_not_invoke_sshd_or_inspect_keys(self):
        result = self.run_shell('''
packages=()
steps=(admin)
module_loaded[admin]=1
module_admin_verify() { :; }
systemctl() { echo 'Unexpected service check' >&2; return 90; }
verify_setup
''')
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_local_transaction_does_not_save_ssh_files_or_service(self):
        with tempfile.TemporaryDirectory() as tmp:
            result = self.run_shell('''
state=$2
mkdir "$state/backups"
admin_user=alex
ssh_source=
selected_presets=(base)
steps=(admin)
module_loaded[admin]=1
save_file() { printf '%s\\n' "$1" >> "$state/saved"; }
systemctl() { echo 'Unexpected service check' >&2; return 90; }
arm_rollback() { :; }
begin_transaction
trap - EXIT
grep -qx 'etc/sudoers.d/10-alex' "$state/saved"
! grep -q 'etc/ssh' "$state/saved"
[[ $(wc -l < "$state/saved") == 4 ]]
[[ ! -s $transaction/services ]]
''', tmp)
            self.assertEqual(result.returncode, 0, result.stderr)

    def test_local_firewall_refuses_remote_session(self):
        result = self.run_shell('''
SSH_CONNECTION='192.0.2.1 1234 192.0.2.2 22'
module_firewall_check_policy
''')
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('local console', result.stderr)

    def test_actual_preset_compositions_are_opt_in(self):
        body = '''
project_dir=$1
declare -a selected_presets=() packages=() steps=()
declare -A preset_seen=() package_seen=()
load_preset desktop-hyprland
load_preset security
if [[ $2 == ssh ]]; then load_preset ssh; fi
printf '%s\\n' "${packages[*]}" "${steps[*]}"
'''
        local = self.run_shell(body, 'local')
        self.assertEqual(local.returncode, 0, local.stderr)
        self.assertNotIn('openssh', local.stdout)
        self.assertNotIn(' ssh', local.stdout)
        remote = self.run_shell(body, 'ssh')
        self.assertEqual(remote.returncode, 0, remote.stderr)
        self.assertIn('openssh', remote.stdout)
        self.assertIn(' ssh', remote.stdout)

    def test_ssh_options_cannot_silently_enable_remote_access(self):
        for args in [['--ssh-key', '/unused.pub'], ['--ssh-from', '192.0.2.1']]:
            result = subprocess.run(['bash', str(PROJECT / 'setup.sh'), '--user', 'alex', *args], capture_output=True, text=True)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn('SSH options require --preset ssh', result.stderr)

    def test_first_desktop_apply_refuses_the_console_it_would_replace(self):
        for terminal in ['direct', 'sudo']:
            with self.subTest(terminal=terminal):
                result = self.run_shell('''
project_dir=$1
source "$1/scripts/modules/desktop.sh"
mode=apply
unset SUDO_TTY
if [[ $2 == sudo ]]; then
  SUDO_TTY=/dev/tty1
  tty() { echo /dev/pts/0; }
else
  tty() { echo /dev/tty1; }
fi
systemctl() { return 1; }
module_desktop_preflight privileged
''', terminal)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn('separate console', result.stderr)

    def test_firewall_allows_first_ssh_opt_in_but_refuses_source_replacement(self):
        for old, new, enabled, success in [('', '', False, True), ('', '192.0.2.1', True, True),
                                           ('192.0.2.1', '192.0.2.1', True, True),
                                           ('192.0.2.1', '', False, False),
                                           ('192.0.2.1', '192.0.2.2', True, False)]:
            with self.subTest(old=old, new=new), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                (root / 'ssh-source').write_text(old + '\n')
                (root / 'user.rules').write_text('### tuple ###\n' if old else '')
                (root / 'user6.rules').write_text('')
                (root / 'bootstrap.sh').write_text((PROJECT / 'scripts/modules/firewall.sh').read_text()
                                                   .replace('/etc/ufw', tmp)
                                                   .replace('/var/lib/aska-security', tmp + '/legacy'))
                result = self.run_shell('''
source "$2/bootstrap.sh"
state=$2
ssh_source=$3
if [[ $4 == True ]]; then step_seen[ssh]=1; fi
systemctl() { return 1; }
ufw() {
  if [[ $1 == status ]]; then echo 'Status: active';
  else printf 'ufw allow from %s to any port 22\n' "$(cat "$state/ssh-source")"; fi
}
module_firewall_check_policy
''', tmp, new, str(enabled))
                self.assertEqual(result.returncode == 0, success, result.stderr)
