"""AppArmor preset: lsm= construction, boot entry edits, guards and standalone recovery."""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

PROJECT = Path(__file__).resolve().parents[1]
ARCH_DEFAULT = 'capability,landlock,lockdown,yama,bpf'


class AppArmorTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.trace = self.root / 'trace'
        self.trace.touch()
        bindir = self.root / 'bin'
        bindir.mkdir()
        # Record systemctl calls; answer the queries the module makes.
        stub = bindir / 'systemctl'
        stub.write_text('''#!/usr/bin/env bash
printf 'systemctl %s\\n' "$*" >> "$TEST_TRACE"
case $1 in
  is-enabled) printf '%s\\n' "$TEST_ENABLED"; [[ $TEST_ENABLED == enabled ]] ;;
  is-active) [[ $TEST_ACTIVE == active ]] ;;
esac
''')
        stub.chmod(0o755)
        self.entries = self.root / 'boot/loader/entries'
        self.entries.mkdir(parents=True)
        self.transaction = self.root / 'transaction'
        self.transaction.mkdir()
        self.env = {**os.environ, 'PATH': f'{bindir}:{os.environ["PATH"]}', 'TEST_TRACE': str(self.trace),
                    'TEST_ENABLED': 'enabled', 'TEST_ACTIVE': 'active', 'TEST_LSM': ARCH_DEFAULT,
                    'TEST_BOOT': str(self.root / 'boot'), 'TEST_BOOTED': 'arch.conf',
                    'TEST_TRANSACTION': str(self.transaction), 'TEST_STEPS': ''}

    def bash(self, body, *args, **env):
        return subprocess.run(['bash', '-c', r'''
set -euo pipefail
project_dir=$1
shift
transaction=$TEST_TRANSACTION
die() { printf '%s\n' "$*" >&2; exit 1; }
has_step() { [[ " $TEST_STEPS " == *" $1 "* ]]; }
save_unit() { printf 'save_unit %s\n' "$*" >> "$TEST_TRACE"; }
save_recovery() { printf 'save_recovery %s\n' "$*" >> "$TEST_TRACE"; }
source "$project_dir/scripts/modules/apparmor.sh"
module_apparmor_running() { [[ -n $TEST_LSM ]] && printf '%s\n' "$TEST_LSM"; }
module_apparmor_kernel_support() { [[ ${TEST_SUPPORT:-yes} == yes ]]; }
module_apparmor_booted_with_systemd_boot() { [[ ${TEST_LOADER:-systemd-boot} == systemd-boot ]]; }
module_apparmor_booted_entry() { printf '%s\n' "$TEST_BOOTED"; }
module_apparmor_generated_cmdline() { [[ ${TEST_GENERATED:-no} == yes ]]; }
module_apparmor_cmdline() { printf '%s\n' "${TEST_CMDLINE:-root=UUID=r rw}"; }
module_apparmor_profile_count() { [[ -n ${TEST_PROFILES:-} ]] && printf '%s\n' "$TEST_PROFILES"; }
boot_entries_path() { printf '%s\n' "$TEST_BOOT"; }
boot_entries_root_token() { printf 'root=UUID=r\n'; }
''' + body, 'test', str(PROJECT), *args], env={**self.env, **env}, text=True, capture_output=True)

    def calls(self):
        return self.trace.read_text().splitlines()

    def write_entry(self, name, options='root=UUID=r rw'):
        entry = self.entries / name
        entry.write_text(f'title Aska\nlinux /vmlinuz-linux\noptions {options}\n')
        return entry

    def test_preset_selects_the_package_and_module(self):
        result = subprocess.run(['bash', '-c', r'''
set -euo pipefail
project_dir=$1
source "$1/scripts/lib/presets.sh"
declare -a selected_presets=() packages=() steps=()
declare -A preset_seen=() package_seen=() step_seen=()
load_preset apparmor
printf '%s\n' "${steps[*]}" "${packages[*]}"
''', 'test', str(PROJECT)], text=True, capture_output=True, cwd=PROJECT)
        self.assertEqual(result.returncode, 0, result.stderr)
        steps, packages = result.stdout.splitlines()
        self.assertEqual(steps, 'admin apparmor')
        self.assertIn('apparmor', packages.split())

    def test_registered_phases_are_implemented(self):
        result = self.bash(r'''
source "$project_dir/scripts/lib/modules.sh"
for phase in ${module_phases[apparmor]}; do
  declare -F "module_apparmor_$phase" >/dev/null || { echo "missing $phase"; exit 1; }
done
''')
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_lsm_token_adds_apparmor_to_the_running_list(self):
        for running, expected in (
                (ARCH_DEFAULT, 'lsm=landlock,lockdown,yama,apparmor,bpf'),
                ('capability,landlock,lockdown,yama,integrity,bpf', 'lsm=landlock,lockdown,yama,integrity,apparmor,bpf'),
                ('capability,landlock,lockdown,yama,bpf,ima,evm', 'lsm=landlock,lockdown,yama,apparmor,bpf,ima,evm'),
                ('capability,landlock,yama', 'lsm=landlock,yama,apparmor'),
                ('capability,landlock,apparmor,bpf', 'lsm=landlock,apparmor,bpf')):
            result = self.bash('module_apparmor_lsm_token', TEST_LSM=running)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(result.stdout, expected + '\n', running)

    def test_lsm_token_refuses_an_unreadable_or_unexpected_list(self):
        for running in ('', 'capability,land lock', 'capability,$(reboot)', 'capability,,bpf'):
            result = self.bash('module_apparmor_lsm_token', TEST_LSM=running)
            self.assertNotEqual(result.returncode, 0, running)
            self.assertEqual(result.stdout, '')

    def test_entry_state_separates_missing_present_and_review(self):
        for options, expected in (
                ('root=UUID=r rw quiet', 'missing'),
                ('root=UUID=r lsm=landlock,apparmor,bpf', 'present'),
                ('root=UUID=r lsm=landlock,bpf', 'review'),
                ('root=UUID=r lsm=landlock,apparmor,bpf apparmor=0', 'review'),
                ('root=UUID=r security=selinux', 'review'),
                ('root=UUID=r lsm=apparmor lsm=bpf', 'review'),
                ('root=UUID=r rw\r', 'review')):
            entry = self.write_entry('a.conf', options)
            result = self.bash('module_apparmor_entry_state "$1"', str(entry))
            self.assertEqual(result.stdout, expected + '\n', options)
        result = self.bash('module_apparmor_entry_state "$1"', str(self.entries / 'missing.conf'))
        self.assertEqual(result.stdout, 'review\n')

    def test_append_and_recovery_keep_whitespace_quotes_and_mode(self):
        entry = self.entries / 'arch.conf'
        before = 'title\tAska\noptions\troot=UUID=r  rw   "foo=a  b"\tquiet\noptions  nowatchdog\n'
        entry.write_text(before)
        entry.chmod(0o600)
        result = self.bash('module_apparmor_backup\nmodule_apparmor_configure')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(entry.read_text(), before[:-1] + ' lsm=landlock,lockdown,yama,apparmor,bpf\n')
        self.assertEqual(entry.stat().st_mode & 0o777, 0o600)
        result = self.bash('module_apparmor_restore_entries "$1"', str(self.transaction))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(entry.read_text(), before)
        self.assertEqual(entry.stat().st_mode & 0o777, 0o600)
        # A second run, with nothing left to strip, changes nothing.
        result = self.bash('module_apparmor_restore_entries "$1"', str(self.transaction))
        self.assertEqual(entry.read_text(), before)

    def test_recovery_ignores_a_longer_token_that_contains_the_recorded_one(self):
        entry = self.write_entry('a.conf', 'root=UUID=r xlsm=landlock,apparmor lsm=landlock,apparmor,bpf')
        (self.transaction / 'apparmor-entries').write_text(f'{entry}\tlsm=landlock,apparmor\n')
        result = self.bash('module_apparmor_restore_entries "$1"', str(self.transaction))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('options root=UUID=r xlsm=landlock,apparmor lsm=landlock,apparmor,bpf\n', entry.read_text())

    def test_configure_appends_once_and_records_what_it_added(self):
        arch = self.write_entry('arch.conf')
        fallback = self.write_entry('arch-fallback.conf', 'root=UUID=r rw lsm=landlock,apparmor,bpf')
        other = self.write_entry('other.conf', 'root=UUID=other rw')
        token = 'lsm=landlock,lockdown,yama,apparmor,bpf'
        for _ in range(2):
            result = self.bash('module_apparmor_backup\nmodule_apparmor_configure')
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertTrue(arch.read_text().endswith(f'options root=UUID=r rw {token}\n'))
        self.assertIn('lsm=landlock,apparmor,bpf\n', fallback.read_text())
        self.assertNotIn('lsm=', other.read_text())
        # The second apply found the token present and recorded nothing to undo.
        self.assertEqual((self.transaction / 'apparmor-entries').read_text(), '')
        self.assertEqual(self.calls()[:3], ['save_unit apparmor.service start',
                                            'save_recovery before-files module_apparmor_restore_entries',
                                            'systemctl enable apparmor.service'])

    def test_configure_then_recovery_restores_the_entry_exactly(self):
        arch = self.write_entry('arch.conf')
        before = arch.read_text()
        result = self.bash('module_apparmor_backup\nmodule_apparmor_configure')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual((self.transaction / 'apparmor-entries').read_text(),
                         f'{arch}\tlsm=landlock,lockdown,yama,apparmor,bpf\n')
        result = self.bash('module_apparmor_restore_entries "$1"', str(self.transaction))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(arch.read_text(), before)
        self.assertEqual(sorted(path.name for path in self.entries.iterdir()), ['arch.conf'])

    def test_recovery_keeps_later_edits_and_unrelated_entries(self):
        edited = self.write_entry('a.conf', 'root=UUID=r rw lsm=landlock,apparmor,bpf quiet nowatchdog')
        untouched = self.write_entry('b.conf', 'root=UUID=r rw lsm=landlock,apparmor')
        (self.transaction / 'apparmor-entries').write_text(
            f'{edited}\tlsm=landlock,apparmor,bpf\n{self.entries / "missing.conf"}\tlsm=landlock,apparmor,bpf\n')
        result = self.bash('module_apparmor_restore_entries "$1"', str(self.transaction))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('options root=UUID=r rw quiet nowatchdog\n', edited.read_text())
        self.assertIn('options root=UUID=r rw lsm=landlock,apparmor\n', untouched.read_text())

    def test_recovery_handler_is_standalone(self):
        body = self.bash('declare -f module_apparmor_restore_entries').stdout
        self.assertIn('apparmor-entries', body)
        for helper in ('die ', 'has_step', 'boot_entries_', 'module_apparmor_lsm', '$project_dir'):
            self.assertNotIn(helper, body)

    def test_active_kernel_only_enables_the_service(self):
        arch = self.write_entry('arch.conf')
        before = arch.read_text()
        active = 'capability,landlock,lockdown,yama,apparmor,bpf'
        result = self.bash('module_apparmor_preflight privileged\nmodule_apparmor_backup\nmodule_apparmor_configure',
                           TEST_LSM=active, TEST_LOADER='grub', TEST_ENABLED='disabled')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(arch.read_text(), before)
        self.assertEqual(self.calls()[-1], 'systemctl enable --now apparmor.service')

    def test_preflight_refusals(self):
        self.write_entry('arch.conf')
        cases = (
            ('unprivileged', {'TEST_SUPPORT': 'no'}, 'built without AppArmor'),
            ('unprivileged', {'TEST_LSM': ''}, 'Cannot read the active security modules'),
            ('unprivileged', {'TEST_LSM': 'capability,selinux,bpf'}, 'selinux security module is active'),
            ('privileged', {'TEST_ENABLED': 'masked'}, 'masked apparmor.service'),
            ('privileged', {'TEST_GENERATED': 'yes'}, '/etc/kernel/cmdline'),
            ('privileged', {'TEST_LOADER': 'grub'}, 'only when booted with systemd-boot'),
            ('privileged', {'TEST_BOOTED': 'arch-linux.efi'}, 'not an editable boot entry'),
            ('privileged', {'TEST_BOOT': str(self.root / 'empty')}, 'boots this root'),
            ('privileged', {}, None),
        )
        for scope, env, error in cases:
            result = self.bash('module_apparmor_preflight "$1"', scope, **env)
            if error is None:
                self.assertEqual(result.returncode, 0, result.stderr)
                continue
            self.assertNotEqual(result.returncode, 0, error)
            self.assertIn(error, result.stderr)

    def test_preflight_refuses_entries_that_need_review(self):
        self.write_entry('arch.conf', 'root=UUID=r rw lsm=landlock,bpf')
        result = self.bash('module_apparmor_preflight privileged')
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('need review before apparmor', result.stderr)

    def test_verify_before_and_after_the_reboot(self):
        arch = self.write_entry('arch.conf')
        result = self.bash('module_apparmor_verify')
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('lacks an lsm= parameter', result.stderr)

        arch.write_text(arch.read_text().replace('rw', 'rw lsm=landlock,apparmor,bpf'))
        result = self.bash('module_apparmor_verify')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, 'AppArmor configured; reboot to activate it.\n')

        result = self.bash('module_apparmor_verify', TEST_ENABLED='disabled')
        self.assertIn('must be persistently enabled', result.stderr)

        for cmdline, stuck in (('root=UUID=r lsm=landlock,apparmor,bpf', True),
                               ('root=UUID=r lsm=landlock,notapparmorx', False)):
            result = self.bash('module_apparmor_verify', TEST_CMDLINE=cmdline)
            self.assertEqual('but AppArmor is not active' in result.stderr, stuck, cmdline)

        active = 'capability,landlock,apparmor,bpf'
        result = self.bash('module_apparmor_verify', TEST_LSM=active)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, 'AppArmor is active.\n')
        result = self.bash('module_apparmor_verify', TEST_LSM=active, TEST_PROFILES='42')
        self.assertEqual(result.stdout, 'AppArmor is active with 42 profiles loaded.\n')
        result = self.bash('module_apparmor_verify', TEST_LSM=active, TEST_PROFILES='0')
        self.assertIn('no profiles are loaded', result.stderr)
        result = self.bash('module_apparmor_verify', TEST_LSM=active, TEST_ACTIVE='inactive')
        self.assertIn('apparmor.service is not active', result.stderr)

    def test_plan_describes_the_kernel_parameter_and_docker(self):
        result = self.bash('module_apparmor_plan', TEST_STEPS='docker')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('Add lsm=landlock,lockdown,yama,apparmor,bpf to systemd-boot entries', result.stdout)
        self.assertIn('docker-default', result.stdout)
        result = self.bash('module_apparmor_plan', TEST_LSM='capability,apparmor')
        self.assertIn('already active', result.stdout)
        self.assertNotIn('docker-default', result.stdout)
        result = self.bash('module_apparmor_plan', TEST_LSM='')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('BLOCKER', result.stdout)
        self.assertEqual(self.calls(), [])


if __name__ == '__main__':
    unittest.main()
