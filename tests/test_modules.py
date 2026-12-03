"""Module selection and lifecycle checks without changing the host."""
from pathlib import Path
import os
import shutil
import subprocess
import tempfile
import unittest

PROJECT = Path(__file__).resolve().parents[1]


class ModuleLifecycleTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        shutil.copytree(PROJECT / 'presets', self.root / 'presets')
        shutil.copytree(PROJECT / 'packages', self.root / 'packages')
        (self.root / 'scripts/modules').mkdir(parents=True)

    def shell(self, body):
        return subprocess.run(['bash', '-c', r'''
set -euo pipefail
source "$1/scripts/lib/presets.sh"
die() { printf 'Error: %s\n' "$*" >&2; exit 1; }
project_dir=$2
declare -a selected_presets=() packages=() steps=()
declare -A preset_seen=() package_seen=() step_seen=()
''' + body, 'test', str(PROJECT), str(self.root)], text=True, capture_output=True)

    def write_modules(self, desktop=''):
        for module in ['admin', 'ssh', 'firewall', 'guest-agent']:
            hooks = ['plan', 'preflight', 'configure', 'verify']
            if module != 'guest-agent':
                hooks.append('backup')
            code = '\n'.join(f'module_{module.replace("-", "_")}_{phase}() {{ :; }}'
                             for phase in hooks)
            code += f'\nmodule_{module.replace("-", "_")}_configure() {{ echo {module}-configure; }}\n'
            (self.root / 'scripts/modules' / (module + '.sh')).write_text(code)
        hooks = '\n'.join(f'module_desktop_{phase}() {{ echo desktop-{phase}; }}'
                          for phase in ['plan', 'preflight', 'install', 'backup', 'configure', 'verify',
                                        'activate'])
        (self.root / 'scripts/modules/desktop.sh').write_text(hooks + '\n' + desktop)
        hooks = '\n'.join(f'module_waybar_{phase}() {{ :; }}'
                          for phase in ['plan', 'preflight', 'backup', 'configure', 'verify'])
        (self.root / 'scripts/modules/waybar.sh').write_text(hooks)
        (self.root / 'scripts/modules/bluetooth.sh').write_text(
            hooks.replace('module_waybar_', 'module_bluetooth_'))
        (self.root / 'scripts/modules/keyring.sh').write_text(
            hooks.replace('module_waybar_', 'module_keyring_'))
        (self.root / 'scripts/modules/hyprland-core.sh').write_text(
            hooks.replace('module_waybar_', 'module_hyprland_core_'))
        hooks = '\n'.join(f'module_chrome_{phase}() {{ :; }}'
                          for phase in ['plan', 'preflight', 'install', 'backup', 'configure', 'verify'])
        (self.root / 'scripts/modules/chrome.sh').write_text(hooks)

    def test_selection_is_data_only_then_each_phase_runs_once_in_dependency_order(self):
        self.write_modules('echo desktop-loaded')
        result = self.shell('''
load_preset desktop-hyprland
load_preset desktop-hyprland
echo resolved
modules_load_selected
modules_load_selected
for phase in plan preflight install backup configure verify activate; do
  modules_run "$phase"
done
''')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.splitlines(), [
            'resolved', 'desktop-loaded', 'desktop-plan', 'desktop-preflight',
            'desktop-backup', 'admin-configure',
            'desktop-configure', 'desktop-verify', 'desktop-activate'])

    def test_unselected_desktop_is_not_loaded_or_executed(self):
        self.write_modules('echo unexpected-desktop; exit 99')
        result = self.shell('''
load_preset base
modules_load_selected
for phase in plan preflight install backup configure verify activate; do modules_run "$phase"; done
''')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, 'admin-configure\n')

    def test_unknown_step_fails_without_loading_module_code(self):
        self.write_modules('echo unexpected-desktop; exit 99')
        (self.root / 'presets/invalid.preset').write_text('step desktop\nstep invalid\n')
        result = self.shell('load_preset invalid\nmodules_load_selected\n')
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('Unknown step: invalid', result.stderr)
        self.assertNotIn('unexpected-desktop', result.stdout)

    def test_failed_hook_stops_before_following_commands_and_modules(self):
        self.write_modules('module_admin_configure() { echo configure-started; false; echo swallowed-failure; }')
        result = self.shell('''
load_preset desktop-hyprland
modules_load_selected
modules_run configure
modules_run verify
''')
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('configure-started', result.stdout)
        self.assertNotIn('swallowed-failure', result.stdout)
        self.assertNotIn('desktop-configure', result.stdout)
        self.assertNotIn('desktop-verify', result.stdout)

    def test_declared_missing_hook_is_an_error(self):
        self.write_modules('unset -f module_desktop_verify')
        result = self.shell('load_preset desktop-hyprland\nmodules_load_selected\n')
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('Missing module hook: module_desktop_verify', result.stderr)


