"""Docker selection, local verification, and standalone service recovery."""
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

PROJECT = Path(__file__).resolve().parents[1]
UNITS = ('containerd.service', 'docker.service', 'docker.socket')


class DockerTests(unittest.TestCase):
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
        (self.root / 'transaction.sh').write_text(
            (PROJECT / 'scripts/lib/transaction.sh').read_text()
            .replace('state=/var/lib/aska', 'state="$TEST_STATE"'))
        bindir = self.root / 'bin'
        bindir.mkdir()
        docker = bindir / 'docker'
        docker.write_text(r'''#!/usr/bin/env bash
set -euo pipefail
printf 'docker %s\n' "$*" >> "$TEST_TRACE"
for name in DOCKER_HOST DOCKER_CONTEXT DOCKER_TLS DOCKER_TLS_VERIFY DOCKER_CERT_PATH DOCKER_API_VERSION; do
  [[ ! -v $name ]] || { printf 'Unexpected environment: %s\n' "$name" >&2; exit 90; }
done
[[ $1 == --host && $2 == unix:///run/docker.sock ]] || exit 91
shift 2
case "$*" in
  info|'compose version'|'buildx version') [[ $* != "$TEST_DOCKER_FAILURE" ]] ;;
  *) exit 92 ;;
esac
''')
        docker.chmod(0o755)
        self.env = {
            **os.environ, 'PATH': str(bindir) + ':' + os.environ['PATH'],
            'TEST_UNITS': str(self.units), 'TEST_TRACE': str(self.trace),
            'TEST_STATE': str(self.root / 'state'), 'TEST_START_FAILURE': '',
            'TEST_DOCKER_FAILURE': '', 'TEST_FIREWALL': '',
            'DOCKER_HOST': 'tcp://remote.example:2376', 'DOCKER_CONTEXT': 'remote',
            'DOCKER_TLS': '1', 'DOCKER_TLS_VERIFY': '1',
            'DOCKER_CERT_PATH': '/missing/certificates', 'DOCKER_API_VERSION': '1.12',
        }

    def set_unit(self, unit, enabled, active):
        (self.units / (unit + '.enabled')).write_text(enabled + '\n')
        (self.units / (unit + '.active')).write_text(active + '\n')

    def unit_state(self, unit):
        return tuple((self.units / (unit + '.' + field)).read_text().strip()
                     for field in ('enabled', 'active'))

    def run_module(self, body, **env):
        # The module registry loads the unit helper ahead of every module.
        (self.root / 'module.sh').write_text(
            (PROJECT / 'scripts/lib/unit-status.sh').read_text()
            + (PROJECT / 'scripts/modules/docker.sh').read_text())
        # Model the packaged units' dependencies: starting Docker activates its
        # socket and runtime; stopping Docker alone leaves its socket listening.
        return subprocess.run(['bash', '-c', r'''
set -euo pipefail
source "$1/module.sh"
die() { printf '%s\n' "$*" >&2; exit 1; }
has_step() { [[ $1 == firewall && $TEST_FIREWALL == yes ]]; }
test_start_unit() {
  local unit=$1
  if [[ $TEST_START_FAILURE == "$unit" ]]; then
    echo failed > "$TEST_UNITS/$unit.active"
    return 1
  fi
  if [[ $unit == docker.service ]]; then
    echo active > "$TEST_UNITS/containerd.service.active"
    echo active > "$TEST_UNITS/docker.socket.active"
  fi
  echo active > "$TEST_UNITS/$unit.active"
}
systemctl() {
  printf '%s\n' "$*" >> "$TEST_TRACE"
  local verb=$1 unit enabled=enabled now=false
  shift
  case $verb in
    show)
      unit=${@: -1}
      if [[ ${TEST_UNREADABLE_UNIT:-} == "$unit" ]]; then return 1; fi
      printf 'LoadState=loaded\nUnitFileState=%s\nActiveState=%s\n' \
        "$(cat "$TEST_UNITS/$unit.enabled")" "$(cat "$TEST_UNITS/$unit.active")"
      ;;
    is-enabled)
      cat "$TEST_UNITS/$1.enabled"
      if [[ $(cat "$TEST_UNITS/$1.enabled") == not-found ]]; then return 4; fi
      [[ $(cat "$TEST_UNITS/$1.enabled") == enabled* ]]
      ;;
    is-active)
      cat "$TEST_UNITS/$1.active"
      [[ $(cat "$TEST_UNITS/$1.active") == active ]]
      ;;
    enable|disable)
      if [[ ${1:-} == --now ]]; then now=true; shift; fi
      if [[ ${1:-} == --runtime ]]; then enabled=enabled-runtime; shift; fi
      if [[ $verb == disable ]]; then enabled=disabled; fi
      for unit in "$@"; do
        # A link under /run does not take precedence over one under /etc.
        if [[ $enabled != enabled-runtime || $(cat "$TEST_UNITS/$unit.enabled") != enabled ]]; then
          echo "$enabled" > "$TEST_UNITS/$unit.enabled"
        fi
        if [[ $now == true ]]; then test_start_unit "$unit"; fi
      done
      ;;
    start|restart) test_start_unit "$1" ;;
    stop)
      echo inactive > "$TEST_UNITS/$1.active"
      if [[ $1 == docker.socket ]]; then
        echo inactive > "$TEST_UNITS/docker.service.active"
      fi
      ;;
    *) printf 'Unexpected systemctl: %s\n' "$verb $*" >&2; return 99 ;;
  esac
}
usermod() { printf 'Unexpected account change\n' >&2; exit 99; }
logger() { :; }
export -f systemctl test_start_unit logger
''' + body, 'test', str(self.root)], env={**self.env, **env},
                              text=True, capture_output=True)

    def test_plan_and_early_preflight_are_read_only(self):
        for firewall in ['', 'yes']:
            with self.subTest(firewall=firewall):
                result = self.run_module('''
module_docker_plan
for scope in options unprivileged account; do module_docker_preflight "$scope"; done
''', TEST_FIREWALL=firewall)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn('sudo docker', result.stdout)
                self.assertEqual('bypass UFW' in result.stdout, firewall == 'yes')
                self.assertEqual(self.trace.read_text(), '')

    def test_masked_services_and_socket_are_rejected_before_changes(self):
        for unit in UNITS:
            for status in ['masked', 'masked-runtime', 'disabled', 'enabled', 'not-found', '']:
                with self.subTest(unit=unit, status=status):
                    self.set_unit(unit, status, 'inactive')
                    self.trace.write_text('')
                    result = self.run_module('module_docker_preflight privileged')
                    self.assertEqual(result.returncode != 0, status.startswith('masked') or not status, result.stderr)
                    self.assertEqual(self.unit_state(unit), (status, 'inactive'))
                    self.assertTrue(all(line.startswith('is-enabled ') for line in
                                        self.trace.read_text().splitlines()))
                    self.set_unit(unit, 'disabled', 'inactive')

    def test_apply_and_reapply_verify_local_daemon_and_plugins(self):
        result = self.run_module('''
module_docker_preflight privileged
module_docker_configure
module_docker_verify
module_docker_configure
module_docker_verify
''')
        self.assertEqual(result.returncode, 0, result.stderr)
        for unit in UNITS[:2]:
            self.assertEqual(self.unit_state(unit), ('enabled', 'active'))
        self.assertEqual(self.unit_state('docker.socket'), ('disabled', 'active'))
        commands = [line for line in self.trace.read_text().splitlines() if line.startswith('docker ')]
        self.assertEqual(commands, [f'docker --host unix:///run/docker.sock {command}'
                                    for command in ['info', 'compose version', 'buildx version']] * 2)

    def test_verification_rejects_inactive_units_and_disabled_services(self):
        for unit in UNITS:
            for enabled, active in [('enabled', 'inactive'), ('disabled', 'active'), ('enabled-runtime', 'active')]:
                if unit == 'docker.socket' and active == 'active':
                    continue
                with self.subTest(unit=unit, enabled=enabled, active=active):
                    for candidate in UNITS:
                        self.set_unit(candidate, 'enabled', 'active')
                    self.set_unit(unit, enabled, active)
                    self.trace.write_text('')
                    result = self.run_module('module_docker_verify\necho unexpectedly-continued')
                    self.assertNotEqual(result.returncode, 0)
                    self.assertNotIn('unexpectedly-continued', result.stdout)
                    self.assertNotIn('docker --host', self.trace.read_text())

    def test_start_or_cli_failure_stops_the_phase(self):
        result = self.run_module('module_docker_configure\necho unexpectedly-continued',
                                 TEST_START_FAILURE='docker.service')
        self.assertNotEqual(result.returncode, 0)
        self.assertNotIn('unexpectedly-continued', result.stdout)
        for command in ['info', 'compose version', 'buildx version']:
            with self.subTest(command=command):
                result = self.run_module('''
module_docker_configure
module_docker_verify
echo unexpectedly-continued
''', TEST_DOCKER_FAILURE=command)
                self.assertNotEqual(result.returncode, 0)
                self.assertNotIn('unexpectedly-continued', result.stdout)

    def test_saved_pending_and_completed_rollback_restore_services_and_socket(self):
        snapshots = [
            [('disabled', 'inactive'), ('disabled', 'inactive'), ('disabled', 'inactive')],
            [('enabled', 'active'), ('enabled', 'active'), ('disabled', 'active')],
            [('enabled', 'active'), ('disabled', 'inactive'), ('enabled', 'active')],
            [('disabled', 'inactive'), ('disabled', 'inactive'), ('enabled', 'active')],
            [('enabled-runtime', 'active'), ('disabled', 'inactive'), ('enabled-runtime', 'active')],
            [('disabled', 'inactive'), ('enabled-runtime', 'active'), ('enabled-runtime', 'active')],
            [('enabled', 'inactive'), ('enabled', 'inactive'), ('enabled', 'inactive')],
        ]
        for completed in ['', 'yes']:
            for snapshot in snapshots:
                with self.subTest(completed=completed, snapshot=snapshot):
                    for unit, status in zip(UNITS, snapshot):
                        self.set_unit(unit, *status)
                    result = self.run_module(r'''
source "$1/transaction.sh"
state=$TEST_STATE
mkdir -p "$state/backups"
admin_user=alex
ssh_source=
selected_presets=(base docker)
steps=(docker)
declare -A module_state_files=()
modules_run() { "module_docker_$1"; }
begin_transaction
trap - EXIT
module_docker_configure
module_docker_verify
rm "$1/module.sh"
if [[ $TEST_COMPLETED == yes ]]; then
  mv "$state/pending" "$state/last-apply"
  bash "$transaction/rollback.sh" --manual
else
  bash "$transaction/rollback.sh"
fi
[[ ! -e $state/pending && ! -e $state/last-apply ]]
''', TEST_COMPLETED=completed)
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertEqual([self.unit_state(unit) for unit in UNITS], snapshot)

    def test_unreadable_unit_aborts_before_configuration(self):
        for unit in UNITS:
            with self.subTest(unit=unit):
                result = self.run_module('''
source "$1/transaction.sh"
transaction=$TEST_STATE
mkdir -p "$transaction"
module_docker_backup
module_docker_configure
''', TEST_UNREADABLE_UNIT=unit)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn(unit, result.stderr)
                self.assertNotIn('enable --now', self.trace.read_text())


