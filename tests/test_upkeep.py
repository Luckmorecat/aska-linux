"""Upkeep, microcode and the recommended bundle without changing the host."""
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

PROJECT = Path(__file__).resolve().parents[1]
UNITS = ('fstrim.timer', 'paccache.timer', 'systemd-oomd.service',
         'systemd-oomd.socket', 'systemd-timesyncd.service')
DROP_IN = '50-aska-upkeep.conf'

# Model systemd at the command boundary: Also= links the oomd socket to its
# service, and Requires= stops the service when its socket stops.
SYSTEMCTL = r'''
test_unit_file() { printf '%s/%s.%s' "$TEST_UNITS" "$1" "$2"; }
test_set() {
  local unit=$1 field=$2 value=$3
  echo "$value" > "$(test_unit_file "$unit" "$field")"
  if [[ $field == enabled && $unit == systemd-oomd.service && $value != enabled-runtime ]]; then
    echo "$value" > "$(test_unit_file systemd-oomd.socket enabled)"
  fi
  if [[ $field == active && $unit == systemd-oomd.socket && $value == inactive ]]; then
    echo inactive > "$(test_unit_file systemd-oomd.service active)"
  fi
}
systemctl() {
  printf '%s\n' "$*" >> "$TEST_TRACE"
  local verb=$1 unit now=false quiet=false value
  shift
  if [[ ${1:-} == --quiet ]]; then quiet=true; shift; fi
  case $verb in
    show)
      unit=${@: -1}
      printf 'LoadState=loaded\nUnitFileState=%s\nActiveState=%s\n' \
        "$(cat "$(test_unit_file "$unit" enabled)")" "$(cat "$(test_unit_file "$unit" active)")"
      ;;
    is-enabled|is-active|is-failed)
      unit=$1
      [[ -e $(test_unit_file "$unit" enabled) ]] || { [[ $quiet == true ]] || echo not-found; return 4; }
      if [[ $verb == is-enabled ]]; then value=$(cat "$(test_unit_file "$unit" enabled)")
      else value=$(cat "$(test_unit_file "$unit" active)"); fi
      [[ $quiet == true ]] || echo "$value"
      case $verb in
        is-enabled) [[ $value == enabled* ]] ;;
        is-active) [[ $value == active ]] ;;
        is-failed) [[ $value == failed ]] ;;
      esac
      ;;
    enable|disable)
      if [[ ${1:-} == --now ]]; then now=true; shift; fi
      value=enabled
      if [[ ${1:-} == --runtime ]]; then value=enabled-runtime; shift; fi
      if [[ $verb == disable ]]; then value=disabled; fi
      for unit in "$@"; do
        test_set "$unit" enabled "$value"
        if [[ $now == true ]]; then
          if [[ $unit == systemd-oomd.* && ! -e $TEST_PRESSURE/memory ]]; then continue; fi
          test_set "$unit" active active
        fi
      done
      ;;
    start|restart) test_set "$1" active active ;;
    stop) test_set "$1" active inactive ;;
    *) printf 'Unexpected systemctl: %s\n' "$verb $*" >&2; return 99 ;;
  esac
}
pacman() {
  printf 'pacman %s\n' "$*" >> "$TEST_TRACE"
  case $1 in
    -Q) [[ " $TEST_INSTALLED " == *" $2 "* ]] && printf '%s 1\n' "$2" ;;
    -S) printf 'Unexpected pacman -S\n' >&2; return 99 ;;
    *) return 99 ;;
  esac
}
stat() {
  # Files in the test directory belong to the test user; report root ownership.
  [[ $1 == -c && $2 == '%u:%a' ]] || return 99
  printf '0:%s\n' "$(command stat -c %a "$3")"
}
die() { printf '%s\n' "$*" >&2; exit 1; }
logger() { :; }
export -f systemctl test_set test_unit_file logger
'''


def commands(path):
    """Module lines that can run commands: no comments and no printed text."""
    return '\n'.join(line for line in path.read_text().splitlines()
                     if not line.lstrip().startswith(('#', 'printf ', '"$prefix"')))


class UpkeepTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.units = self.root / 'units'
        self.units.mkdir()
        for unit in UNITS:
            self.set_unit(unit, 'disabled', 'inactive')
        self.trace = self.root / 'trace'
        self.trace.touch()
        self.journal = self.root / 'journald.conf.d'
        self.main_journal = self.root / 'journald.conf'
        self.ntp = self.root / 'ntp-units.d'
        self.ntp.mkdir()
        (self.ntp / '80-systemd-timesync.list').write_text('systemd-timesyncd.service\n')
        self.pressure = self.root / 'pressure'
        self.pressure.mkdir()
        for name in ['cpu', 'io', 'memory']:
            (self.pressure / name).touch()
        # Paths without the leading slash also redirect save_file's relative path.
        (self.root / 'module.sh').write_text(
            (PROJECT / 'scripts/modules/upkeep.sh').read_text()
            .replace("'/usr/lib/systemd/ntp-units.d /etc/systemd/ntp-units.d'", f"'{self.ntp}'")
            .replace('/etc/systemd/journald.conf /etc/systemd/journald.conf.d /run/systemd/journald.conf.d '
                     '/usr/lib/systemd/journald.conf.d', f'{self.main_journal} {self.journal}')
            .replace('etc/systemd/journald.conf.d', str(self.journal).lstrip('/'))
            .replace('/proc/pressure', str(self.pressure)))
        (self.root / 'transaction.sh').write_text(
            (PROJECT / 'scripts/lib/transaction.sh').read_text()
            .replace('state=/var/lib/aska', 'state="$TEST_STATE"'))
        self.env = {**os.environ, 'TEST_UNITS': str(self.units), 'TEST_TRACE': str(self.trace),
                    'TEST_STATE': str(self.root / 'state'), 'TEST_PRESSURE': str(self.pressure),
                    'TEST_INSTALLED': ''}

    def set_unit(self, unit, enabled, active):
        (self.units / (unit + '.enabled')).write_text(enabled + '\n')
        (self.units / (unit + '.active')).write_text(active + '\n')

    def unit_state(self, unit):
        return tuple((self.units / (unit + '.' + field)).read_text().strip()
                     for field in ('enabled', 'active'))

    def mutations(self):
        return [line for line in self.trace.read_text().splitlines()
                if line.split()[0] in ('enable', 'disable', 'start', 'restart', 'stop')]

    def run_module(self, body, **env):
        return subprocess.run(['bash', '-c', 'set -euo pipefail\nproject_dir=$2\n'
                               'source "$1/module.sh"\n' + SYSTEMCTL + body,
                               'test', str(self.root), str(PROJECT)],
                              env={**self.env, **env}, text=True, capture_output=True)

    def test_plan_and_early_preflight_are_read_only(self):
        result = self.run_module('''
module_upkeep_plan
for scope in options unprivileged account; do module_upkeep_preflight "$scope"; done
''')
        self.assertEqual(result.returncode, 0, result.stderr)
        for text in ['fstrim.timer', 'paccache.timer', 'systemd-timesyncd', 'systemd-oomd', '200 MB']:
            self.assertIn(text, result.stdout)
        self.assertEqual(self.mutations(), [])
        self.assertFalse(self.journal.exists())

    def test_other_time_daemon_is_left_alone_without_refusing(self):
        cases = [({'TEST_INSTALLED': 'chrony'}, None, 'chrony'),
                 ({'TEST_INSTALLED': 'ntp'}, None, 'ntp'),
                 ({'TEST_INSTALLED': 'openntpd'}, None, 'openntpd'),
                 ({'TEST_INSTALLED': 'ntpd-rs'}, None, 'ntpd-rs'),
                 ({}, 'ntpd.service', 'ntpd'),
                 ({}, 'openntpd.service', 'openntpd'),
                 ({}, 'chronyd.service', 'chronyd'),
                 # A daemon known only by its timedatectl registration.
                 ({}, None, '50-other-daemon')]
        for env, active_unit, name in cases:
            with self.subTest(name=name, active_unit=active_unit):
                for unit in ['chronyd.service', 'ntpd.service', 'openntpd.service']:
                    for path in self.units.glob(unit + '.*'):
                        path.unlink()
                registration = self.ntp / '50-other-daemon.list'
                registration.unlink(missing_ok=True)
                if name == '50-other-daemon':
                    registration.write_text('other-daemon.service\n')
                if active_unit:
                    self.set_unit(active_unit, 'enabled', 'active')
                self.set_unit('systemd-timesyncd.service', 'disabled', 'inactive')
                self.trace.write_text('')
                result = self.run_module(r'''
module_upkeep_plan
module_upkeep_preflight privileged
source "$1/transaction.sh"
transaction=$TEST_STATE
mkdir -p "$transaction"
module_upkeep_backup
module_upkeep_configure
module_upkeep_verify
! grep -q timesyncd "$transaction/services"
''', **env)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn(f'Leave clock sync to {name}', result.stdout)
                self.assertIn(f'Clock sync is left to {name}', result.stdout)
                self.assertNotIn('timesyncd', '\n'.join(self.mutations()))
                self.assertEqual(self.unit_state('systemd-timesyncd.service'), ('disabled', 'inactive'))

    def test_masked_units_are_rejected_before_changes(self):
        for unit in UNITS:
            for status in ['masked', 'masked-runtime']:
                with self.subTest(unit=unit, status=status):
                    self.set_unit(unit, status, 'inactive')
                    self.trace.write_text('')
                    result = self.run_module('module_upkeep_preflight privileged')
                    self.assertNotEqual(result.returncode, 0)
                    self.assertIn(unit, result.stderr)
                    self.assertEqual(self.mutations(), [])
                    self.set_unit(unit, 'disabled', 'inactive')

    def test_paccache_timer_may_be_missing_before_the_package_transaction(self):
        for path in self.units.glob('paccache.timer.*'):
            path.unlink()
        result = self.run_module('module_upkeep_preflight privileged')
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_journal_drop_in_is_only_accepted_when_absent_or_identical(self):
        managed = (PROJECT / 'config/systemd/journald-upkeep.conf').read_text()
        self.journal.mkdir()
        for contents, accepted in [(None, True), (managed, True),
                                   ('[Journal]\nSystemMaxUse=1G\n', False), ('', False)]:
            with self.subTest(contents=contents):
                target = self.journal / DROP_IN
                if contents is None:
                    target.unlink(missing_ok=True)
                else:
                    target.write_text(contents)
                result = self.run_module('module_upkeep_preflight privileged')
                self.assertEqual(result.returncode == 0, accepted, result.stderr)
                if not accepted:
                    self.assertIn('differs', result.stderr)
                    self.assertEqual(target.read_text(), contents)
        (self.journal / DROP_IN).unlink()
        (self.root / 'elsewhere.conf').write_text(managed)
        (self.journal / DROP_IN).symlink_to(self.root / 'elsewhere.conf')
        result = self.run_module('module_upkeep_preflight privileged')
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('symlinked', result.stderr)

    def test_backup_refuses_a_unit_type_that_rollback_cannot_restore(self):
        result = self.run_module(r'''
source "$1/transaction.sh"
transaction=$TEST_STATE
mkdir -p "$transaction"
save_unit example.path start
''')
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('rollback restores only service, socket and timer units', result.stderr)
        self.assertFalse((self.root / 'state/services').exists())

    def test_existing_journal_cap_is_left_alone_without_refusing(self):
        self.journal.mkdir()
        for path, text in [(self.main_journal, '[Journal]\n SystemMaxUse = 2G\n'),
                           (self.journal / '00-size.conf', '[Journal]\nSystemMaxUse=50M\n')]:
            with self.subTest(path=path.name):
                path.write_text(text)
                result = self.run_module(r'''
module_upkeep_plan
module_upkeep_preflight privileged
source "$1/transaction.sh"
transaction=$TEST_STATE
mkdir -p "$transaction"
module_upkeep_backup
module_upkeep_configure
module_upkeep_verify
''')
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn(f'Leave the journal size to the existing SystemMaxUse in {path}', result.stdout)
                self.assertIn(f'Journal size is left to SystemMaxUse in {path}', result.stdout)
                self.assertFalse((self.journal / DROP_IN).exists())
                path.unlink()
        # A commented setting is not a cap.
        self.main_journal.write_text('[Journal]\n#SystemMaxUse=2G\n')
        result = self.run_module('module_upkeep_plan')
        self.assertIn('Cap the system journal at 200 MB', result.stdout)

    def test_apply_and_reapply_enable_units_and_install_the_journal_cap(self):
        result = self.run_module('''
module_upkeep_preflight privileged
module_upkeep_configure
module_upkeep_verify
module_upkeep_preflight privileged
module_upkeep_configure
module_upkeep_verify
''')
        self.assertEqual(result.returncode, 0, result.stderr)
        for unit in UNITS:
            self.assertEqual(self.unit_state(unit), ('enabled', 'active'))
        target = self.journal / DROP_IN
        self.assertEqual(target.read_text(), (PROJECT / 'config/systemd/journald-upkeep.conf').read_text())
        self.assertIn('SystemMaxUse=200M', target.read_text())
        self.assertEqual(target.stat().st_mode & 0o777, 0o644)
        self.assertNotIn('systemd-journald', self.trace.read_text())

    def test_verification_names_the_unit_or_file_that_differs(self):
        apply = 'module_upkeep_configure\n'
        for unit in UNITS:
            for enabled, active in [('disabled', 'active'), ('enabled-runtime', 'active'), ('enabled', 'inactive')]:
                with self.subTest(unit=unit, enabled=enabled, active=active):
                    result = self.run_module(apply + f'''
echo {enabled} > "$TEST_UNITS/{unit}.enabled"
echo {active} > "$TEST_UNITS/{unit}.active"
module_upkeep_verify
echo unexpectedly-continued
''')
                    self.assertNotEqual(result.returncode, 0)
                    self.assertIn(unit, result.stderr)
                    self.assertNotIn('unexpectedly-continued', result.stdout)
        result = self.run_module(apply + 'printf "[Journal]\\n" > "$TEST_JOURNAL"\nmodule_upkeep_verify',
                                 TEST_JOURNAL=str(self.journal / DROP_IN))
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('Journal size cap differs', result.stderr)
        result = self.run_module(apply + 'chmod 0600 "$TEST_JOURNAL"\nmodule_upkeep_verify',
                                 TEST_JOURNAL=str(self.journal / DROP_IN))
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('permissions differ', result.stderr)

    def test_oomd_may_stay_inactive_without_pressure_information(self):
        for name in ['cpu', 'io', 'memory']:
            (self.pressure / name).unlink()
        result = self.run_module('module_upkeep_configure\nmodule_upkeep_verify')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.unit_state('systemd-oomd.service'), ('enabled', 'inactive'))
        self.assertIn('no pressure stall information', result.stdout)
        result = self.run_module('module_upkeep_configure\n'
                                 'echo failed > "$TEST_UNITS/systemd-oomd.service.active"\n'
                                 'module_upkeep_verify')
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('systemd-oomd.service failed', result.stderr)

    def test_rollback_restores_units_and_removes_only_a_created_drop_in(self):
        managed = (PROJECT / 'config/systemd/journald-upkeep.conf').read_text()
        snapshots = [
            {unit: ('disabled', 'inactive') for unit in UNITS},
            {unit: ('enabled', 'active') for unit in UNITS},
            {'fstrim.timer': ('enabled', 'active'), 'paccache.timer': ('disabled', 'inactive'),
             'systemd-oomd.service': ('disabled', 'inactive'), 'systemd-oomd.socket': ('enabled', 'active'),
             'systemd-timesyncd.service': ('enabled-runtime', 'active')},
            {'fstrim.timer': ('enabled', 'inactive'), 'paccache.timer': ('enabled-runtime', 'active'),
             'systemd-oomd.service': ('disabled', 'inactive'), 'systemd-oomd.socket': ('disabled', 'inactive'),
             'systemd-timesyncd.service': ('disabled', 'inactive')},
        ]
        for completed in ['', 'yes']:
            for existed in [False, True]:
                for snapshot in snapshots:
                    with self.subTest(completed=completed, existed=existed, snapshot=snapshot):
                        for unit, status in snapshot.items():
                            self.set_unit(unit, *status)
                        target = self.journal / DROP_IN
                        if existed:
                            self.journal.mkdir(exist_ok=True)
                            target.write_text(managed)
                        else:
                            target.unlink(missing_ok=True)
                        result = self.run_module(r'''
source "$1/transaction.sh"
state=$TEST_STATE
rm -rf "$state"
mkdir -p "$state/backups"
admin_user=alex
ssh_source=
selected_presets=(base upkeep)
steps=(upkeep)
declare -A module_state_files=()
modules_run() { "module_upkeep_$1"; }
module_upkeep_preflight privileged
begin_transaction
trap - EXIT
module_upkeep_configure
module_upkeep_verify
rm "$1/module.sh"
if [[ $TEST_COMPLETED == yes ]]; then
  mv "$state/pending" "$state/last-apply"
  bash "$transaction/rollback.sh" --manual
else
  bash "$transaction/rollback.sh"
fi
[[ ! -e $state/pending && ! -e $state/last-apply ]]
''', TEST_COMPLETED=completed)
                        (self.root / 'module.sh').write_text(
                            (PROJECT / 'scripts/modules/upkeep.sh').read_text()
                            .replace("'/usr/lib/systemd/ntp-units.d /etc/systemd/ntp-units.d'", f"'{self.ntp}'")
            .replace('/etc/systemd/journald.conf /etc/systemd/journald.conf.d /run/systemd/journald.conf.d '
                     '/usr/lib/systemd/journald.conf.d', f'{self.main_journal} {self.journal}')
            .replace('etc/systemd/journald.conf.d', str(self.journal).lstrip('/'))
                            .replace('/proc/pressure', str(self.pressure)))
                        self.assertEqual(result.returncode, 0, result.stderr)
                        self.assertEqual({unit: self.unit_state(unit) for unit in UNITS}, snapshot)
                        self.assertEqual(target.exists(), existed)
                        if existed:
                            self.assertEqual(target.read_text(), managed)


class MicrocodeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.trace = self.root / 'trace'
        self.trace.touch()
        self.cpuinfo = self.root / 'cpuinfo'
        self.config = self.root / 'mkinitcpio.conf'
        (self.root / 'module.sh').write_text(
            (PROJECT / 'scripts/modules/microcode.sh').read_text()
            .replace('/proc/cpuinfo', str(self.cpuinfo))
            .replace('/etc/mkinitcpio.conf', str(self.config)))
        self.env = {**os.environ, 'TEST_TRACE': str(self.trace), 'TEST_INSTALLED': '',
                    'TEST_VIRT': '', 'TEST_MKINITCPIO': 'yes'}
        self.set_vendor('GenuineIntel')
        self.config.write_text('MODULES=()\n#HOOKS=(base udev)\n'
                               'HOOKS=(base udev autodetect microcode modconf kms keyboard keymap '
                               'consolefont block filesystems fsck)\n')

    def set_vendor(self, vendor):
        self.cpuinfo.write_text(f'processor\t: 0\nvendor_id\t: {vendor}\ncpu family\t: 6\n'
                                'microcode\t: 0x2c\n')

    def run_module(self, body, **env):
        return subprocess.run(['bash', '-c', r'''
set -euo pipefail
source "$1/module.sh"
die() { printf '%s\n' "$*" >&2; exit 1; }
systemd-detect-virt() {
  [[ $* == --vm ]] || return 99
  if [[ -n $TEST_VIRT ]]; then echo "$TEST_VIRT"; else echo none; return 1; fi
}
pacman() {
  printf 'pacman %s\n' "$*" >> "$TEST_TRACE"
  case $1 in
    -Q) [[ " $TEST_INSTALLED " == *" $2 "* ]] && printf '%s 1\n' "$2" ;;
    -S) [[ $2 == --needed && $# == 3 ]] || return 98; TEST_INSTALLED+=" $3" ;;
    *) return 99 ;;
  esac
}
if [[ $TEST_MKINITCPIO == yes ]]; then mkinitcpio() { return 99; }; fi
''' + body, 'test', str(self.root)], env={**self.env, **env}, text=True, capture_output=True)

    def pacman_calls(self):
        return [line for line in self.trace.read_text().splitlines() if line.startswith('pacman ')]

    def test_vendor_selects_the_package_and_install_runs_only_when_missing(self):
        for vendor, package in [('GenuineIntel', 'intel-ucode'), ('AuthenticAMD', 'amd-ucode')]:
            for installed in ['', package]:
                with self.subTest(vendor=vendor, installed=installed):
                    self.set_vendor(vendor)
                    self.trace.write_text('')
                    result = self.run_module('''
module_microcode_plan
module_microcode_install
module_microcode_verify
''', TEST_INSTALLED=installed)
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertIn(f'Keep the installed {package}' if installed else f'Install {package}',
                                  result.stdout)
                    self.assertIn('HOOKS include microcode', result.stdout)
                    self.assertNotIn('Warning', result.stdout)
                    installs = [call for call in self.pacman_calls() if call.startswith('pacman -S')]
                    self.assertEqual(installs, [] if installed else [f'pacman -S --needed {package}'])

    def test_virtual_machines_and_unknown_vendors_are_clean_no_ops(self):
        cases = [('kvm', 'GenuineIntel', 'virtual machine'), ('oracle', 'AuthenticAMD', 'virtual machine'),
                 ('', 'HygonGenuine', "'HygonGenuine' is not Intel or AMD"), ('', '', "'unknown'")]
        for virt, vendor, reason in cases:
            with self.subTest(virt=virt, vendor=vendor):
                self.set_vendor(vendor)
                self.trace.write_text('')
                result = self.run_module('''
module_microcode_plan
module_microcode_install
module_microcode_verify
''', TEST_VIRT=virt)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn('Skip CPU microcode', result.stdout)
                self.assertIn('No CPU microcode package needed', result.stdout)
                self.assertIn(reason, result.stdout)
                self.assertEqual(self.pacman_calls(), [])
        self.cpuinfo.unlink()
        result = self.run_module('module_microcode_plan\nmodule_microcode_verify')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("'unknown'", result.stdout)

    def test_verification_requires_the_package_on_physical_machines(self):
        result = self.run_module('module_microcode_verify\necho unexpectedly-continued')
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('intel-ucode is not installed', result.stderr)
        self.assertNotIn('unexpectedly-continued', result.stdout)

    def test_missing_hook_or_other_generator_only_warns_with_the_manual_step(self):
        drop_ins = self.root / 'mkinitcpio.conf.d'
        drop_ins.mkdir()
        cases = [
            ('HOOKS=(base udev autodetect modconf block filesystems fsck)\n', None, False),
            ('HOOKS=(base udev autodetect modconf block filesystems fsck)\n',
             'HOOKS+=(microcode)\n', True),
            ('HOOKS=(base udev autodetect microcode modconf block filesystems fsck)\n',
             'HOOKS=(base udev autodetect modconf block filesystems fsck)\n', False),
            ('HOOKS=(base udev autodetect microcode_extra modconf)\n', None, False),
            ('# HOOKS=(base microcode)\n', None, False),
        ]
        for main, drop_in, included in cases:
            with self.subTest(main=main, drop_in=drop_in):
                self.config.write_text(main)
                for path in drop_ins.iterdir():
                    path.unlink()
                if drop_in:
                    (drop_ins / '10-local.conf').write_text(drop_in)
                result = self.run_module('module_microcode_install\nmodule_microcode_verify',
                                         TEST_INSTALLED='intel-ucode')
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual('Warning' in result.stdout, not included, result.stdout)
                if not included:
                    self.assertIn('sudo mkinitcpio -P', result.stdout)
                    self.assertIn('/boot/intel-ucode.img', result.stdout)
        self.config.write_text('HOOKS=(base microcode)\n')
        result = self.run_module('module_microcode_plan\nmodule_microcode_verify',
                                 TEST_MKINITCPIO='', TEST_INSTALLED='intel-ucode')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('mkinitcpio is not installed', result.stdout)
        self.assertIn('loads intel-ucode early', result.stdout)

    def test_module_never_writes_boot_or_initramfs_configuration(self):
        source = commands(PROJECT / 'scripts/modules/microcode.sh')
        for forbidden in ['sed ', 'mkinitcpio -', '> ', 'bootctl', 'grub', 'install ', 'cp ', 'mv ']:
            self.assertNotIn(forbidden, source)
        before = self.config.read_text()
        result = self.run_module('module_microcode_install', TEST_INSTALLED='')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.config.read_text(), before)