class ChromeInstallPhaseTests(unittest.TestCase):
    def run_chrome(self, installed):
        return subprocess.run(['bash', '-c', r'''
set -euo pipefail
project_dir=$1
source "$1/scripts/modules/chrome.sh"
admin_user=alex
chrome_status=$2
pacman() { [[ $* == '-Q google-chrome' ]]; return "$chrome_status"; }
bash() { printf 'installer %s\n' "$*"; }
module_chrome_plan
echo plan-finished
module_chrome_install
echo install-finished
''', 'test', str(PROJECT), str(0 if installed else 1)], text=True, capture_output=True)

    def test_plan_is_read_only_and_missing_chrome_is_installed_in_install_phase(self):
        result = self.run_chrome(False)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('Download Chrome from Google', result.stdout)
        self.assertLess(result.stdout.index('plan-finished'), result.stdout.index('installer '))
        self.assertEqual(result.stdout.count('installer '), 1)

    def test_existing_chrome_needs_no_install(self):
        result = self.run_chrome(True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn('installer ', result.stdout)
        self.assertNotIn('Download Chrome', result.stdout)


class RunnerPhaseTests(unittest.TestCase):
    def test_chrome_and_post_install_checks_precede_backups_watchdog_and_configuration(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            for directory in ['scripts', 'packages', 'presets']:
                shutil.copytree(PROJECT / directory, root / directory)
            # Run the real CLI and transaction assembly against fixture paths.
            # Host eligibility and system effects are replaced, not phase ordering.
            shutil.copy(PROJECT / 'setup.sh', root / 'setup.sh')
            source = (root / 'scripts/lib/runner.sh').read_text()
            source = source.replace('state=/var/lib/aska', 'state=$project_dir/state')
            source = source.replace('/usr/share/omarchy', str(root / 'no-omarchy'))
            source = source.replace('((EUID == 0))', 'true')
            (root / 'scripts/lib/runner.sh').write_text(source)
            with (root / 'scripts/lib/bootstrap.sh').open('a') as script:
                script.write(r'''
record() { printf '%s\n' "$*" >> "$project_dir/trace"; }
check_platform() { :; }
root_preflight() { modules_run preflight privileged; }
verify_setup() { modules_run verify; }
pacman() {
  if [[ $1 == -Syu ]]; then record official-packages;
  elif [[ $* == '-Q google-chrome' ]]; then return 1;
  else return 0; fi
}
''')
            with (root / 'scripts/modules/admin.sh').open('a') as script:
                script.write(r'''
module_admin_read() { admin_home=/home/$admin_user; }
module_admin_preflight() { if [[ $1 == account ]]; then module_admin_read; fi; }
module_admin_configure() { record configure-admin; }
module_admin_verify() { :; }
''')
            with (root / 'scripts/modules/desktop.sh').open('a') as script:
                script.write(r'''
module_desktop_preflight() { record "preflight-$1"; }
module_desktop_backup() { record backup-desktop; }
module_desktop_configure() { record configure-desktop; }
module_desktop_verify() { record verify-desktop; }
module_desktop_activate() { record activate-desktop; }
''')
            # This test isolates the runner's phase ordering from compositor/shell IO.
            with (root / 'scripts/modules/bluetooth.sh').open('a') as script:
                for phase in ['plan', 'preflight', 'backup', 'configure', 'verify']:
                    script.write(f'\nmodule_bluetooth_{phase}() {{ :; }}\n')
            with (root / 'scripts/modules/keyring.sh').open('a') as script:
                for phase in ['plan', 'preflight', 'backup', 'configure', 'verify']:
                    script.write(f'\nmodule_keyring_{phase}() {{ :; }}\n')
            with (root / 'scripts/modules/hyprland-core.sh').open('a') as script:
                for phase in ['plan', 'preflight', 'backup', 'configure', 'verify']:
                    script.write(f'\nmodule_hyprland_core_{phase}() {{ :; }}\n')
            with (root / 'scripts/modules/waybar.sh').open('a') as script:
                for phase in ['plan', 'preflight', 'backup', 'configure', 'verify']:
                    script.write(f'\nmodule_waybar_{phase}() {{ :; }}\n')
            with (root / 'scripts/modules/chrome.sh').open('a') as script:
                for phase in ['preflight', 'backup', 'configure', 'verify']:
                    script.write(f'\nmodule_chrome_{phase}() {{ :; }}\n')
            with (root / 'scripts/lib/transaction.sh').open('a') as script:
                script.write(r'''
save_file() { if [[ $1 == etc/* ]]; then record "backup-$1"; fi; }
arm_rollback() { record watchdog; }
''')
            (root / 'scripts/install-google-chrome.sh').write_text(
                '#!/bin/bash\nprintf "chrome-install\\n" >> "${0%/scripts/*}/trace"\n')
            result = subprocess.run(['bash', str(root / 'setup.sh'), '--user', 'admin', '--apply', '--require-confirmation',
                                     '--preset', 'desktop-hyprland'], text=True, capture_output=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            trace = (root / 'trace').read_text().splitlines()
            self.assertEqual(trace, [
                'preflight-options', 'preflight-unprivileged', 'preflight-account',
                'preflight-privileged', 'preflight-privileged',
                'official-packages', 'chrome-install', 'preflight-privileged',
                'backup-etc/sudoers.d/10-admin', 'backup-desktop', 'watchdog',
                'configure-admin', 'configure-desktop', 'verify-desktop',
                'activate-desktop'])


class RunnerExtensionTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        for directory in ['scripts', 'packages', 'presets']:
            shutil.copytree(PROJECT / directory, self.root / directory)
        shutil.copy(PROJECT / 'setup.sh', self.root / 'setup.sh')
        runner = self.root / 'scripts/lib/runner.sh'
        runner.write_text(runner.read_text()
                          .replace('state=/var/lib/aska', 'state=$project_dir/state')
                          .replace('/usr/share/omarchy', str(self.root / 'no-omarchy'))
                          .replace('((EUID == 0))', 'true'))
        with (self.root / 'scripts/lib/bootstrap.sh').open('a') as script:
            script.write(r"""
record() { printf '%s\n' "$*" >> "$project_dir/trace"; }
check_platform() { :; }
root_preflight() { modules_run preflight privileged; }
pacman() {
  if [[ $1 == -Syu ]]; then record official-packages;
  elif [[ $1 == -Q ]]; then printf '%s 1.0\n' "$2"; fi
}
""")
        with (self.root / 'scripts/modules/admin.sh').open('a') as script:
            script.write(r"""
module_admin_read() { admin_home=/home/$admin_user; }
module_admin_preflight() { if [[ $1 == account ]]; then module_admin_read; fi; }
module_admin_backup() { record backup-admin; }
module_admin_configure() { record configure-admin; }
module_admin_verify() { record verify-admin; }
""")
        with (self.root / 'scripts/lib/transaction.sh').open('a') as script:
            script.write(r"""
arm_rollback() { record watchdog; }
apply_exit() { record "restore-request-$1"; }
systemctl() { if [[ $1 == is-active ]]; then return 3; fi; }
passwd() { [[ $* == '-l root' ]] || exit 99; record lock-root; }
""")
        # This extension changes only a preset, manifest, registry and module.
        # Runner/setup remain byte-identical to the isolated fixture above.
        with (self.root / 'scripts/lib/modules.sh').open('a') as registry:
            registry.write("\nmodule_files[sample-tool]=sample-tool.sh\n"
                           "module_phases[sample-tool]='plan install backup configure verify'\n")
        (self.root / 'presets/sample-tool.preset').write_text(
            '# Description: Example tool $(touch unsafe)\nrequires base\n'
            'packages sample-tool.txt\nstep sample-tool\n')
        (self.root / 'packages/sample-tool.txt').write_text('example-package\n')
        (self.root / 'scripts/modules/sample-tool.sh').write_text(r"""
module_sample_tool_plan() { printf '  - Configure the example tool.\n'; }
module_sample_tool_install() {
  record install-sample
  if [[ ${TEST_FAILURE:-} == install ]]; then false; record swallowed-failure; fi
}
module_sample_tool_backup() { record backup-sample; }
module_sample_tool_configure() {
  record configure-sample
  if [[ ${TEST_FAILURE:-} == configure ]]; then false; record swallowed-failure; fi
}
module_sample_tool_verify() { record verify-sample; }
""")

    def run_cli(self, *args, failure=''):
        return subprocess.run(['bash', str(self.root / 'setup.sh'), *args],
                              cwd=self.root, text=True, capture_output=True,
                              env={**os.environ, 'TEST_FAILURE': failure})

    def trace(self):
        path = self.root / 'trace'
        return path.read_text().splitlines() if path.exists() else []

    def test_new_module_runs_through_existing_cli_without_workflow_edits(self):
        result = self.run_cli('--apply', '--preset', 'sample-tool', '--preset', 'sample-tool')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.trace(), [
            'official-packages', 'install-sample', 'backup-admin', 'backup-sample',
            'configure-admin', 'configure-sample', 'verify-admin', 'verify-sample', 'lock-root'])
        self.assertIn('example-package', result.stdout)
        self.assertFalse((self.root / 'state/pending').exists())
        self.assertFalse((self.root / 'state/confirming').exists())
        self.assertTrue((self.root / 'state/last-apply').exists())

    def test_default_and_explicit_plan_never_install_backup_configure_or_create_state(self):
        for args in [[], ['--plan']]:
            with self.subTest(args=args):
                result = self.run_cli(*args, '--preset', 'sample-tool')
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn('Configure the example tool.', result.stdout)
                self.assertEqual(self.trace(), [])
                self.assertFalse((self.root / 'state').exists())

    def test_new_desktop_and_alias_run_the_lifecycle_without_runner_edits(self):
        runner = (self.root / 'scripts/lib/runner.sh').read_bytes()
        preset = self.root / 'presets/sample-tool.preset'
        preset.write_text(preset.read_text() + 'desktop sample\ndesktop-alias future-ui\n')
        with (self.root / 'scripts/lib/modules.sh').open('a') as registry:
            registry.write("\nmodule_exclusive[sample-tool]=desktop-shell\n")
        result = self.run_cli('--apply', '--desktop', 'future-ui')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.trace(), [
            'official-packages', 'install-sample', 'backup-admin', 'backup-sample',
            'configure-admin', 'configure-sample', 'verify-admin', 'verify-sample', 'lock-root'])
        self.assertIn('example-package', result.stdout)
        self.assertEqual((self.root / 'scripts/lib/runner.sh').read_bytes(), runner)

    def test_missing_or_late_prerequisites_fail_before_feature_load_and_packages(self):
        for module in ['admin', 'desktop', 'waybar', 'lucid', 'ssh']:
            (self.root / f'scripts/modules/{module}.sh').write_text('echo feature-loaded; exit 99\n')
        cases = [
            ('step admin\nstep waybar\n', 'waybar requires module desktop'),
            ('step admin\nstep lucid\nstep desktop\n', 'desktop must precede module lucid'),
            ('step admin\nstep desktop\nstep hyprland-core\nstep lucid\n', 'lucid requires module bluetooth'),
            ('step admin\nstep desktop\nstep hyprland-core\nstep lucid\nstep bluetooth\n', 'bluetooth must precede module lucid'),
            ('step ssh\n', 'ssh requires module admin'),
            ('step desktop\nstep admin\nstep waybar\n', 'admin must precede module desktop'),
        ]
        for selection, error in cases:
            with self.subTest(selection=selection):
                (self.root / 'presets/sample-tool.preset').write_text(selection)
                result = self.run_cli('--apply', '--preset', 'sample-tool')
                self.assertNotEqual(result.returncode, 0)
                self.assertIn(error, result.stderr)
                self.assertNotIn('feature-loaded', result.stdout)
                self.assertEqual(self.trace(), [])
                self.assertFalse((self.root / 'state').exists())

    def test_install_failure_stops_before_backup_watchdog_and_configuration(self):
        result = self.run_cli('--apply', '--preset', 'sample-tool', failure='install')
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(self.trace(), ['official-packages', 'install-sample'])
        self.assertFalse((self.root / 'state/pending').exists())
        self.assertEqual(list((self.root / 'state/backups').iterdir()), [])

    def test_unfinished_confirmation_blocks_new_apply_before_packages(self):
        (self.root / 'state').mkdir()
        (self.root / 'state/confirming').write_text('retained confirmation\n')
        result = self.run_cli('--apply', '--preset', 'sample-tool')
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('Confirmation is unfinished', result.stderr)
        self.assertEqual(self.trace(), [])

    def test_configure_failure_requests_recovery_and_stops_verification(self):
        result = self.run_cli('--apply', '--preset', 'sample-tool', failure='configure')
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(self.trace(), [
            'official-packages', 'install-sample', 'backup-admin', 'backup-sample',
            'configure-admin', 'configure-sample', 'restore-request-1'])

    def add_activation(self):
        with (self.root / 'scripts/lib/modules.sh').open('a') as registry:
            registry.write("\nmodule_phases[sample-tool]+=' activate'\n")
        with (self.root / 'scripts/modules/sample-tool.sh').open('a') as module:
            module.write(r"""
module_sample_tool_activate() {
  record activate-sample
  if [[ ${TEST_FAILURE:-} == activate ]]; then false; record swallowed-failure; fi
}
""")

    def test_activation_follows_verification_and_precedes_completion(self):
        self.add_activation()
        result = self.run_cli('--apply', '--preset', 'sample-tool')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.trace(), [
            'official-packages', 'install-sample', 'backup-admin', 'backup-sample',
            'configure-admin', 'configure-sample', 'verify-admin', 'verify-sample',
            'activate-sample', 'lock-root'])
        self.assertTrue((self.root / 'state/last-apply').exists())

    def test_activation_failure_requests_recovery_before_completion(self):
        self.add_activation()
        result = self.run_cli('--apply', '--preset', 'sample-tool', failure='activate')
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(self.trace(), [
            'official-packages', 'install-sample', 'backup-admin', 'backup-sample',
            'configure-admin', 'configure-sample', 'verify-admin', 'verify-sample',
            'activate-sample', 'restore-request-1'])
        self.assertFalse((self.root / 'state/last-apply').exists())

    def test_verification_alone_never_activates(self):
        self.add_activation()
        with (self.root / 'scripts/lib/transaction.sh').open('a') as script:
            script.write(r"""
passwd() {
  if [[ $* == '-S root' ]]; then echo 'root L'; return; fi
  [[ $* == '-l root' ]] || exit 99; record lock-root
}
""")
        result = self.run_cli('--apply', '--preset', 'sample-tool')
        self.assertEqual(result.returncode, 0, result.stderr)
        (self.root / 'trace').unlink()
        result = self.run_cli('--verify', '--preset', 'sample-tool')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.trace(), ['verify-admin', 'verify-sample'])

    def test_timed_confirmation_is_explicit_and_does_not_finalize_apply(self):
        result = self.run_cli('--apply', '--preset', 'sample-tool', '--require-confirmation')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('watchdog', self.trace())
        self.assertNotIn('lock-root', self.trace())
        self.assertTrue((self.root / 'state/pending').exists())
        self.assertFalse((self.root / 'state/last-apply').exists())

    def test_confirmation_option_is_rejected_for_other_operations_and_reports(self):
        for args in [('--confirm',), ('--verify',), ('--rollback',), ('--plan', '--json'),
                     ('--plan', '--explain'), ('--apply', '--require-confirmation')]:
            with self.subTest(args=args):
                result = self.run_cli(*args, '--require-confirmation')
                self.assertNotEqual(result.returncode, 0)
                self.assertIn('--require-confirmation', result.stdout + result.stderr)
                self.assertEqual(self.trace(), [])
                self.assertFalse((self.root / 'state').exists())

    def test_help_and_listing_discover_description_without_loading_module(self):
        (self.root / 'scripts/modules/sample-tool.sh').write_text('exit 99\n')
        for flag in ['--help', '--list-presets']:
            with self.subTest(flag=flag):
                result = self.run_cli(flag)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn('sample-tool', result.stdout)
                self.assertIn('Example tool $(touch unsafe)', result.stdout)
                self.assertFalse((self.root / 'unsafe').exists())
                self.assertEqual(self.trace(), [])

    def test_listing_rejects_symlinked_preset(self):
        (self.root / 'presets/linked.preset').symlink_to(self.root / 'presets/base.preset')
        result = self.run_cli('--list-presets')
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('Invalid preset file', result.stderr)