class DockerSelectionTests(unittest.TestCase):
    def test_independent_and_desktop_selections_include_packages_once(self):
        for desktop in [None, 'hyprland-waybar', 'hyprland', 'lucid', 'niri', 'niri-noctalia']:
            with self.subTest(desktop=desktop):
                arguments = ['--preset', 'docker', 'docker', 'security', '--plan', '--json']
                if desktop:
                    arguments.extend(['--desktop', desktop])
                result = subprocess.run(['bash', str(PROJECT / 'setup.sh'), *arguments],
                                        text=True, capture_output=True)
                self.assertEqual(result.returncode, 0, result.stderr)
                report = json.loads(result.stdout)
                self.assertEqual(report['checks']['selection'], 'passed')
                self.assertEqual(report['selection']['presets'].count('docker'), 1)
                packages = [package['name'] for package in report['packages']]
                for package in ['docker', 'docker-compose', 'docker-buildx']:
                    self.assertEqual(packages.count(package), 1)
                if desktop is None:
                    self.assertEqual(report['selection']['presets'], ['base', 'docker', 'security'])

    def test_base_does_not_select_docker(self):
        result = subprocess.run(['bash', str(PROJECT / 'setup.sh'), '--preset', 'base', '--plan', '--json'],
                                text=True, capture_output=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        report = json.loads(result.stdout)
        self.assertNotIn('docker', [module['id'] for module in report['selection']['modules']])
        self.assertNotIn('docker', [package['name'] for package in report['packages']])


if __name__ == '__main__':
    unittest.main()