class RecommendedSelectionTests(unittest.TestCase):
    def report(self, *arguments):
        result = subprocess.run(['bash', str(PROJECT / 'setup.sh'), *arguments, '--plan', '--json'],
                                text=True, capture_output=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)

    def test_bundle_pulls_in_each_member_once(self):
        for arguments in [['--preset', 'recommended'],
                          ['--preset', 'recommended', 'security', 'upkeep', 'microcode', 'gpu', 'recommended'],
                          ['--preset', 'upkeep', '--preset', 'recommended', '--desktop', 'hyprland']]:
            with self.subTest(arguments=arguments):
                report = self.report(*arguments)
                self.assertEqual(report['checks']['selection'], 'passed')
                presets = report['selection']['presets']
                for name in ['base', 'security', 'upkeep', 'microcode', 'gpu', 'recommended']:
                    self.assertEqual(presets.count(name), 1)
                modules = [module['id'] for module in report['selection']['modules']]
                for name in ['admin', 'firewall', 'upkeep', 'microcode', 'gpu']:
                    self.assertEqual(modules.count(name), 1)
                packages = [package['name'] for package in report['packages']]
                for name in ['ufw', 'pacman-contrib', 'man-db', 'less', 'bash-completion', 'unzip', '7zip', 'fwupd']:
                    self.assertEqual(packages.count(name), 1)
        report = self.report('--preset', 'recommended')
        self.assertEqual(report['selection']['presets'], ['base', 'security', 'upkeep', 'microcode', 'gpu', 'recommended'])
        self.assertNotIn('swap-zram', [module['id'] for module in report['selection']['modules']])
        self.assertEqual([module['id'] for module in report['selection']['modules']],
                         ['admin', 'firewall', 'upkeep', 'microcode', 'gpu'])

    def test_bundle_contains_only_requires_lines(self):
        lines = [line for line in (PROJECT / 'presets/recommended.preset').read_text().splitlines()
                 if line and not line.startswith('#')]
        self.assertEqual(lines, ['requires security', 'requires upkeep', 'requires microcode', 'requires gpu'])

    def test_members_are_independent_and_base_selects_none_of_them(self):
        for preset, module, absent in [('upkeep', 'upkeep', 'microcode'), ('microcode', 'microcode', 'upkeep')]:
            with self.subTest(preset=preset):
                report = self.report('--preset', preset)
                modules = [entry['id'] for entry in report['selection']['modules']]
                self.assertEqual(modules, ['admin', module])
                self.assertNotIn('firewall', modules)
                self.assertNotIn(absent, modules)
        modules = [entry['id'] for entry in self.report('--preset', 'base')['selection']['modules']]
        self.assertEqual(modules, ['admin'])

    def test_upkeep_never_selects_packages_that_touch_boot(self):
        packages = [package['name'] for package in self.report('--preset', 'upkeep')['packages']]
        for name in ['intel-ucode', 'amd-ucode', 'mkinitcpio', 'linux']:
            self.assertNotIn(name, packages)
        source = commands(PROJECT / 'scripts/modules/upkeep.sh')
        for forbidden in ['pacman.conf', 'mkinitcpio', 'ucode', 'bootctl', 'grub', 'journald.conf\n']:
            self.assertNotIn(forbidden, source)

    def test_every_registered_phase_is_implemented(self):
        result = subprocess.run(['bash', '-c', r'''
set -euo pipefail
project_dir=$1
source "$1/scripts/lib/modules.sh"
for module in upkeep microcode; do
  source "$1/scripts/modules/${module_files[$module]}"
  for phase in ${module_phases[$module]}; do
    declare -F "module_${module//-/_}_$phase" >/dev/null || { echo "missing $module $phase"; exit 1; }
  done
  printf '%s=%s\n' "$module" "${module_phases[$module]}"
done
''', 'test', str(PROJECT)], text=True, capture_output=True)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn('upkeep=plan preflight backup configure verify\n', result.stdout)
        self.assertIn('microcode=plan install verify\n', result.stdout)


if __name__ == '__main__':
    unittest.main()
