"""PAM adoption, failure boundaries, saved recovery and session availability."""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

PROJECT = Path(__file__).resolve().parents[1]


class KeyringModuleTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.system = self.root / 'system'
        self.pam = self.system / 'etc/pam.d'
        self.pam.mkdir(parents=True)
        self.original = {}
        for name in ['greetd', 'passwd']:
            # Real Arch package configuration fixtures, independent of templates.
            text = ('#%PAM-1.0\nauth required pam_securetty.so\nauth requisite pam_nologin.so\n'
                    'auth include system-local-login\naccount include system-local-login\n'
                    'session include system-local-login\n') if name == 'greetd' else (
                    '#%PAM-1.0\nauth\tinclude\tsystem-auth\naccount\tinclude\tsystem-auth\n'
                    'password\tinclude\tsystem-auth\n')
            self.original[name] = text
            (self.pam / name).write_text(text)
        self.enabled = self.root / 'enabled'
        self.enabled.write_text('disabled\n')
        self.trace = self.root / 'trace'
        self.trace.touch()
        module = (PROJECT / 'scripts/modules/keyring.sh').read_text()
        # Redirect filesystem boundaries, retaining the real lifecycle and checks.
        replacements = {}
        for index, path in enumerate(['etc/pam.d/greetd', 'etc/pam.d/passwd', 'usr/local/bin/aska-keyring-check']):
            token = f'__MANAGED_PATH_{index}__'
            module = module.replace(path, token)
            replacements[token] = str(self.system / path).lstrip('/')
        for path in ['/etc/pam.d/', '/usr/lib/security/', '/usr/local/share/']:
            module = module.replace(path, str(self.system) + path)
        for token, path in replacements.items():
            module = module.replace(token, path)
        module = module.replace('== "0:$mode"', '== "$(id -u):$mode"')
        (self.root / 'module.sh').write_text(module)
        pam_module = self.system / 'usr/lib/security/pam_gnome_keyring.so'
        pam_module.parent.mkdir(parents=True)
        pam_module.touch()
        (self.root / 'transaction.sh').write_text(
            (PROJECT / 'scripts/lib/transaction.sh').read_text()
            .replace('state=/var/lib/aska', 'state="$TEST_STATE"'))

    def run_module(self, body, **environment):
        return subprocess.run(['bash', '-c', r'''
set -euo pipefail
project_dir=$1
source "$1/scripts/lib/unit-status.sh"
source "$2/module.sh"
admin_home=$2/home/alex
die() { printf '%s\n' "$*" >&2; exit 1; }
pacman() { [[ $* == '-Q greetd' && ${TEST_GREETD:-installed} == installed ]]; }
systemctl() {
  printf '%s\n' "$*" >> "$TEST_TRACE"
  case "$*" in
    '--global is-enabled gnome-keyring-daemon.socket')
      cat "$TEST_ENABLED"; [[ $(cat "$TEST_ENABLED") == enabled ]] ;;
    '--global is-enabled gnome-keyring-daemon.service')
      printf '%s\n' "${TEST_SERVICE:-disabled}"; return 1 ;;
    '--global enable gnome-keyring-daemon.socket') echo enabled > "$TEST_ENABLED" ;;
    '--global disable gnome-keyring-daemon.socket') echo disabled > "$TEST_ENABLED" ;;
    *) printf 'Unexpected systemctl: %s\n' "$*" >&2; return 99 ;;
  esac
}
logger() { :; }
export -f systemctl logger
''' + body, 'test', str(PROJECT), str(self.root)], text=True, capture_output=True,
            env={**os.environ, 'TEST_ENABLED': str(self.enabled), 'TEST_TRACE': str(self.trace),
                 'TEST_STATE': str(self.root / 'state'), **environment})

    def test_known_stock_and_managed_pam_are_idempotent(self):
        result = self.run_module('''
module_keyring_preflight privileged
module_keyring_configure
module_keyring_verify
module_keyring_preflight privileged
module_keyring_configure
module_keyring_verify
''')
        self.assertEqual(result.returncode, 0, result.stderr)
        for name, count in [('greetd', 2), ('passwd', 1)]:
            content = (self.pam / name).read_text()
            self.assertEqual(content.count('pam_gnome_keyring.so'), count)
            self.assertEqual(content, (PROJECT / f'config/keyring/{name}.pam').read_text())
        self.assertEqual(self.enabled.read_text(), 'enabled\n')

    def test_missing_greetd_is_allowed_only_before_installation(self):
        (self.pam / 'greetd').unlink()
        result = self.run_module('module_keyring_preflight privileged', TEST_GREETD='absent')
        self.assertEqual(result.returncode, 0, result.stderr)
        result = self.run_module('module_keyring_preflight privileged')
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('Missing PAM configuration', result.stderr)

    def test_custom_or_symlinked_pam_is_rejected_without_writes(self):
        for name in ['greetd', 'passwd']:
            with self.subTest(name=name):
                original = (self.pam / name).read_bytes()
                (self.pam / name).write_text('auth sufficient pam_permit.so\n')
                result = self.run_module('module_keyring_preflight privileged')
                self.assertNotEqual(result.returncode, 0)
                self.assertIn('Custom PAM configuration', result.stderr)
                self.assertEqual((self.pam / name).read_text(), 'auth sufficient pam_permit.so\n')
                (self.pam / name).unlink()
                (self.pam / name).symlink_to(self.root / 'private-pam')
                result = self.run_module('module_keyring_preflight privileged')
                self.assertNotEqual(result.returncode, 0)
                self.assertIn('symlink', result.stderr)
                (self.pam / name).unlink()
                (self.pam / name).write_bytes(original)
        self.assertEqual(self.enabled.read_text(), 'disabled\n')

    def test_masked_socket_and_service_and_custom_activation_are_preserved(self):
        self.enabled.write_text('masked\n')
        self.assertNotEqual(self.run_module('module_keyring_preflight privileged').returncode, 0)
        self.assertEqual(self.enabled.read_text(), 'masked\n')
        self.enabled.write_text('disabled\n')
        result = self.run_module('module_keyring_preflight privileged', TEST_SERVICE='masked')
        self.assertNotEqual(result.returncode, 0)
        activation = self.root / 'home/alex/.local/share/dbus-1/services/org.freedesktop.secrets.service'
        activation.parent.mkdir(parents=True)
        activation.write_text('my provider\n')
        result = self.run_module('module_keyring_preflight privileged')
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('Custom Secret Service', result.stderr)
        self.assertEqual(activation.read_text(), 'my provider\n')

    def test_saved_rollback_restores_pam_and_socket_without_touching_user_data(self):
        keyring = self.root / 'home/alex/.local/share/keyrings/login.keyring'
        keyring.parent.mkdir(parents=True)
        keyring.write_bytes(b'existing encrypted user data')
        for initial in ['disabled', 'enabled']:
            with self.subTest(initial=initial):
                self.enabled.write_text(initial + '\n')
                result = self.run_module(r'''
source "$2/transaction.sh"
state=$TEST_STATE
mkdir -p "$state/backups"
admin_user=alex
ssh_source=
selected_presets=(base desktop-core hyprland-core hyprland)
modules_run() { "module_keyring_$1"; }
arm_rollback() { :; }
begin_transaction
trap - EXIT
module_keyring_configure
module_keyring_verify
unset -f module_keyring_restore_socket
bash "$transaction/rollback.sh"
[[ ! -e $state/pending ]]
''')
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(self.enabled.read_text(), initial + '\n')
                for name, text in self.original.items():
                    self.assertEqual((self.pam / name).read_text(), text)
                self.assertFalse((self.system / 'usr/local/bin/aska-keyring-check').exists())
                self.assertEqual(keyring.read_bytes(), b'existing encrypted user data')

    def test_verification_detects_pam_drift(self):
        result = self.run_module('module_keyring_configure')
        self.assertEqual(result.returncode, 0, result.stderr)
        with (self.pam / 'passwd').open('a') as file:
            file.write('password optional pam_exec.so /unreviewed\n')
        result = self.run_module('module_keyring_verify')
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('PAM configuration differs', result.stderr)