class UnitReportTests(unittest.TestCase):
    def report(self, arguments, status, code):
        return subprocess.run(['bash', '-c', r"""
set -euo pipefail
source "$1/scripts/lib/unit-status.sh"
die() { printf 'Error: %s\n' "$*" >&2; exit 1; }
systemctl() {
  printf 'systemctl %s\n' "$*" >&2
  [[ -z $TEST_STATUS ]] || printf '%s\n' "$TEST_STATUS"
  return "$TEST_CODE"
}
module_unit_report $TEST_ARGUMENTS
echo continued
""", 'test', str(PROJECT)], text=True, capture_output=True,
                              env={**os.environ, 'TEST_ARGUMENTS': arguments,
                                   'TEST_STATUS': status, 'TEST_CODE': str(code)})

    def test_passing_check_names_the_unit_beside_its_state(self):
        for arguments, status, command in [
                ('greetd.service enabled', 'enabled', 'is-enabled greetd.service'),
                ('ufw.service active', 'active', 'is-active ufw.service'),
                ('gnome-keyring-daemon.socket enabled --global', 'enabled',
                 '--global is-enabled gnome-keyring-daemon.socket')]:
            with self.subTest(arguments=arguments):
                result = self.report(arguments, status, 0)
                self.assertEqual(result.returncode, 0, result.stderr)
                unit = arguments.split()[0]
                self.assertEqual(result.stdout, f'{unit}: {status}\ncontinued\n')
                self.assertEqual(result.stderr, f'systemctl {command}\n')

    def test_failing_check_stops_and_names_the_unit_and_reported_state(self):
        for status, message in [('inactive', 'sshd.service is not active (inactive)'),
                                ('', 'sshd.service is not active')]:
            with self.subTest(status=status):
                result = self.report('sshd.service active', status, 3)
                self.assertNotEqual(result.returncode, 0)
                self.assertEqual(result.stdout, '')
                self.assertTrue(result.stderr.endswith(f'Error: {message}\n'), result.stderr)


if __name__ == '__main__':
    unittest.main()
