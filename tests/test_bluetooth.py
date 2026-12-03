"""Shared Bluetooth lifecycle, hardware absence and saved service recovery."""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

PROJECT = Path(__file__).resolve().parents[1]


class BluetoothTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.subsystem = self.root / 'bluetooth'
        self.enabled = self.root / 'enabled'
        self.active = self.root / 'active'
        self.trace = self.root / 'trace'
        self.enabled.write_text('disabled\n')
        self.active.write_text('inactive\n')
        self.trace.touch()
        # The module registry loads the unit helper ahead of every module.
        (self.root / 'module.sh').write_text(
            (PROJECT / 'scripts/lib/unit-status.sh').read_text()
            + (PROJECT / 'scripts/modules/bluetooth.sh').read_text()
            .replace('/sys/class/bluetooth', str(self.subsystem)))
        (self.root / 'transaction.sh').write_text(
            (PROJECT / 'scripts/lib/transaction.sh').read_text()
            .replace('state=/var/lib/aska', 'state="$TEST_STATE"'))
        self.env = {**os.environ, 'TEST_ENABLED': str(self.enabled),
                    'TEST_ACTIVE': str(self.active), 'TEST_TRACE': str(self.trace),
                    'TEST_SUBSYSTEM': str(self.subsystem),
                    'TEST_STATE': str(self.root / 'state'), 'TEST_START_FAILURE': ''}

    def run_module(self, body, **env):
        # Model systemd's BlueZ startup condition and service state at the
        # command boundary. The actual hooks and saved rollback remain intact.
        return subprocess.run(['bash', '-c', r'''
set -euo pipefail
source "$1/module.sh"
die() { printf '%s\n' "$*" >&2; exit 1; }
systemctl() {
  printf '%s\n' "$*" >> "$TEST_TRACE"
  case "$*" in
    'show --property=LoadState,UnitFileState,ActiveState bluetooth.service')
      printf 'LoadState=loaded\nUnitFileState=%s\nActiveState=%s\n' "$(cat "$TEST_ENABLED")" "$(cat "$TEST_ACTIVE")"
      ;;
    'is-enabled bluetooth.service')
      cat "$TEST_ENABLED"
      [[ $(cat "$TEST_ENABLED") == enabled ]]
      ;;
    'is-active bluetooth.service')
      cat "$TEST_ACTIVE"
      [[ $(cat "$TEST_ACTIVE") == active ]]
      ;;
    'is-failed --quiet bluetooth.service') [[ $(cat "$TEST_ACTIVE") == failed ]] ;;
    'enable --now bluetooth.service')
      echo enabled > "$TEST_ENABLED"
      if [[ $TEST_START_FAILURE == yes ]]; then
        echo failed > "$TEST_ACTIVE"
        return 1
      fi
      if [[ -d $TEST_SUBSYSTEM ]]; then echo active; else echo inactive; fi > "$TEST_ACTIVE"
      ;;
    'enable bluetooth.service') echo enabled > "$TEST_ENABLED" ;;
    'disable bluetooth.service') echo disabled > "$TEST_ENABLED" ;;
    'restart bluetooth.service') echo active > "$TEST_ACTIVE" ;;
    'stop bluetooth.service') echo inactive > "$TEST_ACTIVE" ;;
    *) printf 'Unexpected systemctl: %s\n' "$*" >&2; return 99 ;;
  esac
}
modprobe() { printf 'Unexpected kernel module load\n' >&2; exit 99; }
logger() { :; }
export -f systemctl logger
''' + body, 'test', str(self.root)], env={**self.env, **env},
                              text=True, capture_output=True)

    def test_plan_and_early_preflight_do_not_inspect_or_modify_services(self):
        result = self.run_module('''
module_bluetooth_plan
for scope in options unprivileged account; do module_bluetooth_preflight "$scope"; done
''')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.trace.read_text(), '')

    def test_masked_services_are_rejected_without_changing_them(self):
        for status in ['masked', 'masked-runtime', 'disabled', 'enabled', 'not-found']:
            with self.subTest(status=status):
                self.enabled.write_text(status + '\n')
                self.trace.write_text('')
                result = self.run_module('module_bluetooth_preflight privileged')
                self.assertEqual(result.returncode != 0, status.startswith('masked'), result.stderr)
                self.assertEqual(self.enabled.read_text(), status + '\n')
                self.assertEqual(self.trace.read_text(), 'is-enabled bluetooth.service\n')
                if status.startswith('masked'):
                    self.assertIn('Review masked Bluetooth service', result.stderr)

    def test_configuration_supports_missing_subsystem_and_reapplication(self):
        for present in [False, True]:
            with self.subTest(present=present):
                if present:
                    self.subsystem.mkdir()
                result = self.run_module('''
module_bluetooth_preflight privileged
module_bluetooth_configure
module_bluetooth_verify
module_bluetooth_configure
module_bluetooth_verify
''')
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(self.enabled.read_text(), 'enabled\n')
                self.assertEqual(self.active.read_text(), 'active\n' if present else 'inactive\n')

    def test_verification_requires_enablement_and_activity_when_subsystem_exists(self):
        for present in [False, True]:
            if present:
                self.subsystem.mkdir()
            for enabled, active in [('enabled', 'active'), ('enabled', 'inactive'),
                                    ('enabled', 'failed'), ('disabled', 'active')]:
                with self.subTest(present=present, enabled=enabled, active=active):
                    self.enabled.write_text(enabled + '\n')
                    self.active.write_text(active + '\n')
                    result = self.run_module('module_bluetooth_verify')
                    expected = enabled == 'enabled' and active != 'failed' and (not present or active == 'active')
                    self.assertEqual(result.returncode == 0, expected, result.stderr)

    def test_start_failure_stops_configuration(self):
        result = self.run_module('module_bluetooth_configure\necho unexpectedly-continued',
                                 TEST_START_FAILURE='yes')
        self.assertNotEqual(result.returncode, 0)
        self.assertNotIn('unexpectedly-continued', result.stdout)

    def test_saved_rollback_restores_enabled_and_active_states_independently(self):
        self.subsystem.mkdir()
        for enabled in ['disabled', 'enabled']:
            for active in ['inactive', 'active']:
                with self.subTest(enabled=enabled, active=active):
                    self.enabled.write_text(enabled + '\n')
                    self.active.write_text(active + '\n')
                    result = self.run_module(r'''
source "$1/transaction.sh"
state=$TEST_STATE
mkdir -p "$state/backups"
admin_user=alex
ssh_source=
selected_presets=(base desktop-core hyprland-core hyprland)
modules_run() { "module_bluetooth_$1"; }
arm_rollback() { :; }
begin_transaction
trap - EXIT
module_bluetooth_configure
module_bluetooth_verify
bash "$transaction/rollback.sh"
[[ ! -e $state/pending ]]
''')
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertEqual(self.enabled.read_text(), enabled + '\n')
                    self.assertEqual(self.active.read_text(), active + '\n')


if __name__ == '__main__':
    unittest.main()