class KeyringSessionTests(unittest.TestCase):
    def test_session_check_distinguishes_unavailable_locked_and_wrong_provider(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            (root / 'busctl').write_text('''#!/bin/bash
case "$*" in
  *GetConnectionUnixProcessID*)
    [[ $CASE != missing ]] || exit 1
    echo 'u 123' ;;
  *ReadAlias*)
    if [[ $CASE == no_default ]]; then echo 'o "/"';
    else echo 'o "/org/freedesktop/secrets/collection/login"'; fi ;;
  *Locked*)
    if [[ $CASE == locked ]]; then echo 'b true'; else echo 'b false'; fi ;;
  *) exit 99 ;;
esac
''')
            (root / 'readlink').write_text('''#!/bin/bash
if [[ $CASE == other ]]; then echo /usr/bin/keepassxc;
else echo /usr/bin/gnome-keyring-daemon; fi
''')
            for name in ['busctl', 'readlink']:
                (root / name).chmod(0o755)
            for case, message in [('ok', 'No secrets were read'), ('missing', 'unavailable'),
                                  ('locked', 'locked'), ('other', 'Another Secret Service'),
                                  ('no_default', 'No default keyring')]:
                with self.subTest(case=case):
                    result = subprocess.run(['bash', str(PROJECT / 'scripts/session/aska-keyring-check')],
                        env={**os.environ, 'PATH': str(root) + ':' + os.environ['PATH'], 'CASE': case,
                             'XDG_RUNTIME_DIR': temporary, 'DBUS_SESSION_BUS_ADDRESS': 'unix:path=/unused'},
                        text=True, capture_output=True)
                    self.assertEqual(result.returncode == 0, case == 'ok', result.stderr)
                    self.assertIn(message, result.stdout + result.stderr)


if __name__ == '__main__':
    unittest.main()
